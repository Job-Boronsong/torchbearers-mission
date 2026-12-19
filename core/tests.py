from datetime import date
import json
from io import BytesIO
import tempfile
from unittest.mock import Mock, patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.admin.models import LogEntry, ADDITION, DELETION
from django.contrib.contenttypes.models import ContentType
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from .models import (
    DiscipleshipReport,
    Donation,
    LoginAudit,
    MANDATORY_INDICATOR_FIELDS,
    Newsletter,
    NewsletterAllowedDomain,
    NewsletterClick,
    NewsletterSubscriber,
    Project,
    UserProfile,
)


class NewsletterRedirectSecurityTests(TestCase):
    def setUp(self):
        self.newsletter = Newsletter.objects.create(
            title="Monthly update",
            subject="Torchbearers news",
            body="<p>Latest news</p>",
        )
        self.subscriber = NewsletterSubscriber.objects.create(
            email="reader@example.com",
        )

    @patch("core.views.send_mail")
    def test_subscription_ignores_untrusted_referrer(self, send_mail):
        response = self.client.post(
            reverse("core:newsletter_subscribe"),
            {"email": "new-reader@example.com"},
            HTTP_REFERER="https://attacker.example/phishing",
        )

        self.assertRedirects(response, "/")

    @patch("core.views.send_mail")
    def test_subscription_uses_fixed_destination_without_referrer(self, send_mail):
        response = self.client.post(
            reverse("core:newsletter_subscribe"),
            {"email": ""},
            HTTP_REFERER="https://attacker.example/phishing",
        )

        self.assertRedirects(response, "/")

    def test_newsletter_click_rejects_untrusted_absolute_url(self):
        response = self.client.get(
            reverse(
                "core:newsletter_click_redirect",
                args=[self.newsletter.id, self.subscriber.id],
            ),
            {"url": "https://attacker.example/phishing"},
        )

        self.assertRedirects(response, "/")
        self.assertFalse(NewsletterClick.objects.exists())

    def test_newsletter_click_rejects_protocol_relative_url(self):
        response = self.client.get(
            reverse(
                "core:newsletter_click_redirect",
                args=[self.newsletter.id, self.subscriber.id],
            ),
            {"next": "//attacker.example/phishing"},
        )

        self.assertRedirects(response, "/")
        self.assertFalse(NewsletterClick.objects.exists())

    def test_newsletter_click_rejects_malformed_url(self):
        response = self.client.get(
            reverse(
                "core:newsletter_click_redirect",
                args=[self.newsletter.id, self.subscriber.id],
            ),
            {"url": "https://[invalid-hostname"},
        )

        self.assertRedirects(response, "/")
        self.assertFalse(NewsletterClick.objects.exists())

    def test_newsletter_click_allows_same_site_relative_path(self):
        target = "/projects/hope/?source=newsletter"
        response = self.client.get(
            reverse(
                "core:newsletter_click_redirect",
                args=[self.newsletter.id, self.subscriber.id],
            ),
            {"url": target},
        )

        self.assertRedirects(response, target, fetch_redirect_response=False)
        self.assertTrue(
            NewsletterClick.objects.filter(
                newsletter=self.newsletter,
                subscriber=self.subscriber,
                url=target,
            ).exists()
        )

    def test_newsletter_click_allows_approved_domain(self):
        target = "https://www.torchbearersmission.org/projects/hope/?source=newsletter"
        response = self.client.get(
            reverse(
                "core:newsletter_click_redirect",
                args=[self.newsletter.id, self.subscriber.id],
            ),
            {"url": target},
        )

        self.assertRedirects(response, target, fetch_redirect_response=False)
        self.assertTrue(
            NewsletterClick.objects.filter(
                newsletter=self.newsletter,
                subscriber=self.subscriber,
                url=target,
            ).exists()
        )

    def test_newsletter_click_allows_domain_added_to_admin_allowlist(self):
        NewsletterAllowedDomain.objects.create(domain="trusted-partner.example")
        target = "https://trusted-partner.example/campaign"

        response = self.client.get(
            reverse(
                "core:newsletter_click_redirect",
                args=[self.newsletter.id, self.subscriber.id],
            ),
            {"url": target},
        )

        self.assertRedirects(response, target, fetch_redirect_response=False)

    def test_newsletter_click_rejects_domain_after_allowlist_removal(self):
        allowed_domain = NewsletterAllowedDomain.objects.create(
            domain="trusted-partner.example"
        )
        target = "https://trusted-partner.example/campaign"
        allowed_domain.delete()

        response = self.client.get(
            reverse(
                "core:newsletter_click_redirect",
                args=[self.newsletter.id, self.subscriber.id],
            ),
            {"url": target},
        )

        self.assertRedirects(response, "/")
        self.assertFalse(NewsletterClick.objects.exists())

    def test_newsletter_allowed_domain_rejects_non_hostname_values(self):
        for invalid_domain in (
            "https://trusted-partner.example",
            "trusted-partner.example/path",
            "*.trusted-partner.example",
            "trusted-partner.example:8443",
        ):
            with self.subTest(invalid_domain=invalid_domain):
                with self.assertRaises(ValidationError):
                    NewsletterAllowedDomain.objects.create(domain=invalid_domain)

    def test_admin_allowlist_changes_are_protected_and_audited(self):
        admin_user = get_user_model().objects.create_superuser(
            username="newsletter-admin",
            email="admin@example.com",
            password="strong-admin-password",
        )
        admin_user.userprofile.must_change_password = False
        admin_user.userprofile.save(update_fields=["must_change_password"])
        changelist_url = reverse("admin:core_newsletteralloweddomain_changelist")
        add_url = reverse("admin:core_newsletteralloweddomain_add")
        response = self.client.get(add_url)
        self.assertRedirects(
            response,
            f"{reverse('admin:login')}?next={add_url}",
        )

        self.client.force_login(admin_user)

        response = self.client.post(add_url, {"domain": "trusted-partner.example"})
        self.assertRedirects(response, changelist_url)

        allowed_domain = NewsletterAllowedDomain.objects.get(
            domain="trusted-partner.example"
        )
        content_type = ContentType.objects.get_for_model(NewsletterAllowedDomain)
        self.assertTrue(
            LogEntry.objects.filter(
                user=admin_user,
                content_type=content_type,
                object_id=str(allowed_domain.pk),
                action_flag=ADDITION,
            ).exists()
        )

        response = self.client.post(
            reverse(
                "admin:core_newsletteralloweddomain_delete",
                args=[allowed_domain.pk],
            ),
            {"post": "yes"},
        )
        self.assertRedirects(response, changelist_url)
        self.assertFalse(
            NewsletterAllowedDomain.objects.filter(pk=allowed_domain.pk).exists()
        )
        self.assertTrue(
            LogEntry.objects.filter(
                user=admin_user,
                content_type=content_type,
                object_id=str(allowed_domain.pk),
                action_flag=DELETION,
            ).exists()
        )


class DonationVerificationSecurityTests(TestCase):
    verify_url = reverse("core:verify_donation")

    def test_frontend_callback_path_reaches_django_and_rejects_invalid_request(self):
        response = self.client.get(
            "/donation/verify/",
            {"transaction_id": "not-a-numeric-transaction"},
        )

        self.assertRedirects(response, "/")

    def test_verify_donation_rejects_invalid_transaction_ids(self):
        invalid_transaction_ids = (
            "abc123",
            "123/verify",
            "123%2Fverify",
            "-1",
            " 123",
        )

        with patch("core.views.requests.get") as get:
            for transaction_id in invalid_transaction_ids:
                with self.subTest(transaction_id=transaction_id):
                    response = self.client.get(
                        self.verify_url,
                        {"transaction_id": transaction_id},
                    )

                    self.assertRedirects(response, "/")

        get.assert_not_called()
        self.assertFalse(Donation.objects.exists())

    @override_settings(FLUTTERWAVE_SECRET_KEY="test-flutterwave-secret")
    @patch("core.views.send_mail")
    @patch("core.views.requests.get")
    def test_verify_donation_accepts_valid_transaction_id(
        self, get, send_mail
    ):
        transaction_id = "1234567890"
        payment_response = Mock()
        payment_response.json.return_value = {
            "status": "success",
            "data": {
                "id": int(transaction_id),
                "status": "successful",
                "currency": "GHS",
                "amount": 50,
                "customer": {
                    "name": "Ama Mensah",
                    "email": "ama@example.com",
                    "phonenumber": "233555123456",
                },
                "payment_type": "card",
            },
        }
        get.return_value = payment_response

        response = self.client.get(
            self.verify_url,
            {"transaction_id": transaction_id},
        )

        self.assertRedirects(response, "/")
        get.assert_called_once_with(
            (
                "https://api.flutterwave.com/v3/transactions/"
                f"{transaction_id}/verify"
            ),
            headers={
                "Authorization": "Bearer test-flutterwave-secret",
                "Content-Type": "application/json",
            },
            timeout=15,
            allow_redirects=False,
        )
        donation = Donation.objects.get(transaction_id=transaction_id)
        self.assertEqual(donation.donor_name, "Ama Mensah")
        self.assertEqual(donation.email, "ama@example.com")
        self.assertEqual(donation.amount, 50)
        self.assertEqual(donation.payment_method, "card")
        self.assertTrue(donation.is_verified)
        send_mail.assert_called_once()

    @override_settings(FLUTTERWAVE_SECRET_KEY="test-flutterwave-secret")
    @patch("core.views.send_mail")
    @patch("core.views.requests.get")
    def test_verify_donation_rejects_unsupported_payment_method(
        self, get, send_mail
    ):
        transaction_id = "1234567890"
        payment_response = Mock()
        payment_response.json.return_value = {
            "status": "success",
            "data": {
                "id": int(transaction_id),
                "status": "successful",
                "currency": "GHS",
                "amount": 50,
                "customer": {
                    "name": "Ama Mensah",
                    "email": "ama@example.com",
                },
                "payment_type": "banktransfer",
            },
        }
        get.return_value = payment_response

        response = self.client.get(
            self.verify_url,
            {"transaction_id": transaction_id},
        )

        self.assertRedirects(response, "/")
        self.assertFalse(Donation.objects.exists())
        send_mail.assert_not_called()

    @override_settings(FLUTTERWAVE_SECRET_KEY="test-flutterwave-secret")
    @patch("core.views.send_mail")
    @patch("core.views.requests.get")
    def test_verify_donation_rejects_unsuccessful_or_mismatched_payment_responses(
        self, get, send_mail
    ):
        transaction_id = "1234567890"
        valid_transaction_data = {
            "id": int(transaction_id),
            "status": "successful",
            "currency": "GHS",
            "amount": 50,
            "customer": {
                "name": "Ama Mensah",
                "email": "ama@example.com",
            },
            "payment_type": "card",
        }
        rejected_responses = (
            (
                "unsuccessful API response",
                {"status": "error", "data": valid_transaction_data},
            ),
            (
                "unsuccessful transaction",
                {
                    "status": "success",
                    "data": {**valid_transaction_data, "status": "failed"},
                },
            ),
            (
                "mismatched transaction ID",
                {
                    "status": "success",
                    "data": {**valid_transaction_data, "id": 987654321},
                },
            ),
            (
                "wrong currency",
                {
                    "status": "success",
                    "data": {**valid_transaction_data, "currency": "USD"},
                },
            ),
            (
                "zero amount",
                {
                    "status": "success",
                    "data": {**valid_transaction_data, "amount": 0},
                },
            ),
            (
                "negative amount",
                {
                    "status": "success",
                    "data": {**valid_transaction_data, "amount": -1},
                },
            ),
            (
                "non-numeric amount",
                {
                    "status": "success",
                    "data": {**valid_transaction_data, "amount": "not-an-amount"},
                },
            ),
        )

        for case, response_data in rejected_responses:
            with self.subTest(case=case):
                payment_response = Mock()
                payment_response.json.return_value = response_data
                get.return_value = payment_response

                response = self.client.get(
                    self.verify_url,
                    {"transaction_id": transaction_id},
                )

                self.assertRedirects(response, "/")
                self.assertFalse(Donation.objects.exists())

        self.assertEqual(get.call_count, len(rejected_responses))
        send_mail.assert_not_called()


class CKEditorImageUploadTests(TestCase):
    def setUp(self):
        self.staff_user = get_user_model().objects.create_user(
            username="project-editor",
            password="test-password",
            is_staff=True,
        )
        UserProfile.objects.filter(user=self.staff_user).update(
            must_change_password=False
        )
        self.client.force_login(self.staff_user)

    def test_project_editor_file_picker_accepts_jpg_images(self):
        description_field = Project._meta.get_field("description").formfield()

        html = description_field.widget.render(
            "description",
            "",
            attrs={"id": "id_description"},
        )

        self.assertIn("&quot;jpg&quot;", html)
        self.assertIn("&quot;jpeg&quot;", html)

    def test_staff_user_can_upload_jpg_into_project_description(self):
        image_data = BytesIO()
        Image.new("RGB", (8, 8), color="red").save(image_data, format="JPEG")
        upload = SimpleUploadedFile(
            "project-paragraph.jpg",
            image_data.getvalue(),
            content_type="image/jpeg",
        )

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    reverse("ck_editor_5_upload_file"),
                    {"upload": upload},
                )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["url"].endswith("project-paragraph.jpg"))


class DiscipleshipReportingSecurityAndWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.missionary_a = User.objects.create_user(
            username="missionary_a",
            email="a@torchbearersmission.org",
            first_name="Kwame",
            last_name="Mensah",
            password="StrongPassword!123",
        )
        UserProfile.objects.filter(user=self.missionary_a).update(
            must_change_password=False,
            is_missionary=True,
            is_report_reviewer=False,
            default_ministry_context="Accra Central Fellowship",
        )

        self.missionary_b = User.objects.create_user(
            username="missionary_b",
            email="b@torchbearersmission.org",
            first_name="Abena",
            last_name="Owusu",
            password="StrongPassword!123",
        )
        UserProfile.objects.filter(user=self.missionary_b).update(
            must_change_password=False,
            is_missionary=True,
            is_report_reviewer=False,
        )

        self.reviewer = User.objects.create_user(
            username="mission_reviewer",
            email="reviewer@torchbearersmission.org",
            first_name="Rev",
            last_name="Director",
            password="StrongPassword!123",
            is_staff=True,
        )
        UserProfile.objects.filter(user=self.reviewer).update(
            must_change_password=False,
            is_missionary=False,
            is_report_reviewer=True,
        )

        self.regular_staff = User.objects.create_user(
            username="blog_editor",
            email="editor@torchbearersmission.org",
            password="StrongPassword!123",
            is_staff=True,
        )
        UserProfile.objects.filter(user=self.regular_staff).update(
            must_change_password=False,
            is_missionary=False,
            is_report_reviewer=False,
        )

        self.locked_password_missionary = User.objects.create_user(
            username="new_missionary",
            email="new@torchbearersmission.org",
            password="StrongPassword!123",
        )
        UserProfile.objects.filter(user=self.locked_password_missionary).update(
            must_change_password=True,
            is_missionary=True,
        )

        today = timezone.localdate()
        self.current_period = today.strftime("%Y-%m")
        if today.month == 1:
            self.previous_period = f"{today.year - 1}-12"
        else:
            self.previous_period = f"{today.year}-{today.month - 1:02d}"
        if today.month == 12:
            self.future_period = f"{today.year + 1}-01"
        else:
            self.future_period = f"{today.year}-{today.month + 1:02d}"

    def _complete_payload(self, *, period=None, action="submit", zero_all=False):
        mandatory = {
            field: (0 if zero_all else idx + 1)
            for idx, field in enumerate(MANDATORY_INDICATOR_FIELDS)
        }
        return {
            "action": action,
            "reporting_period": period or self.current_period,
            "missionary_name": "Kwame Mensah",
            "church_context": "Accra Central Fellowship",
            "mandatory": mandatory,
            "optional": {
                "further_engagement": 0,
                "new_believers_attending": None,
                "foundational_lessons": 4,
            },
            "narrative": {
                "testimonies": "Two families completed discipleship foundations.",
                "challenges": "Heavy rains delayed midweek sessions.",
                "pastoral_support": "One household needs counseling follow-up.",
                "next_month_plans": "Launch a new community Bible study group.",
            },
        }

    def test_unauthenticated_users_cannot_read_submit_or_review_reports(self):
        endpoints = [
            ("get", reverse("api_missionary_reports")),
            ("post", reverse("api_missionary_reports")),
            ("get", reverse("api_review_reports")),
        ]
        for method, url in endpoints:
            with self.subTest(method=method, url=url):
                if method == "get":
                    response = self.client.get(url)
                else:
                    response = getattr(self.client, method)(
                        url,
                        data=json.dumps({}),
                        content_type="application/json",
                    )
                self.assertEqual(response.status_code, 401)
                self.assertIn("no-store", response["Cache-Control"])

    def test_csrf_is_enforced_on_login_and_report_submission(self):
        csrf_client = Client(enforce_csrf_checks=True)
        login_url = reverse("api_auth_login")

        rejected = csrf_client.post(
            login_url,
            data=json.dumps({
                "username": "missionary_a",
                "password": "StrongPassword!123",
            }),
            content_type="application/json",
        )
        self.assertEqual(rejected.status_code, 403)

        csrf_resp = csrf_client.get(reverse("api_auth_csrf"))
        self.assertEqual(csrf_resp.status_code, 200)
        token = csrf_client.cookies["csrftoken"].value

        ok = csrf_client.post(
            login_url,
            data=json.dumps({
                "username": "missionary_a",
                "password": "StrongPassword!123",
            }),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["authenticated"])
        self.assertTrue(ok.json()["user"]["can_submit_reports"])
        self.assertTrue(
            LoginAudit.objects.filter(user=self.missionary_a, successful=True).exists()
        )

        # Logout clears session
        logout_token = csrf_client.cookies["csrftoken"].value
        logout_resp = csrf_client.post(
            reverse("api_auth_logout"),
            HTTP_X_CSRFTOKEN=logout_token,
        )
        self.assertEqual(logout_resp.status_code, 200)
        after_logout = csrf_client.get(reverse("api_missionary_reports"))
        self.assertEqual(after_logout.status_code, 401)

    def test_forced_password_change_blocks_report_api_with_json_403(self):
        self.client.force_login(self.locked_password_missionary)

        me = self.client.get(reverse("api_auth_me"))
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.json()["user"]["must_change_password"])
        self.assertFalse(me.json()["user"]["can_submit_reports"])

        reports = self.client.get(reverse("api_missionary_reports"))
        self.assertEqual(reports.status_code, 403)
        self.assertTrue(reports.json()["must_change_password"])

    def test_non_missionary_staff_cannot_access_missionary_or_reviewer_endpoints(self):
        self.client.force_login(self.regular_staff)

        self.assertEqual(self.client.get(reverse("api_missionary_reports")).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse("api_missionary_reports"),
                data=json.dumps(self._complete_payload()),
                content_type="application/json",
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get(reverse("api_review_reports")).status_code, 403)

    def test_zero_is_accepted_and_distinct_from_blank(self):
        self.client.force_login(self.missionary_a)

        # Blank mandatory indicator rejected on submit
        incomplete = self._complete_payload(zero_all=True)
        incomplete["mandatory"]["people_reached"] = None
        incomplete["mandatory"]["heard_gospel"] = ""
        resp_blank = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(incomplete),
            content_type="application/json",
        )
        self.assertEqual(resp_blank.status_code, 400)
        field_errors = resp_blank.json()["field_errors"]
        self.assertIn("people_reached", field_errors)
        self.assertIn("heard_gospel", field_errors)
        self.assertIn("0", field_errors["people_reached"])

        # Explicit zero for all 14 mandatory indicators succeeds; optional 0 vs None preserved
        all_zeros = self._complete_payload(zero_all=True)
        resp_ok = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(all_zeros),
            content_type="application/json",
        )
        self.assertEqual(resp_ok.status_code, 201)
        report_data = resp_ok.json()["report"]
        self.assertEqual(report_data["status"], "submitted")
        self.assertEqual(report_data["mandatory"]["people_reached"], 0)
        self.assertEqual(report_data["optional"]["further_engagement"], 0)
        self.assertIsNone(report_data["optional"]["new_believers_attending"])

        saved = DiscipleshipReport.objects.get(pk=report_data["id"])
        self.assertEqual(saved.people_reached, 0)
        self.assertEqual(saved.further_engagement, 0)
        self.assertIsNone(saved.new_believers_attending)

    def test_reporting_period_validation_and_duplicate_safeguards(self):
        self.client.force_login(self.missionary_a)

        for bad_period in (self.future_period, "2019-12", "2026-13", "2026", "not-a-date"):
            with self.subTest(bad_period=bad_period):
                payload = self._complete_payload(period=bad_period, action="draft")
                resp = self.client.post(
                    reverse("api_missionary_reports"),
                    data=json.dumps(payload),
                    content_type="application/json",
                )
                self.assertEqual(resp.status_code, 400)
                self.assertIn("reporting_period", resp.json()["field_errors"])

        # Save draft for current period with partial data
        draft_payload = {
            "action": "draft",
            "reporting_period": self.current_period,
            "church_context": "Accra Central Fellowship",
            "mandatory": {"people_reached": 12},
            "optional": {},
            "narrative": {},
        }
        create_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(draft_payload),
            content_type="application/json",
        )
        self.assertEqual(create_resp.status_code, 201)
        report_id = create_resp.json()["report"]["id"]
        self.assertEqual(create_resp.json()["report"]["status"], "draft")

        # Duplicate period blocked with 409
        dup_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(self._complete_payload(period=self.current_period, action="submit")),
            content_type="application/json",
        )
        self.assertEqual(dup_resp.status_code, 409)
        self.assertEqual(dup_resp.json()["code"], "duplicate_period")
        self.assertEqual(dup_resp.json()["existing_report_id"], report_id)

        # Submit the existing draft via PUT
        submit_resp = self.client.put(
            reverse("api_missionary_report_detail", args=[report_id]),
            data=json.dumps(self._complete_payload(period=self.current_period, action="submit")),
            content_type="application/json",
        )
        self.assertEqual(submit_resp.status_code, 200)
        self.assertEqual(submit_resp.json()["report"]["status"], "submitted")

        # Editing or re-submitting a submitted report is blocked with 409
        edit_after_submit = self.client.put(
            reverse("api_missionary_report_detail", args=[report_id]),
            data=json.dumps(self._complete_payload(period=self.current_period, action="draft")),
            content_type="application/json",
        )
        self.assertEqual(edit_after_submit.status_code, 409)
        self.assertEqual(edit_after_submit.json()["code"], "already_submitted")

        # Different missionary CAN submit for the same period
        self.client.force_login(self.missionary_b)
        other_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(self._complete_payload(period=self.current_period, action="submit")),
            content_type="application/json",
        )
        self.assertEqual(other_resp.status_code, 201)

    def test_missionary_isolation_and_authorized_reviewer_access(self):
        # Missionary A creates one draft and one submitted report
        self.client.force_login(self.missionary_a)
        draft_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps({
                "action": "draft",
                "reporting_period": self.previous_period,
                "church_context": "Draft Context",
                "mandatory": {"people_reached": 5},
            }),
            content_type="application/json",
        )
        draft_id = draft_resp.json()["report"]["id"]

        submitted_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(self._complete_payload(period=self.current_period, action="submit")),
            content_type="application/json",
        )
        submitted_id = submitted_resp.json()["report"]["id"]

        # Missionary A cannot access reviewer endpoints
        self.assertEqual(self.client.get(reverse("api_review_reports")).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("api_review_report_detail", args=[submitted_id])).status_code,
            403,
        )

        # Missionary B cannot see or edit Missionary A's reports
        self.client.force_login(self.missionary_b)
        list_b = self.client.get(reverse("api_missionary_reports"))
        self.assertEqual(list_b.status_code, 200)
        self.assertEqual(list_b.json()["reports"], [])
        self.assertEqual(
            self.client.get(reverse("api_missionary_report_detail", args=[submitted_id])).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(
                reverse("api_missionary_report_detail", args=[draft_id]),
                data=json.dumps(self._complete_payload(period=self.previous_period)),
                content_type="application/json",
            ).status_code,
            403,
        )

        # Authorized reviewer sees ONLY submitted reports, NOT drafts, and cannot submit as missionary
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.get(reverse("api_missionary_reports")).status_code, 403)

        review_list = self.client.get(reverse("api_review_reports"))
        self.assertEqual(review_list.status_code, 200)
        ids = [r["id"] for r in review_list.json()["reports"]]
        self.assertEqual(ids, [submitted_id])
        self.assertNotIn(draft_id, ids)

        # Draft detail is hidden from reviewers (404)
        self.assertEqual(
            self.client.get(reverse("api_review_report_detail", args=[draft_id])).status_code,
            404,
        )

        # Submitted detail is readable and reviewable
        detail = self.client.get(reverse("api_review_report_detail", args=[submitted_id]))
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["report"]["mandatory"]["people_reached"], 1)

        ack = self.client.post(
            reverse("api_review_report_acknowledge", args=[submitted_id]),
            data=json.dumps({"reviewer_notes": "Reviewed and prayed over pastoral needs."}),
            content_type="application/json",
        )
        self.assertEqual(ack.status_code, 200)
        self.assertEqual(ack.json()["report"]["status"], "reviewed")
        self.assertEqual(ack.json()["report"]["reviewed_by_name"], "Rev Director")
        self.assertEqual(
            ack.json()["report"]["reviewer_notes"],
            "Reviewed and prayed over pastoral needs.",
        )

        # Django admin enforces reviewer permission too
        changelist = reverse("admin:core_discipleshipreport_changelist")
        admin_resp = self.client.get(changelist)
        self.assertEqual(admin_resp.status_code, 200)

        self.client.force_login(self.regular_staff)
        self.assertEqual(self.client.get(changelist).status_code, 403)

    def test_submission_notifies_authorized_reviewers_without_narrative_text(self):
        User = get_user_model()

        # Additional authorized reviewer via explicit permission
        perm_reviewer = User.objects.create_user(
            username="perm_reviewer",
            email="perm.reviewer@torchbearersmission.org",
            password="StrongPassword!123",
        )
        UserProfile.objects.filter(user=perm_reviewer).update(must_change_password=False)
        review_perm = Permission.objects.get(
            codename="review_discipleshipreport",
            content_type__app_label="core",
        )
        perm_reviewer.user_permissions.add(review_perm)

        # Authorized superuser
        superuser = User.objects.create_superuser(
            username="mission_super",
            email="super@torchbearersmission.org",
            password="StrongPassword!123",
        )
        UserProfile.objects.filter(user=superuser).update(must_change_password=False)

        # Excluded reviewers: inactive or locked behind forced password change
        inactive_reviewer = User.objects.create_user(
            username="inactive_reviewer",
            email="inactive@torchbearersmission.org",
            password="StrongPassword!123",
            is_active=False,
        )
        UserProfile.objects.filter(user=inactive_reviewer).update(
            must_change_password=False,
            is_report_reviewer=True,
        )
        locked_reviewer = User.objects.create_user(
            username="locked_reviewer",
            email="locked@torchbearersmission.org",
            password="StrongPassword!123",
        )
        UserProfile.objects.filter(user=locked_reviewer).update(
            must_change_password=True,
            is_report_reviewer=True,
        )

        self.client.force_login(self.missionary_a)

        # 1. Saving a draft does NOT notify reviewers
        draft_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps({
                "action": "draft",
                "reporting_period": self.previous_period,
                "church_context": "Accra Central Fellowship",
                "mandatory": {"people_reached": 10},
                "narrative": {
                    "pastoral_support": "Confidential pastoral note that must never be emailed.",
                },
            }),
            content_type="application/json",
        )
        self.assertEqual(draft_resp.status_code, 201)
        self.assertEqual(len(mail.outbox), 0)
        draft_id = draft_resp.json()["report"]["id"]

        # 2. Submitting a new report via POST notifies ONLY authorized active reviewers
        payload = self._complete_payload(period=self.current_period, action="submit")
        payload["narrative"] = {
            "testimonies": "SENSITIVE-TESTIMONY-TOKEN",
            "challenges": "SENSITIVE-CHALLENGE-TOKEN",
            "pastoral_support": "SENSITIVE-PASTORAL-SUPPORT-TOKEN",
            "next_month_plans": "SENSITIVE-PLANS-TOKEN",
        }
        submit_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(submit_resp.status_code, 201)
        self.assertEqual(len(mail.outbox), 1)

        alert = mail.outbox[0]
        self.assertIn(self.current_period, alert.subject)
        self.assertEqual(
            set(alert.to),
            {
                "reviewer@torchbearersmission.org",
                "perm.reviewer@torchbearersmission.org",
                "super@torchbearersmission.org",
            },
        )
        self.assertNotIn("editor@torchbearersmission.org", alert.to)
        self.assertNotIn("a@torchbearersmission.org", alert.to)
        self.assertNotIn("inactive@torchbearersmission.org", alert.to)
        self.assertNotIn("locked@torchbearersmission.org", alert.to)

        self.assertIn("Kwame Mensah", alert.body)
        self.assertIn("Accra Central Fellowship", alert.body)
        self.assertIn(self.current_period, alert.body)
        self.assertIn("/missionary/reports", alert.body)

        # Sensitive narrative text must NEVER appear in the email subject or body
        for sensitive in (
            "SENSITIVE-TESTIMONY-TOKEN",
            "SENSITIVE-CHALLENGE-TOKEN",
            "SENSITIVE-PASTORAL-SUPPORT-TOKEN",
            "SENSITIVE-PLANS-TOKEN",
        ):
            self.assertNotIn(sensitive, alert.subject)
            self.assertNotIn(sensitive, alert.body)

        # 3. Submitting an existing draft via PUT also sends a privacy-safe alert
        mail.outbox.clear()
        put_payload = self._complete_payload(period=self.previous_period, action="submit")
        put_payload["narrative"]["pastoral_support"] = "PRIVATE-DRAFT-PASTORAL-NOTE"
        put_submit = self.client.put(
            reverse("api_missionary_report_detail", args=[draft_id]),
            data=json.dumps(put_payload),
            content_type="application/json",
        )
        self.assertEqual(put_submit.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.previous_period, mail.outbox[0].subject)
        self.assertNotIn("PRIVATE-DRAFT-PASTORAL-NOTE", mail.outbox[0].body)

        # 4. Failed or blocked submission sends no email
        mail.outbox.clear()
        blocked_resubmit = self.client.put(
            reverse("api_missionary_report_detail", args=[draft_id]),
            data=json.dumps(put_payload),
            content_type="application/json",
        )
        self.assertEqual(blocked_resubmit.status_code, 409)
        self.assertEqual(len(mail.outbox), 0)

    @patch("core.report_api_views.send_mail", side_effect=RuntimeError("SMTP unavailable"))
    def test_submission_succeeds_even_if_email_delivery_fails(self, mock_send_mail):
        self.client.force_login(self.missionary_a)
        with self.assertLogs("core.report_api_views", level="ERROR"):
            resp = self.client.post(
                reverse("api_missionary_reports"),
                data=json.dumps(self._complete_payload(period=self.current_period, action="submit")),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["report"]["status"], "submitted")
        mock_send_mail.assert_called_once()

    def test_review_summary_preserves_zero_vs_blank_and_excludes_drafts(self):
        # Missionary A submits a report with explicit 0 for further_engagement and blank for inactive_people
        self.client.force_login(self.missionary_a)
        payload_a = self._complete_payload(period=self.current_period, action="submit", zero_all=True)
        payload_a["mandatory"]["people_reached"] = 10
        payload_a["mandatory"]["heard_gospel"] = 0
        payload_a["optional"] = {"further_engagement": 0, "new_believers_attending": None, "inactive_people": None}
        resp_a = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(payload_a),
            content_type="application/json",
        )
        self.assertEqual(resp_a.status_code, 201)

        # Missionary A also saves an unsubmitted draft for previous_period (must be excluded)
        draft_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps({
                "action": "draft",
                "reporting_period": self.previous_period,
                "church_context": "Unsubmitted Draft",
                "mandatory": {"people_reached": 999},
                "optional": {"inactive_people": 77},
            }),
            content_type="application/json",
        )
        self.assertEqual(draft_resp.status_code, 201)

        # Missionary B submits for current_period with further_engagement blank and new_believers_attending=4
        self.client.force_login(self.missionary_b)
        payload_b = self._complete_payload(period=self.current_period, action="submit", zero_all=True)
        payload_b["mandatory"]["people_reached"] = 15
        payload_b["mandatory"]["heard_gospel"] = 0
        payload_b["optional"] = {"further_engagement": None, "new_believers_attending": 4, "inactive_people": None}
        resp_b = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(payload_b),
            content_type="application/json",
        )
        self.assertEqual(resp_b.status_code, 201)

        # Authorized reviewer fetches summary for current_period
        self.client.force_login(self.reviewer)
        review_resp = self.client.get(reverse("api_review_reports"), {"period": self.current_period})
        self.assertEqual(review_resp.status_code, 200)
        summary = review_resp.json()["summary"]

        self.assertEqual(summary["total_reports"], 2)
        self.assertEqual(summary["submitted_count"], 2)
        self.assertEqual(summary["reviewed_count"], 0)

        # Mandatory totals: 10 + 15 = 25; heard_gospel: 0 + 0 = 0 (2 zero, 0 blank)
        self.assertEqual(summary["mandatory"]["people_reached"]["total"], 25)
        self.assertEqual(summary["mandatory"]["heard_gospel"]["total"], 0)
        self.assertEqual(summary["mandatory"]["heard_gospel"]["reported_count"], 2)
        self.assertEqual(summary["mandatory"]["heard_gospel"]["zero_count"], 2)
        self.assertEqual(summary["mandatory"]["heard_gospel"]["blank_count"], 0)

        # Optional: further_engagement reported as 0 once and blank once -> total 0, reported 1, blank 1
        self.assertEqual(summary["optional"]["further_engagement"]["total"], 0)
        self.assertEqual(summary["optional"]["further_engagement"]["reported_count"], 1)
        self.assertEqual(summary["optional"]["further_engagement"]["zero_count"], 1)
        self.assertEqual(summary["optional"]["further_engagement"]["blank_count"], 1)

        # Optional: new_believers_attending reported as 4 once and blank once -> total 4
        self.assertEqual(summary["optional"]["new_believers_attending"]["total"], 4)
        self.assertEqual(summary["optional"]["new_believers_attending"]["reported_count"], 1)
        self.assertEqual(summary["optional"]["new_believers_attending"]["blank_count"], 1)

        # Optional: inactive_people blank on ALL matching reports -> total MUST be None (never 0)
        self.assertIsNone(summary["optional"]["inactive_people"]["total"])
        self.assertEqual(summary["optional"]["inactive_people"]["reported_count"], 0)
        self.assertEqual(summary["optional"]["inactive_people"]["blank_count"], 2)

    def test_review_csv_export_permissions_headers_and_zero_vs_blank(self):
        import csv as csv_mod
        import io

        export_url = reverse("api_review_reports_export")

        # Unauthenticated -> 401 + no-store
        unauth = self.client.get(export_url)
        self.assertEqual(unauth.status_code, 401)
        self.assertIn("no-store", unauth["Cache-Control"])

        # Missionary-only -> 403 + no-store
        self.client.force_login(self.missionary_a)
        m_resp = self.client.get(export_url)
        self.assertEqual(m_resp.status_code, 403)
        self.assertIn("no-store", m_resp["Cache-Control"])

        # Non-reviewer staff -> 403 + no-store
        self.client.force_login(self.regular_staff)
        s_resp = self.client.get(export_url)
        self.assertEqual(s_resp.status_code, 403)
        self.assertIn("no-store", s_resp["Cache-Control"])

        # Create one submitted report with explicit 0, blank optional, and a formula-like church name
        self.client.force_login(self.missionary_a)
        payload = self._complete_payload(period=self.current_period, action="submit", zero_all=True)
        payload["church_context"] = "=HYPERLINK(\"http://evil.example\")"
        payload["mandatory"]["people_reached"] = 0
        payload["mandatory"]["heard_gospel"] = 7
        payload["optional"] = {"further_engagement": 0, "inactive_people": None}
        create_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(create_resp.status_code, 201)

        # Create an unsubmitted draft that must NEVER appear in CSV export
        self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps({
                "action": "draft",
                "reporting_period": self.previous_period,
                "church_context": "Secret Draft Church",
                "mandatory": {"people_reached": 99},
            }),
            content_type="application/json",
        )

        # Authorized reviewer downloads reports CSV filtered by current_period
        self.client.force_login(self.reviewer)
        csv_resp = self.client.get(export_url, {"period": self.current_period})
        self.assertEqual(csv_resp.status_code, 200)
        self.assertTrue(csv_resp["Content-Type"].startswith("text/csv"))
        self.assertIn(f'discipleship-reports-{self.current_period}.csv', csv_resp["Content-Disposition"])
        self.assertEqual(csv_resp["Cache-Control"], "no-store, private")
        self.assertEqual(csv_resp["Pragma"], "no-cache")
        self.assertIn("Cookie", csv_resp["Vary"])

        rows = list(csv_mod.DictReader(io.StringIO(csv_resp.content.decode("utf-8"))))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["Reporting Period"], self.current_period)
        # Spreadsheet formula injection neutralized
        self.assertTrue(row["Church / Ministry Context"].startswith("'="))
        # Explicit 0 stays "0"; blank optional stays ""
        self.assertEqual(row["Number of people reached"], "0")
        self.assertEqual(row["Number of people who heard the Gospel"], "7")
        self.assertEqual(row["Number of people who expressed interest in further engagement"], "0")
        self.assertEqual(row["Number of people who stopped responding or became inactive"], "")

        # Authorized reviewer downloads summary CSV
        summary_resp = self.client.get(
            export_url,
            {"period": self.current_period, "mode": "summary"},
        )
        self.assertEqual(summary_resp.status_code, 200)
        self.assertEqual(summary_resp["Cache-Control"], "no-store, private")
        self.assertIn(f'discipleship-summary-{self.current_period}.csv', summary_resp["Content-Disposition"])

        summary_rows = {
            r["Indicator"]: r
            for r in csv_mod.DictReader(io.StringIO(summary_resp.content.decode("utf-8")))
        }
        self.assertEqual(summary_rows["Number of people reached"]["Total"], "0")
        self.assertEqual(summary_rows["Number of people reached"]["Explicit Zero Reports"], "1")
        self.assertEqual(summary_rows["Number of people who heard the Gospel"]["Total"], "7")
        self.assertEqual(
            summary_rows["Number of people who expressed interest in further engagement"]["Total"],
            "0",
        )
        # All-blank optional indicator MUST have empty Total "" (not "0")
        self.assertEqual(
            summary_rows["Number of people who stopped responding or became inactive"]["Total"],
            "",
        )
        self.assertEqual(
            summary_rows["Number of people who stopped responding or became inactive"]["Blank / Not Applicable Reports"],
            "1",
        )

    def test_admin_csv_export_action_enforces_reviewer_permissions_and_zero_vs_blank(self):
        import csv as csv_mod
        import io
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from .admin import DiscipleshipReportAdmin, export_discipleship_reports_csv

        self.client.force_login(self.missionary_a)
        submitted_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(self._complete_payload(period=self.current_period, action="submit", zero_all=True)),
            content_type="application/json",
        )
        self.assertEqual(submitted_resp.status_code, 201)
        self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps({
                "action": "draft",
                "reporting_period": self.previous_period,
                "church_context": "Draft Excluded From Admin Export",
                "mandatory": {"people_reached": 42},
            }),
            content_type="application/json",
        )

        factory = RequestFactory()
        model_admin = DiscipleshipReportAdmin(DiscipleshipReport, AdminSite())
        all_qs = DiscipleshipReport.objects.all()

        # Non-reviewer staff denied
        denied_req = factory.post("/admin/core/discipleshipreport/")
        denied_req.user = self.regular_staff
        denied_resp = export_discipleship_reports_csv(model_admin, denied_req, all_qs)
        self.assertEqual(denied_resp.status_code, 403)

        # Authorized reviewer receives CSV without drafts, preserving 0 vs blank and no-store headers
        ok_req = factory.post("/admin/core/discipleshipreport/")
        ok_req.user = self.reviewer
        ok_resp = export_discipleship_reports_csv(model_admin, ok_req, all_qs)
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp["Cache-Control"], "no-store, private")
        rows = list(csv_mod.DictReader(io.StringIO(ok_resp.content.decode("utf-8"))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Number of people reached"], "0")
        self.assertEqual(rows[0]["Number of people who expressed interest in further engagement"], "0")
        self.assertEqual(rows[0]["Number of new believers attending church"], "")

    def test_review_multi_month_date_range_filter_and_export(self):
        import csv as csv_mod
        import io

        # Create submitted reports across Jan, Feb, Mar 2025 + one unsubmitted draft in Feb 2025
        self.client.force_login(self.missionary_a)
        for period, reached, further, new_believers in (
            ("2025-01", 10, 0, None),
            ("2025-02", 20, None, 3),
            ("2025-03", 50, 5, 8),
        ):
            payload = self._complete_payload(period=period, action="submit", zero_all=True)
            payload["mandatory"]["people_reached"] = reached
            payload["mandatory"]["heard_gospel"] = 0
            payload["optional"] = {
                "further_engagement": further,
                "new_believers_attending": new_believers,
                "inactive_people": None,
            }
            resp = self.client.post(
                reverse("api_missionary_reports"),
                data=json.dumps(payload),
                content_type="application/json",
            )
            self.assertEqual(resp.status_code, 201)

        # Unsubmitted draft by missionary_b in 2025-02 must never appear in range results
        self.client.force_login(self.missionary_b)
        draft_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps({
                "action": "draft",
                "reporting_period": "2025-02",
                "church_context": "Unsubmitted Feb Draft",
                "mandatory": {"people_reached": 999},
            }),
            content_type="application/json",
        )
        self.assertEqual(draft_resp.status_code, 201)

        self.client.force_login(self.reviewer)
        review_url = reverse("api_review_reports")
        export_url = reverse("api_review_reports_export")

        # 1. Valid two-month range: Jan–Feb 2025 (excludes Mar and excludes Feb draft)
        range_resp = self.client.get(
            review_url,
            {"from_period": "2025-01", "to_period": "2025-02"},
        )
        self.assertEqual(range_resp.status_code, 200)
        body = range_resp.json()
        self.assertEqual([r["reporting_period"] for r in body["reports"]], ["2025-02", "2025-01"])
        summary = body["summary"]
        self.assertEqual(summary["total_reports"], 2)
        self.assertEqual(summary["mandatory"]["people_reached"]["total"], 30)
        self.assertEqual(summary["mandatory"]["heard_gospel"]["total"], 0)
        self.assertEqual(summary["mandatory"]["heard_gospel"]["zero_count"], 2)
        # further_engagement: 0 in Jan, blank in Feb -> total 0, reported 1, blank 1
        self.assertEqual(summary["optional"]["further_engagement"]["total"], 0)
        self.assertEqual(summary["optional"]["further_engagement"]["reported_count"], 1)
        self.assertEqual(summary["optional"]["further_engagement"]["blank_count"], 1)
        # inactive_people: blank in both Jan and Feb -> total None (never coerced to 0)
        self.assertIsNone(summary["optional"]["inactive_people"]["total"])
        self.assertEqual(summary["optional"]["inactive_people"]["blank_count"], 2)

        # 2. Open-ended bounds: from_period only and to_period only
        from_only = self.client.get(review_url, {"from_period": "2025-02"})
        self.assertEqual(from_only.status_code, 200)
        self.assertEqual([r["reporting_period"] for r in from_only.json()["reports"]], ["2025-03", "2025-02"])

        to_only = self.client.get(review_url, {"to_period": "2025-02"})
        self.assertEqual(to_only.status_code, 200)
        self.assertEqual([r["reporting_period"] for r in to_only.json()["reports"]], ["2025-02", "2025-01"])

        # 3. Inverted range returns 400 on both review list and export endpoints
        inv_list = self.client.get(review_url, {"from_period": "2025-03", "to_period": "2025-01"})
        self.assertEqual(inv_list.status_code, 400)
        inv_export = self.client.get(export_url, {"from_period": "2025-03", "to_period": "2025-01"})
        self.assertEqual(inv_export.status_code, 400)

        # 4. Combining period with from_period or invalid formats returns 400
        mixed = self.client.get(review_url, {"period": "2025-01", "from_period": "2025-01"})
        self.assertEqual(mixed.status_code, 400)
        bad_from = self.client.get(review_url, {"from_period": "2025-13"})
        self.assertEqual(bad_from.status_code, 400)
        future_to = self.client.get(review_url, {"to_period": self.future_period})
        self.assertEqual(future_to.status_code, 400)

        # 5. CSV reports & summary exports honor multi-month range, filename, no-store, and 0 vs blank
        csv_reports = self.client.get(
            export_url,
            {"from_period": "2025-01", "to_period": "2025-02"},
        )
        self.assertEqual(csv_reports.status_code, 200)
        self.assertEqual(csv_reports["Cache-Control"], "no-store, private")
        self.assertIn("discipleship-reports-2025-01-to-2025-02.csv", csv_reports["Content-Disposition"])
        rows = list(csv_mod.DictReader(io.StringIO(csv_reports.content.decode("utf-8"))))
        self.assertEqual([r["Reporting Period"] for r in rows], ["2025-02", "2025-01"])
        # Jan row: further_engagement=0, inactive_people=""
        jan_row = rows[1]
        self.assertEqual(jan_row["Number of people who expressed interest in further engagement"], "0")
        self.assertEqual(jan_row["Number of people who stopped responding or became inactive"], "")

        csv_summary = self.client.get(
            export_url,
            {"from_period": "2025-01", "to_period": "2025-02", "mode": "summary"},
        )
        self.assertEqual(csv_summary.status_code, 200)
        self.assertEqual(csv_summary["Cache-Control"], "no-store, private")
        self.assertIn("discipleship-summary-2025-01-to-2025-02.csv", csv_summary["Content-Disposition"])
        summary_rows = {
            r["Indicator"]: r
            for r in csv_mod.DictReader(io.StringIO(csv_summary.content.decode("utf-8")))
        }
        self.assertEqual(summary_rows["Number of people reached"]["Total"], "30")
        self.assertEqual(
            summary_rows["Number of people who expressed interest in further engagement"]["Total"],
            "0",
        )
        self.assertEqual(
            summary_rows["Number of people who stopped responding or became inactive"]["Total"],
            "",
        )

    def test_review_compliance_blocks_non_reviewers_and_validates_period(self):
        compliance_url = reverse("api_review_compliance")

        # 1. Unauthenticated -> 401
        anon_resp = self.client.get(compliance_url, {"period": self.previous_period})
        self.assertEqual(anon_resp.status_code, 401)
        self.assertEqual(anon_resp["Cache-Control"], "no-store, private")

        # 2. Missionary without reviewer permission -> 403
        self.client.force_login(self.missionary_a)
        miss_resp = self.client.get(compliance_url, {"period": self.previous_period})
        self.assertEqual(miss_resp.status_code, 403)

        # 3. Regular staff without reviewer permission -> 403
        self.client.force_login(self.regular_staff)
        staff_resp = self.client.get(compliance_url, {"period": self.previous_period})
        self.assertEqual(staff_resp.status_code, 403)

        # 4. Reviewer with forced password change -> 403
        User = get_user_model()
        locked_reviewer = User.objects.create_user(
            username="locked_reviewer",
            email="locked_rev@torchbearersmission.org",
            password="StrongPassword!123",
            is_staff=True,
        )
        UserProfile.objects.filter(user=locked_reviewer).update(
            must_change_password=True,
            is_report_reviewer=True,
        )
        self.client.force_login(locked_reviewer)
        locked_resp = self.client.get(compliance_url, {"period": self.previous_period})
        self.assertEqual(locked_resp.status_code, 403)

        # 5. Authorized reviewer: period validation (missing, malformed, future -> 400)
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.get(compliance_url).status_code, 400)
        self.assertEqual(self.client.get(compliance_url, {"period": "2025"}).status_code, 400)
        self.assertEqual(self.client.get(compliance_url, {"period": "2025-13"}).status_code, 400)
        self.assertEqual(
            self.client.get(compliance_url, {"period": self.future_period}).status_code,
            400,
        )

    def test_review_compliance_lists_missing_active_missionaries_without_exposing_drafts(self):
        User = get_user_model()

        # Inactive missionary must be excluded
        inactive_missionary = User.objects.create_user(
            username="inactive_missionary",
            email="inactive@torchbearersmission.org",
            first_name="Retired",
            last_name="Worker",
            password="StrongPassword!123",
            is_active=False,
        )
        UserProfile.objects.filter(user=inactive_missionary).update(
            must_change_password=False,
            is_missionary=True,
        )

        # Active user granted submit_discipleshipreport permission directly must be included
        perm_missionary = User.objects.create_user(
            username="perm_missionary",
            email="perm@torchbearersmission.org",
            first_name="Esi",
            last_name="Boateng",
            password="StrongPassword!123",
        )
        UserProfile.objects.filter(user=perm_missionary).update(
            must_change_password=False,
            is_missionary=False,
            default_ministry_context="Kumasi Outreach Hub",
        )
        content_type = ContentType.objects.get_for_model(DiscipleshipReport)
        submit_perm = Permission.objects.get(
            content_type=content_type,
            codename="submit_discipleshipreport",
        )
        perm_missionary.user_permissions.add(submit_perm)

        # Superuser without missionary role/permission must NOT be counted as a missionary
        admin_only = User.objects.create_superuser(
            username="admin_only",
            email="admin@torchbearersmission.org",
            password="StrongPassword!123",
        )
        UserProfile.objects.filter(user=admin_only).update(
            must_change_password=False,
            is_missionary=False,
        )

        # missionary_a submits a report for previous_period
        self.client.force_login(self.missionary_a)
        sub_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(self._complete_payload(period=self.previous_period, action="submit")),
            content_type="application/json",
        )
        self.assertEqual(sub_resp.status_code, 201)
        report_a_id = sub_resp.json()["report"]["id"]

        # missionary_b saves ONLY a private draft for previous_period, plus a submitted report for another month
        self.client.force_login(self.missionary_b)
        draft_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps({
                "action": "draft",
                "reporting_period": self.previous_period,
                "church_context": "Secret Private Draft Fellowship",
                "mandatory": {"people_reached": 777},
                "narrative": {
                    "challenges": "Confidential draft challenge text",
                    "pastoral_support": "Private pastoral note",
                },
            }),
            content_type="application/json",
        )
        self.assertEqual(draft_resp.status_code, 201)

        other_month = "2024-11" if self.previous_period != "2024-11" else "2024-10"
        other_sub_resp = self.client.post(
            reverse("api_missionary_reports"),
            data=json.dumps(self._complete_payload(period=other_month, action="submit")),
            content_type="application/json",
        )
        self.assertEqual(other_sub_resp.status_code, 201)

        # Reviewer checks compliance for previous_period
        self.client.force_login(self.reviewer)
        compliance_url = reverse("api_review_compliance")
        resp = self.client.get(compliance_url, {"period": self.previous_period})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Cache-Control"], "no-store, private")

        raw_body = resp.content.decode("utf-8")
        # Private draft details must never leak into the compliance payload
        self.assertNotIn("Secret Private Draft Fellowship", raw_body)
        self.assertNotIn("Confidential draft challenge text", raw_body)
        self.assertNotIn("Private pastoral note", raw_body)
        self.assertNotIn("777", raw_body)
        self.assertNotIn("draft", raw_body.lower())

        data = resp.json()
        self.assertEqual(data["period"], self.previous_period)
        # Active missionaries: missionary_a, missionary_b, locked_password_missionary, perm_missionary
        self.assertEqual(data["total_active_missionaries"], 4)
        self.assertEqual(data["submitted_count"], 1)
        self.assertEqual(data["missing_count"], 3)
        self.assertEqual(data["compliance_rate"], 25.0)

        missing_usernames = {m["username"] for m in data["missing_missionaries"]}
        self.assertEqual(
            missing_usernames,
            {"missionary_b", "new_missionary", "perm_missionary"},
        )
        self.assertNotIn("missionary_a", missing_usernames)
        self.assertNotIn("inactive_missionary", missing_usernames)
        self.assertNotIn("mission_reviewer", missing_usernames)
        self.assertNotIn("blog_editor", missing_usernames)
        self.assertNotIn("admin_only", missing_usernames)

        expected_keys = {"id", "username", "full_name", "email", "default_ministry_context"}
        for item in data["missing_missionaries"]:
            self.assertEqual(set(item.keys()), expected_keys)

        # Marking missionary_a's report as reviewed keeps missionary_a compliant
        ack_resp = self.client.post(
            reverse("api_review_report_acknowledge", args=[report_a_id]),
            data=json.dumps({"reviewer_notes": "Reviewed and appreciated."}),
            content_type="application/json",
        )
        self.assertEqual(ack_resp.status_code, 200)

        resp_after_review = self.client.get(compliance_url, {"period": self.previous_period})
        self.assertEqual(resp_after_review.status_code, 200)
        data_after = resp_after_review.json()
        self.assertEqual(data_after["submitted_count"], 1)
        self.assertEqual(data_after["missing_count"], 3)
        self.assertNotIn(
            "missionary_a",
            {m["username"] for m in data_after["missing_missionaries"]},
        )



