"""Config-push endpoint for the external integration (e.g. the Rexa dialer).

Rexa owns the LinkedIn credentials and campaign definition on its own profile and
pushes them here; OpenOutreach persists them through its existing idempotent
onboarding write path (``core.onboarding.apply``), so there is a single source of
truth for how a Campaign / LinkedInProfile / SiteConfig row is created.

``POST /api/config`` is an upsert: it creates the Campaign, LinkedIn account, and
LLM config when missing, and updates the active account's credentials in place
when they change. ``GET /api/config`` reports readiness (which onboarding fields
are still missing) without ever echoing secrets.

Token-authed (same bearer as the read API) and CSRF-exempt — this is a
machine-to-machine surface, not a browser form.
"""
from __future__ import annotations

import json

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from openoutreach.core.onboarding import OnboardConfig, apply, missing_keys

from .auth import require_token

# Body keys we accept, mapped 1:1 onto OnboardConfig fields. Anything else is
# ignored so a caller sending extra keys never breaks the push.
_STR_FIELDS = (
    "linkedin_email",
    "linkedin_password",
    "campaign_name",
    "product_description",
    "campaign_objective",
    "booking_link",
    "seed_urls",
    "llm_api_key",
    "ai_model",
    "llm_api_base",
)
_BOOL_FIELDS = ("newsletter", "contribute_to_hub", "legal_acceptance")
_INT_FIELDS = ("connect_daily_limit", "follow_up_daily_limit")


def _readiness() -> dict:
    from openoutreach.core.models import Campaign, SiteConfig
    from openoutreach.linkedin.models import LinkedInProfile

    cfg = SiteConfig.load()
    return {
        "has_campaign": Campaign.objects.exists(),
        "has_active_account": LinkedInProfile.objects.filter(active=True).exists(),
        "llm_configured": bool(cfg.ai_model and cfg.llm_api_key),
        "missing": sorted(missing_keys()),
    }


def _build_config(body: dict) -> OnboardConfig:
    kwargs: dict = {}
    for key in _STR_FIELDS:
        if isinstance(body.get(key), str) and body[key] != "":
            kwargs[key] = body[key]
    for key in _BOOL_FIELDS:
        if isinstance(body.get(key), bool):
            kwargs[key] = body[key]
    for key in _INT_FIELDS:
        val = body.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            kwargs[key] = val
    # A default campaign name lets apply() create a Campaign to attach a brand-new
    # account to when the caller pushes creds without naming a campaign.
    if kwargs.get("linkedin_email") and not kwargs.get("campaign_name"):
        kwargs["campaign_name"] = "Rexa Campaign"
    return OnboardConfig(**kwargs)


def _upsert_account_credentials(email: str, password: str) -> None:
    """Update the active LinkedInProfile's credentials in place.

    ``apply()`` only *creates* an account when none is active; when one already
    exists we update its username/password here so a rotated credential from the
    Rexa profile actually takes effect.
    """
    from openoutreach.linkedin.models import LinkedInProfile

    profile = LinkedInProfile.objects.filter(active=True).first()
    if profile is None:
        return
    fields = []
    if email and profile.linkedin_username != email:
        profile.linkedin_username = email
        fields.append("linkedin_username")
    if password and profile.linkedin_password != password:
        profile.linkedin_password = password
        fields.append("linkedin_password")
    if fields:
        profile.save(update_fields=fields)


def _campaign_dict(camp) -> dict:
    return {
        "id": camp.pk,
        "name": camp.name,
        "product_docs": camp.product_docs,
        "campaign_objective": camp.campaign_objective,
        "booking_link": camp.booking_link,
    }


@csrf_exempt
@require_http_methods(["POST"])
@require_token
def outreach(request: HttpRequest) -> JsonResponse:
    """Queue LinkedIn profiles for outreach by seeding them as QUALIFIED leads.

    This does NOT send anything — it creates url-only Leads + QUALIFIED Deals so
    the OpenOutreach daemon will connect + run the AI DM conversation on its next
    run (subject to the account's connect_daily_limit). Sending only happens when
    the daemon runs with a limit > 0.

    Body: ``{"linkedin_urls": ["https://www.linkedin.com/in/...", ...]}``.
    """
    from openoutreach.core.models import Campaign
    from openoutreach.linkedin.setup.seeds import create_seed_leads, parse_seed_urls

    try:
        body = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"detail": "Invalid JSON body"}, status=400)
    urls = body.get("linkedin_urls") if isinstance(body, dict) else None
    if not isinstance(urls, list) or not urls:
        return JsonResponse({"detail": "linkedin_urls (non-empty list) required"}, status=400)

    camp = Campaign.objects.first()
    if camp is None:
        return JsonResponse({"detail": "No campaign configured"}, status=404)

    public_ids = parse_seed_urls("\n".join(str(u) for u in urls))
    queued = create_seed_leads(camp, public_ids)
    return JsonResponse({"requested": len(urls), "queued": queued, "note": "queued as QUALIFIED; no messages sent"})


@csrf_exempt
@require_http_methods(["GET", "PATCH"])
@require_token
def campaign(request: HttpRequest) -> JsonResponse:
    """GET → the current campaign brief; PATCH → edit product/objective/booking.

    Editing the brief changes what the LLM searches for on the next discovery run.
    """
    from openoutreach.core.models import Campaign

    camp = Campaign.objects.first()
    if camp is None:
        return JsonResponse({"detail": "No campaign configured"}, status=404)

    if request.method == "GET":
        return JsonResponse(_campaign_dict(camp))

    try:
        body = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"detail": "Invalid JSON body"}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"detail": "Body must be a JSON object"}, status=400)

    changed = False
    for field in ("name", "product_docs", "campaign_objective", "booking_link"):
        if isinstance(body.get(field), str):
            setattr(camp, field, body[field])
            changed = True
    if changed:
        camp.save()
    return JsonResponse(_campaign_dict(camp))


@csrf_exempt
@require_http_methods(["GET", "POST"])
@require_token
def config(request: HttpRequest) -> JsonResponse:
    """GET → readiness report; POST → upsert campaign/account/LLM config."""
    if request.method == "GET":
        return JsonResponse(_readiness())

    try:
        body = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"detail": "Invalid JSON body"}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"detail": "Body must be a JSON object"}, status=400)

    cfg = _build_config(body)
    apply(cfg)
    # apply() is create-if-missing for the account; push credential rotations too.
    if cfg.linkedin_email or cfg.linkedin_password:
        _upsert_account_credentials(cfg.linkedin_email, cfg.linkedin_password)

    return JsonResponse({"ok": True, **_readiness()})
