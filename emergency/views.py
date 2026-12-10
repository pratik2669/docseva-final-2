"""Views.

Two audiences, deliberately separated:

  * The owner (logged in) edits the card, manages contacts, prints the QR.
  * The responder (anonymous) opens /c/<uuid>/ and reads. No account needed,
    no JavaScript required, works on a cheap phone in a corridor.
"""

from __future__ import annotations

import base64
import io
import logging

import qrcode
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Count
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

try:
    from django_ratelimit.decorators import ratelimit
except ImportError:  # pragma: no cover - dev machines without the package

    def ratelimit(*args, **kwargs):
        def decorator(view):
            return view

        return decorator


from . import lookup
from .forms import CardForm, ContactForm, LookupForm, PinForm, SignUpForm, UnlockForm
from .models import AccessLog, ConsentRecord, EmergencyCard, EmergencyContact, ScanEvent

logger = logging.getLogger(__name__)

#: How long a PIN unlock stays valid in that browser session.
PIN_SESSION_MINUTES = 30

#: Bump this whenever the privacy notice text changes, so a consent record always
#: points at the words the person actually agreed to.
PRIVACY_NOTICE_VERSION = "2026-12-10"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def public_url(request, path: str) -> str:
    """Absolute URL for QR codes and shared links."""
    if settings.PUBLIC_BASE_URL:
        return f"{settings.PUBLIC_BASE_URL}{path}"
    return request.build_absolute_uri(path)


def _pin_session_key(card: EmergencyCard) -> str:
    return f"card_unlocked_{card.public_id}"


def _is_unlocked(request, card: EmergencyCard) -> bool:
    if not card.is_pin_protected:
        return True
    stamp = request.session.get(_pin_session_key(card))
    if not stamp:
        return False
    try:
        unlocked_at = timezone.datetime.fromisoformat(stamp)
    except ValueError:
        return False
    if timezone.is_naive(unlocked_at):
        unlocked_at = timezone.make_aware(unlocked_at)
    return timezone.now() - unlocked_at < timezone.timedelta(minutes=PIN_SESSION_MINUTES)


def _record_access(request, card: EmergencyCard, method: str) -> None:
    """Count the open, stamp the card, and log how it was reached."""
    EmergencyCard.objects.filter(pk=card.pk).update(
        scan_count=card.scan_count + 1, last_scanned_at=timezone.now()
    )
    region = (request.META.get("HTTP_CF_IPCOUNTRY") or "")[:64]
    AccessLog.objects.create(card=card, method=method, region_hint=region)
    # Kept so existing scan history and the dashboard counter stay meaningful.
    ScanEvent.objects.create(card=card, region_hint=region)


def _render_card(request, card: EmergencyCard, method: str) -> HttpResponse:
    """The one place a card is rendered for a reader, used by both entry paths."""
    _record_access(request, card, method)
    response = render(
        request,
        "emergency/public_card.html",
        {
            "card": card,
            "contacts": _public_contacts(card),
            "now": timezone.now(),
        },
    )
    response["Cache-Control"] = "no-store, max-age=0"
    response["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    return response


def _get_card_for(user) -> EmergencyCard:
    """Return the user's card, creating an empty one on first visit."""
    card, _ = EmergencyCard.objects.get_or_create(
        user=user, defaults={"display_name": user.get_full_name() or user.get_username()}
    )
    return card


def _public_contacts(card: EmergencyCard):
    return card.contacts.filter(show_publicly=True)


# ---------------------------------------------------------------------------
# Public: landing page and the card a responder reads
# ---------------------------------------------------------------------------


@require_GET
def landing(request):
    if request.user.is_authenticated:
        return redirect("card_dashboard")
    return render(request, "emergency/landing.html")


@require_GET
@never_cache
def how_it_works(request):
    return render(request, "emergency/how_it_works.html")


@require_GET
def privacy_notice(request):
    """The standalone notice DPDP Rule 3 expects, in plain language."""
    return render(
        request,
        "emergency/privacy_notice.html",
        {
            "notice_version": PRIVACY_NOTICE_VERSION,
            "log_retention_days": settings.ACCESS_LOG_RETENTION_DAYS,
        },
    )


@ratelimit(key="ip", rate="120/h", method=["GET", "POST"], block=True)
@require_http_methods(["GET", "POST"])
def public_card(request, token):
    """The page a responder lands on after scanning the QR.

    Cached for nobody, indexed by nobody, and it never renders a document,
    an address, or an email address.
    """
    card = get_object_or_404(
        EmergencyCard.objects.select_related("user").prefetch_related("contacts"),
        public_id=token,
        is_public=True,
    )

    if card.is_pin_protected and not _is_unlocked(request, card):
        form = UnlockForm(request.POST or None)
        error = ""
        if request.method == "POST" and form.is_valid():
            if card.check_pin(form.cleaned_data["pin"]):
                request.session[_pin_session_key(card)] = timezone.now().isoformat()
                request.session.modified = True
                return redirect("public_card", token=card.public_id)
            error = "That PIN did not match. Check the card and try again."
            logger.warning("card.pin_failed", extra={"card": str(card.public_id)})
        return render(
            request,
            "emergency/public_card_locked.html",
            {"card": card, "form": form, "error": error},
            status=401 if error else 200,
        )

    return _render_card(request, card, AccessLog.Method.SCAN)


# ---------------------------------------------------------------------------
# Hospital side: find a patient who cannot tell you anything
# ---------------------------------------------------------------------------


@ratelimit(key="ip", rate="60/h", method=["GET", "POST"], block=True)
@require_http_methods(["GET", "POST"])
def hospital_lookup(request):
    """The page a hospital opens when a patient arrives with no QR code.

    Deliberately usable by anyone: an emergency department should not need an
    integration, a contract or a login to save a life. What it must not do is
    hand out medical records on a name guess — so a name or phone search returns
    a short candidate list, and only a Health ID (or a deliberate "open this
    patient" click) shows the medical card.
    """
    form = LookupForm(request.POST or None)
    results: list[EmergencyCard] = []
    outcome = ""
    searched = False

    if request.method == "POST" and form.is_valid():
        searched = True
        health_id = form.cleaned_data.get("health_id", "").strip()
        name = form.cleaned_data.get("name", "").strip()
        phone = form.cleaned_data.get("phone", "").strip()

        if health_id:
            card = lookup.find_by_health_id(health_id)
            if card:
                return _render_card(request, card, AccessLog.Method.HEALTH_ID)
            # Distinguish "private" from "does not exist" using the same rules as
            # a scan, without leaking anything about the patient.
            exists = lookup.find_by_health_id_any_state(health_id)
            outcome = (
                "That card is switched off by its owner, so it cannot be read."
                if exists
                else "No card matches that Health ID. Check the digits and letters."
            )
        elif name or phone:
            results = lookup.search_candidates(name=name, phone=phone)
            if not results:
                outcome = (
                    "No published card matched. Try the Health ID from the patient's "
                    "card or bracelet, or the phone number they registered."
                )
        logger.info(
            "lookup.performed",
            extra={
                "searched_by": "health_id" if health_id else ("phone" if phone else "name"),
                "result_count": len(results),
            },
        )

    return render(
        request,
        "emergency/hospital_lookup.html",
        {
            "form": form,
            "results": results,
            "outcome": outcome,
            "searched": searched,
            "is_staff_user": request.user.is_staff,
        },
    )


@ratelimit(key="ip", rate="120/h", method="GET", block=True)
@require_GET
def lookup_open_card(request, token):
    """Second step of a name/phone search: the hospital chose this patient."""
    card = get_object_or_404(
        EmergencyCard.objects.select_related("user").prefetch_related("contacts"),
        public_id=token,
        is_public=True,
    )
    if card.is_pin_protected and not _is_unlocked(request, card):
        form = UnlockForm(request.GET or None)
        return render(
            request,
            "emergency/public_card_locked.html",
            {"card": card, "form": form, "error": ""},
        )
    return _render_card(request, card, AccessLog.Method.NAME)


# ---------------------------------------------------------------------------
# Owner: dashboard, editing, contacts, QR, scan log
# ---------------------------------------------------------------------------


@login_required
def card_dashboard(request):
    card = _get_card_for(request.user)
    contacts = card.contacts.all()
    return render(
        request,
        "emergency/dashboard.html",
        {
            "card": card,
            "contacts": contacts,
            "card_url": public_url(request, card.public_path),
            "recent_scans": card.scans.all()[:5],
            "scan_total": card.scans.count(),
            "is_complete": bool(card.has_emergency_content),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def card_edit(request):
    card = _get_card_for(request.user)
    form = CardForm(request.POST or None, instance=card)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Card saved.")
        return redirect("card_dashboard")
    if request.method == "POST":
        messages.error(request, "Please fix the highlighted fields.")
    return render(
        request,
        "emergency/card_form.html",
        {"form": form, "card": card},
    )


@login_required
@require_http_methods(["GET", "POST"])
def share_settings(request):
    card = _get_card_for(request.user)
    form = PinForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        card.set_pin(form.cleaned_data["pin"])
        card.save(update_fields=["pin_hash", "updated_at"])
        messages.success(
            request,
            "PIN updated." if card.pin_hash else "PIN removed — the link is now open.",
        )
        return redirect("share_settings")
    return render(
        request,
        "emergency/share_settings.html",
        {
            "card": card,
            "form": form,
            "card_url": public_url(request, card.public_path),
            "scan_total": card.scans.count(),
            "recent_scans": card.scans.all()[:10],
        },
    )


@login_required
@require_POST
def toggle_public(request):
    card = _get_card_for(request.user)
    if not card.has_emergency_content:
        messages.error(request, "Add medical details before making the card public.")
        return redirect("card_edit")
    card.is_public = not card.is_public
    card.save(update_fields=["is_public", "updated_at"])
    messages.success(
        request,
        (
            "Your card is now live — anyone with the link can read it."
            if card.is_public
            else "Your card is private. Scans will show 'not found'."
        ),
    )
    return redirect("share_settings")


@login_required
@require_POST
def rotate_link(request):
    """Burn the current QR code and issue a new one."""
    card = _get_card_for(request.user)
    import uuid as uuid_module

    card.public_id = uuid_module.uuid4()
    card.save(update_fields=["public_id", "updated_at"])
    messages.success(
        request,
        "New link issued. Any card printed with the old QR code no longer works.",
    )
    return redirect("share_settings")


@login_required
@require_http_methods(["GET", "POST"])
def delete_card(request):
    """The erasure right, without a support ticket.

    Deleting removes the card, its contacts and its access history in one
    cascade. We ask for the username typed in, because a mis-click here is
    irreversible and the patient may be in distress when they use it.
    """
    card = _get_card_for(request.user)
    if request.method == "POST":
        typed = (request.POST.get("confirm_username") or "").strip()
        if typed != request.user.get_username():
            messages.error(request, "Type your username exactly to confirm deletion.")
            return render(request, "emergency/delete_card.html", {"card": card})
        logger.info("card.deleted", extra={"user_id": request.user.pk})
        card.delete()
        messages.success(
            request,
            "Your card and all its data have been deleted. Your login still exists — "
            "delete the account too if you want that gone.",
        )
        return redirect("card_dashboard")
    return render(request, "emergency/delete_card.html", {"card": card})


@login_required
@require_POST
def delete_account(request):
    """Deleting the account removes the login, the card, contacts and logs."""
    user = request.user
    typed = (request.POST.get("confirm_username") or "").strip()
    if typed != user.get_username():
        messages.error(request, "Type your username exactly to confirm deletion.")
        return redirect("delete_card")
    logger.info("account.deleted", extra={"user_id": user.pk})
    from django.contrib.auth import logout as auth_logout

    auth_logout(request)
    user.delete()
    messages.success(request, "Account deleted.")
    return redirect("landing")


@login_required
def scan_log(request):
    card = _get_card_for(request.user)
    scans = card.scans.all()[:100]
    by_day = (
        card.scans.extra(select={"day": "date(scanned_at)"})
        .values("day")
        .annotate(total=Count("id"))
        .order_by("-day")[:14]
        if card.scans.exists()
        else []
    )
    return render(
        request, "emergency/scan_log.html", {"card": card, "scans": scans, "by_day": by_day}
    )


# ── Emergency contacts ──────────────────────────────────────────────────────


@login_required
@require_http_methods(["GET", "POST"])
def contact_add(request):
    card = _get_card_for(request.user)
    if card.contacts.count() >= 5:
        messages.error(request, "You can keep up to five emergency contacts.")
        return redirect("card_dashboard")
    form = ContactForm(request.POST or None, initial={"order": card.contacts.count()})
    if request.method == "POST" and form.is_valid():
        contact = form.save(commit=False)
        contact.card = card
        contact.save()
        messages.success(request, f"Added {contact.name}.")
        return redirect("card_dashboard")
    return render(request, "emergency/contact_form.html", {"form": form, "card": card})


@login_required
@require_http_methods(["GET", "POST"])
def contact_edit(request, pk):
    card = _get_card_for(request.user)
    contact = get_object_or_404(EmergencyContact, pk=pk, card=card)
    form = ContactForm(request.POST or None, instance=contact)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Contact updated.")
        return redirect("card_dashboard")
    return render(request, "emergency/contact_form.html", {"form": form, "card": card})


@login_required
@require_POST
def contact_delete(request, pk):
    card = _get_card_for(request.user)
    contact = get_object_or_404(EmergencyContact, pk=pk, card=card)
    name = contact.name
    contact.delete()
    messages.success(request, f"Removed {name}.")
    return redirect("card_dashboard")


# ── QR / printable card ─────────────────────────────────────────────────────


@login_required
def print_card(request):
    """A print-optimised wallet card and a large QR for a phone lock screen."""
    card = _get_card_for(request.user)
    if not card.is_public:
        messages.info(request, "Turn on public sharing to generate a QR code that works.")
        return redirect("share_settings")

    url = public_url(request, card.public_path)
    qr = qrcode.QRCode(box_size=10, border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    data_uri = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")

    return render(
        request,
        "emergency/print_card.html",
        {
            "card": card,
            "contacts": _public_contacts(card),
            "card_url": url,
            "qr_data_uri": data_uri,
        },
    )


@login_required
def qr_png(request):
    """Raw PNG download, for pasting into a document or a phone widget."""
    card = _get_card_for(request.user)
    if not card.is_public:
        raise Http404("Card is not public.")
    qr = qrcode.QRCode(box_size=12, border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(public_url(request, card.public_path))
    qr.make(fit=True)
    buffer = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    response = HttpResponse(buffer.getvalue(), content_type="image/png")
    response["Content-Disposition"] = 'attachment; filename="safetag-qr.png"'
    return response


# ---------------------------------------------------------------------------
# Small public API, used by the hospital-side display and health checks
# ---------------------------------------------------------------------------


@require_GET
def healthz(request):
    """Liveness probe. No database query — a broken DB should fail here too."""
    from django.db import connection

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # pragma: no cover - covered by integration only
        logger.exception("healthz.database_unavailable")
        return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
    return JsonResponse({"status": "ok", "service": "safetag"})


@require_GET
def robots_txt(request):
    body = (
        "User-agent: *\n"
        "Disallow: /c/\n"
        f"Disallow: /{settings.ADMIN_URL}\n"
        "Disallow: /dashboard/\n"
        "Disallow: /card/\n"
        "Disallow: /scan-log/\n"
    )
    return HttpResponse(body, content_type="text/plain")


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


def signup(request):
    if request.user.is_authenticated:
        return redirect("card_dashboard")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        _get_card_for(user).__class__.objects.filter(user=user).update(
            date_of_birth=form.cleaned_data["date_of_birth"]
        )
        ConsentRecord.objects.create(
            user=user,
            notice_version=PRIVACY_NOTICE_VERSION,
            purpose="Emergency medical card: store and share my medical summary "
            "with responders and hospitals I enable",
            ip_region=(request.META.get("HTTP_CF_IPCOUNTRY") or "")[:64],
        )
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(
            request,
            "Account created. Fill in your medical details so the card is useful.",
        )
        return redirect("card_edit")
    return render(request, "registration/signup.html", {"form": form})


class CardLoginView(LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True


class CardLogoutView(LogoutView):
    next_page = "landing"


# ---------------------------------------------------------------------------
# Error handlers (django-ratelimit sends blocked requests to `rate_limited`)
# ---------------------------------------------------------------------------


def rate_limited(request, exception=None):
    return render(request, "errors/429.html", status=429)


def handler400(request, exception=None):
    return render(request, "errors/400.html", status=400)


def handler403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def handler404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def handler429(request, exception=None):
    return render(request, "errors/429.html", status=429)


def handler500(request):
    logger.exception("server.error.500")
    return render(request, "errors/500.html", status=500)
