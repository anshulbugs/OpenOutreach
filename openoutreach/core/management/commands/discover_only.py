"""Discovery + qualification ONLY — never contacts anyone.

Runs the same search + Bayesian/LLM qualification pipeline the daemon uses
(``find_candidate``), building a pool of QUALIFIED leads (LinkedIn URL + details)
for an external consumer such as the Rexa dialer to read (``GET /api/leads``) and
enrich. It deliberately does NOT run the daemon's task loop, so it sends **no
connection requests, no emails, and no newsletter subscription** — the only
LinkedIn activity is searching and viewing profiles to qualify them.

    python manage.py discover_only --target 10

Requires an onboarded active LinkedIn profile + campaign + LLM (see onboarding /
seed_from_env). Opens a real browser and logs in with the stored credentials.
"""
import logging
import sys

from django.core.management import call_command
from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Discover + qualify LinkedIn leads only (NO outreach). --target N stops after N qualified."

    def add_arguments(self, parser):
        parser.add_argument("--target", type=int, default=10, help="Stop after this many qualified leads exist.")
        parser.add_argument("--max-iterations", type=int, default=60, help="Hard cap on pipeline iterations.")

    def handle(self, *args, **options):
        from openoutreach.core.logging import configure_logging

        configure_logging(level=logging.INFO)
        call_command("migrate", "--no-input")
        from openoutreach.core.management.setup_crm import setup_crm

        setup_crm()

        from openoutreach.core.models import SiteConfig
        from openoutreach.linkedin.browser.registry import get_first_active_profile, get_or_create_session

        if not SiteConfig.load().llm_api_key:
            self.stderr.write("LLM is not configured (SiteConfig.llm_api_key empty).")
            sys.exit(1)
        profile = get_first_active_profile()
        if profile is None:
            self.stderr.write("No active LinkedIn profile — onboard one first.")
            sys.exit(1)

        session = get_or_create_session(profile)  # opens browser + logs in
        if not session.campaigns:
            self.stderr.write("No campaign found for this profile.")
            sys.exit(1)
        campaign = next((c for c in session.campaigns if not c.is_freemium), None) or session.campaigns[0]
        session.campaign = campaign

        from openoutreach.core.daemon import CAMPAIGN_CONFIG, _build_qualifiers
        from openoutreach.crm.models.deal import Deal, DealState
        from openoutreach.linkedin.pipeline.pools import find_candidate

        qualifier = _build_qualifiers([campaign], CAMPAIGN_CONFIG, kit_model=None)[campaign.pk]

        def _pool() -> int:
            return Deal.objects.filter(campaign=campaign).exclude(state=DealState.FAILED).count()

        target = options["target"]
        start = _pool()
        logger.info("discover_only: starting — campaign '%s', target %d new qualified (pool=%d)", campaign, target, start)

        for i in range(options["max_iterations"]):
            candidate = find_candidate(session, qualifier)  # search + qualify; persists QUALIFIED; NO send
            pool = _pool()
            logger.info("discover_only: iteration %d — qualified pool = %d (+%d)", i + 1, pool, pool - start)
            if pool - start >= target:
                logger.info("discover_only: reached target of %d new qualified leads.", target)
                break
            if candidate is None:
                logger.info("discover_only: pipeline returned no candidate — stopping.")
                break

        logger.info("discover_only: done — %d qualified leads available via GET /api/leads. No outreach sent.", _pool())
