"""Forms. Validation here exists to protect a stranger reading the card."""

from __future__ import annotations

import re

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import EmergencyCard, EmergencyContact

INPUT = (
    "w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base "
    "text-slate-900 placeholder:text-slate-400 focus:border-red-500 "
    "focus:outline-none focus:ring-2 focus:ring-red-200"
)
CHECKBOX = "h-5 w-5 rounded border-slate-300 text-red-600 focus:ring-red-500"
TEXTAREA = INPUT + " min-h-28 font-mono text-sm leading-relaxed"


def _style(
    fields: dict, *, textareas: tuple[str, ...] = (), checkboxes: tuple[str, ...] = ()
) -> None:
    for name, field in fields.items():
        if name in checkboxes:
            field.widget.attrs["class"] = CHECKBOX
        elif name in textareas:
            field.widget.attrs["class"] = TEXTAREA
        else:
            field.widget.attrs.setdefault("class", INPUT)


class SignUpForm(UserCreationForm):
    """Plain signup — one account, one card. No plans, no billing."""

    email = forms.EmailField(required=True, help_text="Used only for password recovery.")
    date_of_birth = forms.DateField(
        required=True,
        label="Date of birth",
        widget=forms.DateInput(attrs={"type": "date", "class": INPUT}),
        help_text="We need this on the card, and the law requires extra protection "
        "for anyone under 18.",
    )
    accept_terms = forms.BooleanField(
        required=True,
        label="I have read the privacy notice and agree to it.",
        error_messages={"required": "You must accept the privacy notice to continue."},
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields, checkboxes=("accept_terms",))
        self.fields["username"].help_text = "Letters, digits and @/./+/-/_ only."
        self.fields["username"].widget.attrs["placeholder"] = "priya.sharma"
        self.fields["email"].widget.attrs["placeholder"] = "you@example.com"
        for name in ("password1", "password2"):
            self.fields[name].widget.attrs["placeholder"] = "At least 10 characters"

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean_date_of_birth(self):
        dob = self.cleaned_data["date_of_birth"]
        if dob > timezone.localdate():
            raise ValidationError("Date of birth cannot be in the future.")
        if dob.year < 1900:
            raise ValidationError("Check the date of birth — that year looks wrong.")
        return dob

    def clean(self):
        cleaned = super().clean()
        dob = cleaned.get("date_of_birth")
        if dob:
            today = timezone.localdate()
            age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
            if age < 18:
                # Under-18 cards are a genuine paediatric use case, but they need
                # verifiable parental consent, which this app does not implement.
                # Refusing is the honest option; pretending to comply is not.
                raise ValidationError(
                    "This card is currently for adults (18+). For a child, a parent or "
                    "guardian must be able to give verifiable consent, which is not yet "
                    "built. Use the child's existing hospital records for now."
                )
        return cleaned

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
        return user


class CardForm(forms.ModelForm):
    """The medical facts. Kept close to the model, validated in the open."""

    class Meta:
        model = EmergencyCard
        fields = [
            "display_name",
            "date_of_birth",
            "gender",
            "preferred_language",
            "phone",
            "blood_group",
            "organ_donor",
            "is_pregnant",
            "weight_kg",
            "conditions",
            "allergies",
            "medications",
            "implants_devices",
            "notes_for_responders",
            "primary_doctor_name",
            "primary_doctor_phone",
            "hospital_preference",
            "is_public",
        ]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "phone": forms.TextInput(attrs={"inputmode": "tel"}),
            "conditions": forms.Textarea(attrs={"rows": 4}),
            "allergies": forms.Textarea(attrs={"rows": 4}),
            "medications": forms.Textarea(attrs={"rows": 4}),
            "implants_devices": forms.Textarea(attrs={"rows": 2}),
            "notes_for_responders": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "display_name": "Name on the card",
            "preferred_language": "Language spoken",
            "phone": "Phone number (for hospital search)",
            "conditions": "Ongoing conditions",
            "allergies": "Allergies",
            "medications": "Current medicines",
            "implants_devices": "Implants & devices",
            "notes_for_responders": "Notes for responders",
            "is_pregnant": "Currently pregnant",
            "weight_kg": "Weight (kg)",
            "is_public": "Make this card readable by anyone with the link",
        }
        help_texts = {
            "phone": "Lets a hospital find this card by the number they already have on "
            "file. Never shown on the public card.",
            "conditions": "One per line. Example: Type 2 diabetes (since 2019).",
            "allergies": "One per line. Drug allergies first. Example: Penicillin — rash.",
            "medications": "One per line with dose. Example: Metformin 500mg, twice daily.",
            "notes_for_responders": "Short and factual. Example: Do not use penicillin.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(
            self.fields,
            textareas=(
                "conditions",
                "allergies",
                "medications",
                "implants_devices",
                "notes_for_responders",
            ),
            checkboxes=("organ_donor", "is_pregnant", "is_public"),
        )
        self.fields["display_name"].widget.attrs["placeholder"] = "Priya Sharma"
        self.fields["preferred_language"].widget.attrs["placeholder"] = "Marathi, Hindi, English"
        self.fields["weight_kg"].widget.attrs.update(
            {"placeholder": "62", "min": 1, "max": 400, "inputmode": "numeric"}
        )
        self.fields["primary_doctor_name"].widget.attrs["placeholder"] = "Dr. Anil Deshmukh"
        self.fields["primary_doctor_phone"].widget.attrs.update(
            {"placeholder": "+91 98765 43210", "inputmode": "tel"}
        )
        self.fields["hospital_preference"].widget.attrs["placeholder"] = "Lokmanya Tilak Hospital"

    # ── Validation that matters ─────────────────────────────────────────────

    def clean_display_name(self) -> str:
        name = self.cleaned_data["display_name"].strip()
        if len(name) < 3:
            raise ValidationError("Use the name a responder should call them by.")
        return name

    def clean_date_of_birth(self):
        dob = self.cleaned_data.get("date_of_birth")
        if dob and dob > timezone.localdate():
            raise ValidationError("Date of birth cannot be in the future.")
        if dob and dob.year < 1900:
            raise ValidationError("Check the date of birth — that year looks wrong.")
        return dob

    def clean_weight_kg(self):
        weight = self.cleaned_data.get("weight_kg")
        if weight is not None and not 1 <= weight <= 400:
            raise ValidationError("Weight must be between 1 and 400 kg.")
        return weight

    def clean_phone(self) -> str:
        return _clean_phone(self.cleaned_data.get("phone", ""))

    def clean_primary_doctor_phone(self) -> str:
        return _clean_phone(self.cleaned_data.get("primary_doctor_phone", ""))

    def clean(self):
        cleaned = super().clean()
        # A card with nothing medical on it is worse than no card: it tells a
        # responder that we checked and found nothing.
        has_clinical_content = any(
            [
                cleaned.get("blood_group") not in (None, "", "unknown"),
                (cleaned.get("conditions") or "").strip(),
                (cleaned.get("allergies") or "").strip(),
                (cleaned.get("medications") or "").strip(),
                (cleaned.get("notes_for_responders") or "").strip(),
            ]
        )
        if not has_clinical_content:
            raise ValidationError(
                "Add at least one clinical fact — blood group, a condition, an allergy "
                "or a medicine. An empty card cannot help anyone."
            )
        if cleaned.get("is_pregnant") and cleaned.get("gender") == "male":
            self.add_error("is_pregnant", "This combination is not possible — please check.")
        return cleaned


class ContactForm(forms.ModelForm):
    """Emergency contacts: who to ring, in what order."""

    class Meta:
        model = EmergencyContact
        fields = ["name", "relationship", "phone", "show_publicly", "order"]
        widgets = {
            "relationship": forms.TextInput(attrs={"placeholder": "Spouse, son, neighbour"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields, checkboxes=("show_publicly",))
        self.fields["name"].widget.attrs["placeholder"] = "Rahul Sharma"
        self.fields["phone"].widget.attrs.update(
            {"placeholder": "+91 98765 43210", "inputmode": "tel"}
        )
        self.fields["order"].widget.attrs.update({"min": 0, "max": 99})
        self.fields["show_publicly"].label = "Show this number on the public card"

    def clean_name(self) -> str:
        name = self.cleaned_data["name"].strip()
        if len(name) < 2:
            raise ValidationError("Enter the contact's name.")
        return name

    def clean_phone(self) -> str:
        phone = _clean_phone(self.cleaned_data["phone"])
        digits = sum(ch.isdigit() for ch in phone)
        if digits < 7:
            raise ValidationError("That phone number looks too short to dial.")
        return phone


class PinForm(forms.Form):
    """Optional extra lock on the public card."""

    pin = forms.CharField(
        required=False,
        min_length=4,
        max_length=8,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "inputmode": "numeric", "class": INPUT}
        ),
        help_text="4–8 digits. Leave blank to remove the PIN.",
        label="Card PIN",
    )

    def clean_pin(self) -> str:
        pin = (self.cleaned_data.get("pin") or "").strip()
        if pin and not re.fullmatch(r"\d{4,8}", pin):
            raise ValidationError("The PIN must be 4 to 8 digits.")
        return pin


class UnlockForm(forms.Form):
    """Shown to a responder when the card is PIN-locked."""

    pin = forms.CharField(
        max_length=8,
        widget=forms.PasswordInput(
            attrs={
                "class": INPUT,
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "autofocus": True,
                "placeholder": "PIN from the card",
            }
        ),
        label="Card PIN",
    )


def _clean_phone(value: str | None) -> str:
    """Keep a dialable phone number, reject obvious junk."""
    raw = (value or "").strip()
    if not raw:
        return ""
    if not re.fullmatch(r"[+0-9 ()\-.]{6,32}", raw):
        raise ValidationError("Use digits, spaces, +, - or brackets only.")
    return raw


class LookupForm(forms.Form):
    """The hospital's search box. Any one field is enough."""

    health_id = forms.CharField(
        required=False,
        max_length=16,
        label="Health ID",
        widget=forms.TextInput(
            attrs={
                "class": INPUT + " font-mono uppercase tracking-widest",
                "placeholder": "ST-XXXXXXXX",
                "autocapitalize": "characters",
                "autocomplete": "off",
                "spellcheck": "false",
            }
        ),
        help_text="Printed on the patient's card, bracelet or phone sticker.",
    )
    name = forms.CharField(
        required=False,
        max_length=120,
        label="Patient name (optional)",
        widget=forms.TextInput(
            attrs={"class": INPUT, "placeholder": "As written on the file", "autocomplete": "off"}
        ),
        help_text="Narrows the results. Cannot be used on its own — that would let "
        "anyone list who has a card.",
    )
    phone = forms.CharField(
        required=False,
        max_length=32,
        label="Phone number on file",
        widget=forms.TextInput(
            attrs={"class": INPUT, "inputmode": "tel", "placeholder": "+91 98765 43210"}
        ),
        help_text="Any format. We compare digits only.",
    )

    def clean(self):
        cleaned = super().clean()
        health_id = (cleaned.get("health_id") or "").strip()
        name = (cleaned.get("name") or "").strip()
        phone = (cleaned.get("phone") or "").strip()

        if not any([health_id, name, phone]):
            raise ValidationError("Enter a Health ID, or a phone number.")
        if not health_id and not phone:
            raise ValidationError(
                "A name alone cannot be searched. Enter the Health ID from the "
                "patient's card, or the phone number on their file."
            )
        if not health_id and phone and len("".join(ch for ch in phone if ch.isdigit())) < 6:
            raise ValidationError("Enter a fuller phone number — at least six digits.")
        return cleaned
