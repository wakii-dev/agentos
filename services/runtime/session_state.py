"""Shared session storage-state extraction for authenticated browser replay.

A captured login session blob (``session_vault.decode_session_blob``) carries the
Playwright ``storage_state`` — BOTH ``cookies`` AND ``origins`` (localStorage /
sessionStorage per origin) — plus extra keys (``jwt`` / ``sessionStorage``). Modern
portals authenticate via tokens in **localStorage** (an OIDC SPA like report.frt.vn
keeps no auth cookie at all), so injecting cookies ALONE leaves the replay
un-authenticated → it lands on the login page and the first post-login selector
fails ("Selector not found at step N").

This helper returns the exact ``{"cookies": [...], "origins": [...]}`` shape
``BrowserContext`` accepts at ``new_context(storage_state=...)`` so every replay
caller injects the FULL state, not just cookies. Centralised (DRY) because three
call sites previously each re-derived it (recording_start R-07, the test-run job,
the run-path browser_worker) — and two of them dropped ``origins``.
"""
from __future__ import annotations

from typing import Any


def extract_storage_state(payload: Any) -> dict:
    """Return ``{"cookies": list, "origins": list}`` from a decrypted session payload.

    ``capture()`` may store the Playwright state nested under a ``storage_state`` key
    OR flat at the top level — accept both. Always returns lists (a corrupted blob
    must never inject a non-list that makes Playwright raise). Empty lists when the
    payload carries neither — callers treat an all-empty result as "no session".
    """
    if not isinstance(payload, dict):
        return {"cookies": [], "origins": []}
    inner = payload.get("storage_state")
    src = inner if isinstance(inner, dict) else payload
    cookies = src.get("cookies") if isinstance(src, dict) else None
    origins = src.get("origins") if isinstance(src, dict) else None
    return {
        "cookies": cookies if isinstance(cookies, list) else [],
        "origins": origins if isinstance(origins, list) else [],
    }


def has_state(storage_state: dict | None) -> bool:
    """True when the extracted storage_state carries any cookies or origins."""
    if not isinstance(storage_state, dict):
        return False
    return bool(storage_state.get("cookies") or storage_state.get("origins"))
