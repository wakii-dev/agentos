"""Recording runtime-params → run-inputs derivation (BUG #2).

A browser-recording fetch op declares only ``{source:"recording", recording_id,
access_method}`` in its agent_spec; the recording's REQUIRED runtime params
(``{{runtime.from_Date}}`` / ``{{runtime.to_Date}}``) live ONLY in the recording's
``recorded_steps``. They were never promoted to the workflow's declared ``inputs``,
so RunNew rendered no field for them (the live ``wf_e5277286c1a2`` symptom).

These tests pin the fix in ``services.runtime.ai.spec_inputs``: a recording's
``{{runtime.<key>}}`` params are extracted, typed (date for date-like keys), and
promoted to declared run-inputs of a workflow definition whose steps carry a
recording fetch op.
"""
from __future__ import annotations

from services.runtime.ai.spec_inputs import (
    enrich_inputs_with_recording_params,
    extract_recording_param_keys,
    humanize_param_name,
    recording_fetch_ops,
    recording_param_inputs,
)


# ── Recording steps with {{runtime.*}} params (the from_Date/to_Date case) ──────

_REC_STEPS = [
    {"seq": 0, "action": "navigate", "url": "https://portal.example/report"},
    {"seq": 1, "action": "input", "value": "{{runtime.from_Date}}",
     "selectors": [{"strategy": "css", "value": "#start"}]},
    {"seq": 2, "action": "input", "value": "{{runtime.to_Date}}",
     "selectors": [{"strategy": "css", "value": "#end"}]},
    # A param re-used in a URL must NOT be double-counted.
    {"seq": 3, "action": "navigate", "url": "https://portal.example/x?d={{runtime.from_Date}}"},
    {"seq": 4, "action": "download"},
]


def _recording_fetch_definition(recording_id: str = "rec_demo123") -> dict:
    """A built WorkflowDefinition whose single step carries a browser-recording fetch
    op — the shape ``build_workflow_definition`` emits."""
    return {
        "id": "wf_test_rec",
        "steps": [
            {
                "id": "an_fetch",
                "type": "ai_generated",
                "config": {
                    "agent_spec": {
                        "agent_id": "an_fetch",
                        "operations": [
                            {"id": "op_0_fetch", "kind": "fetch", "params": {
                                "source": "recording",
                                "access_method": "browser_recording",
                                "recording_id": recording_id,
                            }},
                        ],
                    }
                },
            },
        ],
    }


# ── extract_recording_param_keys ───────────────────────────────────────────────

def test_extract_param_keys_first_seen_order_deduped():
    keys = extract_recording_param_keys(_REC_STEPS)
    assert keys == ["from_Date", "to_Date"]  # deterministic, deduped


def test_extract_param_keys_empty_when_no_runtime_placeholders():
    plain = [{"seq": 0, "action": "click", "value": "Submit"}]
    assert extract_recording_param_keys(plain) == []
    assert extract_recording_param_keys(None) == []


# ── recording_param_inputs typing + labelling ──────────────────────────────────

def test_param_inputs_date_typed_and_labelled():
    inputs = recording_param_inputs(["from_Date", "to_Date"])
    by_name = {i["name"]: i for i in inputs}
    assert by_name["from_Date"]["type"] == "date"
    assert by_name["to_Date"]["type"] == "date"
    # required + user-supplied + a readable description (the run form's label fallback)
    assert by_name["from_Date"]["required"] is True
    assert by_name["from_Date"]["source"] == "user"
    assert by_name["from_Date"]["description"] == "From Date"


def test_param_inputs_non_date_is_string():
    inputs = recording_param_inputs(["branch_code", "ngay_lap"])
    by_name = {i["name"]: i for i in inputs}
    assert by_name["branch_code"]["type"] == "string"
    # "ngay" is the VN date marker → date-typed (mirrors FE isDateParam)
    assert by_name["ngay_lap"]["type"] == "date"


def test_humanize_param_name():
    assert humanize_param_name("from_Date") == "From Date"
    assert humanize_param_name("fromDate") == "From Date"
    assert humanize_param_name("branch-code") == "Branch Code"
    assert humanize_param_name("") == ""


# ── recording_fetch_ops discovery ──────────────────────────────────────────────

def test_recording_fetch_ops_finds_browser_recording_op():
    ops = recording_fetch_ops(_recording_fetch_definition("rec_demo123"))
    assert len(ops) == 1
    assert ops[0]["recording_id"] == "rec_demo123"
    assert ops[0]["agent_id"] == "an_fetch"


def test_recording_fetch_ops_ignores_non_recording_fetch():
    defn = {
        "steps": [
            {"id": "u", "config": {"agent_spec": {"agent_id": "u", "operations": [
                {"id": "op_0_fetch", "kind": "fetch", "params": {"source": "upload"}},
            ]}}},
        ]
    }
    assert recording_fetch_ops(defn) == []


# ── enrich_inputs_with_recording_params — the BUG #2 derivation ─────────────────

def test_enrich_promotes_recording_params_to_run_inputs():
    """A recording with from_Date/to_Date params → the derived workflow inputs
    include them (the core acceptance criterion)."""
    defn = _recording_fetch_definition("rec_demo123")

    def _loader(recording_id, agent_id):
        assert recording_id == "rec_demo123"
        assert agent_id == "an_fetch"
        return _REC_STEPS

    enriched = enrich_inputs_with_recording_params(defn, [], _loader)
    names = [i["name"] for i in enriched]
    assert "from_Date" in names
    assert "to_Date" in names
    by_name = {i["name"]: i for i in enriched}
    assert by_name["from_Date"]["type"] == "date"
    assert by_name["to_Date"]["type"] == "date"


def test_enrich_does_not_duplicate_already_declared():
    defn = _recording_fetch_definition("rec_demo123")
    existing = [{"name": "from_Date", "type": "date", "required": True}]

    enriched = enrich_inputs_with_recording_params(defn, existing, lambda r, a: _REC_STEPS)
    names = [i["name"] for i in enriched]
    assert names.count("from_Date") == 1  # not double-declared
    assert "to_Date" in names


def test_enrich_fail_open_on_missing_recording():
    """A not-yet-taught / unloadable recording (loader → None) adds nothing — the
    form is never blocked; the replay still fail-closes on a real missing value."""
    defn = _recording_fetch_definition("rec_pending_an_fetch")
    enriched = enrich_inputs_with_recording_params(defn, [{"name": "x", "type": "string"}], lambda r, a: None)
    assert [i["name"] for i in enriched] == ["x"]


def test_enrich_fail_open_when_loader_raises():
    defn = _recording_fetch_definition("rec_demo123")

    def _boom(recording_id, agent_id):
        raise RuntimeError("db down")

    enriched = enrich_inputs_with_recording_params(defn, [], _boom)
    assert enriched == []  # never propagates the error


def test_enrich_noop_when_no_recording_ops():
    defn = {"steps": [{"id": "u", "config": {"agent_spec": {"agent_id": "u", "operations": [
        {"id": "op", "kind": "fetch", "params": {"source": "upload"}},
    ]}}}]}
    base = [{"name": "file_upload", "type": "file[]"}]
    assert enrich_inputs_with_recording_params(defn, base, lambda r, a: _REC_STEPS) == base
