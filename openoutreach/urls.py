# openoutreach/urls.py
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    # Read-only JSON API for external consumers (e.g. Rexa dialer). Token-auth;
    # see openoutreach/api/.
    path("api/", include("openoutreach.api.urls")),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
