"""Pure URL classifiers shared by the session probe and the replay engine.

Two *generic* (no per-portal host list) shapes, kept apart on purpose:

* :func:`is_login_redirect` — ANY auth-flow URL: an IdP login page OR a transient
  OIDC/OAuth/SAML callback. Reuses the ONE auth-URL definition used by the recording
  login-phase boundary (``smart_detection._is_auth_callback_url``). Means "not settled
  on an app page yet" — NOT "session dead".
* :func:`is_idp_login` — an obvious IdP *login prompt* path (``/Account/Login``,
  ``/auth/login``, ``/login``). This is the only URL shape that may contribute to a
  dead verdict, and only as a repeated observation inside the decision window.

Transient callbacks (``/signin-oidc``, ``/connect/token``, ``/callback``, ``/saml/acs``)
are deliberately excluded from :func:`is_idp_login`: the SSO cookie was accepted and the
app is still finishing its code exchange (report.frt.vn takes ~3 s). Treating them as
login prompts is exactly the 2026-07-21 false-``expired`` defect.

Split out of ``session_probe`` (MR394 Stage 13) so the settle state machine can classify
samples without importing the browser-driving module. ``session_probe`` re-exports both
names, so ``from .session_probe import is_login_redirect`` keeps working.
"""
from __future__ import annotations

import re

# Generic IdP login-prompt paths. No per-portal host list, no OIDC/SAML callbacks.
_IDP_LOGIN_RE = re.compile(
    r"/account/login|/auth/login|/login($|[?#/])",
    re.IGNORECASE,
)


def is_login_redirect(url: str | None) -> bool:
    """True when ``url`` is any auth-flow URL (login page OR OIDC/SAML callback) — the
    portal has NOT settled on a real app page yet."""
    from .smart_detection import _is_auth_callback_url

    return _is_auth_callback_url(url)


def is_idp_login(url: str | None) -> bool:
    """True when ``url`` looks like a genuine IdP login prompt. URL SHAPE ONLY — a
    single hit never proves death (a live SPA can paint a login shell for a few hundred
    milliseconds before its SSO redirect fires)."""
    if not url:
        return False
    return bool(_IDP_LOGIN_RE.search(url))


def is_auth_context(url: str | None) -> bool:
    """True when the URL is anywhere inside the auth flow (login prompt or callback).

    The DOM password signal counts as death evidence only in this context: a settled
    app page may legitimately carry a hidden password-change form, and demoting it to
    ``dead`` for that reason is a false kill.
    """
    return is_idp_login(url) or is_login_redirect(url)


__all__ = ["is_auth_context", "is_idp_login", "is_login_redirect"]
