"""Bearer-token guard for the read-only external API.

The expected token comes from the ``REXA_API_TOKEN`` setting (env-injected on
Render). When it is unset the API **fails closed** — every request is rejected
with 503 — so a misconfigured deploy can never serve the CRM unauthenticated.

Consumers present the token either as ``Authorization: Bearer <token>`` or as an
``X-API-Key: <token>`` header. Comparison is constant-time.
"""
from __future__ import annotations

import hmac
from collections.abc import Callable
from functools import wraps

from django.conf import settings
from django.http import HttpRequest, JsonResponse


def _presented_token(request: HttpRequest) -> str | None:
    """Extract the caller's token from the Authorization or X-API-Key header."""
    auth = request.META.get("HTTP_AUTHORIZATION", "")
    if auth.startswith("Bearer "):
        token = auth[len("Bearer "):].strip()
        return token or None
    key = request.META.get("HTTP_X_API_KEY", "").strip()
    return key or None


def require_token(view: Callable) -> Callable:
    """Reject requests lacking a valid ``REXA_API_TOKEN`` bearer token.

    :returns: 503 when the server has no token configured (fail closed),
        401 when the presented token is missing or wrong, otherwise the view.
    """

    @wraps(view)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        expected = (getattr(settings, "REXA_API_TOKEN", "") or "").strip()
        if not expected:
            return JsonResponse(
                {"detail": "API disabled: REXA_API_TOKEN is not set on the server"},
                status=503,
            )
        presented = _presented_token(request)
        if not presented or not hmac.compare_digest(presented, expected):
            return JsonResponse({"detail": "Unauthorized"}, status=401)
        return view(request, *args, **kwargs)

    return _wrapped
