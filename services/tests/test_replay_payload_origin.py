"""H9 + H1 server half (spec ``cowork-sheet-row-enrich``): a ``replay_web`` job's origin
is computed from the steps AFTER parameter substitution, every ``navigate`` must stay on
it (``origin_mismatch``), and a ``capture_page`` step needs a download folder exactly
like a ``download`` step. Plus ``step_noise`` treating ``capture_page`` as the terminal
artifact step.

Red when reverted:

* origin read from the recording text again → ``test_the_origin_is_the_row_link_*``
  (``${url}`` has no origin) and every ``origin_mismatch`` test;
* the parametric-navigate check dropped → ``test_a_parametric_navigate_to_another_host_*``
  and ``test_a_row_link_on_another_site_than_the_taught_page_*`` (the job would carry the
  taught origin while the browser opens another site);
* the check widened to fixed URLs / pre-marker steps → ``test_a_fixed_cross_origin_*`` and
  ``test_navigates_before_the_marker_are_ignored`` (taught SSO hops regress);
* ``capture_page`` dropped from ``ARTIFACT_ACTIONS`` → the ``capture_page`` download
  tests (no ``download_dir``; the host refuses the job) and the step_noise tests.
"""
from __future__ import annotations

import pytest

from services.runtime.devices import replay_payload
from services.runtime.devices.capabilities import CAPABILITY_FILE_WRITE, DEFAULT_CAPABILITIES
from services.runtime.devices.step_noise import suggest_noise
from services.tests._de_support import OWNER, TENANT, seed_device
from services.tests._teach_rec_device_support import (  # noqa: F401 — fixtures
    client, seed_recording, signer,
)

ROW_LINK = "https://www.example.test/posts/123"
READ_PAGE_STEPS = [
    {"seq": 0, "action": "navigate", "url": "${url}"},
    {"seq": 1, "action": "wait", "ms": 1000},
    {"seq": 2, "action": "capture_page", "filename": "page.html"},
]
WRITER = [*DEFAULT_CAPABILITIES, CAPABILITY_FILE_WRITE]
ROOT = "/Users/an/RAI Cowork/Tải về"


def _material(pg_store, recording_id: str, **params: str) -> dict:
    with pg_store._conn() as c:
        return replay_payload.replay_web_material(
            pg_store, c, tenant_id=TENANT, recording_id=recording_id, user_sub=OWNER,
            fixed_params=params or None)


def _refusal(pg_store, recording_id: str, **params: str) -> replay_payload.ReplayPayloadError:
    with pytest.raises(replay_payload.ReplayPayloadError) as excinfo:
        _material(pg_store, recording_id, **params)
    return excinfo.value


def _writer_with_folder(api, headers, pg_store) -> str:
    device = seed_device(pg_store, user_sub=OWNER, capabilities=WRITER)
    answer = api.put(f"/devices/{device}/grants", headers=headers[OWNER],
                     json={"grants": [{"root": ROOT, "mode": "read_write"}]})
    assert answer.status_code == 200, answer.text
    return device


# ── origin after substitution ────────────────────────────────────────────────

def test_the_origin_is_the_row_link_once_substituted(client, pg_store):
    seed_recording(pg_store, recording_id="rec_o_ext", target_url=None, config=[],
                   steps=[{"seq": 0, "action": "navigate", "url": "${url}"},
                          {"seq": 1, "action": "wait", "ms": 500}])

    material = _material(pg_store, "rec_o_ext", url="https://WWW.Example.test/posts/1")

    assert material["origin"] == "https://www.example.test"
    # The steps that travel are unchanged: the extension still resolves `${url}` itself.
    assert material["steps"][0]["url"] == "${url}"
    assert material["dynamic_params"] == {"url": "https://WWW.Example.test/posts/1"}


def test_a_runtime_placeholder_counts_after_substitution_too(client, pg_store):
    seed_recording(pg_store, recording_id="rec_o_rt", target_url=None, config=[],
                   steps=[{"seq": 0, "action": "navigate", "url": "{{runtime.url}}"}])

    material = _material(pg_store, "rec_o_rt", url="http://intranet.test:8080/x")

    assert material["origin"] == "http://intranet.test:8080"
    assert material["steps"][0]["url"] == "http://intranet.test:8080/x"


def test_navigates_on_one_site_with_different_paths_are_one_origin(client, pg_store):
    seed_recording(pg_store, recording_id="rec_o_same", config=[],
                   target_url="https://portal.example.test/report",
                   steps=[{"seq": 0, "action": "navigate",
                           "url": "https://portal.example.test/login"},
                          {"seq": 1, "action": "navigate",
                           "url": "https://PORTAL.example.test/report?p=2"}])

    assert _material(pg_store, "rec_o_same")["origin"] == "https://portal.example.test"


MARKER = {"seq": 2, "action": "__login_phase_end"}


def test_a_fixed_cross_origin_navigate_after_the_marker_is_allowed(client, pg_store):
    """A taught SSO hop: the recorded URLs are fixed, so nothing a row supplies decides
    them — the job keeps today's behaviour (the host checks the allowlist)."""
    seed_recording(pg_store, recording_id="rec_o_sso", target_url=None, config=[],
                   steps=[{"seq": 0, "action": "navigate", "url": "https://sso.example.test/"},
                          {"seq": 1, "action": "input", "value": "x",
                           "selectors": [{"strategy": "css", "value": "#u"}]},
                          MARKER,
                          {"seq": 3, "action": "navigate",
                           "url": "https://portal.example.test/report"},
                          {"seq": 4, "action": "navigate",
                           "url": "https://sso.example.test/refresh"},
                          {"seq": 5, "action": "navigate", "url": "about:blank"}])

    assert _material(pg_store, "rec_o_sso")["origin"] == "https://portal.example.test"


def test_a_parametric_navigate_to_another_host_is_an_origin_mismatch(client, pg_store):
    seed_recording(pg_store, recording_id="rec_o_par", target_url=None, config=[],
                   steps=[{"seq": 0, "action": "navigate",
                           "url": "https://portal.example.test/report"},
                          {"seq": 1, "action": "navigate", "url": "${url}"}])

    refusal = _refusal(pg_store, "rec_o_par", url="https://evil.example.test/x")

    assert refusal.reason == "origin_mismatch"
    assert refusal.detail == "https://evil.example.test"
    assert "Bước 1" in str(refusal)


def test_navigates_before_the_marker_are_ignored(client, pg_store):
    """The person's own sign-in is never replayed, so it neither names the origin nor
    can be a mismatch — even when its URL is a parameter."""
    seed_recording(pg_store, recording_id="rec_o_pre", target_url=None, config=[],
                   steps=[{"seq": 0, "action": "navigate", "url": "${login_url}"},
                          {"seq": 1, "action": "navigate", "url": "https://sso.example.test/"},
                          MARKER,
                          {"seq": 3, "action": "navigate", "url": "${url}"}])

    material = _material(pg_store, "rec_o_pre", login_url="https://idp.example.test/a",
                         url=ROW_LINK)

    assert material["origin"] == "https://www.example.test"


def test_a_row_link_on_another_site_than_the_taught_page_is_refused(client, pg_store):
    """The taught page names ``portal.example.test``; the spreadsheet row's link points
    elsewhere. Before H9 the job carried the TAUGHT origin, so the machine checked an
    allowlist entry for a site the browser never opened."""
    seed_recording(pg_store, recording_id="rec_o_row", config=[],
                   target_url="https://portal.example.test/report",
                   steps=[{"seq": 0, "action": "navigate", "url": "${url}"}])

    refusal = _refusal(pg_store, "rec_o_row", url="https://other.example.test/p/9")

    assert refusal.reason == "origin_mismatch"
    assert refusal.detail == "https://other.example.test"


@pytest.mark.parametrize("link", ["javascript:alert(1)", "file:///etc/passwd",
                                  "ftp://files.example.test/a"])
def test_a_row_link_that_is_not_a_web_page_is_recording_invalid(client, pg_store, link):
    seed_recording(pg_store, recording_id="rec_o_bad", config=[],
                   target_url="https://portal.example.test/report",
                   steps=[{"seq": 0, "action": "navigate", "url": "${url}"}])

    assert _refusal(pg_store, "rec_o_bad", url=link).reason == "recording_invalid"


def test_a_recording_that_names_no_site_is_still_recording_invalid(client, pg_store):
    seed_recording(pg_store, recording_id="rec_o_none", target_url=None, config=[],
                   steps=[{"seq": 0, "action": "click",
                           "selectors": [{"strategy": "css", "value": "#a"}]}])

    assert _refusal(pg_store, "rec_o_none").reason == "recording_invalid"


# ── capture_page needs a download folder, like download ──────────────────────

def test_a_capture_page_job_gets_the_granted_download_folder(client, pg_store):
    api, headers = client
    device = _writer_with_folder(api, headers, pg_store)
    seed_recording(pg_store, recording_id="rec_cap", target_url=None, config=[],
                   steps=READ_PAGE_STEPS)

    material = _material(pg_store, "rec_cap", url=ROW_LINK)

    assert material["download_dir"] == ROOT
    assert material["device_id"] == device
    assert material["origin"] == "https://www.example.test"


def test_a_capture_page_job_without_a_folder_fails_loud_by_name(client, pg_store):
    seed_device(pg_store, user_sub=OWNER)  # linked, nothing granted
    seed_recording(pg_store, recording_id="rec_cap_nogrant", target_url=None, config=[],
                   steps=READ_PAGE_STEPS)

    assert _refusal(pg_store, "rec_cap_nogrant",
                    url=ROW_LINK).reason == "download_grant_missing"


def test_a_capture_page_is_an_artifact_action():
    assert replay_payload.CAPTURE_PAGE_ACTION in replay_payload.ARTIFACT_ACTIONS
    assert replay_payload.DOWNLOAD_ACTION in replay_payload.ARTIFACT_ACTIONS


# ── step_noise: capture_page is the terminal artifact step ───────────────────

SEL_A = [{"strategy": "css", "value": "#a"}]
URL = "https://portal.example.test/report"


def test_steps_after_the_last_capture_page_are_hinted():
    steps = [{"seq": 1, "action": "navigate", "url": URL},
             {"seq": 2, "action": "capture_page"},
             {"seq": 3, "action": "click", "selectors": SEL_A, "url": URL}]
    assert suggest_noise(steps) == [{"seq": 3, "reason": "after_last_download"}]


def test_a_capture_page_between_typing_and_clearing_keeps_both():
    """The capture saves the page WITH the typed text, so the pair is not noise."""
    steps = [{"seq": 1, "action": "input", "selectors": SEL_A, "value": "abc"},
             {"seq": 2, "action": "capture_page"},
             {"seq": 3, "action": "input", "selectors": SEL_A, "value": ""}]
    assert [h for h in suggest_noise(steps) if h["reason"] == "typed_then_cleared"] == []
