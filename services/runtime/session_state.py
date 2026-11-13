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


def normalize_captured_session(payload: Any) -> dict:
    """The capture body (``POST /sessions/{id}/capture`` ``cookies``) as the dict the vault
    stores — or :class:`ValueError` naming why it cannot be stored (GitLab #1615).

    Every reader of a session blob (``session_vault.decode_session_blob`` → this module's
    :func:`extract_storage_state`, the TTL derivation, the liveness probe) understands a
    JSON OBJECT only. Accepted shapes:

    * a Playwright ``storage_state`` / session payload object (``{cookies, origins}``,
      optionally nested under ``storage_state`` or carrying ``jwt``/``sessionStorage``) —
      stored as-is once its list fields are proven to be lists;
    * a bare cookie list (Playwright ``context.cookies()``) — normalised to
      ``{"cookies": [...], "origins": []}``, which is exactly what it means;
    * either of the above serialised as a JSON string.

    Anything else (a number, ``null``, a non-JSON string, a list of non-objects, a
    ``cookies`` field that is not a list) used to be stored verbatim and then decoded to
    ``{}`` — the session read ``captured`` while every run start refused it with a 409 no
    user action could clear (silent-wrong at the boundary, rules §0 inv. 4). Refusing it
    here makes the capture itself fail loud instead.
    """
    import json

    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (json.JSONDecodeError, TypeError):
            raise ValueError("not JSON: expected a storage_state object or a cookie list") from None
    if isinstance(payload, list):
        payload = {"cookies": payload, "origins": []}
    if not isinstance(payload, dict):
        raise ValueError(f"expected a storage_state object or a cookie list, got "
                         f"{type(payload).__name__}")
    inner = payload.get("storage_state", payload)
    if not isinstance(inner, dict):
        raise ValueError("storage_state must be an object")
    for field in ("cookies", "origins"):
        value = inner.get(field)
        if value is None:
            continue
        if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
            raise ValueError(f"{field} must be a list of objects")
    return payload
