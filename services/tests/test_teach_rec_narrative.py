"""R-14 (spec ``teach-recorded-workflow-e2e``, D-12): the optional narrative on a run
summary — every number must be a number of the deterministic table (verifier), both guard
directions are fail-closed, and only a verified sentence is ever stored.

The model and the guard endpoint are replaced by in-process doubles (no network, no paid
API); the verifier, redaction and the ``run_summary`` hook are the real code on a real
migrated PostgreSQL (``pg_store``).

Red when removed:
* the verifier (``ungrounded_numbers``) → a sentence with a wrong count is ``verified``;
* the output guard → a blocked sentence is stored;
* the input guard → the model is called on input the guard refused;
* the tenant switch → the model is called for every run;
* the ``finalize`` hook → the summary of a finished run never gets a narrative.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import run_summary_narrative as rsn

SUMMARY = {"run_id": "run_n_1", "numbers": {
    "counts": {"matched": 88, "mismatched": 4, "only_left": 4, "only_right": 9},
    "rules": [{"rule_id": "BR-01", "label": "Bỏ dòng huỷ", "rows_before": 1500,
               "rows_after": 1494}]}}


@pytest.fixture()
def doubles(monkeypatch):
    calls: dict = {"model": 0, "text": "", "in": True, "out": True}

    def complete(prompt, *, tenant_id, run_id):
        calls["model"] += 1
        calls["prompt"] = prompt
        return calls["text"]

    monkeypatch.setattr(rsn, "_complete", complete)
    monkeypatch.setattr(rsn, "_guard_input", lambda *a, **k: calls["in"])
    monkeypatch.setattr(rsn, "_guard_output", lambda *a, **k: calls["out"])
    return calls


def test_every_number_must_be_in_the_table():
    numbers = SUMMARY["numbers"]
    assert rsn.ungrounded_numbers("Khớp 88, lệch 4, 1.500 → 1494 dòng.", numbers) == []
    assert rsn.ungrounded_numbers("Khớp 90 dòng", numbers) == ["90"]
    assert "84%" in rsn.ungrounded_numbers("tỉ lệ khớp 84%", numbers)
    assert rsn.ungrounded_numbers("khớp 88%", numbers) == ["88%"]   # no % in the table
    assert rsn.ungrounded_numbers("Quy tắc BR-01 bỏ dòng huỷ", numbers) == []


def test_a_grounded_sentence_is_verified(doubles):
    doubles["text"] = "Anh chị ơi, có 88 dòng khớp và 4 dòng lệch."
    status, text = rsn.compose(SUMMARY, workflow_name="Đối chiếu", tenant_id="fptshop")
    assert (status, text) == ("verified", doubles["text"])
    assert "88" in doubles["prompt"] and "Đối chiếu" in doubles["prompt"]


@pytest.mark.parametrize(("text", "guard_out"), [
    ("Có 89 dòng khớp.", True),            # a number the table does not have
    ("Có 88 dòng khớp.", False),           # the output guard refuses it
    ("Khách «NAME_7» có 88 dòng.", True),  # an unresolved redaction token
])
def test_anything_unverified_is_held_and_never_returned(doubles, text, guard_out):
    doubles["text"], doubles["out"] = text, guard_out
    assert rsn.compose(SUMMARY, workflow_name="x", tenant_id="fptshop") == ("held", None)


def test_input_guard_block_means_no_model_call(doubles):
    doubles["in"] = False
    assert rsn.compose(SUMMARY, workflow_name="x", tenant_id="fptshop") == ("none", None)
    assert doubles["model"] == 0


def test_a_model_or_redaction_fault_means_no_narrative(doubles, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(rsn, "_complete", boom)
    assert rsn.compose(SUMMARY, workflow_name="x", tenant_id="fptshop") == ("none", None)
    monkeypatch.setattr(rsn, "_redact", boom)
    assert rsn.compose(SUMMARY, workflow_name="x", tenant_id="fptshop") == ("none", None)


def test_an_empty_table_needs_no_narrative(doubles):
    empty = {"run_id": "r", "numbers": {"counts": {}}}
    assert rsn.compose(empty, workflow_name="x", tenant_id="fptshop") == ("none", None)
    assert doubles["model"] == 0


def test_the_model_call_is_capped_and_self_hosted_tiered(monkeypatch):
    seen: dict = {}

    class FakeLLM:
        def complete(self, **kw):
            seen.update(kw)
            return type("R", (), {"text": "ok"})()

    monkeypatch.setattr("services.runtime.ai.llm_service.LLMService", FakeLLM)
    assert rsn._complete("p", tenant_id="t", run_id="r") == "ok"
    assert seen["feature"] == "run.summary" and seen["model_tier"] == "light"
    assert seen["max_tokens"] == rsn.MAX_TOKENS and seen["timeout"] == rsn.TIMEOUT_SECONDS
    assert "response_format" not in seen


# ── the finalize hook (real store) ──────────────────────────────────────────

TENANT, OWNER, WF = "fptshop", "finance.lead", "wf_narr_t8"
RECONCILED = [{"k": "1", "_match": "match"}, {"k": "2", "_match": "match"},
              {"k": "3", "_match": "mismatch"}]


def _seed(store, run_id: str) -> str:
    now = store._now()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
                       "created_by, definition_json, created_at, updated_at) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
                    (WF, "Đối chiếu tồn kho", "ops", "published", TENANT, OWNER, OWNER,
                     store._json({"steps": [{"id": "rec_0", "type": "ai_generated"}]}),
                     now, now))
        store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
                       "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
                    (run_id, TENANT, WF, "succeeded", OWNER, store._json({}), now))
    sid = store.step_started(run_id, "rec_0", "ai_generated")
    store.step_finished(sid, "succeeded", outputs={"result": RECONCILED})
    return run_id


def _enable(store, on: bool) -> None:
    from services.runtime.tenant_config_store import set_value

    set_value(store, TENANT, rsn.TENANT_KEY, "true" if on else "false")


@pytest.mark.parametrize(("text", "status", "stored"), [
    ("Có 2 dòng khớp và 1 dòng lệch.", "verified", "Có 2 dòng khớp và 1 dòng lệch."),
    ("Có 3 dòng khớp.", "held", None),
])
def test_finalize_attaches_the_checked_narrative(pg_store, doubles, text, status, stored):
    from services.runtime import run_summary

    _enable(pg_store, True)
    doubles["text"] = text
    run_id = _seed(pg_store, f"run_narr_{status}")
    summary = run_summary.finalize(run_id, store=pg_store)
    assert summary["narrative_status"] == status and summary["narrative"] == stored
    assert run_summary.load(run_id, store=pg_store)["narrative"] == stored


def test_off_for_the_tenant_means_no_model_call(pg_store, doubles):
    from services.runtime import run_summary

    _enable(pg_store, False)
    run_id = _seed(pg_store, "run_narr_off")
    summary = run_summary.finalize(run_id, store=pg_store)
    assert summary["narrative_status"] == "none" and doubles["model"] == 0
