from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    ABHARecord,
    ChatMessage,
    Document,
    Notification,
    SecurityLog,
    SubscriptionPlan,
    UserProfile,
)


class FailingEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        raise RuntimeError("SMTP test failure")


class AuthTests(TestCase):
    def test_registration_blocks_duplicate_email(self):
        User.objects.create_user(
            username="old", email="same@example.com", password="pass12345"
        )
        response = self.client.post(
            reverse("registration"),
            {
                "username": "newuser",
                "first_name": "New",
                "last_name": "User",
                "email": "same@example.com",
                "password1": "ComplexPass123!",
                "password2": "ComplexPass123!",
                "accept_terms": "on",
            },
        )
        self.assertContains(response, "already registered", status_code=200)

    def test_registration_requires_number_in_password(self):
        response = self.client.post(
            reverse("registration"),
            {
                "username": "nonumber",
                "first_name": "No",
                "last_name": "Number",
                "email": "nonumber@example.com",
                "password1": "ComplexPass!",
                "password2": "ComplexPass!",
                "accept_terms": "on",
            },
        )
        self.assertContains(
            response, "Password must contain at least one number.", status_code=200
        )
        self.assertFalse(User.objects.filter(username="nonumber").exists())

    def test_registration_requires_special_character_in_password(self):
        response = self.client.post(
            reverse("registration"),
            {
                "username": "nospecial",
                "first_name": "No",
                "last_name": "Special",
                "email": "nospecial@example.com",
                "password1": "ComplexPass123",
                "password2": "ComplexPass123",
                "accept_terms": "on",
            },
        )
        self.assertContains(
            response,
            "Password must contain at least one special character.",
            status_code=200,
        )
        self.assertFalse(User.objects.filter(username="nospecial").exists())

    def test_login_with_email(self):
        User.objects.create_user(
            username="pratik", email="p@example.com", password="ComplexPass123!"
        )
        response = self.client.post(
            reverse("login"),
            {"username": "p@example.com", "password": "ComplexPass123!"},
        )
        self.assertRedirects(response, reverse("dashboard"))

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_sends_for_active_user(self):
        User.objects.create_user(
            username="resetuser",
            email="reset@example.com",
            password="ComplexPass123!",
        )

        response = self.client.post(
            reverse("password_reset"),
            {"email": "reset@example.com"},
        )

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_skips_unknown_email(self):
        response = self.client.post(
            reverse("password_reset"),
            {"email": "missing@example.com"},
        )

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(EMAIL_BACKEND="core.tests.FailingEmailBackend")
    def test_password_reset_does_not_500_when_email_backend_fails(self):
        User.objects.create_user(
            username="smtpuser",
            email="smtp@example.com",
            password="ComplexPass123!",
        )

        response = self.client.post(
            reverse("password_reset"),
            {"email": "smtp@example.com"},
        )

        self.assertRedirects(response, reverse("password_reset_done"))


class PortalAdminAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="normal", password="ComplexPass123!"
        )
        self.admin = User.objects.create_user(
            username="portaladmin", password="ComplexPass123!"
        )
        UserProfile.objects.create(user=self.admin, portal_role="admin")

    def test_normal_user_cannot_access_custom_admin(self):
        self.client.login(username="normal", password="ComplexPass123!")
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_portal_admin_can_access_custom_admin(self):
        self.client.login(username="portaladmin", password="ComplexPass123!")
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 200)

    def test_django_superuser_without_portal_role_redirects_from_custom_admin(self):
        User.objects.create_superuser(
            username="root", email="root@example.com", password="ComplexPass123!"
        )
        self.client.login(username="root", password="ComplexPass123!")
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_portal_superadmin_can_access_custom_admin(self):
        super_admin = User.objects.create_user(
            username="superportal", password="ComplexPass123!"
        )
        UserProfile.objects.create(user=super_admin, portal_role="superadmin")
        self.client.login(username="superportal", password="ComplexPass123!")
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 200)

    def test_portal_admin_cannot_download_documents(self):
        owner = User.objects.create_user(username="owner", password="ComplexPass123!")
        doc = Document.objects.create(
            user=owner,
            title="Sensitive PDF",
            category="id",
            file=SimpleUploadedFile(
                "sensitive.pdf", b"%PDF-1.4", content_type="application/pdf"
            ),
        )
        self.client.login(username="portaladmin", password="ComplexPass123!")
        response = self.client.get(reverse("admin_document_download", args=[doc.pk]))
        self.assertEqual(response.status_code, 302)

    def test_portal_superadmin_can_download_documents(self):
        owner = User.objects.create_user(username="owner2", password="ComplexPass123!")
        doc = Document.objects.create(
            user=owner,
            title="Sensitive PDF",
            category="id",
            file=SimpleUploadedFile(
                "sensitive.pdf", b"%PDF-1.4", content_type="application/pdf"
            ),
        )
        super_admin = User.objects.create_user(
            username="superportal2", password="ComplexPass123!"
        )
        UserProfile.objects.create(user=super_admin, portal_role="superadmin")
        self.client.login(username="superportal2", password="ComplexPass123!")
        response = self.client.get(reverse("admin_document_download", args=[doc.pk]))
        self.assertEqual(response.status_code, 200)


class DocumentFeatureTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="u1", password="ComplexPass123!")
        self.client.login(username="u1", password="ComplexPass123!")

    def test_user_confirms_extracted_document_before_save(self):
        file = SimpleUploadedFile(
            "test.pdf", b"%PDF-1.4\ncontent", content_type="application/pdf"
        )
        response = self.client.post(
            reverse("upload"),
            {
                "file": file,
                "action": "extract",
            },
        )
        self.assertRedirects(response, reverse("document"))
        self.assertFalse(
            Document.objects.filter(user=self.user, title="Test PDF").exists()
        )
        self.assertIn("pending_document_upload", self.client.session)

        response = self.client.post(
            reverse("upload"),
            {
                "action": "confirm",
                "title": "Test PDF",
                "category": "id",
                "source": "Unit Test",
                "date": "2026-01-01",
                "expiry_date": "2026-06-01",
            },
        )
        self.assertTrue(
            Document.objects.filter(user=self.user, title="Test PDF").exists()
        )
        document = Document.objects.get(user=self.user, title="Test PDF")
        self.assertRedirects(response, reverse("document_detail", args=[document.pk]))

    def test_medical_documents_are_hidden_from_document_vault(self):
        Document.objects.create(
            user=self.user,
            title="Medical Report",
            category="other",
            source="Uploaded medical document",
            file=SimpleUploadedFile(
                "medical.pdf", b"%PDF-1.4\ncontent", content_type="application/pdf"
            ),
        )
        Document.objects.create(
            user=self.user,
            title="ID Card",
            category="id",
            source="Manual upload",
            file=SimpleUploadedFile(
                "id.pdf", b"%PDF-1.4\ncontent", content_type="application/pdf"
            ),
        )
        response = self.client.get(reverse("document"))
        self.assertContains(response, "ID Card")
        self.assertNotContains(response, "Medical Report")

    def test_fake_pdf_rejected(self):
        bad_file = SimpleUploadedFile(
            "evil.pdf", b"Not a real PDF content", content_type="application/pdf"
        )
        response = self.client.post(
            reverse("upload"),
            {"title": "Fake PDF", "file": bad_file, "category": "other"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Document.objects.filter(title="Fake PDF").exists())

    def test_renewal_page_loads(self):
        doc = Document.objects.create(
            user=self.user,
            title="Aadhaar",
            category="id",
            file=SimpleUploadedFile(
                "a.pdf", b"%PDF-1.4", content_type="application/pdf"
            ),
            expiry_date=timezone.localdate() + timedelta(days=10),
        )
        response = self.client.get(reverse("document_renewal", args=[doc.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Documents usually required")


class GovHubConfirmationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="govuser", password="ComplexPass123!"
        )
        self.client.login(username="govuser", password="ComplexPass123!")

    def test_abha_update_requires_confirmation(self):
        response = self.client.post(
            reverse("gov"),
            {"action": "abha_review", "abha_id": "12-3456-7890-1234"},
        )
        self.assertRedirects(response, reverse("gov"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.profile.abha_id, "")
        self.assertIn("pending_abha_link", self.client.session)

        response = self.client.post(
            reverse("gov"),
            {"action": "abha_confirm", "abha_id": "12-3456-7890-1234"},
        )
        self.assertRedirects(response, reverse("gov"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.profile.abha_id, "12-3456-7890-1234")
        self.assertNotIn("pending_abha_link", self.client.session)

    def test_medical_document_requires_confirmation_before_record_save(self):
        file = SimpleUploadedFile(
            "lab-report.txt",
            b"City Lab\nBlood glucose report\nDate 2026-01-10\nHemoglobin normal",
            content_type="text/plain",
        )
        response = self.client.post(
            reverse("gov"),
            {"action": "medical_record_review", "file": file},
        )
        self.assertRedirects(response, reverse("gov"))
        self.assertFalse(ABHARecord.objects.filter(user=self.user).exists())
        self.assertIn("pending_medical_record", self.client.session)

        response = self.client.post(
            reverse("gov"),
            {
                "action": "medical_record_confirm",
                "abha_id": "",
                "record_type": "lab",
                "title": "Blood glucose report",
                "provider": "City Lab",
                "record_date": "2026-01-10",
                "summary": "Hemoglobin normal",
            },
        )
        self.assertRedirects(response, reverse("gov"))
        record = ABHARecord.objects.get(user=self.user)
        self.assertEqual(record.record_type, "lab")
        self.assertEqual(record.data["title"], "Blood glucose report")
        self.assertIn("file_path", record.data)
        self.assertFalse(Document.objects.filter(user=self.user).exists())

        download_response = self.client.get(
            reverse("medical_record_download", args=[record.pk])
        )
        self.assertEqual(download_response.status_code, 200)
        self.assertIn(
            b"Blood glucose report", b"".join(download_response.streaming_content)
        )
        self.assertNotIn("pending_medical_record", self.client.session)


class DashboardActivityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="dashuser", password="ComplexPass123!"
        )
        self.client.login(username="dashuser", password="ComplexPass123!")

    def test_dashboard_shows_regular_and_medical_activity(self):
        Document.objects.create(
            user=self.user,
            title="Passport",
            category="id",
            source="Manual upload",
            file=SimpleUploadedFile(
                "passport.pdf", b"%PDF-1.4\ncontent", content_type="application/pdf"
            ),
        )
        ABHARecord.objects.create(
            user=self.user,
            abha_id="12-3456-7890-1234",
            record_type="lab",
            data={
                "title": "Blood test",
                "provider": "City Lab",
                "record_date": "2026-06-01",
                "summary": "Normal",
            },
        )
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Passport")
        self.assertContains(response, "Blood test")
        self.assertContains(response, "16.0 B")


class EmergencyQRTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="emergency", password="ComplexPass123!"
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            emergency_share_enabled=True,
            blood_group="O+",
            allergies="Penicillin",
            emergency_contact="9999999999",
        )

    def test_public_emergency_page_works_when_enabled(self):
        response = self.client.get(
            reverse("emergency_public", args=[self.profile.emergency_token])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "O+")

    def test_qr_page_requires_login(self):
        response = self.client.get(reverse("emergency_qr"))
        self.assertEqual(response.status_code, 302)


class ChatPrivacyTests(TestCase):
    def test_chat_poll_does_not_show_other_users_global_messages(self):
        user1 = User.objects.create_user(username="u1", password="ComplexPass123!")
        user2 = User.objects.create_user(username="u2", password="ComplexPass123!")
        ChatMessage.objects.create(
            sender=user2, receiver=None, message="private from u2"
        )
        self.client.login(username="u1", password="ComplexPass123!")
        response = self.client.get(reverse("chat_poll"))
        self.assertEqual(response.json()["messages"], [])


class HealthAndNotificationTests(TestCase):
    def test_healthz_returns_200(self):
        response = self.client.get(reverse("health_check"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("ok", response.json()["status"])

    def test_notifications_api_returns_list(self):
        user = User.objects.create_user(
            username="notifuser", password="ComplexPass123!"
        )
        self.client.login(username="notifuser", password="ComplexPass123!")
        Notification.objects.create(
            user=user, title="Test", message="Hello", notification_type="info"
        )
        response = self.client.get(reverse("api_notifications"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("notifications", response.json())


class SecurityLogFilterTests(TestCase):
    def test_security_log_date_filters_match_rendered_controls(self):
        user = User.objects.create_user(
            username="securityfilter", password="ComplexPass123!"
        )
        self.client.login(username="securityfilter", password="ComplexPass123!")
        recent = SecurityLog.objects.create(
            user=user, title="Recent Login", status="success"
        )
        old = SecurityLog.objects.create(user=user, title="Old Login", status="success")
        SecurityLog.objects.filter(pk=old.pk).update(
            timestamp=timezone.now() - timedelta(days=3)
        )

        response = self.client.get(
            reverse("security"), {"date_from": timezone.localdate().isoformat()}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, recent.title)
        self.assertNotContains(response, old.title)


class DocumentSharingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="shareuser", password="ComplexPass123!"
        )
        self.doc = Document.objects.create(
            user=self.user,
            title="Share PDF",
            category="id",
            file=SimpleUploadedFile(
                "s.pdf", b"%PDF-1.4", content_type="application/pdf"
            ),
            share_enabled=True,
            share_download_enabled=False,
        )

    def test_public_document_share_link(self):
        response = self.client.get(
            reverse("public_document_share", args=[self.doc.share_token])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Share PDF")

    def test_public_document_download_blocked_when_disabled(self):
        response = self.client.get(
            reverse("public_document_download", args=[self.doc.share_token])
        )
        self.assertEqual(response.status_code, 404)

    def test_public_document_share_requires_pin_when_configured(self):
        self.doc.set_share_pin("1234!")
        self.doc.save(update_fields=["share_pin_hash"])
        share_url = reverse("public_document_share", args=[self.doc.share_token])
        response = self.client.get(share_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter Share PIN")
        response = self.client.post(share_url, {"share_pin": "wrong"})
        self.assertEqual(response.status_code, 403)
        response = self.client.post(share_url, {"share_pin": "1234!"})
        self.assertEqual(response.status_code, 302)
        response = self.client.get(share_url)
        self.assertContains(response, "Share PDF")


class LocalQrPublicBaseUrlTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="lanqr", password="ComplexPass123!"
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            emergency_share_enabled=True,
            blood_group="O+",
            emergency_contact="9999999999",
        )

    @override_settings(PUBLIC_BASE_URL="http://192.168.1.10:8000")
    def test_emergency_qr_uses_public_base_url_for_lan_scan(self):
        self.client.login(username="lanqr", password="ComplexPass123!")
        response = self.client.get(reverse("emergency_qr"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f"http://192.168.1.10:8000/emergency/{self.profile.emergency_token}/",
        )

    @override_settings(PUBLIC_BASE_URL="http://192.168.1.10:8000")
    def test_profile_uses_public_base_url_for_emergency_preview(self):
        self.client.login(username="lanqr", password="ComplexPass123!")
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f"http://192.168.1.10:8000/emergency/{self.profile.emergency_token}/",
        )


class PublicInformationPageTests(TestCase):
    def test_public_information_pages_render(self):
        for name in [
            "about",
            "pricing",
            "contact",
            "faq",
            "resources",
            "privacy",
            "terms",
        ]:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
