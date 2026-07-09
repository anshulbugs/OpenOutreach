"""Read-only JSON API over the OpenOutreach CRM.

This is the arm's-length integration surface for external consumers such as the
Rexa dialer: OpenOutreach owns this endpoint (GPLv3) and consumers call it over
HTTP with a bearer token — they never import OpenOutreach code, so the two
codebases stay independent works.

Every response is derived from a ``Deal`` (the per-lead outreach record) joined
to its ``Lead`` (identity + resolved contact). Read-only: no mutation, and no
data beyond what the operator already holds in their own CRM.
"""
from __future__ import annotations

from datetime import datetime

from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

from openoutreach.crm.models.deal import Deal

from .auth import require_token

_MAX_LIMIT = 1000
_DEFAULT_LIMIT = 200


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _lead_email(lead) -> str | None:
    """Best resolved email: the enrichment-API result first, else the LinkedIn
    contact-info overlay (single ``email`` or first of ``emails``)."""
    if lead.api_email:
        return lead.api_email
    ci = lead.contact_info if isinstance(lead.contact_info, dict) else {}
    if ci.get("email"):
        return ci["email"]
    emails = ci.get("emails") or []
    return emails[0] if emails else None


def _phone_numbers(lead) -> list:
    ci = lead.contact_info if isinstance(lead.contact_info, dict) else {}
    return ci.get("phone_numbers") or []


def _serialize(deal: Deal) -> dict:
    lead = deal.lead
    return {
        "id": deal.pk,
        "state": deal.state,
        "outcome": deal.outcome or None,
        "reason": deal.reason or None,
        "campaign_id": deal.campaign_id,
        "email_subject": deal.email_subject or None,
        "email_sent_at": _iso(deal.email_sent_at),
        "profile_summary": deal.profile_summary,
        "chat_summary": deal.chat_summary,
        "created_at": _iso(deal.creation_date),
        "updated_at": _iso(deal.update_date),
        "lead": {
            "id": lead.pk,
            "public_identifier": lead.public_identifier,
            "linkedin_url": lead.linkedin_url,
            "urn": lead.urn,
            "country_code": lead.country_code or None,
            "email": _lead_email(lead),
            "phone_numbers": _phone_numbers(lead),
            "api_email": lead.api_email,
            "disqualified": lead.disqualified,
        },
    }


def _int_param(request: HttpRequest, name: str, default: int, *, minimum: int, maximum: int | None) -> int:
    raw = request.GET.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    value = max(value, minimum)
    if maximum is not None:
        value = min(value, maximum)
    return value


@require_GET
@require_token
def leads(request: HttpRequest) -> JsonResponse:
    """List outreach deals (each joined to its lead), newest-updated first.

    Query params (all optional):
      - ``state``: filter by Deal state (e.g. ``Qualified``, ``Emailed``).
      - ``campaign_id``: filter by campaign.
      - ``updated_since``: ISO-8601; only deals updated strictly after this.
      - ``limit`` (default 200, max 1000) / ``offset`` for pagination.

    :returns: ``{count, limit, offset, results: [...]}`` where ``count`` is the
        total matching the filters (before pagination).
    """
    qs = Deal.objects.select_related("lead", "campaign").order_by("-update_date")

    state = request.GET.get("state")
    if state:
        qs = qs.filter(state=state)

    campaign_id = request.GET.get("campaign_id")
    if campaign_id:
        qs = qs.filter(campaign_id=campaign_id)

    updated_since = request.GET.get("updated_since")
    if updated_since:
        qs = qs.filter(update_date__gt=updated_since)

    limit = _int_param(request, "limit", _DEFAULT_LIMIT, minimum=1, maximum=_MAX_LIMIT)
    offset = _int_param(request, "offset", 0, minimum=0, maximum=None)

    total = qs.count()
    results = [_serialize(deal) for deal in qs[offset:offset + limit]]
    return JsonResponse({"count": total, "limit": limit, "offset": offset, "results": results})


@require_GET
@require_token
def lead_messages(request: HttpRequest, deal_id: int) -> JsonResponse:
    """The LinkedIn DM conversation for one deal, oldest first.

    :returns: ``{deal_id, messages: [{content, is_outgoing, created_at}, ...]}``.
    """
    from openoutreach.chat.models import ChatMessage

    msgs = ChatMessage.objects.filter(deal_id=deal_id).order_by("creation_date")
    return JsonResponse({
        "deal_id": deal_id,
        "messages": [
            {"content": m.content, "is_outgoing": m.is_outgoing, "created_at": _iso(m.creation_date)}
            for m in msgs
        ],
    })


@require_GET
def health(request: HttpRequest) -> JsonResponse:
    """Unauthenticated liveness probe for Render health checks."""
    return JsonResponse({"status": "ok"})
