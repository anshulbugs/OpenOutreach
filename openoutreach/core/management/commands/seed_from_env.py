"""Seed onboarding config from environment variables (idempotent).

Run once at container start (Render) to configure the LLM — and optionally the
LinkedIn account / campaign — without an interactive TTY. Reuses the same
``core.onboarding.apply`` write path as the wizard, so there is one source of
truth for record creation. Values already present are left untouched.

Recognised env vars (all optional; only non-empty ones are applied):

    OO_LLM_MODEL          → ai_model      (e.g. openai_compatible:Qwen/Qwen3-VL-8B-Instruct-FP8)
    OO_LLM_API_KEY        → llm_api_key
    OO_LLM_API_BASE       → llm_api_base  (e.g. https://cortex.jobtalk.ai/v1)
    OO_LINKEDIN_EMAIL     → linkedin_email
    OO_LINKEDIN_PASSWORD  → linkedin_password
    OO_CAMPAIGN_NAME      → campaign_name
    OO_CAMPAIGN_OBJECTIVE → campaign_objective
    OO_PRODUCT_DESC       → product_description
    OO_BOOKING_LINK       → booking_link
    OO_LEGAL_ACCEPTANCE   → legal_acceptance ("true"/"1"/"yes")
"""
import os

from django.core.management.base import BaseCommand

_STR_ENV = {
    "OO_LLM_MODEL": "ai_model",
    "OO_LLM_API_KEY": "llm_api_key",
    "OO_LLM_API_BASE": "llm_api_base",
    "OO_LINKEDIN_EMAIL": "linkedin_email",
    "OO_LINKEDIN_PASSWORD": "linkedin_password",
    "OO_CAMPAIGN_NAME": "campaign_name",
    "OO_CAMPAIGN_OBJECTIVE": "campaign_objective",
    "OO_PRODUCT_DESC": "product_description",
    "OO_BOOKING_LINK": "booking_link",
}
_BOOL_ENV = {"OO_LEGAL_ACCEPTANCE": "legal_acceptance"}


def _truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Command(BaseCommand):
    help = "Idempotently seed onboarding config (LLM / account / campaign) from OO_* env vars."

    def handle(self, *args, **options):
        from openoutreach.core.onboarding import OnboardConfig, apply

        kwargs: dict = {}
        for env_key, field in _STR_ENV.items():
            val = os.environ.get(env_key, "").strip()
            if val:
                kwargs[field] = val
        for env_key, field in _BOOL_ENV.items():
            val = os.environ.get(env_key)
            if val is not None:
                kwargs[field] = _truthy(val)

        if not kwargs:
            self.stdout.write("seed_from_env: no OO_* env vars set — nothing to do.")
            return

        apply(OnboardConfig(**kwargs))
        applied = ", ".join(sorted(kwargs)) or "(none)"
        self.stdout.write(f"seed_from_env: applied {applied}")
