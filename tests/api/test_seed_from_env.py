"""Tests for the seed_from_env management command (env → onboarding.apply)."""
import pytest
from django.core.management import call_command

from openoutreach.core.models import SiteConfig


@pytest.mark.django_db
def test_seeds_llm_from_env(monkeypatch):
    monkeypatch.setenv("OO_LLM_MODEL", "openai_compatible:Qwen/Qwen3-VL-8B-Instruct-FP8")
    monkeypatch.setenv("OO_LLM_API_KEY", "local")
    monkeypatch.setenv("OO_LLM_API_BASE", "https://cortex.jobtalk.ai/v1")

    call_command("seed_from_env")

    cfg = SiteConfig.load()
    assert cfg.ai_model == "openai_compatible:Qwen/Qwen3-VL-8B-Instruct-FP8"
    assert cfg.llm_api_key == "local"
    assert cfg.llm_api_base == "https://cortex.jobtalk.ai/v1"


@pytest.mark.django_db
def test_noop_when_no_env(monkeypatch):
    for key in ("OO_LLM_MODEL", "OO_LLM_API_KEY", "OO_LLM_API_BASE"):
        monkeypatch.delenv(key, raising=False)
    call_command("seed_from_env")
    cfg = SiteConfig.load()
    assert cfg.ai_model == ""
