"""URL routing for SafeTag."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("", include("emergency.urls")),
]

handler400 = "emergency.views.handler400"
handler403 = "emergency.views.handler403"
handler404 = "emergency.views.handler404"
handler429 = "emergency.views.handler429"
handler500 = "emergency.views.handler500"
