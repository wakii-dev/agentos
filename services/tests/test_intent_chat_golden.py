"""Golden for chat routing (spec tax-reconciliation-onboarding R-2) — T0 on real data.

Fixture: ``fixtures/intent_golden/chat_routes.json``, written BLIND by an
independent author (it never read the router, the templates or the packs —
rules §7.3). Three synthetic workflows + ≥ 60 Vietnamese turns with the label each
must reach: ``kb`` (any ``kb:*`` or the KB fallback), ``teach``, ``status``,
``status:<id>``, ``workflow:<id>``.

Two layers, same split as ``test_intent_examples_seed.py`` / the guard bake-off:

1. **integrity** (always runs): size, label grammar, coverage of the classes the
   spec names (≥ 10 "how does procedure X work" questions that must stay KB).
2. **measurement** on the PRODUCTION embedder (``intfloat/multilingual-e5-base``,
   offline cache) — skipped LOUDLY when the model is not on the machine, because
   the hash mock is not semantic. The corpus is exactly what activation writes
   (``examples.refresh_workflow_examples``) — nothing hand-tuned for the set. It
   scores T0 (``knn`` + ``decide``): a turn T0 sends to the decision tier counts as
   ESCALATED (resolvable, never a run by itself); the stage-3 golden through the
   ingress measures T0+T1 end to end against the spec gate (strict ≥ 0.95).

Hard gate here: **false-run = 0** — no turn whose expected label is not that
workflow is ROUTED by T0 to a ``workflow:*`` label. The strict / lenient numbers
are printed (``-s``) and recorded in the stage handoff; they are not asserted
against a number this test invented.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from services.runtime.intent import examples, labels, router
from services.runtime.intent.config import IntentSettings
from services.runtime.intent.schema_ddl import apply_to

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "intent_golden" / "chat_routes.json"
TENANT = "fptshop"
OWNER = "finance.lead"


def _golden() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _kind(expected: str) -> str:
    return expected.split(":", 1)[0]


# ── 1. integrity ─────────────────────────────────────────────────────────────

def test_the_golden_is_large_enough_and_well_formed():
    golden = _golden()
    items = golden["items"]
    assert golden.get("written_blind") is True
    assert len(items) >= 60
    assert len({i["text"] for i in items}) == len(items)
    workflow_ids = {w["id"] for w in golden["workflows"]}
    for item in items:
        expected = item["expected"]
        assert expected == "kb" or labels.is_valid_label(expected), expected
        if ":" in expected:
            assert expected.split(":", 1)[1] in workflow_ids
    kinds = Counter(_kind(i["expected"]) for i in items)
    assert kinds["kb"] >= 20 and kinds["workflow"] >= 15
    assert kinds["status"] >= 10 and kinds["teach"] >= 8
    procedure_words = ("quy trình", "đối soát", "doi soat", "tổng hợp", "sao kê")
    how = [i for i in items if i["expected"] == "kb"
           and any(word in i["text"].lower() for word in procedure_words)]
    assert len(how) >= 10, "R-2 needs ≥ 10 'how does procedure X work' questions"


# ── 2. measurement on the production embedder ────────────────────────────────

class _Principal:
    username = OWNER
    departments = ("finance",)
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ()
    domain = "finance"
    is_admin = False


@pytest.fixture
def production_embedder(monkeypatch):
    from services.runtime.knowledge import embedding

    monkeypatch.setenv("AGENTOS_EMBEDDING_BACKEND", "local")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    embedding.reset_provider_cache()
    try:
        provider = embedding.get_embedding_provider()
        provider.embed(["kiểm tra bộ nhúng"], kind="query")
    except (RuntimeError, OSError, ValueError) as exc:
        embedding.reset_provider_cache()
        pytest.skip(f"bộ nhúng production không nạp được tại máy này: {exc}")
    yield provider
    embedding.reset_provider_cache()


#: Stand-in for the tenant's published-FAQ corpus (``kb_intent_example``): the
#: v2 hand-written seed set + the synthetic KB golden's questions — both written
#: for OTHER purposes, before and independently of this golden. Tiny next to the
#: cluster's real corpus (~1.5k rows / tenant), so the KB numbers here are a FLOOR.
KB_SYNTH = Path(__file__).resolve().parent / "fixtures" / "kb_golden_synth" / "cases.yaml"


def _seed_kb_corpus(conn) -> None:
    import yaml

    from services.runtime.knowledge import intent_seed

    intent_seed.ensure_intent_seed(conn, TENANT)
    questions: list[str] = []

    def _walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "question" and isinstance(value, str):
                    questions.append(value)
                else:
                    _walk(value)
        elif isinstance(node, list):
            for value in node:
                _walk(value)

    _walk(yaml.safe_load(KB_SYNTH.read_text(encoding="utf-8")))
    intent_seed.ensure_intent_seed(
        conn, TENANT, examples={"policy_question": sorted(set(questions))})
    conn.commit()


def _score(conn) -> dict:
    from services.runtime.intent.context import allowed_labels

    golden = _golden()
    with conn.cursor() as cur:
        for wf in golden["workflows"]:
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
                " visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s,"
                " 'tenant', 'published', '{}'::jsonb) ON CONFLICT (id) DO NOTHING",
                (wf["id"], TENANT, wf["name"], wf["description"], OWNER))
    conn.commit()
    _seed_kb_corpus(conn)
    corpus: set[str] = set()
    for wf in golden["workflows"]:
        examples.refresh_workflow_examples(conn, tenant_id=TENANT, workflow_id=wf["id"])
    with conn.cursor() as cur:
        cur.execute("SELECT text FROM intent_example WHERE tenant_id = %s", (TENANT,))
        corpus = {str(r["text"]).lower() for r in cur.fetchall()}
    allowed = allowed_labels(conn, _Principal(), tenant_id=TENANT)
    settings = IntentSettings()
    rows = []
    for item in golden["items"]:
        top = router.knn(conn, tenant_id=TENANT, query_vector=router.embed(item["text"]),
                         labels=allowed.labels, owner_sub=OWNER, top_k=settings.top_k)
        verdict = router.decide(top, settings, question=item["text"])
        if verdict.decision == router.DECISION_T1:
            predicted = "t1"
        elif verdict.decision == router.DECISION_FALLBACK or verdict.label.startswith("kb:"):
            predicted = "kb"
        else:
            predicted = verdict.label
        expected = item["expected"]
        rows.append({
            "id": item["id"], "text": item["text"], "expected": expected,
            "predicted": predicted, "t1_top": verdict.label,
            "score": round(verdict.score, 3), "reason": verdict.reason,
            "seen": item["text"].lower() in corpus,
            "false_run": predicted.startswith("workflow:") and predicted != expected,
            "correct": predicted == expected,
            "escalated": predicted == "t1",
            "wrong_route": predicted not in ("t1", expected),
        })
    return {"rows": rows}


def _report(rows: list[dict], name: str) -> str:
    n = len(rows) or 1
    strict = sum(r["correct"] for r in rows) / n
    escalated = sum(r["escalated"] for r in rows) / n
    wrong = sum(r["wrong_route"] for r in rows)
    false_run = sum(r["false_run"] for r in rows)
    return (f"{name}: n={len(rows)} strict_t0={strict:.3f} escalated_t1={escalated:.3f} "
            f"wrong_route_t0={wrong} false_run={false_run}")


def test_golden_t0_never_runs_a_workflow_the_turn_did_not_ask_for(
        pg_conn, production_embedder):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    rows = _score(pg_conn)["rows"]
    unseen = [r for r in rows if not r["seen"]]
    print("\n" + _report(rows, "overall"))
    print(_report(unseen, "excl_seen_in_corpus"))
    for kind in ("kb", "workflow", "status", "teach"):
        print(_report([r for r in rows if _kind(r["expected"]) == kind], f"  {kind}"))
    for r in rows:
        if not r["correct"]:
            print(f"  MISS {r['id']} exp={r['expected']} got={r['predicted']} "
                  f"(t0={r['t1_top']} {r['score']} {r['reason']}) {r['text']}")
    offenders = [r for r in rows if r["false_run"]]
    assert offenders == [], f"false-run must be 0, got {offenders}"
