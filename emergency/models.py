"""The whole domain: one person, one emergency card.

Deliberate design decisions, because this data is read by strangers in a
hospital corridor:

  * Nothing is public unless the owner switched it on.
  * The public card never exposes an address, a phone number or a document.
  * Every scan is counted and logged, so the owner can see who looked.
  * Emergency contacts are capped, ordered, and shown only if enabled.
"""

from __future__ import annotations

import secrets
import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class BloodGroup(models.TextChoices):
    A_POS = "A+", "A+"
    A_NEG = "A-", "A−"
    B_POS = "B+", "B+"
    B_NEG = "B-", "B−"
    AB_POS = "AB+", "AB+"
    AB_NEG = "AB-", "AB−"
    O_POS = "O+", "O+"
    O_NEG = "O-", "O−"
    UNKNOWN = "unknown", "Unknown"


def generate_health_id() -> str:
    """A short code a patient can memorise or a relative can read out.

    No 0/O or 1/I: these get read aloud over a bad phone line and copied by
    hand onto a form, so ambiguous characters are removed entirely.
    """
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # Crockford-ish, no vowels to avoid words
    return "ST-" + "".join(secrets.choice(alphabet) for _ in range(8))


class AccessLog(models.Model):
    """One row per time somebody opened a card through a hospital lookup.

    We never store the patient's query, the requester's IP, or their identity.
    Only: which card was looked up, when, and how.
    """

    class Method(models.TextChoices):
        SCAN = "scan", "QR scan"
        HEALTH_ID = "health_id", "Health ID lookup"
        PHONE = "phone", "Phone lookup"
        NAME = "name", "Name search"

    card = models.ForeignKey("EmergencyCard", on_delete=models.CASCADE, related_name="access_logs")
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.SCAN)
    happened_at = models.DateTimeField(auto_now_add=True, db_index=True)
    region_hint = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-happened_at"]
        verbose_name = "card access"

    def __str__(self) -> str:
        return f"{self.get_method_display()} → {self.card_id} at {self.happened_at:%Y-%m-%d %H:%M}"


class Severity(models.TextChoices):
    """How urgent a condition or allergy is for a first responder."""

    CRITICAL = "critical", "Critical — life threatening"
    HIGH = "high", "High"
    MODERATE = "moderate", "Moderate"
    LOW = "low", "Low"


class EmergencyCard(models.Model):
    """The medical facts that save time in an emergency."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="emergency_card",
    )

    # ── Identity ────────────────────────────────────────────────────────────
    display_name = models.CharField(
        max_length=120,
        help_text="Name a responder should use, e.g. 'Priya Sharma'.",
    )
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(
        max_length=20,
        blank=True,
        choices=[
            ("female", "Female"),
            ("male", "Male"),
            ("other", "Other"),
            ("", "Prefer not to say"),
        ],
    )
    preferred_language = models.CharField(
        max_length=40,
        blank=True,
        help_text="Language the patient speaks, so staff can greet them properly.",
    )
    #: Readable code the patient can memorise, print on a card, or a relative can
    #: dictate over the phone. This is the lookup key when nobody has the QR code.
    health_id = models.CharField(
        max_length=12,
        unique=True,
        default=generate_health_id,
        editable=False,
        db_index=True,
    )
    #: Used only for hospital lookup, never shown on the public card.
    phone = models.CharField(
        max_length=32,
        blank=True,
        db_index=True,
        help_text="The number a hospital may already have on file. Never shown publicly.",
    )
    #: Digits-only copy of `phone`, maintained on save, so "9876543210",
    #: "+91 98765 43210" and "0091-9876543210" all match the same patient.
    phone_digits = models.CharField(max_length=32, blank=True, db_index=True, editable=False)

    # ── The medical core ────────────────────────────────────────────────────
    blood_group = models.CharField(
        max_length=10, choices=BloodGroup.choices, default=BloodGroup.UNKNOWN
    )
    organ_donor = models.BooleanField(default=False)
    is_pregnant = models.BooleanField(
        default=False, help_text="Only shown when enabled; relevant to treatment."
    )
    weight_kg = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Needed for drug dosing in an emergency."
    )
    conditions = models.TextField(
        blank=True,
        help_text="One per line, e.g. 'Type 2 diabetes (2019)'.",
    )
    allergies = models.TextField(
        blank=True,
        help_text="One per line. Include drug allergies first.",
    )
    medications = models.TextField(
        blank=True,
        help_text="One per line with dose, e.g. 'Metformin 500mg twice daily'.",
    )
    implants_devices = models.TextField(
        blank=True,
        help_text="Pacemaker, stent, insulin pump, joint replacement, etc.",
    )
    notes_for_responders = models.TextField(
        blank=True,
        help_text="Anything else that changes treatment, e.g. 'Do not use penicillin'.",
    )

    # ── Who to call ─────────────────────────────────────────────────────────
    primary_doctor_name = models.CharField(max_length=120, blank=True)
    primary_doctor_phone = models.CharField(max_length=32, blank=True)
    hospital_preference = models.CharField(
        max_length=160, blank=True, help_text="Preferred hospital or clinic."
    )

    # ── Sharing switches ────────────────────────────────────────────────────
    #: Master switch. When off, the public URL 404s for everyone.
    is_public = models.BooleanField(
        default=False,
        help_text="Turn on to make this card readable by anyone with the link.",
    )
    #: Random, unguessable, and separate from the primary key.
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    #: Optional 4–8 character PIN printed on the card for extra privacy.
    pin_hash = models.CharField(max_length=128, blank=True)
    #: How many times the public card was opened. Purely informational.
    scan_count = models.PositiveIntegerField(default=0)

    # ── Audit ───────────────────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_scanned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "emergency card"

    def __str__(self) -> str:
        return f"{self.display_name} ({self.user.get_username()})"

    def save(self, *args, **kwargs):
        self.phone_digits = "".join(ch for ch in (self.phone or "") if ch.isdigit())
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            # Keep the derived digits in sync even on a narrow save(); otherwise
            # a save(update_fields=["phone"]) silently leaves search stale.
            kwargs["update_fields"] = set(update_fields) | {"phone_digits"}
        super().save(*args, **kwargs)

    # ── Properties used by templates ────────────────────────────────────────

    @property
    def age(self) -> int | None:
        if not self.date_of_birth:
            return None
        today = timezone.localdate()
        return (
            today.year
            - self.date_of_birth.year
            - ((today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day))
        )

    @property
    def age_display(self) -> str:
        return f"{self.age} yrs" if self.age is not None else "Age not recorded"

    @property
    def condition_list(self) -> list[str]:
        return _lines(self.conditions)

    @property
    def allergy_list(self) -> list[str]:
        return _lines(self.allergies)

    @property
    def medication_list(self) -> list[str]:
        return _lines(self.medications)

    @property
    def device_list(self) -> list[str]:
        return _lines(self.implants_devices)

    @property
    def is_pin_protected(self) -> bool:
        return bool(self.pin_hash)

    @property
    def has_emergency_content(self) -> bool:
        return any(
            [
                self.blood_group != BloodGroup.UNKNOWN,
                self.conditions.strip(),
                self.allergies.strip(),
                self.medications.strip(),
                self.notes_for_responders.strip(),
                self.contacts.exists(),
            ]
        )

    @property
    def public_path(self) -> str:
        return reverse("public_card", args=[self.public_id])

    @property
    def public_url_path(self) -> str:
        """The path a responder lands on. Short, so it fits on a printed card."""
        return self.public_path

    @property
    def hospital_summary(self) -> str:
        """One line for a hospital search result. Never includes contact data."""
        parts = [self.display_name, self.age_display]
        if self.blood_group != BloodGroup.UNKNOWN:
            parts.append(self.get_blood_group_display())
        return " · ".join(str(part) for part in parts if part)

    # ── PIN handling ────────────────────────────────────────────────────────

    def set_pin(self, raw_pin: str | None) -> None:
        from django.contrib.auth.hashers import make_password

        cleaned = (raw_pin or "").strip()
        self.pin_hash = make_password(cleaned) if cleaned else ""

    def check_pin(self, raw_pin: str | None) -> bool:
        from django.contrib.auth.hashers import check_password

        if not self.pin_hash:
            return True
        return check_password((raw_pin or "").strip(), self.pin_hash)


class EmergencyContact(models.Model):
    """A person to call. Shown on the public card only when flagged."""

    card = models.ForeignKey(EmergencyCard, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=120)
    relationship = models.CharField(
        max_length=60, blank=True, help_text="e.g. spouse, son, neighbour"
    )
    phone = models.CharField(max_length=32)
    show_publicly = models.BooleanField(
        default=True,
        help_text="Untick to keep the number visible only to you.",
    )
    order = models.PositiveSmallIntegerField(default=0, help_text="Lower numbers are called first.")

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"{self.name} ({self.relationship or 'contact'})"

    @property
    def tel_href(self) -> str:
        digits = "".join(ch for ch in self.phone if ch.isdigit() or ch == "+")
        return f"tel:{digits}"


class ScanEvent(models.Model):
    """One row per time somebody opened a public card.

    We store no IP address and no user agent: the value of knowing *that* the
    card was scanned does not justify storing who scanned it.
    """

    card = models.ForeignKey(EmergencyCard, on_delete=models.CASCADE, related_name="scans")
    scanned_at = models.DateTimeField(auto_now_add=True, db_index=True)
    #: Best-effort country guess from the proxy/CDN, never a precise location.
    region_hint = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-scanned_at"]

    def __str__(self) -> str:
        return f"scan of {self.card_id} at {self.scanned_at:%Y-%m-%d %H:%M}"


def _lines(value: str | None) -> list[str]:
    """Split a free-text list into clean, non-empty lines."""
    if not value:
        return []
    return [line.strip(" -•\t") for line in value.splitlines() if line.strip(" -•\t")]


class ConsentRecord(models.Model):
    """Proof that the owner saw a specific notice and agreed to it.

    DPDP requires consent to be free, specific, informed, unconditional and
    unambiguous; Rule 3 requires a standalone notice. We store which notice
    version was accepted and when, because "they ticked a box" is not a defence
    if you cannot say what the box said.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="consent_records",
    )
    notice_version = models.CharField(max_length=20)
    purpose = models.CharField(max_length=200)
    accepted_at = models.DateTimeField(auto_now_add=True)
    ip_region = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-accepted_at"]

    def __str__(self) -> str:
        return f"{self.user} accepted {self.notice_version}"
