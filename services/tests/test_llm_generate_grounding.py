"""Identifier grounding of ``llm_generate`` output (#2570): ``ground_identifiers`` +
``ungrounded_fallback``.

* the rule (``operations/_llm_grounding.py``) on every sample set that was used to design
  it (own 28, reviewer 40 / 47 / 33 mutations, the 14 + 8 controls) — data in
  ``fixtures/llm_grounding_cases.json``, one expected outcome per case;
* the op wired to the gateway (fake ``LLMService.complete``): bad sentence → fallback + note
  + counter + log without ticket text; good sentence → verbatim; flag off → unchanged;
  trial/mock and LLM errors unchanged; ``${ref}`` of ``ungrounded_fallback`` substituted.

Accepted limits are NOT pinned here (a green test would pin a defect): digit groups of
2 (``0909 12 34 57``), rewrites to another form (``+84…``, ``250k``) — see the op spec.
"""

import asyncio
import json
import logging
from pathlib import Path

import pandas as pd
import pytest
from prometheus_client import REGISTRY

from services.runtime.operations import OperationError, llm_generate
from services.runtime.operations._llm_grounding import canon, find_ungrounded, prompt_leaves
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine

_CASES = json.loads((Path(__file__).parent / "fixtures" / "llm_grounding_cases.json")
                    .read_text(encoding="utf-8"))
ORDER = "58002613731795850222234"
BAD_SENTENCE = "Requester nhờ kiểm tra log đơn hàng (mã số 5800261373179585022234) tại Shop 58002."
GOOD_SENTENCE = f"Requester nhờ kiểm tra log đơn hàng (mã số {ORDER}) tại Shop 58002."
HEAD = "Phần tóm tắt tự động đã được bỏ; xem mô tả của phiếu."
CONTEXT = {"issue_key": "FADS-52089", "summary": "Kiểm tra log",
           "description": f"Nhờ kiểm tra log đơn hàng số {ORDER} tại shop 58002"}


# ── the rule on the design sample sets ───────────────────────────────────────


@pytest.mark.parametrize("case", _CASES, ids=lambda c: f"{c['set']}:{c['id']}")
def test_rule_on_sample_sets(case):
    got = "drop" if find_ungrounded(case["output"], case["leaves"]) else "keep"
    assert got == case["expect"]


def test_sample_sets_are_all_present():
    sets = {}
    for c in _CASES:
        sets[c["set"]] = sets.get(c["set"], 0) + 1
    assert sets == {"own28": 28, "review40": 38, "review47": 45, "s1_14": 14,
                    "ctrl8": 8, "mut33": 33}


def test_22_digits_is_not_a_substring_match_of_23():
    assert find_ungrounded(ORDER[:-1], [f"đơn {ORDER}"])
    assert not find_ungrounded(ORDER, [f"đơn {ORDER}"])


def test_same_digits_regrouped_is_one_identifier():
    # case 15 of the review: 0909 123 456 written 090 912 3456 — same digits, passes.
    assert not find_ungrounded("090 912 3456", ["SĐT 0909 123 456"])


def test_canon_is_one_for_both_sides():
    assert canon("Đơn\u00a05800\u200b2\u2013") == canon("Đơn 58002-")


def test_prompt_leaves_walk_dict_list_frame_series():
    bb = {"d": {"a": ["x1", {"b": 5}], "c": None}, "f": pd.DataFrame({"k": [11111, 22222]}),
          "s": pd.Series(["p", "q"])}
    leaves = prompt_leaves("fix ${d} ${f} ${s} ${missing?}", lambda p: bb.get(p))
    assert "x1" in leaves and "5" in leaves and "11111" in leaves and "q" in leaves
    assert leaves[0].startswith("fix")  # the fixed text, refs cut out


# ── the op wired to the gateway ──────────────────────────────────────────────


def _ctx(**extra) -> OpContext:
    return OpContext(expr=ExprEngine(), extra=dict(extra))


class _Resp:
    def __init__(self, text):
        self.text = text


def _gateway(monkeypatch, text):
    from services.api import config as cfg
    from services.runtime.ai import llm_service as svc_mod

    calls = []

    def _complete(self, **kwargs):
        calls.append(kwargs)
        return _Resp(text(kwargs) if callable(text) else text)

    monkeypatch.setattr(svc_mod.LLMService, "complete", _complete)
    monkeypatch.setattr(cfg.settings, "anthropic_api_key", "sk-test", raising=False)
    monkeypatch.setattr(cfg, "llm_mock_enabled", lambda override=None: False)
    return calls


def _params(**over):
    p = {"prompt": "${instruction}\n\nDỮ LIỆU:\n${context}", "feature": "narrative",
         "ground_identifiers": True, "ungrounded_fallback": HEAD + "${fallback_tail?}"}
    p.update(over)
    return p


def _run(params, ctx):
    return asyncio.run(llm_generate.execute(params, None, ctx))


def _board(**extra):
    return {"instruction": "Tóm tắt vấn đề.", "context": CONTEXT, **extra}


def _counter(kind="digits"):
    return REGISTRY.get_sample_value("agentos_llm_ungrounded_total",
                                     {"feature": "narrative", "kind": kind}) or 0.0


def test_bad_sentence_becomes_fallback_with_note_counter_and_clean_log(monkeypatch, caplog):
    _gateway(monkeypatch, BAD_SENTENCE)
    ctx = _ctx(_blackboard=_board(), run_id="run_x", _current_op_id="draft_text")
    before = _counter()
    with caplog.at_level(logging.WARNING):
        out = _run(_params(), ctx)
    assert out == HEAD
    assert _counter() == before + 1
    note = ctx.extra["warnings"][0]
    assert "digits" in note and ORDER not in note and "5800261373179585022234" not in note
    log = " ".join(r.getMessage() for r in caplog.records if "ungrounded" in r.getMessage())
    assert "run_id=run_x" in log and "op_id=draft_text" in log
    assert "58002613731795" not in log and "Requester" not in log


def test_good_sentence_passes_verbatim(monkeypatch):
    _gateway(monkeypatch, GOOD_SENTENCE)
    ctx = _ctx(_blackboard=_board())
    before = _counter()
    assert _run(_params(), ctx) == GOOD_SENTENCE
    assert _counter() == before and not ctx.extra.get("warnings")


def test_flag_off_is_byte_identical_to_before(monkeypatch):
    _gateway(monkeypatch, BAD_SENTENCE)
    ctx = _ctx(_blackboard=_board())
    p = _params()
    p.pop("ground_identifiers")
    assert _run(p, ctx) == BAD_SENTENCE and not ctx.extra.get("warnings")
    p["ground_identifiers"] = False
    assert _run(p, _ctx(_blackboard=_board())) == BAD_SENTENCE


def test_fallback_gets_the_tail_when_given_and_head_only_when_absent(monkeypatch):
    _gateway(monkeypatch, BAD_SENTENCE)
    tail = "\nKết quả kiểm tra: đúng ${không đệ quy}"
    out = _run(_params(), _ctx(_blackboard=_board(fallback_tail=tail)))
    assert out == HEAD + tail  # one pass, the value is not substituted again
    assert _run(_params(), _ctx(_blackboard=_board())) == HEAD


def test_required_ref_of_the_fallback_missing_fails_early_even_when_not_dropped(monkeypatch):
    _gateway(monkeypatch, GOOD_SENTENCE)
    p = _params(ungrounded_fallback=HEAD + "${fallback_tail}")
    with pytest.raises(OperationError):
        _run(p, _ctx(_blackboard=_board()))
    with pytest.raises(OperationError):  # also in a trial: surfaces before the mock branch
        _run(p, _ctx(_blackboard=_board(), trial=True))


def test_trial_is_mocked_and_not_grounded(monkeypatch):
    _gateway(monkeypatch, BAD_SENTENCE)
    out = _run(_params(), _ctx(_blackboard=_board(), trial=True))
    assert "MÔ PHỎNG" in out and out != HEAD


def test_real_llm_error_still_raises(monkeypatch):
    from services.runtime.ai import llm_service as svc_mod

    _gateway(monkeypatch, "x")

    def _boom(self, **kw):
        raise RuntimeError("endpoint down")

    monkeypatch.setattr(svc_mod.LLMService, "complete", _boom)
    with pytest.raises(OperationError):
        _run(_params(), _ctx(_blackboard=_board()))


@pytest.mark.parametrize("description", [
    f"Mã đơn:\n{ORDER}\nShop 58002",
    f"Đơn\u00a0{ORDER} Shop 58002",
    "Đơn 5800261373\u200b1795850222234 Shop 58002",
    f"Đơn *{ORDER}* Shop 58002",
])
def test_source_is_the_leaf_value_whatever_the_markup(monkeypatch, description):
    _gateway(monkeypatch, GOOD_SENTENCE)
    board = _board(context={**CONTEXT, "description": description})
    assert _run(_params(), _ctx(_blackboard=board)) == GOOD_SENTENCE


def test_value_restored_after_redaction_is_judged_against_the_unredacted_source(monkeypatch):
    """The model sees sentinels; the gateway restores them; the check compares the restored
    text with the blackboard (read before redaction)."""
    mst = "0312345678"
    _gateway(monkeypatch, lambda kw: "Công ty MST " + mst + " nhờ kiểm tra.")
    board = _board(context={"description": f"Công ty MST {mst} nhờ kiểm tra"})
    assert _run(_params(), _ctx(_blackboard=board, tenant_id="fptshop")) \
        == "Công ty MST " + mst + " nhờ kiểm tra."


def test_a_code_the_model_invented_is_dropped_and_counted_as_code(monkeypatch):
    _gateway(monkeypatch, "Liên quan FADS-52098.")
    before = _counter("code")
    assert _run(_params(), _ctx(_blackboard=_board())) == HEAD
    assert _counter("code") == before + 1
