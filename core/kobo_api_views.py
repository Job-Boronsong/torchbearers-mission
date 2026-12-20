"""
    Two-layer KoboToolbox integration for TMMS:
    - TMMS controls who can enter the reporting portal and maps each missionary to their
    assigned mission station, district, and region.
    - Kobo forms remain independently authenticated (Option A embedded form).
    - All Kobo API credentials (KOBO_API_TOKEN, KOBO_WEBHOOK_SECRET, KOBO_BASE_URL,
    KOBO_ASSET_UID, KOBO_FORM_URL) live strictly on the backend.
    """

    from datetime import date
    import hmac
    import json
    import os
    import re
    from urllib.error import URLError
    from urllib.request import Request, urlopen

    from django.contrib.auth import get_user_model
    from django.http import JsonResponse
    from django.utils import timezone
    from django.views.decorators.csrf import csrf_exempt
    from django.views.decorators.http import require_GET, require_POST

    from .models import DiscipleshipReport, KoboSyncLog, UserProfile

    User = get_user_model()
    PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
    MAX_COUNT = 1_000_000

    MANDATORY_FIELDS = (
      "people_reached",
      "heard_gospel",
      "decisions_follow_christ",
      "referred_follow_up",
      "people_followed_up",
      "successfully_contacted",
      "connected_local_church",
      "enrolled_discipleship",
      "active_disciples",
      "discipleship_sessions",
      "individual_mentoring",
      "group_bible_study",
      "ministry_activities",
      "leadership_training",
    )

    OPTIONAL_FIELDS = (
      "further_engagement",
      "new_believers_attending",
      "inactive_people",
      "foundational_lessons",
      "biblical_understanding",
      "prayer_bible_habits",
      "christian_character",
      "church_fellowship",
      "readiness_service",
      "ministry_responsibilities",
      "mentored_leadership",
      "discipling_others",
      "multiplication_new_disciples",
      "groups_established",
    )

    NARRATIVE_FIELDS = (
      "testimonies",
      "challenges",
      "pastoral_support",
      "next_month_plans",
    )


    def _no_store(response):
      response["Cache-Control"] = "no-store, private"
      response["Pragma"] = "no-cache"
      response["Vary"] = "Cookie"
      return response


    def _pick_field(payload, key):
      if key in payload:
          return payload[key]
      suffix = f"/{key}"
      for k, v in payload.items():
          if isinstance(k, str) and k.endswith(suffix):
              return v
      return None


    def _parse_int(raw):
      if raw is None:
          return None
      s = str(raw).strip()
      if s == "":
          return None
      if not s.isdigit():
          return "invalid"
      n = int(s)
      if n < 0 or n > MAX_COUNT:
          return "invalid"
      return n


    def ingest_kobo_payload(payload, source):
      """Validate, deduplicate, and save a single KoboToolbox submission."""
      submission_id_raw = _pick_field(payload, "_id")
      submission_id = str(submission_id_raw).strip() if submission_id_raw is not None else None
      if submission_id == "":
          submission_id = None

      instance_uuid_raw = _pick_field(payload, "_uuid")
      instance_uuid = str(instance_uuid_raw).strip() if instance_uuid_raw is not None else None

      if submission_id and DiscipleshipReport.objects.filter(kobo_submission_id=submission_id).exists():
          return ("duplicate", f"Kobo submission {submission_id} already imported.")

      submitted_by = str(
          _pick_field(payload, "_submitted_by")
          or _pick_field(payload, "tmms_username")
          or _pick_field(payload, "kobo_username")
          or ""
      ).strip().lower()
      if not submitted_by:
          return ("rejected", "Submission is missing authenticated Kobo reporter (_submitted_by).")

      profile = (
          UserProfile.objects.select_related("user")
          .filter(is_missionary=True, kobo_username__iexact=submitted_by)
          .first()
          or UserProfile.objects.select_related("user")
          .filter(is_missionary=True, user__username__iexact=submitted_by)
          .first()
      )
      if not profile:
          return ("rejected", f"Reporter '{submitted_by}' is not mapped to an authorised TMMS missionary.")

      period_raw = str(_pick_field(payload, "reporting_period") or "").strip()
      if PERIOD_RE.match(period_raw):
          period_str = period_raw
      elif re.match(r"^\d{4}-\d{2}-\d{2}", period_raw):
          period_str = period_raw[:7]
      else:
          return ("rejected", f"Invalid reporting_period '{period_raw}'. Expected YYYY-MM.")

      year, month = map(int, period_str.split("-"))
      period_date = date(year, month, 1)

      if DiscipleshipReport.objects.filter(
          missionary=profile.user, reporting_period=period_date
      ).exists():
          return ("duplicate", f"A report for {profile.user.username} ({period_str}) already exists.")

      kwargs = {
          "missionary": profile.user,
          "missionary_name": str(_pick_field(payload, "missionary_name") or "").strip()
          or profile.user.get_full_name()
          or profile.user.username,
          "reporting_period": period_date,
          "church_context": str(_pick_field(payload, "church_context") or "").strip()
          or profile.default_ministry_context,
          "station_name": profile.station_name,
          "district_name": profile.district_name,
          "region_name": profile.region_name,
          "status": DiscipleshipReport.STATUS_SUBMITTED,
          "source": source,
          "kobo_submission_id": submission_id,
          "kobo_instance_uuid": instance_uuid,
          "kobo_submitted_by": submitted_by,
          "submitted_at": timezone.now(),
      }

      for field in MANDATORY_FIELDS:
          val = _parse_int(_pick_field(payload, field))
          if val is None or val == "invalid":
              return ("rejected", f"Mandatory indicator '{field}' is missing or invalid (blank is not 0).")
          kwargs[field] = val

      for field in OPTIONAL_FIELDS:
          val = _parse_int(_pick_field(payload, field))
          if val == "invalid":
              return ("rejected", f"Optional indicator '{field}' must be a non-negative integer.")
          kwargs[field] = val

      for field in NARRATIVE_FIELDS:
          raw = _pick_field(payload, field)
          kwargs[field] = "" if raw is None else str(raw).strip()

      DiscipleshipReport.objects.create(**kwargs)
      return ("imported", "Imported Kobo submission and associated with TMMS station.")


    @require_GET
    def api_kobo_config(request):
      if not request.user.is_authenticated:
          return _no_store(JsonResponse({"error": "Sign-in is required."}, status=401))

      profile, _ = UserProfile.objects.get_or_create(user=request.user)
      form_url = (os.environ.get("KOBO_FORM_URL") or "").strip() or None
      api_configured = bool(
          (os.environ.get("KOBO_API_TOKEN") or "").strip()
          and (os.environ.get("KOBO_BASE_URL") or "").strip()
          and (os.environ.get("KOBO_ASSET_UID") or "").strip()
      )
      webhook_configured = bool((os.environ.get("KOBO_WEBHOOK_SECRET") or "").strip())

      recent_logs = []
      if profile.is_report_reviewer:
          for log in KoboSyncLog.objects.all()[:10]:
              recent_logs.append(
                  {
                      "id": log.id,
                      "mode": log.mode,
                      "status": log.status,
                      "imported_count": log.imported_count,
                      "duplicate_count": log.duplicate_count,
                      "rejected_count": log.rejected_count,
                      "message": log.message,
                      "created_at": log.created_at.isoformat(),
                  }
              )

      return _no_store(
          JsonResponse(
              {
                  "form_configured": bool(form_url),
                  "api_configured": api_configured,
                  "webhook_configured": webhook_configured,
                  "form_embed_url": form_url,
                  "webhook_path": "/api/kobo/webhook/",
                  "assigned_station": profile.station_name,
                  "assigned_district": profile.district_name,
                  "assigned_region": profile.region_name,
                  "kobo_username": profile.kobo_username or request.user.username,
                  "recent_logs": recent_logs,
              }
          )
      )


    @csrf_exempt
    @require_POST
    def api_kobo_webhook(request):
      expected_secret = (os.environ.get("KOBO_WEBHOOK_SECRET") or "").strip()
      if not expected_secret:
          return _no_store(
              JsonResponse(
                  {
                      "error": (
                          "Kobo webhook receiver is not yet configured. "
                          "Set KOBO_WEBHOOK_SECRET on the backend."
                      )
                  },
                  status=503,
              )
          )

      supplied_secret = (
          request.headers.get("X-Kobo-Webhook-Secret") or request.GET.get("secret") or ""
      ).strip()
      if not supplied_secret or not hmac.compare_digest(supplied_secret, expected_secret):
          return _no_store(JsonResponse({"error": "Invalid Kobo webhook secret."}, status=401))

      try:
          payload = json.loads(request.body.decode("utf-8"))
      except (UnicodeDecodeError, json.JSONDecodeError):
          return _no_store(JsonResponse({"error": "Expected JSON payload."}, status=400))

      if not isinstance(payload, dict):
          return _no_store(JsonResponse({"error": "Expected JSON object payload."}, status=400))

      outcome, message = ingest_kobo_payload(payload, DiscipleshipReport.SOURCE_KOBO_WEBHOOK)
      KoboSyncLog.objects.create(
          mode=KoboSyncLog.MODE_WEBHOOK,
          status="error" if outcome == "rejected" else "success",
          imported_count=1 if outcome == "imported" else 0,
          duplicate_count=1 if outcome == "duplicate" else 0,
          rejected_count=1 if outcome == "rejected" else 0,
          message=message,
      )

      if outcome == "rejected":
          return _no_store(JsonResponse({"error": message}, status=422))
      return _no_store(
          JsonResponse(
              {"status": outcome, "message": message},
              status=201 if outcome == "imported" else 200,
          )
      )


    @require_POST
    def api_kobo_sync(request):
      if not request.user.is_authenticated:
          return _no_store(JsonResponse({"error": "Sign-in is required."}, status=401))

      profile, _ = UserProfile.objects.get_or_create(user=request.user)
      if not profile.is_report_reviewer:
          return _no_store(
              JsonResponse(
                  {"error": "Assistant Mission Secretary or Mission Secretary permission required."},
                  status=403,
              )
          )

      token = (os.environ.get("KOBO_API_TOKEN") or "").strip()
      base_url = (os.environ.get("KOBO_BASE_URL") or "").strip().rstrip("/")
      asset_uid = (os.environ.get("KOBO_ASSET_UID") or "").strip()
      if not token or not base_url or not asset_uid:
          return _no_store(
              JsonResponse(
                  {
                      "error": (
                          "Kobo REST API credentials are not configured yet. "
                          "Set KOBO_API_TOKEN, KOBO_BASE_URL, and KOBO_ASSET_UID on the backend."
                      )
                  },
                  status=503,
              )
          )

      endpoint = f"{base_url}/api/v2/assets/{asset_uid}/data.json"
      req = Request(
          endpoint,
          headers={"Authorization": f"Token {token}", "Accept": "application/json"},
      )
      try:
          with urlopen(req, timeout=20) as upstream:
              data = json.loads(upstream.read().decode("utf-8"))
      except (URLError, TimeoutError, json.JSONDecodeError) as exc:
          KoboSyncLog.objects.create(
              mode=KoboSyncLog.MODE_REST_SYNC,
              status="error",
              message=str(exc),
              triggered_by=request.user,
          )
          return _no_store(JsonResponse({"error": f"Failed to reach Kobo API: {exc}"}, status=502))

      items = data.get("results") if isinstance(data, dict) else []
      imported = duplicates = rejected = 0
      for item in items if isinstance(items, list) else []:
          if not isinstance(item, dict):
              rejected += 1
              continue
          outcome, _ = ingest_kobo_payload(item, DiscipleshipReport.SOURCE_KOBO_API)
          if outcome == "imported":
              imported += 1
          elif outcome == "duplicate":
              duplicates += 1
          else:
              rejected += 1

      summary_msg = (
          f"Synced {len(items)} Kobo record(s): {imported} imported, "
          f"{duplicates} duplicates skipped, {rejected} rejected."
      )
      KoboSyncLog.objects.create(
          mode=KoboSyncLog.MODE_REST_SYNC,
          status="partial" if rejected else "success",
          imported_count=imported,
          duplicate_count=duplicates,
          rejected_count=rejected,
          message=summary_msg,
          triggered_by=request.user,
      )
      return _no_store(
          JsonResponse(
              {
                  "imported_count": imported,
                  "duplicate_count": duplicates,
                  "rejected_count": rejected,
                  "message": summary_msg,
              }
          )
      )
    