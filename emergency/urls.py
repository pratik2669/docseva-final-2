"""URLs. Short public path on purpose: cards get printed, space is limited."""

from django.urls import path

from . import views

urlpatterns = [
    # Public
    path("", views.landing, name="landing"),
    path("how-it-works/", views.how_it_works, name="how_it_works"),
    path("privacy/", views.privacy_notice, name="privacy_notice"),
    path("c/<uuid:token>/", views.public_card, name="public_card"),
    # Hospital lookup: no login, because emergencies do not wait for one
    path("find/", views.hospital_lookup, name="hospital_lookup"),
    path("find/<uuid:token>/", views.lookup_open_card, name="lookup_open_card"),
    path("healthz/", views.healthz, name="healthz"),
    path("robots.txt", views.robots_txt, name="robots_txt"),
    # Auth
    path("signup/", views.signup, name="signup"),
    path("login/", views.CardLoginView.as_view(), name="login"),
    path("logout/", views.CardLogoutView.as_view(), name="logout"),
    # Owner
    path("dashboard/", views.card_dashboard, name="card_dashboard"),
    path("card/edit/", views.card_edit, name="card_edit"),
    path("card/share/", views.share_settings, name="share_settings"),
    path("card/share/toggle/", views.toggle_public, name="toggle_public"),
    path("card/share/rotate/", views.rotate_link, name="rotate_link"),
    path("card/print/", views.print_card, name="print_card"),
    path("card/qr.png", views.qr_png, name="qr_png"),
    path("scan-log/", views.scan_log, name="scan_log"),
    path("card/delete/", views.delete_card, name="delete_card"),
    path("account/delete/", views.delete_account, name="delete_account"),
    path("contacts/add/", views.contact_add, name="contact_add"),
    path("contacts/<int:pk>/edit/", views.contact_edit, name="contact_edit"),
    path("contacts/<int:pk>/delete/", views.contact_delete, name="contact_delete"),
]
