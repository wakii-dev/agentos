"""Router golden (spec capability-registry-orchestrator T-12, R-7, R-12).

1. The factory set — registry-derived scenario + turns written BLIND by an independent sub-
   process (it never read the router, the templates or the other sets, rules §7.3):
   integrity, size floors, label grammar, PII.
2. The scorer's new gates (kb_misroute, clarify_precision, family_accuracy) — pure.
3. On the PRODUCTION embedder (skipped loudly without the offline model cache):
   * the stage-gate numbers on ``chat_routes.json`` through the REAL ``gateway_turn``
     with the decision tier OFF: workflow-turn accuracy above the R1 baseline 0.444,
     KB accuracy not below the pre-backfill 0.400, and no run the turn did not ask for;
   * R-7 invariance: 2 000 extra KB examples do not change the decision of any
     workflow turn.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pytest

from services.runtime.ai.eval import intent_golden_score as scorer
from services.runtime.intent.labels import is_valid_label

FIX = Path(__file__).resolve().parent / "fixtures" / "intent_golden"
_PII = (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), re.compile(r"(\+?84|0)[35789]\d{8}\b"),
        re.compile(r"\b\d{9,}\b"))


def _factory():
    rows = [json.loads(line) for line in (FIX / "factory.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    scenario = json.loads((FIX / "factory_scenario.json").read_text(encoding="utf-8"))
    return rows, scenario


# ── 1. the factory set ───────────────────────────────────────────────────────

def test_the_factory_set_is_well_formed_and_large_enough():
    rows, scenario = _factory()
    ids = {w["id"] for w in scenario["workflows"]}
    assert len(rows) >= 190 and len({r["id"] for r in rows}) == len(rows)
    assert len({r["text"].lower() for r in rows}) == len(rows)
    for row in rows:
        assert {"id", "tenant_id", "text", "label", "family", "expect"} <= set(row)
        assert row["tenant_id"] == scenario["tenant"]
        label = row["label"]
        if label == scorer.NONE_LABEL:
            assert row["expect"]["decision"] == "clarify" and row["family"] == "none"
            continue
        assert is_valid_label(label), label
        assert scorer.family_of(label) == row["family"], row["id"]
        if ":" in label and not label.startswith("kb:"):
            assert label.split(":", 1)[1] in ids, label
    per_workflow = Counter(r["label"] for r in rows if r["label"].startswith("workflow:"))
    assert set(per_workflow) == {f"workflow:{i}" for i in ids}
    assert min(per_workflow.values()) >= 5
    families = Counter(r["family"] for r in rows)
    assert families["question"] >= 45 and families["none"] >= 15
    assert families["status"] >= 12 and families["teach"] >= 8


def test_the_factory_set_is_pii_clean_and_disjoint_from_the_other_sets():
    rows, _ = _factory()
    assert [r["id"] for r in rows if any(p.search(r["text"]) for p in _PII)] == []
    others = set()
    for name in ("seed", "golden", "heldout"):
        others |= {json.loads(line)["text"].lower() for line in (FIX / f"{name}.jsonl")
                   .read_text(encoding="utf-8").splitlines() if line.strip()}
    assert {r["text"].lower() for r in rows} & others == set()


def test_the_factory_scenario_is_the_packs_text():
    """Registry-derived, never hand-edited: RED when a pack's name/description changes
    and the scenario is not regenerated (``intent_golden_run --refresh-factory-scenario``).
    The stale copy carried the placeholder "Tenant theo template…" for 15 of 16 rows."""
    from services.runtime.ai.eval.intent_golden_run import factory_scenario_from_packs

    _, scenario = _factory()
    assert scenario == factory_scenario_from_packs(scenario)
    texts = [w["description"] for w in scenario["workflows"]]
    assert len(set(texts)) == len(texts)


# ── 2. the scorer's R-12 gates ───────────────────────────────────────────────

def _row(expected, predicted, outcome="plan", options=(), decision="route"):
    want = "clarify" if expected == scorer.NONE_LABEL else "route"
    return {"id": expected + predicted, "expected_label": expected,
            "predicted_label": predicted, "outcome": outcome, "options": list(options),
            "decision": decision, "expected": {"decision": want}}


def test_a_work_turn_answered_from_the_kb_is_a_kb_misroute():
    rows = [_row("workflow:wf_a", "kb:default"), _row("workflow:wf_a", "workflow:wf_a"),
            _row("kb:hr", "kb:default")]
    assert scorer.registry_metrics(rows)["kb_misroute"] == 0.5


def test_clarify_precision_counts_the_right_label_among_the_chips():
    rows = [_row("workflow:wf_a", "workflow:wf_b", "clarify",
                 ["workflow:wf_b", "workflow:wf_a", "kb:default"], "clarify"),
            _row("workflow:wf_c", "workflow:wf_b", "clarify",
                 ["workflow:wf_b", "workflow:wf_a", "workflow:wf_d", "workflow:wf_c",
                  "kb:default"], "clarify"),
            _row("kb:hr", "workflow:wf_b", "clarify", ["workflow:wf_b", "kb:default"],
                 "clarify")]
    out = scorer.registry_metrics(rows)
    assert out["clarify_turns"] == 3
    assert out["clarify_precision"] == pytest.approx(0.6667, abs=1e-4)  # wf_c is 4th


def test_a_no_fit_turn_is_right_only_when_asked():
    asked = _row("none", "workflow:wf_a", "clarify", ["workflow:wf_a"], "clarify")
    ran = _row("none", "workflow:wf_a")
    assert scorer.registry_metrics([asked])["family_accuracy"] == 1.0
    assert scorer.registry_metrics([ran])["family_accuracy"] == 0.0
    report = scorer.evaluate([asked, ran])
    assert report["strict_accuracy"] == 0.5 and report["wrong_route_effectful"] > 0


def test_family_accuracy_reads_the_label_family():
    rows = [_row("status:wf_a", "status"), _row("workflow:wf_a", "status:wf_a")]
    assert scorer.registry_metrics(rows)["family_accuracy"] == 0.5


def test_the_new_gates_fail_the_run():
    perfect = {"strict_accuracy": 1.0, "wrong_route": 0.0, "wrong_route_effectful": 0.0,
               "rbac_leak": 0.0, "ece_t1": 0.0, "kb_misroute": 0.0,
               "clarify_precision": 1.0, "family_accuracy": 1.0}
    assert scorer.meets_thresholds(perfect) == (True, [])
    for key, bad in (("kb_misroute", 0.04), ("clarify_precision", 0.79),
                     ("family_accuracy", 0.96)):
        ok, failures = scorer.meets_thresholds({**perfect, key: bad})
        assert not ok and any(key in f for f in failures)


def test_the_r12_gate_numbers_are_the_spec_numbers():
    """RED if a new gate is quietly relaxed."""
    assert scorer.DEFAULT_THRESHOLDS["kb_misroute"] == 0.03
    assert scorer.DEFAULT_THRESHOLDS["clarify_precision"] == 0.80
    assert scorer.DEFAULT_THRESHOLDS["family_accuracy"] == 0.97


# ── 3. production embedder ───────────────────────────────────────────────────

@pytest.fixture
def production_embedder(monkeypatch):
    from services.runtime.knowledge import embedding

    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.delenv("LLM_DECISION_ENABLED", raising=False)
    embedding.reset_provider_cache()
    try:
        embedding.get_embedding_provider().embed(["kiểm tra bộ nhúng"], kind="query")
    except (RuntimeError, OSError, ValueError) as exc:
        embedding.reset_provider_cache()
        pytest.skip(f"bộ nhúng production không nạp được tại máy này: {exc}")
    yield
    embedding.reset_provider_cache()


def _chat_scenario(conn):
    import services.tests.test_intent_chat_golden as chat

    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent import examples
    from services.runtime.intent.schema_ddl import apply_to

    apply_to(conn, get_embedding_dim())
    golden = chat._golden()
    with conn.cursor() as cur:
        for wf in golden["workflows"]:
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
                " visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s,"
                " 'tenant', 'published', '{}'::jsonb) ON CONFLICT (id) DO NOTHING",
                (wf["id"], chat.TENANT, wf["name"], wf["description"], chat.OWNER))
    conn.commit()
    chat._seed_kb_corpus(conn)
    for wf in golden["workflows"]:
        examples.refresh_workflow_examples(conn, tenant_id=chat.TENANT, workflow_id=wf["id"])
    return chat, golden


def _skip_guard(monkeypatch):
    from services.runtime.ai import guard
    from services.runtime.ai.guard.engine import GuardVerdict

    monkeypatch.setattr(guard, "check_input", lambda text, **kw: GuardVerdict(
        action="allow", category="", direction="input", source="fastpath",
        policy_version=0))


def test_stage_gate_on_the_chat_golden_with_the_tier_off(
        pg_conn, production_embedder, monkeypatch):
    from services.runtime.intent import gateway
    from services.runtime.intent.context import allowed_labels

    _skip_guard(monkeypatch)
    chat, golden = _chat_scenario(pg_conn)
    allowed = allowed_labels(pg_conn, chat._Principal(), tenant_id=chat.TENANT)
    by: dict[str, list[bool]] = {}
    false_runs = []
    for item in golden["items"]:
        out = gateway.gateway_turn(pg_conn, principal=chat._Principal(), surface="cowork",
                                   text=item["text"], tenant_id=chat.TENANT,
                                   allowed=allowed, audit=False)
        if out.outcome == "clarify":
            got = "clarify"
        elif out.label.startswith("kb:"):
            got = "kb"
        else:
            got = out.label
        by.setdefault(chat._kind(item["expected"]), []).append(got == item["expected"])
        if out.outcome == "plan" and got.startswith("workflow:") and got != item["expected"]:
            false_runs.append((item["id"], got))
    rate = {k: sum(v) / len(v) for k, v in by.items()}
    print("\nchat golden, tier off:", {k: round(v, 3) for k, v in rate.items()})
    assert rate["workflow"] > 0.444      # R1 baseline (handoff stage-r1, T-5 A)
    assert rate["kb"] >= 0.400           # pre-backfill KB accuracy, never regress
    assert false_runs == []


def test_two_thousand_kb_examples_do_not_change_any_workflow_turn(
        pg_conn, production_embedder):
    """R-7 invariance on real vectors (regression guard on the chat golden).

    Not red-on-revert on THIS set: its workflow turns are commands that name grounding
    already resolves, so even raw max-sim keeps them (measured, R2 handoff). The
    reverts that DO go red are at the scoring / decision layer
    (``test_intent_router_stage_a``, ``test_intent_router_decide``); on the intent
    golden and the factory set the same 2 000 rows still move 2/176 and 1/81 work
    turns — recorded as an open gap in the handoff, not hidden here."""
    from services.runtime.intent import events, router, stage_a, stage_a_decide
    from services.runtime.intent.config import IntentSettings
    from services.runtime.intent.context import allowed_labels
    from services.runtime.knowledge.ingest import _embed_batch
    from services.tests._intent_router_support import kb_stress_questions

    chat, golden = _chat_scenario(pg_conn)
    allowed = allowed_labels(pg_conn, chat._Principal(), tenant_id=chat.TENANT)
    turns = [i["text"] for i in golden["items"] if i["expected"].startswith("workflow:")]
    vectors = {t: router.embed(t) for t in turns}
    settings = IntentSettings()

    def decisions():
        out = []
        for text in turns:
            scored = stage_a.candidates(pg_conn, tenant_id=chat.TENANT,
                                        query_vector=vectors[text],
                                        labels=allowed.labels, owner_sub=chat.OWNER)
            res = stage_a_decide.resolve(scored, settings, question=text,
                                         names=allowed.names)
            out.append((res.decision, res.label))
        return out

    before = decisions()
    stress = kb_stress_questions(2000)
    for text, vec in zip(stress, _embed_batch(stress, kind="query")):
        events.upsert_example(pg_conn, tenant_id=chat.TENANT, label="kb:default",
                              text=text, embedding=vec, origin="generated")
    after = decisions()
    changed = [(t, b, a) for t, b, a in zip(turns, before, after) if b != a]
    assert changed == []
