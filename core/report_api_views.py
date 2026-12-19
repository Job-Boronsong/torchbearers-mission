import csv
from datetime import date
import json
import logging
import re

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import (
    DiscipleshipReport,
    LoginAudit,
    MANDATORY_INDICATOR_FIELDS,
    MIN_REPORTING_YEAR,
    NARRATIVE_INDICATOR_FIELDS,
    OPTIONAL_INDICATOR_FIELDS,
    UserProfile,
)

logger = logging.getLogger(__name__)

PERIOD_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_INDICATOR_VALUE = 1_000_000


def _no_store(response):
    response["Cache-Control"] = "no-store, private"
    response["Pragma"] = "no-cache"
    response["Vary"] = "Cookie"
    return response


def _json_response(payload, status=200):
    return _no_store(JsonResponse(payload, status=status))


def _get_client_ip(request):
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def _get_user_profile(user):
    if not user or not user.is_authenticated:
        return None
    profile, _ = UserProfile.objects.get_or_create(user=user)
    return profile


def user_must_change_password(user):
    profile = _get_user_profile(user)
    return bool(profile and profile.must_change_password)


def user_can_submit_reports(user):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user_must_change_password(user):
        return False
    profile = _get_user_profile(user)
    return bool(
        (profile and profile.is_missionary)
        or user.has_perm("core.submit_discipleshipreport")
    )


def user_can_review_reports(user):
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user_must_change_password(user):
        return False
    if user.is_superuser:
        return True
    profile = _get_user_profile(user)
    return bool(
        (profile and profile.is_report_reviewer)
        or user.has_perm("core.review_discipleshipreport")
    )


def _serialize_user(user):
    profile = _get_user_profile(user)
    full_name = user.get_full_name().strip() or user.username
    must_change = bool(profile and profile.must_change_password)
    return {
        "id": user.id,
        "username": user.username,
        "full_name": full_name,
        "email": user.email,
        "must_change_password": must_change,
        "password_change_url": reverse("password_change") if must_change else None,
        "can_submit_reports": user_can_submit_reports(user),
        "can_review_reports": user_can_review_reports(user),
        "default_ministry_context": profile.default_ministry_context if profile else "",
    }


def _require_authenticated_role(request, *, role):
    user = request.user
    if not user or not user.is_authenticated:
        return _json_response(
            {"error": "Sign-in is required to access missionary reports."},
            status=401,
        )
    if not user.is_active:
        return _json_response(
            {"error": "This account is inactive."},
            status=403,
        )
    if user_must_change_password(user):
        return _json_response(
            {
                "error": "You must change your password before accessing missionary reports.",
                "must_change_password": True,
                "password_change_url": reverse("password_change"),
            },
            status=403,
        )
    if role == "missionary" and not user_can_submit_reports(user):
        return _json_response(
            {"error": "Missionary reporting permission is required."},
            status=403,
        )
    if role == "reviewer" and not user_can_review_reports(user):
        return _json_response(
            {"error": "Authorized mission reviewer permission is required."},
            status=403,
        )
    return None


def _parse_json_body(request):
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, _json_response({"error": "Invalid JSON payload."}, status=400)
    if not isinstance(data, dict):
        return None, _json_response({"error": "JSON body must be an object."}, status=400)
    return data, None


def _parse_reporting_period(raw_value):
    if not isinstance(raw_value, str):
        return None, "Reporting period must be in YYYY-MM format."
    cleaned = raw_value.strip()
    if not PERIOD_PATTERN.match(cleaned):
        return None, "Reporting period must be in YYYY-MM format."
    year, month = map(int, cleaned.split("-"))
    period_date = date(year, month, 1)
    current_month = timezone.localdate().replace(day=1)
    if period_date > current_month:
        return None, "Reporting period cannot be in the future."
    if year < MIN_REPORTING_YEAR:
        return None, f"Reporting period must be {MIN_REPORTING_YEAR}-01 or later."
    return period_date, None


def _parse_non_negative_int(raw_value):
    """
    Parse an indicator count while strictly preserving the distinction between
    blank (None / "") and explicit zero (0 / "0").
    """
    if raw_value is None:
        return None, None
    if isinstance(raw_value, bool):
        return None, "Must be a whole number (0 or greater)."
    if isinstance(raw_value, int):
        if raw_value < 0:
            return None, "Must be 0 or greater."
        if raw_value > MAX_INDICATOR_VALUE:
            return None, f"Must be {MAX_INDICATOR_VALUE} or less."
        return raw_value, None
    if isinstance(raw_value, str):
        stripped = raw_value.strip()
        if stripped == "":
            return None, None
        if not re.fullmatch(r"\d+", stripped):
            return None, "Must be a whole number (0 or greater)."
        parsed = int(stripped)
        if parsed > MAX_INDICATOR_VALUE:
            return None, f"Must be {MAX_INDICATOR_VALUE} or less."
        return parsed, None
    return None, "Must be a whole number (0 or greater)."


def _serialize_report(report, *, include_details=True):
    missionary_display = (
        report.missionary_name.strip()
        or report.missionary.get_full_name().strip()
        or report.missionary.username
    )
    payload = {
        "id": report.id,
        "reporting_period": report.reporting_period_str,
        "missionary_id": report.missionary_id,
        "missionary_username": report.missionary.username,
        "missionary_name": missionary_display,
        "church_context": report.church_context,
        "status": report.status,
        "submitted_at": report.submitted_at.isoformat() if report.submitted_at else None,
        "reviewed_at": report.reviewed_at.isoformat() if report.reviewed_at else None,
        "reviewed_by_name": (
            report.reviewed_by.get_full_name().strip() or report.reviewed_by.username
            if report.reviewed_by
            else None
        ),
        "reviewer_notes": report.reviewer_notes,
        "created_at": report.created_at.isoformat() if report.created_at else None,
        "updated_at": report.updated_at.isoformat() if report.updated_at else None,
        "mandatory_completed_count": sum(
            1 for field in MANDATORY_INDICATOR_FIELDS if getattr(report, field) is not None
        ),
        "mandatory_total_count": len(MANDATORY_INDICATOR_FIELDS),
    }
    if include_details:
        payload["mandatory"] = {
            field: getattr(report, field) for field in MANDATORY_INDICATOR_FIELDS
        }
        payload["optional"] = {
            field: getattr(report, field) for field in OPTIONAL_INDICATOR_FIELDS
        }
        payload["narrative"] = {
            field: getattr(report, field) for field in NARRATIVE_INDICATOR_FIELDS
        }
    return payload


def _extract_and_validate_report_payload(data, *, user, is_submit):
    field_errors = {}

    period_date, period_err = _parse_reporting_period(data.get("reporting_period"))
    if period_err:
        field_errors["reporting_period"] = period_err

    raw_missionary_name = data.get("missionary_name")
    if raw_missionary_name is None:
        missionary_name = user.get_full_name().strip() or user.username
    elif isinstance(raw_missionary_name, str):
        missionary_name = raw_missionary_name.strip() or user.get_full_name().strip() or user.username
    else:
        missionary_name = ""
        field_errors["missionary_name"] = "Must be text."
    if len(missionary_name) > 200:
        field_errors["missionary_name"] = "Must be 200 characters or fewer."

    raw_church_context = data.get("church_context", "")
    if not isinstance(raw_church_context, str):
        church_context = ""
        field_errors["church_context"] = "Must be text."
    else:
        church_context = raw_church_context.strip()
    if len(church_context) > 200:
        field_errors["church_context"] = "Must be 200 characters or fewer."
    if is_submit and not church_context:
        field_errors["church_context"] = "Church / ministry context is required before submission."

    mandatory_src = data.get("mandatory") if isinstance(data.get("mandatory"), dict) else data
    optional_src = data.get("optional") if isinstance(data.get("optional"), dict) else data
    narrative_src = data.get("narrative") if isinstance(data.get("narrative"), dict) else data

    values = {
        "reporting_period": period_date,
        "missionary_name": missionary_name,
        "church_context": church_context,
    }

    for field in MANDATORY_INDICATOR_FIELDS:
        parsed, err = _parse_non_negative_int(mandatory_src.get(field))
        if err:
            field_errors[field] = err
        elif is_submit and parsed is None:
            field_errors[field] = (
                "Required before submission. Enter 0 if none occurred; blank is not treated as zero."
            )
        else:
            values[field] = parsed

    for field in OPTIONAL_INDICATOR_FIELDS:
        parsed, err = _parse_non_negative_int(optional_src.get(field))
        if err:
            field_errors[field] = err
        else:
            values[field] = parsed

    for field in NARRATIVE_INDICATOR_FIELDS:
        raw_text = narrative_src.get(field, "")
        if raw_text is None:
            values[field] = ""
        elif isinstance(raw_text, str):
            trimmed = raw_text.strip()
            if len(trimmed) > 5000:
                field_errors[field] = "Must be 5,000 characters or fewer."
            else:
                values[field] = trimmed
        else:
            field_errors[field] = "Must be text."

    return values, field_errors


def _sanitize_email_line(value):
    return re.sub(r"[\r\n]+", " ", str(value or "")).strip()


def _get_authorized_reviewer_emails():
    User = get_user_model()
    reviewers = (
        User.objects.filter(is_active=True)
        .filter(
            Q(is_superuser=True)
            | Q(userprofile__is_report_reviewer=True)
            | Q(
                user_permissions__codename="review_discipleshipreport",
                user_permissions__content_type__app_label="core",
            )
            | Q(
                groups__permissions__codename="review_discipleshipreport",
                groups__permissions__content_type__app_label="core",
            )
        )
        .exclude(userprofile__must_change_password=True)
        .exclude(email="")
        .distinct()
        .order_by("id")
    )
    recipients = []
    seen = set()
    for user in reviewers:
        email = (user.email or "").strip()
        lowered = email.lower()
        if email and lowered not in seen:
            seen.add(lowered)
            recipients.append(email)
    return recipients


def _notify_reviewers_of_submission(report, *, request=None):
    """
    Send a minimal, privacy-safe notification email to authorized mission reviewers
    when a missionary submits a report. Never include sensitive narrative text or
    raw report indicator values in the email body.
    """
    recipients = _get_authorized_reviewer_emails()
    if not recipients:
        return

    period = _sanitize_email_line(report.reporting_period_str)
    missionary_display = _sanitize_email_line(
        report.missionary_name.strip()
        or report.missionary.get_full_name().strip()
        or report.missionary.username
    )
    church_context = _sanitize_email_line(report.church_context or "Not specified")
    submitted_at_str = (
        report.submitted_at.strftime("%Y-%m-%d %H:%M UTC")
        if report.submitted_at
        else timezone.now().strftime("%Y-%m-%d %H:%M UTC")
    )
    if request is not None:
        portal_url = request.build_absolute_uri("/missionary/reports")
    else:
        portal_url = "https://torchbearersmission.org/missionary/reports"

    subject = f"New Discipleship Report Submitted — {period}"
    message = (
        "Hello Mission Reviewer,\n\n"
        "A new monthly discipleship report has been submitted for review.\n\n"
        f"- Reporting period: {period}\n"
        f"- Missionary / Leader: {missionary_display}\n"
        f"- Church / Ministry context: {church_context}\n"
        f"- Submitted at: {submitted_at_str}\n\n"
        "To protect privacy, report figures and narrative notes are not included in this email.\n"
        "Please sign in to the Torchbearers Mission reporting portal to review the full report:\n"
        f"{portal_url}\n\n"
        "— Torchbearers Mission Incorporated"
    )

    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=recipients,
            fail_silently=False,
        )
    except Exception:
        logger.exception(
            "Failed to send discipleship report submission alert for report %s",
            report.pk,
        )


# ========================= AUTH API =========================
@require_GET
@ensure_csrf_cookie
def api_auth_csrf(request):
    return _json_response({"csrf": "ok"})


@require_GET
@ensure_csrf_cookie
def api_auth_me(request):
    if not request.user.is_authenticated:
        return _json_response({"authenticated": False, "user": None})
    return _json_response({
        "authenticated": True,
        "user": _serialize_user(request.user),
    })


@require_POST
def api_auth_login(request):
    data, error_response = _parse_json_body(request)
    if error_response:
        return error_response

    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return _json_response(
            {"error": "Username and password are required."},
            status=400,
        )

    user = authenticate(request=request, username=username, password=password)
    if user is None:
        LoginAudit.objects.create(
            user=None,
            ip_address=_get_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            successful=False,
        )
        return _json_response(
            {"error": "Invalid username or password, or account temporarily locked."},
            status=401,
        )

    if not user.is_active:
        return _json_response({"error": "This account is inactive."}, status=403)

    login(request, user)
    LoginAudit.objects.create(
        user=user,
        ip_address=_get_client_ip(request),
        user_agent=request.META.get("HTTP_USER_AGENT", ""),
        successful=True,
    )

    return _json_response({
        "authenticated": True,
        "user": _serialize_user(user),
    })


@require_POST
def api_auth_logout(request):
    if request.user.is_authenticated:
        logout(request)
    return _json_response({"authenticated": False, "user": None})


# ========================= MISSIONARY REPORTS API =========================
@require_http_methods(["GET", "POST"])
def api_missionary_reports(request):
    auth_error = _require_authenticated_role(request, role="missionary")
    if auth_error:
        return auth_error

    if request.method == "GET":
        reports = (
            DiscipleshipReport.objects.filter(missionary=request.user)
            .select_related("missionary", "reviewed_by")
            .order_by("-reporting_period", "-updated_at")
        )
        return _json_response({
            "reports": [_serialize_report(r, include_details=False) for r in reports],
        })

    # POST — create draft or submit new report
    data, error_response = _parse_json_body(request)
    if error_response:
        return error_response

    action = (data.get("action") or "draft").strip().lower()
    if action not in ("draft", "submit"):
        return _json_response(
            {"error": "Action must be either 'draft' or 'submit'."},
            status=400,
        )

    is_submit = action == "submit"
    values, field_errors = _extract_and_validate_report_payload(
        data, user=request.user, is_submit=is_submit
    )
    if field_errors:
        return _json_response(
            {
                "error": "Please correct the highlighted fields.",
                "field_errors": field_errors,
            },
            status=400,
        )

    existing = DiscipleshipReport.objects.filter(
        missionary=request.user,
        reporting_period=values["reporting_period"],
    ).first()
    if existing:
        return _json_response(
            {
                "error": (
                    f"You already have a {existing.status} report for "
                    f"{existing.reporting_period_str}. Open that report instead of creating a duplicate."
                ),
                "code": "duplicate_period",
                "existing_report_id": existing.id,
                "existing_status": existing.status,
            },
            status=409,
        )

    report = DiscipleshipReport(
        missionary=request.user,
        status=DiscipleshipReport.STATUS_SUBMITTED if is_submit else DiscipleshipReport.STATUS_DRAFT,
        submitted_at=timezone.now() if is_submit else None,
        **values,
    )

    try:
        with transaction.atomic():
            report.full_clean()
            report.save()
    except IntegrityError:
        duplicate = DiscipleshipReport.objects.filter(
            missionary=request.user,
            reporting_period=values["reporting_period"],
        ).first()
        return _json_response(
            {
                "error": "A report for this reporting period already exists.",
                "code": "duplicate_period",
                "existing_report_id": duplicate.id if duplicate else None,
                "existing_status": duplicate.status if duplicate else None,
            },
            status=409,
        )

    if is_submit:
        _notify_reviewers_of_submission(report, request=request)

    return _json_response(
        {"report": _serialize_report(report, include_details=True)},
        status=201,
    )


@require_http_methods(["GET", "PUT"])
def api_missionary_report_detail(request, report_id):
    auth_error = _require_authenticated_role(request, role="missionary")
    if auth_error:
        return auth_error

    try:
        report = DiscipleshipReport.objects.select_related(
            "missionary", "reviewed_by"
        ).get(pk=report_id)
    except DiscipleshipReport.DoesNotExist:
        return _json_response({"error": "Report not found."}, status=404)

    if report.missionary_id != request.user.id:
        return _json_response(
            {"error": "You do not have permission to access another missionary's report."},
            status=403,
        )

    if request.method == "GET":
        return _json_response({"report": _serialize_report(report, include_details=True)})

    # PUT — update draft or submit draft
    if report.status != DiscipleshipReport.STATUS_DRAFT:
        return _json_response(
            {
                "error": "This report has already been submitted and can no longer be edited.",
                "code": "already_submitted",
            },
            status=409,
        )

    data, error_response = _parse_json_body(request)
    if error_response:
        return error_response

    action = (data.get("action") or "draft").strip().lower()
    if action not in ("draft", "submit"):
        return _json_response(
            {"error": "Action must be either 'draft' or 'submit'."},
            status=400,
        )

    is_submit = action == "submit"
    values, field_errors = _extract_and_validate_report_payload(
        data, user=request.user, is_submit=is_submit
    )
    if field_errors:
        return _json_response(
            {
                "error": "Please correct the highlighted fields.",
                "field_errors": field_errors,
            },
            status=400,
        )

    collision = (
        DiscipleshipReport.objects.filter(
            missionary=request.user,
            reporting_period=values["reporting_period"],
        )
        .exclude(pk=report.pk)
        .first()
    )
    if collision:
        return _json_response(
            {
                "error": (
                    f"Another {collision.status} report already exists for "
                    f"{collision.reporting_period_str}."
                ),
                "code": "duplicate_period",
                "existing_report_id": collision.id,
                "existing_status": collision.status,
            },
            status=409,
        )

    for key, val in values.items():
        setattr(report, key, val)

    if is_submit:
        report.status = DiscipleshipReport.STATUS_SUBMITTED
        report.submitted_at = timezone.now()

    try:
        with transaction.atomic():
            report.full_clean()
            report.save()
    except IntegrityError:
        return _json_response(
            {
                "error": "A report for this reporting period already exists.",
                "code": "duplicate_period",
            },
            status=409,
        )

    if is_submit:
        _notify_reviewers_of_submission(report, request=request)

    return _json_response({"report": _serialize_report(report, include_details=True)})


# ========================= AUTHORIZED REVIEWER API =========================
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe_text(value):
    text = "" if value is None else str(value)
    if text and text[0] in CSV_FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _csv_count_cell(value):
    """Preserve explicit 0 as '0' while keeping unreported/blank None as ''."""
    if value is None:
        return ""
    return str(value)


def _field_verbose_label(field_name):
    return str(DiscipleshipReport._meta.get_field(field_name).verbose_name)


def build_discipleship_summary(reports):
    report_list = list(reports)
    total_reports = len(report_list)
    submitted_count = sum(
        1 for r in report_list if r.status == DiscipleshipReport.STATUS_SUBMITTED
    )
    reviewed_count = sum(
        1 for r in report_list if r.status == DiscipleshipReport.STATUS_REVIEWED
    )
    periods = sorted({r.reporting_period_str for r in report_list}, reverse=True)

    def summarize_fields(fields):
        result = {}
        for field in fields:
            values = [getattr(r, field) for r in report_list]
            non_null = [v for v in values if v is not None]
            reported_count = len(non_null)
            zero_count = sum(1 for v in non_null if v == 0)
            blank_count = total_reports - reported_count
            result[field] = {
                "total": sum(non_null) if reported_count > 0 else None,
                "reported_count": reported_count,
                "zero_count": zero_count,
                "blank_count": blank_count,
            }
        return result

    return {
        "total_reports": total_reports,
        "submitted_count": submitted_count,
        "reviewed_count": reviewed_count,
        "periods": periods,
        "mandatory": summarize_fields(MANDATORY_INDICATOR_FIELDS),
        "optional": summarize_fields(OPTIONAL_INDICATOR_FIELDS),
    }


def build_discipleship_csv_response(reports, *, filename, mode="reports"):
    report_list = list(reports)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)

    if mode == "summary":
        summary = build_discipleship_summary(report_list)
        writer.writerow([
            "Section",
            "Indicator",
            "Total",
            "Reports With Value",
            "Explicit Zero Reports",
            "Blank / Not Applicable Reports",
            "Total Matching Reports",
        ])
        for section_label, fields, section_key in (
            ("Mandatory", MANDATORY_INDICATOR_FIELDS, "mandatory"),
            ("Optional", OPTIONAL_INDICATOR_FIELDS, "optional"),
        ):
            for field in fields:
                stats = summary[section_key][field]
                writer.writerow([
                    section_label,
                    _field_verbose_label(field),
                    _csv_count_cell(stats["total"]),
                    str(stats["reported_count"]),
                    str(stats["zero_count"]),
                    str(stats["blank_count"]),
                    str(summary["total_reports"]),
                ])
        return _no_store(response)

    header = [
        "Reporting Period",
        "Status",
        "Missionary Name",
        "Missionary Username",
        "Church / Ministry Context",
        "Submitted At",
        "Reviewed At",
        "Reviewed By",
        "Reviewer Notes",
        *[_field_verbose_label(f) for f in MANDATORY_INDICATOR_FIELDS],
        *[_field_verbose_label(f) for f in OPTIONAL_INDICATOR_FIELDS],
        *[_field_verbose_label(f) for f in NARRATIVE_INDICATOR_FIELDS],
    ]
    writer.writerow(header)

    for report in report_list:
        missionary_display = (
            report.missionary_name.strip()
            or report.missionary.get_full_name().strip()
            or report.missionary.username
        )
        reviewed_by_name = (
            report.reviewed_by.get_full_name().strip() or report.reviewed_by.username
            if report.reviewed_by
            else ""
        )
        row = [
            report.reporting_period_str,
            report.status,
            _csv_safe_text(missionary_display),
            _csv_safe_text(report.missionary.username),
            _csv_safe_text(report.church_context),
            report.submitted_at.isoformat() if report.submitted_at else "",
            report.reviewed_at.isoformat() if report.reviewed_at else "",
            _csv_safe_text(reviewed_by_name),
            _csv_safe_text(report.reviewer_notes),
            *[_csv_count_cell(getattr(report, f)) for f in MANDATORY_INDICATOR_FIELDS],
            *[_csv_count_cell(getattr(report, f)) for f in OPTIONAL_INDICATOR_FIELDS],
            *[_csv_safe_text(getattr(report, f)) for f in NARRATIVE_INDICATOR_FIELDS],
        ]
        writer.writerow(row)

    return _no_store(response)


def _filter_review_queryset(request):
    qs = (
        DiscipleshipReport.objects.filter(
            status__in=(
                DiscipleshipReport.STATUS_SUBMITTED,
                DiscipleshipReport.STATUS_REVIEWED,
            )
        )
        .select_related("missionary", "reviewed_by")
        .order_by("-reporting_period", "-submitted_at")
    )

    period_filter = (request.GET.get("period") or "").strip()
    from_period_filter = (request.GET.get("from_period") or "").strip()
    to_period_filter = (request.GET.get("to_period") or "").strip()

    if period_filter and (from_period_filter or to_period_filter):
        return (
            None,
            None,
            _json_response(
                {"error": "Use either 'period' or 'from_period'/'to_period', not both."},
                status=400,
            ),
        )

    if period_filter:
        period_date, period_err = _parse_reporting_period(period_filter)
        if period_err:
            return None, None, _json_response({"error": period_err}, status=400)
        qs = qs.filter(reporting_period=period_date)
    else:
        from_date = None
        to_date = None
        if from_period_filter:
            from_date, from_err = _parse_reporting_period(from_period_filter)
            if from_err:
                return None, None, _json_response({"error": f"Invalid from_period: {from_err}"}, status=400)
        if to_period_filter:
            to_date, to_err = _parse_reporting_period(to_period_filter)
            if to_err:
                return None, None, _json_response({"error": f"Invalid to_period: {to_err}"}, status=400)
        if from_date and to_date and from_date > to_date:
            return (
                None,
                None,
                _json_response(
                    {"error": "Start period (from_period) cannot be later than end period (to_period)."},
                    status=400,
                ),
            )
        if from_date:
            qs = qs.filter(reporting_period__gte=from_date)
        if to_date:
            qs = qs.filter(reporting_period__lte=to_date)

    status_filter = (request.GET.get("status") or "").strip().lower()
    if status_filter:
        if status_filter not in (
            DiscipleshipReport.STATUS_SUBMITTED,
            DiscipleshipReport.STATUS_REVIEWED,
        ):
            return (
                None,
                None,
                _json_response(
                    {"error": "Status filter must be 'submitted' or 'reviewed'."},
                    status=400,
                ),
            )
        qs = qs.filter(status=status_filter)

    search = (request.GET.get("q") or "").strip()
    if search:
        qs = qs.filter(
            Q(missionary_name__icontains=search)
            | Q(church_context__icontains=search)
            | Q(missionary__username__icontains=search)
            | Q(missionary__first_name__icontains=search)
            | Q(missionary__last_name__icontains=search)
        )

    filters_meta = {
        "period": period_filter,
        "from_period": from_period_filter,
        "to_period": to_period_filter,
        "status": status_filter,
        "q": search,
    }
    return qs, filters_meta, None


@require_GET
def api_review_reports(request):
    auth_error = _require_authenticated_role(request, role="reviewer")
    if auth_error:
        return auth_error

    qs, _, filter_error = _filter_review_queryset(request)
    if filter_error:
        return filter_error

    report_list = list(qs)
    return _json_response({
        "reports": [_serialize_report(r, include_details=False) for r in report_list],
        "summary": build_discipleship_summary(report_list),
    })


@require_GET
def api_review_reports_export(request):
    auth_error = _require_authenticated_role(request, role="reviewer")
    if auth_error:
        return auth_error

    mode = (request.GET.get("mode") or "reports").strip().lower()
    if mode not in ("reports", "summary"):
        return _json_response(
            {"error": "Export mode must be 'reports' or 'summary'."},
            status=400,
        )

    qs, filters_meta, filter_error = _filter_review_queryset(request)
    if filter_error:
        return filter_error

    if filters_meta["period"]:
        period_slug = filters_meta["period"]
    elif filters_meta["from_period"] and filters_meta["to_period"]:
        period_slug = f"{filters_meta['from_period']}-to-{filters_meta['to_period']}"
    elif filters_meta["from_period"]:
        period_slug = f"from-{filters_meta['from_period']}"
    elif filters_meta["to_period"]:
        period_slug = f"through-{filters_meta['to_period']}"
    else:
        period_slug = "all-periods"
    prefix = "discipleship-summary" if mode == "summary" else "discipleship-reports"
    filename = f"{prefix}-{period_slug}.csv"
    return build_discipleship_csv_response(qs, filename=filename, mode=mode)


def _get_active_missionaries_queryset():
    User = get_user_model()
    return (
        User.objects.filter(is_active=True)
        .filter(
            Q(userprofile__is_missionary=True)
            | Q(
                user_permissions__codename="submit_discipleshipreport",
                user_permissions__content_type__app_label="core",
            )
            | Q(
                groups__permissions__codename="submit_discipleshipreport",
                groups__permissions__content_type__app_label="core",
            )
        )
        .select_related("userprofile")
        .distinct()
        .order_by("first_name", "last_name", "username")
    )


def _serialize_missing_missionary(user):
    profile = getattr(user, "userprofile", None)
    full_name = user.get_full_name().strip() or user.username
    return {
        "id": user.id,
        "username": user.username,
        "full_name": full_name,
        "email": user.email,
        "default_ministry_context": profile.default_ministry_context if profile else "",
    }


def build_monthly_compliance(period_date):
    """
    Build submission compliance data for a single YYYY-MM period.
    Only considers submitted and reviewed reports; private drafts are never
    queried or exposed.
    """
    active_missionaries = list(_get_active_missionaries_queryset())
    submitted_missionary_ids = set(
        DiscipleshipReport.objects.filter(
            reporting_period=period_date,
            status__in=(
                DiscipleshipReport.STATUS_SUBMITTED,
                DiscipleshipReport.STATUS_REVIEWED,
            ),
        ).values_list("missionary_id", flat=True)
    )
    missing_missionaries = [
        _serialize_missing_missionary(user)
        for user in active_missionaries
        if user.id not in submitted_missionary_ids
    ]
    total_active = len(active_missionaries)
    missing_count = len(missing_missionaries)
    submitted_count = total_active - missing_count
    compliance_rate = (
        round((submitted_count / total_active) * 100, 1) if total_active > 0 else None
    )
    return {
        "period": period_date.strftime("%Y-%m"),
        "total_active_missionaries": total_active,
        "submitted_count": submitted_count,
        "missing_count": missing_count,
        "compliance_rate": compliance_rate,
        "missing_missionaries": missing_missionaries,
    }


@require_GET
def api_review_compliance(request):
    auth_error = _require_authenticated_role(request, role="reviewer")
    if auth_error:
        return auth_error

    raw_period = (request.GET.get("period") or "").strip()
    if not raw_period:
        return _json_response(
            {"error": "Query parameter 'period' (YYYY-MM) is required."},
            status=400,
        )

    period_date, period_err = _parse_reporting_period(raw_period)
    if period_err:
        return _json_response({"error": period_err}, status=400)

    return _json_response(build_monthly_compliance(period_date))


@require_GET
def api_review_report_detail(request, report_id):
    auth_error = _require_authenticated_role(request, role="reviewer")
    if auth_error:
        return auth_error

    try:
        report = DiscipleshipReport.objects.select_related(
            "missionary", "reviewed_by"
        ).get(
            pk=report_id,
            status__in=(
                DiscipleshipReport.STATUS_SUBMITTED,
                DiscipleshipReport.STATUS_REVIEWED,
            ),
        )
    except DiscipleshipReport.DoesNotExist:
        return _json_response({"error": "Submitted report not found."}, status=404)

    return _json_response({"report": _serialize_report(report, include_details=True)})


@require_POST
def api_review_report_acknowledge(request, report_id):
    auth_error = _require_authenticated_role(request, role="reviewer")
    if auth_error:
        return auth_error

    try:
        report = DiscipleshipReport.objects.select_related(
            "missionary", "reviewed_by"
        ).get(
            pk=report_id,
            status__in=(
                DiscipleshipReport.STATUS_SUBMITTED,
                DiscipleshipReport.STATUS_REVIEWED,
            ),
        )
    except DiscipleshipReport.DoesNotExist:
        return _json_response({"error": "Submitted report not found."}, status=404)

    data, error_response = _parse_json_body(request)
    if error_response:
        return error_response

    raw_notes = data.get("reviewer_notes", "")
    if raw_notes is None:
        notes = ""
    elif isinstance(raw_notes, str):
        notes = raw_notes.strip()
        if len(notes) > 5000:
            return _json_response(
                {"error": "Reviewer notes must be 5,000 characters or fewer."},
                status=400,
            )
    else:
        return _json_response({"error": "Reviewer notes must be text."}, status=400)

    report.status = DiscipleshipReport.STATUS_REVIEWED
    report.reviewed_by = request.user
    report.reviewed_at = timezone.now()
    report.reviewer_notes = notes
    report.save(update_fields=["status", "reviewed_by", "reviewed_at", "reviewer_notes", "updated_at"])

    return _json_response({"report": _serialize_report(report, include_details=True)})
