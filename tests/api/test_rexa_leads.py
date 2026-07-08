"""Tests for the read-only external leads API (openoutreach/api/)."""
import pytest
from django.utils import timezone

from openoutreach.core.models import Campaign
from openoutreach.crm.models.deal import Deal, DealState
from tests.factories import DealFactory, LeadFactory

TOKEN = "test-rexa-token"


@pytest.fixture
def api_token(settings):
    settings.REXA_API_TOKEN = TOKEN
    return TOKEN


@pytest.fixture
def campaign(db):
    return Campaign.objects.create(name="Rexa test campaign")


def _auth(token=TOKEN):
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


@pytest.mark.django_db
def test_requires_token(client, api_token):
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/leads", **_auth("wrong")).status_code == 401


@pytest.mark.django_db
def test_fails_closed_when_token_unset(client, settings):
    settings.REXA_API_TOKEN = ""
    assert client.get("/api/leads", **_auth()).status_code == 503


@pytest.mark.django_db
def test_health_is_open(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.django_db
def test_lists_deals_joined_to_leads(client, api_token, campaign):
    lead = LeadFactory(
        public_identifier="alice-smith",
        api_email="alice@example.com",
        contact_info={"email": None, "emails": [], "phone_numbers": ["+123"]},
        country_code="us",
    )
    DealFactory(
        lead=lead,
        campaign=campaign,
        state=DealState.EMAILED,
        email_subject="Quick question",
        profile_summary={"name": "Alice Smith", "company": "Acme"},
    )

    resp = client.get("/api/leads", **_auth())
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    item = body["results"][0]
    assert item["state"] == DealState.EMAILED
    assert item["email_subject"] == "Quick question"
    assert item["profile_summary"] == {"name": "Alice Smith", "company": "Acme"}
    assert item["lead"]["public_identifier"] == "alice-smith"
    assert item["lead"]["email"] == "alice@example.com"  # api_email preferred
    assert item["lead"]["phone_numbers"] == ["+123"]
    assert item["lead"]["country_code"] == "us"


@pytest.mark.django_db
def test_state_filter_and_pagination(client, api_token, campaign):
    for i in range(3):
        DealFactory(
            lead=LeadFactory(public_identifier=f"q-{i}"),
            campaign=campaign,
            state=DealState.QUALIFIED,
        )
    DealFactory(
        lead=LeadFactory(public_identifier="emailed-1"),
        campaign=campaign,
        state=DealState.EMAILED,
    )

    qualified = client.get("/api/leads?state=Qualified", **_auth()).json()
    assert qualified["count"] == 3

    page = client.get("/api/leads?state=Qualified&limit=2&offset=0", **_auth()).json()
    assert page["count"] == 3
    assert len(page["results"]) == 2


@pytest.mark.django_db
def test_email_falls_back_to_contact_info(client, api_token, campaign):
    lead = LeadFactory(
        public_identifier="bob",
        api_email=None,
        contact_info={"email": "bob@work.com", "emails": [], "phone_numbers": []},
    )
    DealFactory(lead=lead, campaign=campaign)
    item = client.get("/api/leads", **_auth()).json()["results"][0]
    assert item["lead"]["email"] == "bob@work.com"
