"""The recording-derived success marker (probe evidence from the taught recording).

Anchored on the REAL CI failure of 2026-07-28: ``report_frt`` carried the catalog pattern
``signin-oidc|/home|dashboard`` while the authenticated landing page was
``https://report.frt.vn/report/ict/serviceRequestReport``. Every live session capped out
at the settle ceiling and the fail-closed gate refused every run. These tests pin both
halves of the fix: that the real recording yields a marker which matches the real page,
and that every widening rule refuses in the direction of "do not claim alive".
"""
from __future__ import annotations

import re

import pytest

from services.runtime.session_recording_policy import (
    post_login_url,
    success_hint_from_recording,
    widen_success_pattern,
)

# The shape measured in CI (rec_9246d67570a5, session_phase_end=10): IdP login, the OIDC
# callback, then the real page. Only the third is evidence of being logged in.
_REAL_STEPS = [
    {"seq": 0, "action": "navigate",
     "url": "https://identity.frt.vn/Account/Login?ReturnUrl=%2Fconnect%2Fauthorize"},
    {"seq": 9, "action": "navigate",
     "url": "https://report.frt.vn/signin-oidc/signin?code=abc&state=xyz"},
    {"seq": 10, "action": "navigate",
     "url": "https://report.frt.vn/report/ict/serviceRequestReport"},
]
_REAL_LANDING = "https://report.frt.vn/report/ict/serviceRequestReport"
_BROKEN_CATALOG_PATTERN = "signin-oidc|/home|dashboard"


def _matches(pattern: str | None, url: str) -> bool:
    """Mirror the probe's matcher: a search of the pattern against the settled URL."""
    return bool(pattern) and re.search(pattern, url) is not None


# ── the regression this module exists for ────────────────────────────────────

def test_broken_catalog_pattern_cannot_recognise_the_authenticated_page():
    """Pin the BUG, so a future 'simplification' that drops the hint fails loudly."""
    assert not _matches(_BROKEN_CATALOG_PATTERN, _REAL_LANDING)


def test_recording_hint_recognises_the_page_the_catalog_pattern_missed():
    hint = success_hint_from_recording(_REAL_STEPS, 10)
    assert hint is not None
    widened = widen_success_pattern(_BROKEN_CATALOG_PATTERN, hint)
    assert _matches(widened, _REAL_LANDING)


def test_widening_keeps_the_curated_pattern_working():
    """Additive, not a replacement: what matched before still matches."""
    widened = widen_success_pattern(_BROKEN_CATALOG_PATTERN, success_hint_from_recording(_REAL_STEPS, 10))
    assert _matches(widened, "https://report.frt.vn/home")
    assert _matches(widened, "https://report.frt.vn/x/dashboard")


def test_hint_does_not_match_the_login_page_or_the_callback():
    """The widened pattern must not turn an auth hop into proof of life."""
    widened = widen_success_pattern(_BROKEN_CATALOG_PATTERN, success_hint_from_recording(_REAL_STEPS, 10))
    hint = success_hint_from_recording(_REAL_STEPS, 10)
    assert not _matches(hint, "https://identity.frt.vn/Account/Login?ReturnUrl=%2Fconnect")
    assert not _matches(hint, "https://report.frt.vn/signin-oidc/signin?code=abc")
    assert widened  # the catalog half may still match the callback; the hint half never does


# ── boundary semantics (same predicate the replay engine uses) ───────────────

def test_boundary_picks_the_first_step_at_or_after_session_phase_end():
    assert post_login_url(_REAL_STEPS, 10) == _REAL_LANDING


def test_boundary_marker_step_is_skipped():
    steps = [
        {"seq": 4, "action": "__login_phase_end"},
        {"seq": 5, "action": "navigate", "url": "https://p.example.com/app/orders"},
    ]
    assert post_login_url(steps, 4) == "https://p.example.com/app/orders"


def test_steps_are_ordered_by_seq_not_list_position():
    steps = [
        {"seq": 7, "action": "navigate", "url": "https://p.example.com/app/second"},
        {"seq": 3, "action": "navigate", "url": "https://p.example.com/app/first"},
    ]
    assert post_login_url(steps, 3) == "https://p.example.com/app/first"


def test_url_is_read_from_params_when_the_step_nests_it():
    steps = [{"seq": 2, "action": "navigate", "params": {"url": "https://p.example.com/app/x"}}]
    assert post_login_url(steps, 2) == "https://p.example.com/app/x"


def test_json_encoded_steps_are_accepted():
    import json
    assert post_login_url(json.dumps(_REAL_STEPS), 10) == _REAL_LANDING


# ── every refusal path: the answer must be None, never a guess ───────────────

@pytest.mark.parametrize(
    "phase_end",
    [None, 0, -1, "", "not-a-number"],
    ids=["none", "zero", "negative", "blank", "garbage"],
)
def test_no_boundary_means_no_hint(phase_end):
    """An unset boundary means the recording was never split into login/work — nothing
    in it is evidence of being past a login."""
    assert success_hint_from_recording(_REAL_STEPS, phase_end) is None


def test_auth_shaped_boundary_is_refused():
    """The exact way this feature could recreate the bug it fixes: if the boundary sits on
    the OIDC callback, deriving from it would mint another marker that only matches while
    logged OUT. Refuse instead."""
    steps = [{"seq": 1, "action": "navigate",
              "url": "https://report.frt.vn/signin-oidc/signin?code=abc"}]
    assert success_hint_from_recording(steps, 1) is None


def test_root_path_is_refused_because_it_would_match_everything():
    steps = [{"seq": 1, "action": "navigate", "url": "https://p.example.com/"}]
    assert success_hint_from_recording(steps, 1) is None


def test_malformed_payloads_degrade_to_no_hint():
    for payload in (None, "not json", 42, [], [1, 2, 3], {"not": "a list"}):
        assert success_hint_from_recording(payload, 5) is None


def test_steps_without_seq_never_mint_a_hint():
    """Replay parity for the fallback: the replay engine reads ``step.get("seq", 0)``,
    so a recording whose steps carry no ``seq`` is ENTIRELY login-phase to the engine —
    it must be entirely login-phase here too, not repositioned by list index."""
    steps = [
        {"action": "navigate", "url": "https://idp.example.com/Account/Login"},
        {"action": "navigate", "url": "https://p.example.com/app/report"},
    ]
    assert success_hint_from_recording(steps, 1) is None


def test_non_web_boundary_url_is_refused():
    """``about:blank`` has path "blank" — an unanchored free-floating token, not a page."""
    steps = [{"seq": 1, "action": "navigate", "url": "about:blank"}]
    assert success_hint_from_recording(steps, 1) is None


def test_step_without_any_url_is_skipped():
    steps = [
        {"seq": 5, "action": "click", "selector": "#go"},
        {"seq": 6, "action": "navigate", "url": "https://p.example.com/app/report"},
    ]
    assert post_login_url(steps, 5) == "https://p.example.com/app/report"


# ── the derived marker is a literal, never a pattern fragment ────────────────

def test_hint_matches_only_whole_path_segments():
    """The probe's matcher is a bare ``re.search`` over the settled URL. Unanchored,
    ``/app`` would also match ``/apple`` and ``/app-session-expired`` — pages a portal
    can serve to the logged-OUT — turning the hint into a false proof of life."""
    steps = [{"seq": 1, "action": "navigate", "url": "https://p.example.com/app"}]
    hint = success_hint_from_recording(steps, 1)
    assert _matches(hint, "https://p.example.com/app")
    assert _matches(hint, "https://p.example.com/app?tab=1")
    assert _matches(hint, "https://p.example.com/app/orders")
    assert not _matches(hint, "https://p.example.com/apple")
    assert not _matches(hint, "https://p.example.com/app-session-expired")
    # And the real-shaped case: a public "…Viewer" sibling must not ride along.
    real = success_hint_from_recording(_REAL_STEPS, 10)
    assert not _matches(real, _REAL_LANDING + "Viewer")


def test_hint_is_regex_escaped_so_it_matches_only_its_own_page():
    steps = [{"seq": 1, "action": "navigate", "url": "https://p.example.com/a.b/c+d"}]
    hint = success_hint_from_recording(steps, 1)
    assert _matches(hint, "https://p.example.com/a.b/c+d")
    # Unescaped, '.' and '+' would match these too.
    assert not _matches(hint, "https://p.example.com/aXb/c+d")
    assert not _matches(hint, "https://p.example.com/a.b/cd")


def test_trailing_slash_does_not_create_a_second_marker():
    steps = [{"seq": 1, "action": "navigate", "url": "https://p.example.com/app/orders/"}]
    hint = success_hint_from_recording(steps, 1)
    assert _matches(hint, "https://p.example.com/app/orders")


# ── widen_success_pattern contract ───────────────────────────────────────────

def test_widen_is_identity_without_a_hint():
    assert widen_success_pattern("dashboard", None) == "dashboard"
    assert widen_success_pattern(None, None) is None


def test_widen_uses_the_hint_alone_when_the_catalog_has_nothing():
    assert widen_success_pattern(None, "/app") == "/app"
    assert widen_success_pattern("   ", "/app") == "/app"


def test_widen_is_idempotent():
    once = widen_success_pattern("dashboard", "/app")
    assert widen_success_pattern(once, "/app") == once
