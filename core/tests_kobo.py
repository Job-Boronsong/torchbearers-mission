import json
    from unittest import mock

    from django.contrib.auth import get_user_model
    from django.test import TestCase

    from .models import DiscipleshipReport, KoboSyncLog, UserProfile

    User = get_user_model()


    def _valid_kobo_payload(**overrides):
      base = {
          "_id": "9001",
          "_uuid": "uuid-9001",
          "_submitted_by": "daniel.mensah",
          "reporting_period": "2026-10",
          "church_context": "Accra Central Fellowship",
          "people_reached": "40",
          "heard_gospel": "25",
          "decisions_follow_christ": "4",
          "referred_follow_up": "4",
          "people_followed_up": "6",
          "successfully_contacted": "5",
          "connected_local_church": "3",
          "enrolled_discipleship": "8",
          "active_disciples": "7",
          "discipleship_sessions": "6",
          "individual_mentoring": "3",
          "group_bible_study": "3",
          "ministry_activities": "5",
          "leadership_training": "0",
          "inactive_people": "",
      }
      base.update(overrides)
      return base


    class KoboIntegrationTests(TestCase):
      def setUp(self):
          self.missionary = User.objects.create_user(
              username="daniel.mensah", password="Password123!", first_name="Daniel", last_name="Mensah"
          )
          profile, _ = UserProfile.objects.get_or_create(user=self.missionary)
          profile.is_missionary = True
          profile.must_change_password = False
          profile.station_name = "Accra Central Station"
          profile.district_name = "Greater Accra Metro District"
          profile.region_name = "Greater Accra Region"
          profile.kobo_username = "daniel.mensah"
          profile.save()

      def test_config_requires_authentication_and_never_leaks_secrets(self):
          resp = self.client.get("/api/kobo/config/")
          self.assertEqual(resp.status_code, 401)

          self.client.force_login(self.missionary)
          with mock.patch.dict(
              "os.environ",
              {
                  "KOBO_API_TOKEN": "super-secret-token",
                  "KOBO_WEBHOOK_SECRET": "super-secret-webhook",
                  "KOBO_BASE_URL": "https://kf.kobotoolbox.org",
                  "KOBO_ASSET_UID": "aBcDeFg",
              },
              clear=False,
          ):
              resp = self.client.get("/api/kobo/config/")
          self.assertEqual(resp.status_code, 200)
          body = resp.json()
          self.assertTrue(body["api_configured"])
          self.assertTrue(body["webhook_configured"])
          self.assertEqual(body["assigned_station"], "Accra Central Station")
          self.assertNotIn("super-secret-token", json.dumps(body))
          self.assertNotIn("super-secret-webhook", json.dumps(body))

      def test_webhook_imports_deduplicates_and_preserves_zero_vs_blank(self):
          with mock.patch.dict("os.environ", {"KOBO_WEBHOOK_SECRET": "wh-secret"}, clear=False):
              bad = self.client.post(
                  "/api/kobo/webhook/",
                  data=json.dumps(_valid_kobo_payload()),
                  content_type="application/json",
                  HTTP_X_KOBO_WEBHOOK_SECRET="wrong",
              )
              self.assertEqual(bad.status_code, 401)

              ok = self.client.post(
                  "/api/kobo/webhook/",
                  data=json.dumps(_valid_kobo_payload()),
                  content_type="application/json",
                  HTTP_X_KOBO_WEBHOOK_SECRET="wh-secret",
              )
              self.assertEqual(ok.status_code, 201)
              report = DiscipleshipReport.objects.get(kobo_submission_id="9001")
              self.assertEqual(report.station_name, "Accra Central Station")
              self.assertEqual(report.region_name, "Greater Accra Region")
              self.assertEqual(report.leadership_training, 0)
              self.assertIsNone(report.inactive_people)

              dup = self.client.post(
                  "/api/kobo/webhook/",
                  data=json.dumps(_valid_kobo_payload()),
                  content_type="application/json",
                  HTTP_X_KOBO_WEBHOOK_SECRET="wh-secret",
              )
              self.assertEqual(dup.status_code, 200)
              self.assertEqual(dup.json()["status"], "duplicate")
              self.assertEqual(DiscipleshipReport.objects.count(), 1)
              self.assertEqual(KoboSyncLog.objects.count(), 2)
    