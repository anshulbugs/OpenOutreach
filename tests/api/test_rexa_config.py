"""Tests for the config-push endpoint (openoutreach/api/config_views.py)."""
import json

import pytest

from openoutreach.core.models import Campaign, SiteConfig
from openoutreach.linkedin.models import LinkedInProfile

TOKEN = "test-rexa-token"


@pytest.fixture
def api_token(settings):
    settings.REXA_API_TOKEN = TOKEN
    return TOKEN


@pytest.fixture
def campaign(db):
    from openoutreach.core.models import Campaign
    return Campaign.objects.create(name="Rexa test campaign")


def _auth(token=TOKEN):
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _post(client, payload):
    return client.post(
        "/api/config",
        data=json.dumps(payload),
        content_type="application/json",
        **_auth(),
    )


@pytest.mark.django_db
def test_config_requires_token(client, api_token):
    assert client.get("/api/config").status_code == 401
    assert client.post("/api/config", data="{}", content_type="application/json").status_code == 401


@pytest.mark.django_db
def test_get_reports_missing_when_empty(client, api_token):
    body = client.get("/api/config", **_auth()).json()
    assert body["has_campaign"] is False
    assert body["has_active_account"] is False
    assert body["llm_configured"] is False
    assert "linkedin_email" in body["missing"]


@pytest.mark.django_db
def test_post_creates_account_campaign_and_llm(client, api_token):
    resp = _post(client, {
        "linkedin_email": "sales@example.com",
        "linkedin_password": "secret-pw",
        "campaign_name": "Q3 Outbound",
        "ai_model": "openai_compatible:Qwen/Qwen3-VL-8B-Instruct-FP8",
        "llm_api_key": "local",
        "llm_api_base": "https://cortex.jobtalk.ai/v1",
        "legal_acceptance": True,
    })
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["has_campaign"] and body["has_active_account"] and body["llm_configured"]

    assert Campaign.objects.filter(name="Q3 Outbound").exists()
    profile = LinkedInProfile.objects.get(active=True)
    assert profile.linkedin_username == "sales@example.com"
    assert profile.linkedin_password == "secret-pw"
    assert profile.legal_accepted is True

    cfg = SiteConfig.load()
    assert cfg.ai_model == "openai_compatible:Qwen/Qwen3-VL-8B-Instruct-FP8"
    assert cfg.llm_api_base == "https://cortex.jobtalk.ai/v1"


@pytest.mark.django_db
def test_post_updates_rotated_credentials(client, api_token):
    _post(client, {"linkedin_email": "old@example.com", "linkedin_password": "old-pw"})
    assert LinkedInProfile.objects.get(active=True).linkedin_username == "old@example.com"

    _post(client, {"linkedin_email": "new@example.com", "linkedin_password": "new-pw"})
    profile = LinkedInProfile.objects.get(active=True)
    assert profile.linkedin_username == "new@example.com"
    assert profile.linkedin_password == "new-pw"
    # Still exactly one active account — rotation updates in place, no duplicate.
    assert LinkedInProfile.objects.filter(active=True).count() == 1


@pytest.mark.django_db
def test_post_never_echoes_password(client, api_token):
    resp = _post(client, {"linkedin_email": "x@example.com", "linkedin_password": "top-secret"})
    assert "top-secret" not in resp.content.decode()


@pytest.mark.django_db
def test_post_rejects_bad_json(client, api_token):
    resp = client.post("/api/config", data="not-json", content_type="application/json", **_auth())
    assert resp.status_code == 400


@pytest.mark.django_db
def test_campaign_get_and_patch(client, api_token, campaign):
    got = client.get("/api/campaign", **_auth()).json()
    assert got["id"] == campaign.pk

    resp = client.patch(
        "/api/campaign",
        data=json.dumps({"campaign_objective": "Find people seeking voice agents", "product_docs": "AI voice agents"}),
        content_type="application/json",
        **_auth(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["campaign_objective"] == "Find people seeking voice agents"
    assert body["product_docs"] == "AI voice agents"
    campaign.refresh_from_db()
    assert campaign.campaign_objective == "Find people seeking voice agents"


@pytest.mark.django_db
def test_campaign_requires_token(client, api_token):
    assert client.get("/api/campaign").status_code == 401


@pytest.mark.django_db
def test_outreach_queues_seeds_without_sending(client, api_token, campaign):
    from openoutreach.crm.models.deal import Deal, DealState

    assert client.post("/api/outreach", data=json.dumps({"linkedin_urls": ["x"]}),
                       content_type="application/json").status_code == 401

    resp = client.post(
        "/api/outreach",
        data=json.dumps({"linkedin_urls": [
            "https://www.linkedin.com/in/shobhit-pandey-52b508271/",
            "https://www.linkedin.com/in/ayush-pallav/",
        ]}),
        content_type="application/json",
        **_auth(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["requested"] == 2
    assert body["queued"] == 2
    # Seeded as QUALIFIED — queued for outreach, nothing sent.
    assert Deal.objects.filter(campaign=campaign, state=DealState.QUALIFIED).count() == 2


@pytest.mark.django_db
def test_outreach_requires_urls(client, api_token, campaign):
    resp = client.post("/api/outreach", data=json.dumps({}), content_type="application/json", **_auth())
    assert resp.status_code == 400


@pytest.mark.django_db
def test_lead_messages(client, api_token, campaign):
    from openoutreach.chat.models import ChatMessage
    from openoutreach.crm.models.deal import Deal, DealState
    from tests.factories import DealFactory, LeadFactory

    deal = DealFactory(lead=LeadFactory(public_identifier="conv-1"), campaign=campaign, state=DealState.CONNECTED)
    ChatMessage.objects.create(deal=deal, content="Hi there", is_outgoing=True, linkedin_urn="urn:1")
    ChatMessage.objects.create(deal=deal, content="Tell me more", is_outgoing=False, linkedin_urn="urn:2")

    assert client.get(f"/api/leads/{deal.pk}/messages").status_code == 401
    body = client.get(f"/api/leads/{deal.pk}/messages", **_auth()).json()
    assert body["deal_id"] == deal.pk
    assert [m["content"] for m in body["messages"]] == ["Hi there", "Tell me more"]
    assert body["messages"][0]["is_outgoing"] is True
    assert body["messages"][1]["is_outgoing"] is False
