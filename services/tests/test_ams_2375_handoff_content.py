"""#2375 T-2 — the hand-off of a content-fingerprinted item (spec ams-ticket-content-version
R-4 / R-5).

* ``handoff_version.reuse_reason``: a ``sha256:`` version is compared for "different", never
  parsed as a moment — same ⇒ ``same_version``; different and the old chain ended ⇒ hand
  again; still running ⇒ ``live``. A moment version keeps the #2190 rule.
* ``handoff_rerun_limit``: at most N automatic hands of one item to one target per day
  (Asia/Ho_Chi_Minh); more ⇒ ``SpawnRefused`` code ``rerun_limit``. A parent run started by a
  person is not capped; a step without a fingerprint is not capped.

PG-only, on the ``test_dwf_handoff`` fixtures. Red when reverted: the fingerprint branch (a
different hash would be ``version_unparsed`` ⇒ reused), the cap (the 11th hand is made).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.activities import handoff_rerun_limit as cap
from services.runtime.activities.handoff_version import reuse_reason
from services.tests.test_dwf_handoff import (  # noqa: F401  (store = fixture)
    ACTOR, AFTER, BEFORE, TENANT, T_END, _audits, _finish, _handoff, _refused, _run, _wf, store,
)

H1, H2 = "sha256:" + "a" * 64, "sha256:" + "b" * 64
ITEM = "TADS-67352"


def _auto_run(store, wf: str, tmp_path) -> str:
    """A parent run the ticket poll started (not a person)."""
    return store.create_run(workflow_id=wf, workflow_version="",
                            inputs={"chain": TENANT, "_on_behalf_of": ACTOR},
                            workspace=str(tmp_path), initiator="ticket_poll")


def _hand(store, tmp_path, version: str, *, manual: bool = False, **kw) -> dict:
    parent = (_run if manual else _auto_run)(store, "wf_ho_a", tmp_path)
    return _handoff(store, parent, "wf_ho_b", item_key=ITEM, item_version=version, **kw)


@pytest.fixture
def wfs(store):
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    return store


def _counter(reason: str) -> float:
    from prometheus_client import REGISTRY

    return REGISTRY.get_sample_value("agentos_handoff_rerun_total", {"reason": reason}) or 0.0


# ── R-4: reuse_reason ────────────────────────────────────────────────────────────────────

def test_a_different_fingerprint_after_the_chain_ended_hands_again(wfs, tmp_path):
    first = _hand(wfs, tmp_path, H1)
    _finish(wfs, first["run_id"])
    before = _counter("content_changed")
    again = _hand(wfs, tmp_path, H2)
    assert again["run_id"] != first["run_id"] and again["reused"] is False
    assert reuse_reason(wfs, {"run_id": first["run_id"], "item_version": H1}, H2) is None
    assert _counter("content_changed") == before + 1
    assert _audits(wfs, "run.handoff")[-1]["supersedes_run_id"] == first["run_id"]


def test_the_same_fingerprint_is_reused(wfs, tmp_path):
    first = _hand(wfs, tmp_path, H1)
    _finish(wfs, first["run_id"])
    again = _hand(wfs, tmp_path, H1)
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "same_version"


def test_a_different_fingerprint_while_the_chain_runs_is_live(wfs, tmp_path):
    first = _hand(wfs, tmp_path, H1)                               # still running
    again = _hand(wfs, tmp_path, H2)
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "live"
    _wf(wfs, "wf_ho_c")
    _finish(wfs, first["run_id"])
    child = _run(wfs, "wf_ho_c", tmp_path, parent=first["run_id"])  # W1-04 of the chain
    assert _hand(wfs, tmp_path, H2)["reuse_reason"] == "live"
    _finish(wfs, child)
    assert _hand(wfs, tmp_path, H2)["run_id"] != first["run_id"]


def test_a_moment_version_keeps_the_old_rule(wfs, tmp_path):
    """Red when the fingerprint branch also catches moments (``not_newer`` would be lost)."""
    first = _hand(wfs, tmp_path, BEFORE)
    _finish(wfs, first["run_id"], at=T_END)
    assert _hand(wfs, tmp_path, "2026-11-17T09:45:00.000+0700")["reuse_reason"] == "not_newer"
    assert _hand(wfs, tmp_path, "not a moment")["reuse_reason"] == "version_unparsed"
    assert _hand(wfs, tmp_path, AFTER)["run_id"] != first["run_id"]


def test_a_reopen_after_a_fingerprint_hands_again_and_is_counted(wfs, tmp_path):
    first = _hand(wfs, tmp_path, H1)
    _finish(wfs, first["run_id"])                                  # 10:00 VN
    before = _counter("reopen")
    assert _hand(wfs, tmp_path, AFTER)["run_id"] != first["run_id"]  # Re-Open: updated 10:36
    assert _counter("reopen") == before + 1


def test_a_reopen_runs_once_and_the_scan_after_it_does_not_run_again(wfs, tmp_path):
    """AD-11 (one extra run after a Re-Open, found on the previous pass): the Re-Open version
    keeps the fingerprint (``<hash>@<updated>``), so once AMS moves the status on, the bare
    fingerprint is the SAME content as the Re-Open hand. Red when the op goes back to
    ``updated`` alone or ``reuse_reason`` compares the whole string."""
    first = _hand(wfs, tmp_path, H1)
    _finish(wfs, first["run_id"])                                          # 10:00 VN
    before = _counter("reopen")
    second = _hand(wfs, tmp_path, f"{H1}@{AFTER}")                          # Re-Open 10:36
    assert second["run_id"] != first["run_id"] and _counter("reopen") == before + 1
    _finish(wfs, second["run_id"], at="2026-11-17T04:00:00+00:00")         # 11:00 VN
    # still Re-Open, ``updated`` moved by the chain's own comment (10:50 < 11:00) ⇒ reused
    still = _hand(wfs, tmp_path, f"{H1}@2026-11-17T10:50:00.000+0700")
    assert still["run_id"] == second["run_id"] and still["reuse_reason"] == "not_newer"
    # the status moved on: same content ⇒ no second run
    moved = _hand(wfs, tmp_path, H1)
    assert moved["run_id"] == second["run_id"] and moved["reuse_reason"] == "same_version"
    # the content changed while in Re-Open ⇒ handed again
    assert _hand(wfs, tmp_path, f"{H2}@2026-11-17T10:50:00.000+0700")["run_id"] != \
        second["run_id"]


def test_a_reopen_while_the_chain_runs_is_live(wfs, tmp_path):
    first = _hand(wfs, tmp_path, H1)                                       # still running
    again = _hand(wfs, tmp_path, f"{H1}@{AFTER}")
    assert again["run_id"] == first["run_id"] and again["reuse_reason"] == "live"


# ── R-5: the daily cap ───────────────────────────────────────────────────────────────────

def _versions(n: int) -> list[str]:
    return [f"sha256:{i:064x}" for i in range(1, n + 1)]


def _hand_n(store, tmp_path, n: int, **kw) -> list[dict]:
    out = []
    for version in _versions(n):
        made = _hand(store, tmp_path, version, **kw)
        assert made["reused"] is False, made
        _finish(store, made["run_id"])
        out.append(made)
    return out


def test_the_eleventh_automatic_hand_of_the_day_is_refused(wfs, tmp_path):
    _hand_n(wfs, tmp_path, cap.DEFAULT_LIMIT)
    before = _counter("limit")
    from services.runtime.triggers.targets import SpawnRefused

    with pytest.raises(SpawnRefused) as exc:
        _hand(wfs, tmp_path, "sha256:" + "f" * 64)
    assert exc.value.code == "rerun_limit" and not exc.value.retryable
    assert str(exc.value) == "Ticket đã tự kiểm tra lại 10 lần hôm nay — cần AMS xử lý tay"
    assert _counter("limit") == before + 1
    # a run started by a person (chat / re-run button) is not capped
    assert _hand(wfs, tmp_path, "sha256:" + "f" * 64, manual=True)["reused"] is False


def test_the_count_starts_again_the_next_day(wfs, tmp_path):
    _hand_n(wfs, tmp_path, cap.DEFAULT_LIMIT)
    with wfs._conn() as conn:   # yesterday's hands (VN day)
        wfs._exec(conn, "UPDATE run_spawns SET claimed_at = %s WHERE item_key = %s",
                  (cap.day_start() - timedelta(minutes=1), ITEM))
    assert _hand(wfs, tmp_path, "sha256:" + "f" * 64)["reused"] is False


def test_the_step_limit_is_data(wfs, tmp_path):
    _hand_n(wfs, tmp_path, 2, rerun_limit_per_day=2)
    _refused(lambda: _hand(wfs, tmp_path, "sha256:" + "f" * 64, rerun_limit_per_day=2),
             "rerun_limit")
    _refused(lambda: _hand(wfs, tmp_path, "sha256:" + "f" * 64, rerun_limit_per_day=0),
             "HandoffInputInvalid")


def test_a_moment_version_is_never_capped(wfs, tmp_path):
    """Without a fingerprint (the W2 steps), no limit — the old behaviour."""
    for i in range(cap.DEFAULT_LIMIT + 1):
        made = _hand(wfs, tmp_path, f"2026-11-17T{11 + i:02d}:00:00.000+0700")
        assert made["reused"] is False, (i, made)
        _finish(wfs, made["run_id"], at=f"2026-11-17T{4 + i:02d}:30:00+00:00")  # :30 VN


def test_day_start_is_vietnam_midnight():
    start = cap.day_start(datetime(2026, 11, 20, 17, 30, tzinfo=timezone.utc))  # 00:30 VN 21st
    assert start.isoformat() == "2026-11-21T00:00:00+07:00"


def test_the_payload_and_the_compiled_step_carry_the_limit():
    from services.runtime.activities.handoff_compile import HandoffStepError, compile_handoff_step
    from services.runtime.triggers.workflows import handoff_payload

    step = {"id": "s07c", "type": "handoff",
            "inputs": {"target_workflow": "wf_b", "item_key": "K", "item_version": H1,
                       "rerun_limit_per_day": 3}}
    compiled = compile_handoff_step(step)
    assert compiled["inputs"]["rerun_limit_per_day"] == 3
    assert handoff_payload(compiled, compiled["inputs"], run_id="r")["rerun_limit_per_day"] == 3
    plain = {**step, "inputs": {k: v for k, v in step["inputs"].items()
                                if k != "rerun_limit_per_day"}}
    assert "rerun_limit_per_day" not in handoff_payload(plain, plain["inputs"], run_id="r")
    with pytest.raises(HandoffStepError):
        compile_handoff_step({**step, "inputs": {**step["inputs"], "rerun_limit_per_day": "3"}})


# ── the merge with #2379 / #2376 (AD-9) ──────────────────────────────────────────────────

def test_a_target_upgrade_rerun_is_not_capped(wfs, tmp_path):
    """The cap gates what the CONTENT re-hands (anti-loop); a re-run because the use case was
    published in a newer version (#2379) is one per publish and is not refused. Red when the
    cap runs before / regardless of the #2379 verdict."""
    from services.tests.test_dwf_handoff import RERUN, _publish

    _publish(wfs, "wf_ho_b", "2.9.0")
    made = _hand_n(wfs, tmp_path, cap.DEFAULT_LIMIT)                    # the day's 10 hands
    _publish(wfs, "wf_ho_b", "2.10.0")
    again = _hand(wfs, tmp_path, _versions(cap.DEFAULT_LIMIT)[-1], **RERUN)
    assert again["run_id"] != made[-1]["run_id"] and again["reuse_reason"] == "target_upgraded"
    _finish(wfs, again["run_id"])
    # a content change on the same day is still refused
    _refused(lambda: _hand(wfs, tmp_path, "sha256:" + "e" * 64, **RERUN), "rerun_limit")


def test_the_limit_is_one_of_the_handoff_options():
    """#2376: one list of per-step switches — the compile accepts it and the payload carries
    it without a second, hand-written path."""
    from services.runtime.activities.handoff_compile import _KEYS
    from services.runtime.triggers.handoff_options import OPTION_KEYS

    assert cap.LIMIT_PARAM in OPTION_KEYS and cap.LIMIT_PARAM in _KEYS
