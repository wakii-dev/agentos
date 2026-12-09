"""#2823 T-5c — source (c) of ocr-core-quality R-5: the ticket's codes reach op ``extract``.

A ``code`` read on an image is verified when two of (a) the whole-image read, (b) the tile
re-read, (c) ``params.code_candidates`` agree. (c) had no way in: ``document_image_extract``
1.1.0 declared no such input, and ``specs/interpreter._substitute_scalar_params`` turned a
bound list into ``str(list)``. Now:

* the interpreter keeps a whole ``${name}`` of an ``array`` user-param a list, and leaves an
  absent optional param out of the call (unit cases: test_interpreter_param_substitution);
* library ``document_image_extract@1.2.0`` declares the OPTIONAL input ``code_candidates``
  bound to op ``read_image_fields`` (1.0.0 / 1.1.0 unchanged; a usage that binds none ⇒ the
  op never receives the key, as on 1.1.0);
* W2 INC-03.1 2.18.0 / INC-03.2 2.17.0 bind the ticket's order codes to s02d / s02d2 / s02d4.

The real path below is the one of test_ams_2323: library entry → ``bind_usage`` → step
``inputs`` resolved by ``executor._resolve_value`` → ``Interpreter.run_skill_spec`` → the
registered ``extract`` op. Only the model, the object store and the tier config are doubles.
All codes are synthetic.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services.tests._w2_inc031_doubles import C0300, C0305, image_model, ocr_text
from services.tests.test_ams_2158_inc03_unviewable_order_code import W2, W2_OVERLAY, WORKFLOWS
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps
from services.tests.test_ams_2323_cross_text_wiring import _entry, _png

BIND = "${s00b_ticket_facts.rows_derived.0.run_codes}"
IMAGE_STEPS = ("s02d_image_fields", "s02d2_code_reread", "s02d4_detail_reread")
REF = "minio://agentos/tenants/long_chau/mcp/jira-files/TADS-MOCK-2823/ck-ma-don-2823.png"
FILE = "ck-ma-don-2823.png"
#: a transfer printing the ticket's code; the tile re-read loses its last digit (one model
#: read twice, OQ-1) — only source (c) can verify the whole-image read
IMAGES = {FILE: {"screen": "transfer", "order_code": C0305, "amount": "184.000 đ",
                 "paid_at": "10:05 06/11/2026", "transaction_ref": "EW-MOCK-0305-1",
                 "tiles": {"order_code": C0305[:-1]}}}
ITEM = {"file": FILE, "text": ocr_text(IMAGES, FILE), "ref": REF, "mime": "image/png"}


def _vars(codes: list[str]) -> dict:
    return {"img": ITEM, "s00b_ticket_facts": {"rows_derived": [{"run_codes": codes}]}}


def _unbound(step: dict) -> dict:
    return {**step, "inputs": {k: v for k, v in step["inputs"].items() if k != "code_candidates"}}


# ── library: 1.2.0 adds the optional input, 1.0.0 / 1.1.0 untouched ─────────────


def test_1_2_0_declares_an_optional_array_input_bound_to_the_extract_op():
    old, new = _entry("1.1.0"), _entry("1.2.0")
    decl = {i["name"]: i for i in new["spec"]["inputs"]}
    assert {k: decl["code_candidates"][k] for k in ("type", "source", "required")} == {
        "type": "array", "source": "user", "required": False}
    assert {n: (d["source"], d["type"]) for n, d in decl.items() if n != "code_candidates"} \
        == {i["name"]: (i["source"], i["type"]) for i in old["spec"]["inputs"]}
    op_old, op_new = old["spec"]["operations"][0], new["spec"]["operations"][0]
    assert op_new["params"] == {**op_old["params"], "code_candidates": "${code_candidates}"}
    assert (op_new["id"], op_new["kind"], op_new["input_ref"]) == (
        op_old["id"], op_old["kind"], op_old["input_ref"])
    assert "code_candidates" not in json.dumps(old["spec"])  # published, immutable


def test_the_1_2_0_contract_case_passes():
    from services.runtime.skills.contract_trial_cases import case_for, case_trial
    from services.runtime.skills.versioning import gate_signature

    entry = _entry("1.2.0")
    assert case_trial(entry, case_for(entry)) == gate_signature(entry["spec"])


# ── pack: s02d / s02d2 / s02d4 bind the ticket's codes, overlay == finished ─────


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_three_image_steps_pin_1_2_0_and_bind_the_ticket_codes(wf):
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.workforce_seed.data_flow import usage_problems

    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, wf)
        for sid in IMAGE_STEPS:
            step = steps[sid]
            assert step["skill_ref"] == {"skill_id": "document_image_extract",
                                         "version": "1.2.0"}, (path.name, sid)
            assert step["inputs"]["code_candidates"] == BIND, (path.name, sid)
            spec = bind_usage(_entry("1.2.0"), step["params"])
            assert usage_problems(spec, {"id": sid, **step}) == []
    finished, overlay = _wf_steps(W2, wf), _wf_steps(W2_OVERLAY, wf)
    for sid in IMAGE_STEPS:
        assert finished[sid]["inputs"] == overlay[sid]["inputs"]


def test_inc_11_1_keeps_1_1_0_without_code_candidates():
    step = _wf_steps(W2, "wf_ams_inc_11_1")["s02d_image_fields"]
    assert step["skill_ref"]["version"] == "1.1.0"
    assert "code_candidates" not in step["inputs"]


# ── the real path: bound list → interpreter → extract op ───────────────────────


class _Gateway:
    """The vision model: the whole image reads the ticket's code; a tile (a call asking only
    the code fields) loses its last digit."""
    calls: list[dict] = []

    def complete_with_tool(self, **kwargs):
        _Gateway.calls.append(kwargs)
        asked = kwargs["tools"][0]["input_schema"]["properties"]["data"]["properties"]
        tile = "doc_type" not in asked
        answer = {"doc_type": "transfer", "order_code": C0305[:-1] if tile else C0305,
                  "order_number": None, "amount": "184.000 đ", "paid_at": None,
                  "transaction_ref": None, "wallet": None}
        data = {k: v for k, v in answer.items() if k in asked}
        return SimpleNamespace(tool_input={
            "data": data, "evidence": {k: {"source_span": None} for k in data}})


@pytest.fixture
def seams(monkeypatch):
    """Model / object store / tier doubles; a spy on what the op receives as (c)."""
    from services.api import config_llm
    from services.runtime import object_refs
    from services.runtime.ai import llm_service
    from services.runtime.operations import extract

    monkeypatch.setattr(object_refs, "read_ref_bytes", lambda ref, **_kw: _png(1280, 900))
    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda tier: tier == "vision")
    monkeypatch.setattr(llm_service, "_resolve_tier_config", lambda feature, tier, tenant=None: (
        tier, {"provider": "openai_compat", "model": f"{tier}-double"}))
    monkeypatch.setattr(llm_service, "LLMService", _Gateway)
    _Gateway.calls = []
    seen: list = []
    real = extract.code_candidates

    def _spy(params):
        seen.append(params.get("code_candidates", "<absent>"))
        return real(params)

    monkeypatch.setattr(extract, "code_candidates", _spy)
    return seen


def _run(wf: str, codes: list[str], *, bind: bool = True) -> dict:
    from services.runtime.executor import _resolve_value
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    step = _wf_steps(W2_OVERLAY, wf)["s02d_image_fields"]
    step = step if bind else _unbound(step)
    spec = bind_usage(_entry("1.2.0"), step["params"])
    inputs = _resolve_value(step["inputs"], _vars(codes), fail_loud=True)
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, inputs, extra={"run_id": "run-2823", "step_id": "s02d_image_fields",
                             "tenant_id": "long_chau"}))
    return result.outputs["extraction"]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_image_code_equal_to_a_ticket_code_is_verified_by_source_c(seams, wf):
    out = _run(wf, [C0300, C0305])
    # a real list reached the op (every read of it), not "['…', '…']"
    assert seams and all(s == [C0300, C0305] for s in seams)
    assert out["data"]["order_code"] == C0305
    assert out["evidence"]["order_code"]["status"] == "verified"
    assert len(_Gateway.calls) == 1  # a code already known is never re-read on tiles


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_without_the_binding_the_same_read_stays_unverified(seams, wf):
    """Red when the pack binding is removed: the tile read disagrees, nothing else agrees."""
    out = _run(wf, [C0300, C0305], bind=False)
    # 1.2.0 with no binding: the op never receives the key
    assert seams and all(s == "<absent>" for s in seams)
    assert len(_Gateway.calls) == 1 + 3
    ev = out["evidence"]["order_code"]
    assert (ev["status"], ev["reason"], ev["offered_value"], ev["read_value"]) == (
        "unverified", "code_crosscheck", C0305, C0305[:-1])


def test_an_empty_ticket_code_list_verifies_nothing(seams):
    out = _run(WORKFLOWS[0], [])
    assert seams and all(s == [] for s in seams)
    assert out["evidence"]["order_code"]["status"] == "unverified"


# ── the golden doubles follow the step's own wiring ────────────────────────────


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_image_double_reads_code_candidates_from_the_step_wiring(wf):
    from services.runtime.skills.contract_trial import bind_usage

    step = {"id": "s02d_image_fields", **_wf_steps(W2, wf)["s02d_image_fields"]}
    spec = bind_usage(_entry("1.2.0"), step["params"])
    model = image_model(IMAGES)
    bound = model(_vars([C0305]), step, spec)["extraction"]["evidence"]["order_code"]
    unbound = model(_vars([C0305]), _unbound(step), spec)["extraction"]["evidence"]["order_code"]
    assert bound["status"] == "verified"
    assert (unbound["status"], unbound["reason"]) == ("unverified", "code_crosscheck")
