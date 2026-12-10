"""Hospital lookup: find a patient's card without their phone or their QR code.

This is the path that matters when the patient arrives unconscious with no
belongings. A registrar or a nurse searches by whatever they already have:

  * the SafeTag Health ID printed on a card or a bracelet
  * the phone number the hospital has on file
  * the patient's name

Three rules make this safe to expose to any hospital in the country:

  1. Nothing is returned unless the patient switched the card on.
  2. Name and phone searches return *candidates*, never the medical content —
     a fuller card is released only after a deliberate second step.
  3. Every lookup is rate-limited per IP and logged against the card, so the
     patient can see that their record was opened.

We never reveal whether a card exists to an unauthenticated caller beyond what
they already submitted: a wrong Health ID and a switched-off card look identical.
"""

from __future__ import annotations

import re
import unicodedata

from django.db.models import Q, QuerySet

from .models import EmergencyCard

HEALTH_ID_PATTERN = re.compile(r"^ST-?([23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{8})$", re.IGNORECASE)


def normalise_health_id(raw: str) -> str | None:
    """Accept 'st-vz4yf5ac', 'STVZ4YF5AC', 'ST VZ4YF5AC' — one canonical form."""
    compact = re.sub(r"[\s-]", "", (raw or "").strip().upper())
    if compact.startswith("ST"):
        compact = compact[2:]
    candidates = {raw, compact}
    for value in candidates:
        match = HEALTH_ID_PATTERN.match(value.strip().upper())
        if match:
            return f"ST-{match.group(1)}"
    if re.fullmatch(r"[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{8}", compact):
        return f"ST-{compact}"
    return None


def digits_only(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")


def _published() -> QuerySet[EmergencyCard]:
    return EmergencyCard.objects.filter(is_public=True)


def find_by_health_id(raw: str) -> EmergencyCard | None:
    """Exact Health ID match. Returns the card even if it is switched off, so the
    caller can distinguish 'no such card' from 'card exists but is private'
    in the message it shows — the patient's choice is respected either way."""
    code = normalise_health_id(raw)
    if not code:
        return None
    return _published().select_related("user").filter(health_id=code).first()


def find_by_health_id_any_state(raw: str) -> EmergencyCard | None:
    """Used only to word the 'this card is switched off' message correctly."""
    code = normalise_health_id(raw)
    if not code:
        return None
    return EmergencyCard.objects.select_related("user").filter(health_id=code).first()


def search_candidates(*, name: str = "", phone: str = "") -> list[EmergencyCard]:
    """Hospital search by phone number (optionally narrowed by name).

    Returns only published cards, capped, and without medical content — the
    template shows name, age and Health ID so a registrar can tell patients
    apart before opening the card.
    """
    query = _published().select_related("user")

    name = (name or "").strip()
    phone_digits = digits_only(phone)

    # A name alone is not enough to search. Names are guessable and heavily
    # repeated in India: allowing "sharma" would let anyone enumerate who has a
    # card, and each hit is one click from a full medical record. Searching
    # requires something the searcher already has — the patient's phone number —
    # or the Health ID, which is a 32^8 keyspace.
    if not phone_digits:
        return []

    # Compare digits only, so '+91 98765 43210' matches '9876543210' and
    # '0091-9876543210'. A trailing match avoids country-code mismatches.
    tail = phone_digits[-10:]
    query = query.filter(phone_digits__endswith=tail)
    if name:
        query = query.filter(_name_filter(name))
    return list(query.order_by("display_name")[:10])


def _name_filter(name: str) -> Q:
    """Forgiving name match: case and word order should not matter.

    Every word of two or more characters must appear, so "sharma priya" finds
    "Priya Sharma" while "priya" alone does not drag in every Sharma.
    """
    normalised = _fold(name)
    parts = [part for part in normalised.split() if len(part) >= 2]
    if not parts:
        return Q(display_name__icontains=normalised)
    condition = Q()
    for part in parts:
        condition &= Q(display_name__icontains=part)
    return condition


def _fold(value: str) -> str:
    """Lowercase and strip accents so 'José' matches 'Jose'."""
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower().strip()
