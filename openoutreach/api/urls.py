"""URL routes for the read-only external API (mounted under ``/api/`` by the
root urlconf)."""
from django.urls import path

from . import config_views, views

urlpatterns = [
    path("health", views.health, name="rexa-api-health"),
    path("leads", views.leads, name="rexa-api-leads"),
    path("config", config_views.config, name="rexa-api-config"),
]
