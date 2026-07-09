"""URL routes for the read-only external API (mounted under ``/api/`` by the
root urlconf)."""
from django.urls import path

from . import config_views, views

urlpatterns = [
    path("health", views.health, name="rexa-api-health"),
    path("leads", views.leads, name="rexa-api-leads"),
    path("leads/<int:deal_id>/messages", views.lead_messages, name="rexa-api-lead-messages"),
    path("config", config_views.config, name="rexa-api-config"),
    path("campaign", config_views.campaign, name="rexa-api-campaign"),
    path("outreach", config_views.outreach, name="rexa-api-outreach"),
]
