"""Factory Stage 3 H7 — WF-HR-05 is routed to the KB surface, not to a workflow.

B's decision (OQ-WLhr-2): "reset mật khẩu mail / Authen" is IT self-service; the only part
AgentOS serves is the guidance, answered on the existing ``kb_chat`` surface (guard in/out,
citations). The pack therefore declares NO label for it, and the gateway's T0 decision
(``intent.router.decide`` — the real rule, pure) must hand those turns to the KB cascade
(``kb:default``), while the H7 workflows stay separable from every other finished worker.

The embedding is a deterministic bag-of-folded-words double (no model): it measures the
corpus the PACKS author, which is what this pack controls. The real-embedding check is
the intent golden on kind.
"""
from __future__ import annotations

import json
import math
from collections import Counter

import pytest

from services.runtime.intent import router
from services.runtime.intent.config import IntentSettings
from services.runtime.intent.labels import FALLBACK_LABEL, kind_of
from services.runtime.intent.slot_values import fold
from services.runtime.workforce_seed import pack_v2
from services.tests._golden_fake_engine import PACKS

PACK_FILE = "hr-h7-employee-support.json"
OWN = ("workflow:wf_hr_10", "workflow:wf_hr_11")

#: Synthetic HR-05 turns (sheet Bước HR-05 TT1: "Yêu cầu reset mật khẩu mail / Authen").
HR_05_TURNS = (
    "Reset mật khẩu email công ty giúp em, em quên pass",
    "reset pass mail cho user mới bị khoá tài khoản",
    "Email của em bị khoá vì nhập sai mật khẩu nhiều lần, mở lại giúp em",
    "Đổi điện thoại mới nên không nhận được mã Authenticator, reset authen giúp anh",
    "Cài lại MFA cho tài khoản Outlook của shop trưởng",
)


def _vec(text: str) -> Counter:
    return Counter(fold(text).split())


def _cos(a: Counter, b: Counter) -> float:
    dot = sum(a[k] * b[k] for k in a)
    na, nb = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def _corpus() -> dict[str, list[Counter]]:
    """``workflow:<id>`` → its authored examples, over EVERY finished worker pack."""
    out: dict[str, list[Counter]] = {}
    for path in sorted(PACKS.glob("*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        if "workflows" not in pack or str(pack.get("pack_id", "")).startswith("library-"):
            continue
        for wf in pack_v2.pack_workflows(pack):
            examples = pack_v2.intent_examples(wf)
            if examples:
                out[f"workflow:{wf['id']}"] = [_vec(t) for t in examples]
    return out


def _decide(text: str, corpus: dict[str, list[Counter]]) -> router.RouterDecision:
    q = _vec(text)
    top = sorted((router.Candidate(label, max(_cos(q, e) for e in ex))
                  for label, ex in corpus.items()), key=lambda c: (-c.sim, c.label))
    return router.decide(tuple(top[:5]), IntentSettings(), question=text)


def test_the_pack_declares_no_label_for_hr_05():
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    assert pack["intent_labels"] == list(OWN)
    pack_v2.check_intent_labels(pack, [w["id"] for w in pack["workflows"]])
    # a kb: label can never be declared by a pack — the KB cascade owns those turns
    with pytest.raises(pack_v2.PackShapeError):
        pack_v2.check_intent_labels({"intent_labels": ["kb:default"]}, ["wf_hr_10"])


@pytest.mark.parametrize("text", HR_05_TURNS)
def test_a_reset_pass_turn_goes_to_the_kb_surface(text):
    decision = _decide(text, _corpus())
    assert decision.label == FALLBACK_LABEL, decision
    assert kind_of(decision.label) == "kb_answer"


def test_every_h7_example_routes_to_its_own_workflow_not_another_worker():
    corpus = _corpus()
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    for wf in pack["workflows"]:
        for text in wf["intent"]["examples"]:
            decision = _decide(text, corpus)
            assert (decision.decision, decision.label) == ("route", f"workflow:{wf['id']}"), \
                (text, decision)


def test_no_h7_negative_example_routes_to_its_own_workflow():
    corpus = _corpus()
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    for wf in pack["workflows"]:
        assert len(wf["intent"]["examples"]) >= 8
        assert len(wf["intent"]["negative_examples"]) >= 3
        for text in wf["intent"]["negative_examples"]:
            assert _decide(text, corpus).label != f"workflow:{wf['id']}", text
