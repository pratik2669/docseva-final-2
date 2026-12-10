"""Tests grouped by the promise they protect.

If a test here fails, something a responder relies on has changed.
"""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import BloodGroup, EmergencyCard, EmergencyContact, ScanEvent


def make_user(username: str = "priya", **kwargs) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password="TestPass123!", **kwargs
    )


def make_card(user: User, **kwargs) -> EmergencyCard:
    defaults = {
        "display_name": "Priya Sharma",
        "blood_group": BloodGroup.O_NEG,
        "allergies": "Penicillin\nPeanuts",
        "conditions": "Type 2 diabetes",
        "medications": "Metformin 500mg twice daily",
        "is_public": True,
    }
    defaults.update(kwargs)
    return EmergencyCard.objects.create(user=user, **defaults)


class PublicCardTests(TestCase):
    """What a stranger sees after scanning the QR code."""

    def setUp(self):
        self.user = make_user()
        self.card = make_card(self.user)

    def test_public_card_renders_medical_facts(self):
        response = self.client.get(reverse("public_card", args=[self.card.public_id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Priya Sharma")
        self.assertContains(response, "O−")
        self.assertContains(response, "Penicillin")
        self.assertContains(response, "Metformin 500mg twice daily")

    def test_public_card_is_not_indexed_or_cached(self):
        response = self.client.get(reverse("public_card", args=[self.card.public_id]))
        self.assertIn("noindex", response["X-Robots-Tag"])
        self.assertIn("no-store", response["Cache-Control"])

    def test_private_card_returns_404(self):
        self.card.is_public = False
        self.card.save(update_fields=["is_public"])
        response = self.client.get(reverse("public_card", args=[self.card.public_id]))
        self.assertEqual(response.status_code, 404)

    def test_unknown_card_id_returns_404(self):
        response = self.client.get(
            reverse("public_card", args=["00000000-0000-4000-8000-000000000000"])
        )
        self.assertEqual(response.status_code, 404)

    def test_public_card_never_leaks_private_fields(self):
        response = self.client.get(reverse("public_card", args=[self.card.public_id]))
        body = response.content.decode()
        self.assertNotIn(self.user.email, body)
        self.assertNotIn("pin_hash", body)
        self.assertNotIn(self.user.username, body)

    def test_hidden_contact_is_not_shown(self):
        EmergencyContact.objects.create(
            card=self.card, name="Visible Person", phone="+919876543210", show_publicly=True
        )
        EmergencyContact.objects.create(
            card=self.card, name="Hidden Person", phone="+919000000000", show_publicly=False
        )
        response = self.client.get(reverse("public_card", args=[self.card.public_id]))
        self.assertContains(response, "Visible Person")
        self.assertNotContains(response, "Hidden Person")

    def test_contact_order_is_respected(self):
        EmergencyContact.objects.create(
            card=self.card, name="Second", phone="+911111111111", order=2
        )
        EmergencyContact.objects.create(
            card=self.card, name="First", phone="+912222222222", order=1
        )
        response = self.client.get(reverse("public_card", args=[self.card.public_id]))
        body = response.content.decode()
        self.assertLess(body.index("First"), body.index("Second"))

    def test_scan_increments_counter_and_writes_event(self):
        url = reverse("public_card", args=[self.card.public_id])
        self.client.get(url)
        self.client.get(url)
        self.card.refresh_from_db()
        self.assertEqual(self.card.scan_count, 2)
        self.assertEqual(ScanEvent.objects.filter(card=self.card).count(), 2)
        self.assertIsNotNone(self.card.last_scanned_at)

    def test_scan_event_stores_no_ip_address(self):
        self.client.get(
            reverse("public_card", args=[self.card.public_id]),
            REMOTE_ADDR="203.0.113.7",
            HTTP_USER_AGENT="test-agent",
        )
        event = ScanEvent.objects.get(card=self.card)
        self.assertFalse(hasattr(event, "ip_address"))
        self.assertNotIn("203.0.113.7", str(event.__dict__))

    def test_pin_protected_card_hides_content_until_unlocked(self):
        self.card.set_pin("4821")
        self.card.save(update_fields=["pin_hash"])
        url = reverse("public_card", args=[self.card.public_id])

        locked = self.client.get(url)
        self.assertEqual(locked.status_code, 200)
        self.assertNotContains(locked, "Penicillin")
        self.assertContains(locked, "PIN")

        wrong = self.client.post(url, {"pin": "0000"})
        self.assertEqual(wrong.status_code, 401)
        self.assertNotIn("Penicillin", wrong.content.decode())

        unlocked = self.client.post(url, {"pin": "4821"})
        self.assertEqual(unlocked.status_code, 302)
        self.assertContains(self.client.get(url), "Penicillin")

    def test_empty_card_has_no_content_flag(self):
        empty = make_card(
            make_user("empty"),
            display_name="Blank",
            blood_group=BloodGroup.UNKNOWN,
            allergies="",
            conditions="",
            medications="",
        )
        self.assertFalse(empty.has_emergency_content)


class OwnerAccessTests(TestCase):
    """The owner's pages must be closed to everyone else."""

    def setUp(self):
        self.owner = make_user("owner")
        self.card = make_card(self.owner)
        self.other = make_user("other")
        self.other_card = make_card(self.other, display_name="Other Person")

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("card_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_owner_sees_own_card(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("card_dashboard"))
        self.assertContains(response, "Priya Sharma")

    def test_cannot_edit_someone_elses_card(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("contact_edit", args=[self.other_card.pk]))
        self.assertEqual(response.status_code, 404)

    def test_cannot_delete_someone_elses_contact(self):
        contact = EmergencyContact.objects.create(
            card=self.other_card, name="Victim", phone="+919999999999"
        )
        self.client.force_login(self.owner)
        response = self.client.post(reverse("contact_delete", args=[contact.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(EmergencyContact.objects.filter(pk=contact.pk).exists())

    def test_dashboard_creates_a_card_on_first_visit(self):
        fresh = make_user("fresh")
        self.client.force_login(fresh)
        self.client.get(reverse("card_dashboard"))
        self.assertTrue(EmergencyCard.objects.filter(user=fresh).exists())


class CardValidationTests(TestCase):
    """A card that cannot help is worse than no card."""

    def setUp(self):
        self.user = make_user()
        self.card = make_card(self.user)
        self.client.force_login(self.user)

    def test_empty_card_rejected(self):
        response = self.client.post(
            reverse("card_edit"),
            {
                "display_name": "Priya Sharma",
                "blood_group": "unknown",
                "conditions": "",
                "allergies": "",
                "medications": "",
                "notes_for_responders": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "at least one clinical fact")
        self.card.refresh_from_db()
        self.assertEqual(self.card.allergies, "Penicillin\nPeanuts")  # unchanged

    def test_valid_edit_saves(self):
        response = self.client.post(
            reverse("card_edit"),
            {
                "display_name": "Priya S. Sharma",
                "blood_group": "A+",
                "conditions": "Asthma",
                "allergies": "None known",
                "medications": "",
                "notes_for_responders": "",
                "preferred_language": "Marathi",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.card.refresh_from_db()
        self.assertEqual(self.card.display_name, "Priya S. Sharma")
        self.assertEqual(self.card.blood_group, "A+")
        self.assertEqual(self.card.preferred_language, "Marathi")

    def test_future_date_of_birth_rejected(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        response = self.client.post(
            reverse("card_edit"),
            {
                "display_name": "Priya Sharma",
                "blood_group": "O+",
                "date_of_birth": tomorrow.isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot be in the future")

    def test_impossible_pregnancy_combination_rejected(self):
        response = self.client.post(
            reverse("card_edit"),
            {
                "display_name": "Priya Sharma",
                "blood_group": "O+",
                "gender": "male",
                "is_pregnant": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not possible")

    def test_absurd_weight_rejected(self):
        response = self.client.post(
            reverse("card_edit"),
            {"display_name": "Priya Sharma", "blood_group": "O+", "weight_kg": "900"},
        )
        self.assertEqual(response.status_code, 200)

    def test_conditions_split_into_lines(self):
        self.card.conditions = "Diabetes\n\n  Asthma  \n- Hypertension"
        self.assertEqual(self.card.condition_list, ["Diabetes", "Asthma", "Hypertension"])


class SharingTests(TestCase):
    """Turning the card on and off has to be exact."""

    def setUp(self):
        self.user = make_user()
        self.card = make_card(self.user, is_public=False)
        self.client.force_login(self.user)

    def test_toggle_makes_card_public(self):
        self.client.post(reverse("toggle_public"))
        self.card.refresh_from_db()
        self.assertTrue(self.card.is_public)

    def test_cannot_go_public_without_content(self):
        self.card.allergies = ""
        self.card.conditions = ""
        self.card.medications = ""
        self.card.blood_group = BloodGroup.UNKNOWN
        self.card.save()
        self.client.post(reverse("toggle_public"))
        self.card.refresh_from_db()
        self.assertFalse(self.card.is_public)

    def test_rotate_link_invalidates_old_qr(self):
        old_id = self.card.public_id
        self.card.is_public = True
        self.card.save(update_fields=["is_public"])
        self.client.post(reverse("rotate_link"))
        self.card.refresh_from_db()
        self.assertNotEqual(self.card.public_id, old_id)
        self.assertEqual(self.client.get(reverse("public_card", args=[old_id])).status_code, 404)

    def test_pin_can_be_set_and_removed(self):
        self.client.post(reverse("share_settings"), {"pin": "1234"})
        self.card.refresh_from_db()
        self.assertTrue(self.card.is_pin_protected)

        self.client.post(reverse("share_settings"), {"pin": ""})
        self.card.refresh_from_db()
        self.assertFalse(self.card.is_pin_protected)

    def test_pin_must_be_digits(self):
        response = self.client.post(reverse("share_settings"), {"pin": "abcd"})
        self.assertEqual(response.status_code, 200)
        self.card.refresh_from_db()
        self.assertFalse(self.card.is_pin_protected)

    def test_qr_png_requires_public_card(self):
        response = self.client.get(reverse("qr_png"))
        self.assertEqual(response.status_code, 404)
        self.card.is_public = True
        self.card.save(update_fields=["is_public"])
        response = self.client.get(reverse("qr_png"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")

    def test_print_card_warns_when_not_public(self):
        response = self.client.get(reverse("print_card"), follow=True)
        self.assertRedirects(response, reverse("share_settings"))


class ContactLimitTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.card = make_card(self.user)
        self.client.force_login(self.user)

    def test_five_contacts_then_refused(self):
        for i in range(5):
            EmergencyContact.objects.create(
                card=self.card, name=f"Person {i}", phone="+919876543210"
            )
        response = self.client.post(
            reverse("contact_add"),
            {"name": "Sixth Person", "phone": "+919876543210", "order": 6},
            follow=True,
        )
        self.assertContains(response, "up to five")
        self.assertEqual(self.card.contacts.count(), 5)

    def test_short_phone_rejected(self):
        response = self.client.post(
            reverse("contact_add"), {"name": "Rahul", "phone": "12", "order": 1}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.card.contacts.count(), 0)


class AuthTests(TestCase):
    def test_signup_creates_account_and_redirects_to_card_edit(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "newuser",
                "email": "new@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "accept_terms": "on",
                "date_of_birth": "1991-06-14",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("card_edit"))
        self.assertTrue(User.objects.filter(username="newuser").exists())

    def test_signup_rejects_duplicate_email(self):
        make_user("taken")
        response = self.client.post(
            reverse("signup"),
            {
                "username": "another",
                "email": "taken@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "accept_terms": "on",
                "date_of_birth": "1991-06-14",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")

    def test_signup_requires_terms(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "nope",
                "email": "nope@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "date_of_birth": "1991-06-14",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="nope").exists())

    def test_weak_password_rejected(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "weak",
                "email": "weak@example.com",
                "password1": "password",
                "password2": "password",
                "accept_terms": "on",
                "date_of_birth": "1991-06-14",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="weak").exists())


class PageTests(TestCase):
    def test_landing_renders(self):
        response = self.client.get(reverse("landing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Safe")

    def test_how_it_works_renders(self):
        self.assertEqual(self.client.get(reverse("how_it_works")).status_code, 200)

    def test_healthz_reports_ok(self):
        response = self.client.get(reverse("healthz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_robots_blocks_public_card_paths(self):
        response = self.client.get(reverse("robots_txt"))
        self.assertContains(response, "Disallow: /c/")

    def test_logged_in_user_skips_landing(self):
        user = make_user()
        self.client.force_login(user)
        response = self.client.get(reverse("landing"))
        self.assertRedirects(response, reverse("card_dashboard"))


class HealthIdTests(TestCase):
    """The code that has to work when the phone does not."""

    def test_health_id_is_generated_and_readable(self):
        card = make_card(make_user("hid"))
        self.assertTrue(card.health_id.startswith("ST-"))
        self.assertEqual(len(card.health_id), 11)  # "ST-" + 8
        body = card.health_id[3:]
        self.assertFalse(set(body) & set("01IO"), "ambiguous characters must not appear")

    def test_health_ids_are_unique_across_many_cards(self):
        ids = {make_card(make_user(f"u{i}"), display_name=f"P{i}").health_id for i in range(25)}
        self.assertEqual(len(ids), 25)

    def test_normalisation_accepts_human_formats(self):
        from .lookup import normalise_health_id

        for raw in ["ST-VZ4YF5AC", "st-vz4yf5ac", "STVZ4YF5AC", " st vz4yf5ac ", "VZ4YF5AC"]:
            self.assertEqual(normalise_health_id(raw), "ST-VZ4YF5AC", raw)

    def test_normalisation_rejects_junk(self):
        from .lookup import normalise_health_id

        for raw in ["", "hello", "ST-123", "0O1I2345"]:
            self.assertIsNone(normalise_health_id(raw), raw)


class HospitalLookupTests(TestCase):
    """Any hospital, no login, patient unconscious."""

    def setUp(self):
        self.patient = make_user("patient")
        self.card = make_card(self.patient, display_name="Priya Sharma")
        self.card.phone = "+91 98765 43210"
        self.card.save(update_fields=["phone"])

    def test_lookup_page_needs_no_login(self):
        response = self.client.get(reverse("hospital_lookup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Find a patient")

    def test_health_id_opens_the_card_without_login(self):
        response = self.client.post(reverse("hospital_lookup"), {"health_id": self.card.health_id})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Priya Sharma")
        self.assertContains(response, "Penicillin")

    def test_health_id_accepts_lowercase_and_no_dash(self):
        compact = self.card.health_id.replace("-", "").lower()
        response = self.client.post(reverse("hospital_lookup"), {"health_id": compact})
        self.assertContains(response, "Penicillin")

    def test_health_id_lookup_logs_the_access_method(self):
        from .models import AccessLog

        self.client.post(reverse("hospital_lookup"), {"health_id": self.card.health_id})
        log = AccessLog.objects.filter(card=self.card).latest("happened_at")
        self.assertEqual(log.method, AccessLog.Method.HEALTH_ID)

    def test_wrong_health_id_shows_no_medical_content(self):
        response = self.client.post(reverse("hospital_lookup"), {"health_id": "ST-ZZZZZZZZ"})
        self.assertNotContains(response, "Penicillin")
        self.assertContains(response, "No card matches")

    def test_private_card_is_not_reachable_by_health_id(self):
        self.card.is_public = False
        self.card.save(update_fields=["is_public"])
        response = self.client.post(reverse("hospital_lookup"), {"health_id": self.card.health_id})
        self.assertNotContains(response, "Penicillin")
        self.assertContains(response, "switched off")

    def test_name_alone_cannot_be_searched(self):
        """A name is guessable; allowing it would let anyone enumerate card holders."""
        response = self.client.post(reverse("hospital_lookup"), {"name": "priya"})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Priya Sharma")
        self.assertContains(response, "cannot be searched")

    def test_phone_plus_name_narrows_results_without_leaking_content(self):
        response = self.client.post(
            reverse("hospital_lookup"), {"phone": "9876543210", "name": "sharma priya"}
        )
        self.assertContains(response, "Priya Sharma")
        self.assertNotContains(response, "Penicillin")

    def test_phone_plus_wrong_name_excludes_the_patient(self):
        response = self.client.post(
            reverse("hospital_lookup"), {"phone": "9876543210", "name": "someone else"}
        )
        self.assertNotContains(response, "Priya Sharma")

    def test_short_name_is_not_searched(self):
        response = self.client.post(reverse("hospital_lookup"), {"name": "pr"})
        self.assertNotContains(response, "Priya Sharma")

    def test_phone_search_matches_any_format(self):
        for query in ["9876543210", "+91 98765 43210", "0091-9876543210"]:
            response = self.client.post(reverse("hospital_lookup"), {"phone": query})
            self.assertContains(response, "Priya Sharma", msg_prefix=query)
            self.assertNotContains(response, "Penicillin")

    def test_phone_search_never_finds_private_cards(self):
        self.card.is_public = False
        self.card.save(update_fields=["is_public"])
        response = self.client.post(reverse("hospital_lookup"), {"phone": "9876543210"})
        self.assertNotContains(response, "Priya Sharma")

    def test_empty_search_asks_for_input(self):
        response = self.client.post(reverse("hospital_lookup"), {})
        self.assertEqual(response.status_code, 200)

    def test_lookup_open_card_shows_medical_detail_after_selection(self):
        response = self.client.get(reverse("lookup_open_card", args=[self.card.public_id]))
        self.assertContains(response, "Penicillin")

    def test_lookup_open_card_refuses_private_card(self):
        self.card.is_public = False
        self.card.save(update_fields=["is_public"])
        response = self.client.get(reverse("lookup_open_card", args=[self.card.public_id]))
        self.assertEqual(response.status_code, 404)

    def test_public_card_never_shows_the_health_id_of_others(self):
        """The scan page may show the ID, but it must not leak the phone number."""
        response = self.client.get(reverse("public_card", args=[self.card.public_id]))
        self.assertNotContains(response, "9876543210")


class PrivacyControlsTests(TestCase):
    """DPDP-facing behaviour: consent record, age gate, erasure, retention."""

    def test_signup_records_consent_with_version(self):
        from .models import ConsentRecord

        self.client.post(
            reverse("signup"),
            {
                "username": "consenting",
                "email": "c@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "accept_terms": "on",
                "date_of_birth": "1990-01-01",
            },
        )
        record = ConsentRecord.objects.get(user__username="consenting")
        self.assertTrue(record.notice_version)
        self.assertIn("medical", record.purpose.lower())

    def test_under_18_signup_is_refused(self):
        underage = (timezone.localdate() - timedelta(days=365 * 12)).isoformat()
        response = self.client.post(
            reverse("signup"),
            {
                "username": "child",
                "email": "child@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "accept_terms": "on",
                "date_of_birth": underage,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="child").exists())
        self.assertContains(response, "18+")

    def test_date_of_birth_carried_onto_the_card(self):
        self.client.post(
            reverse("signup"),
            {
                "username": "dobuser",
                "email": "dob@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "accept_terms": "on",
                "date_of_birth": "1985-03-02",
            },
        )
        card = EmergencyCard.objects.get(user__username="dobuser")
        self.assertEqual(card.date_of_birth.isoformat(), "1985-03-02")

    def test_privacy_notice_is_public(self):
        response = self.client.get(reverse("privacy_notice"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Privacy notice")

    def test_owner_can_delete_their_card(self):
        user = make_user("deleter")
        card = make_card(user)
        self.client.force_login(user)
        response = self.client.post(reverse("delete_card"), {"confirm_username": "deleter"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(EmergencyCard.objects.filter(pk=card.pk).exists())

    def test_deletion_requires_exact_username(self):
        user = make_user("careful")
        card = make_card(user)
        self.client.force_login(user)
        self.client.post(reverse("delete_card"), {"confirm_username": "wrong"})
        self.assertTrue(EmergencyCard.objects.filter(pk=card.pk).exists())

    def test_deleting_card_cascades_contacts_and_logs(self):
        from .models import AccessLog

        user = make_user("cascade")
        card = make_card(user)
        EmergencyContact.objects.create(card=card, name="Rel", phone="+919876543210")
        AccessLog.objects.create(card=card, method="scan")
        self.client.force_login(user)
        self.client.post(reverse("delete_card"), {"confirm_username": "cascade"})
        self.assertEqual(EmergencyContact.objects.count(), 0)
        self.assertEqual(AccessLog.objects.count(), 0)

    def test_account_deletion_removes_the_user(self):
        user = make_user("gone")
        make_card(user)
        self.client.force_login(user)
        self.client.post(reverse("delete_account"), {"confirm_username": "gone"})
        self.assertFalse(User.objects.filter(username="gone").exists())

    def test_purge_command_removes_old_logs_only(self):
        from io import StringIO

        from django.core.management import call_command

        from .models import AccessLog

        user = make_user("purge")
        card = make_card(user)
        old = AccessLog.objects.create(card=card, method="scan")
        AccessLog.objects.filter(pk=old.pk).update(happened_at=timezone.now() - timedelta(days=400))
        recent = AccessLog.objects.create(card=card, method="scan")

        call_command("purge_access_logs", stdout=StringIO())
        self.assertFalse(AccessLog.objects.filter(pk=old.pk).exists())
        self.assertTrue(AccessLog.objects.filter(pk=recent.pk).exists())

    def test_purge_dry_run_deletes_nothing(self):
        from io import StringIO

        from django.core.management import call_command

        from .models import AccessLog

        user = make_user("dry")
        card = make_card(user)
        old = AccessLog.objects.create(card=card, method="scan")
        AccessLog.objects.filter(pk=old.pk).update(happened_at=timezone.now() - timedelta(days=400))
        call_command("purge_access_logs", "--dry-run", stdout=StringIO())
        self.assertTrue(AccessLog.objects.filter(pk=old.pk).exists())
