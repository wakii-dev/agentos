"""Spec tax-reconciliation-onboarding T-1 (R-1, R-2): the gateway's new kinds,
the procedure-noun mood fix, and examples generated on activation.

Each test names the behaviour it pins and is RED when the change it covers is
reverted:

* mood — "chạy quy trình X" is a COMMAND (decision tier picks, no mood veto);
  "quy trình X làm thế nào" stays a QUESTION (decision tier + mood check ⇒ KB);
* ``status`` / ``status:<id>`` — grammar, RBAC twin of ``workflow:<id>``, reply;
* ``teach`` — the shared renderer links the session the surface opened;
* examples — activation writes ``workflow:<id>`` + ``status:<id>`` rows from the
  row's name/description, replaces them on re-run, and the teach route calls it.

Embeddings: the suite's hash mock (exact text ⇒ cosine 1.0, anything else ⇒
noise ~0.75), the same double ``test_intent_gateway.py`` uses — enough for
claims about ROWS and ROUTING MECHANICS. Claims about MEANING live in
``test_intent_chat_golden.py`` on the production embedder.
"""
from __future__ import annotations

import ast
import inspect

import pytest

from services.runtime.intent import chat_kinds, examples, labels, mood, router
from services.runtime.intent import decision as t1
from services.runtime.intent import stage_b
from services.runtime.intent import gateway as intent_gateway
from services.runtime.intent.config import IntentSettings
from services.runtime.intent.schema_ddl import apply_to

TENANT = "fptshop"
OWNER = "finance.lead"
WF = "wf_bank_recon_test"
WF_NAME = "Đối soát sao kê ngân hàng"


class FakePrincipal:
    username = OWNER
    departments = ("finance",)
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ("fin-ops",)
    domain = "finance"
    is_admin = False


@pytest.fixture
def intent_db(pg_conn):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


def _workflow(conn, wid=WF, name=WF_NAME,
              description="Đối chiếu sao kê với sổ thu chi. Báo khoản lệch."):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s,"
            " 'tenant', 'published', '{\"inputs\": []}'::jsonb)"
            " ON CONFLICT (id) DO NOTHING", (wid, TENANT, name, description, OWNER))
    conn.commit()


def _examples(conn, label_prefix: str) -> list[tuple[str, str, str]]:
    with conn.cursor() as cur:
        cur.execute("SELECT label, text, origin FROM intent_example WHERE tenant_id = %s"
                    " AND label LIKE %s ORDER BY label, text",
                    (TENANT, label_prefix + "%"))
        return [(r["label"], r["text"], r["origin"]) for r in cur.fetchall()]


# ── mood (pure) ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "chạy quy trình đối soát sao kê ngân hàng",
    "Chạy quy trình đối soát thuế giúp em",
    "em ơi chạy quy trình tổng hợp nghỉ phép",
    "thực hiện thủ tục đối soát hoá đơn",
    "chay quy trinh doi soat thue",
])
def test_a_command_naming_a_procedure_is_not_a_question(text):
    """RED when the procedure noun alone makes a command read as "asks how"."""
    assert mood.imperative_over_topic(text)
    assert not mood.asks_how(text)
    assert not router.asks_how(text)


@pytest.mark.parametrize("text", [
    "quy trình đối soát thuế làm thế nào",
    "quy trình đối soát sao kê gồm những bước gì",
    "chạy quy trình đối soát thuế như thế nào",
    "hướng dẫn chạy quy trình đối soát",
    "quy trình nghỉ phép",
    "thủ tục xin nghỉ không lương",
])
def test_a_question_about_a_procedure_still_asks_how(text):
    """The fix must not turn real questions into commands (false-run = 0)."""
    assert mood.asks_how(text)
    assert not mood.imperative_over_topic(text)


def test_the_kb_marker_set_itself_is_unchanged():
    """The KB router keeps its own reading (Portal reaches it only for ``kb:*``)."""
    from services.runtime.ai.kb_answer_router import asks_for_information

    assert asks_for_information("chạy quy trình đối soát thuế")


def _top(*pairs):
    return tuple(router.Candidate(label, sim) for label, sim in pairs)


def test_a_command_naming_a_procedure_goes_to_the_decision_tier():
    """R-2: the marker no longer forces the outcome — T1 chooses."""
    verdict = router.decide(_top((f"workflow:{WF}", 0.97), ("kb:default", 0.80)),
                            IntentSettings(),
                            question="chạy quy trình đối soát sao kê ngân hàng")
    assert (verdict.decision, verdict.reason) == (router.DECISION_T1, "mood_imperative")


def test_a_plain_command_still_routes_without_the_decision_tier():
    verdict = router.decide(_top((f"workflow:{WF}", 0.97), ("kb:default", 0.80)),
                            IntentSettings(), question="đối soát sao kê hôm nay")
    assert verdict.decision == router.DECISION_ROUTE


# ── grammar + RBAC twin ──────────────────────────────────────────────────────

def test_status_is_a_read_only_kind_in_the_grammar():
    assert labels.split("status") == ("status", "status")
    assert labels.split(f"status:{WF}") == ("status", f"status:{WF}")
    assert not labels.is_effectful_prefix(f"status:{WF}")
    assert "status" in labels.KINDS


def test_status_label_is_offered_exactly_for_allowed_workflows(intent_db):
    from services.runtime.intent.context import allowed_labels

    _workflow(intent_db)
    allowed = allowed_labels(intent_db, FakePrincipal(), tenant_id=TENANT)
    assert f"workflow:{WF}" in allowed and f"status:{WF}" in allowed
    assert "status" in allowed and "teach" in allowed
    assert "status:wf_secret" not in allowed


# ── examples on activation (T-30) ────────────────────────────────────────────

def test_activation_generates_workflow_and_status_examples(intent_db):
    """RED when nothing writes examples for an activated workflow (G-1/TD-0439)."""
    _workflow(intent_db)
    counts = examples.refresh_workflow_examples(
        intent_db, tenant_id=TENANT, workflow_id=WF)
    rows = _examples(intent_db, f"workflow:{WF}")
    assert counts["workflow"] == len(rows) >= len(examples.WORKFLOW_TEMPLATES)
    texts = {text for _label, text, _o in rows}
    assert "chạy quy trình đối soát sao kê ngân hàng" in texts
    assert "đối chiếu sao kê với sổ thu chi" in texts           # from the description
    assert {origin for *_x, origin in rows} == {"generated"}
    status = _examples(intent_db, f"status:{WF}")
    assert "đối soát sao kê ngân hàng chạy tới đâu rồi" in {t for _l, t, _o in status}
    pack = {label for label, *_ in _examples(intent_db, "teach")} | \
        {label for label, *_ in _examples(intent_db, "status")}
    assert {"teach", "status"} <= pack


def test_a_rename_replaces_the_generated_examples(intent_db):
    _workflow(intent_db)
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    with intent_db.cursor() as cur:
        cur.execute("UPDATE workflows SET name = 'Đối chiếu ngân hàng' WHERE id = %s", (WF,))
    intent_db.commit()
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    texts = {t for _l, t, _o in _examples(intent_db, f"workflow:{WF}")}
    assert "chạy đối chiếu ngân hàng" in texts
    assert "chạy đối soát sao kê ngân hàng" not in texts


def test_a_workflow_that_is_not_published_keeps_no_examples(intent_db):
    _workflow(intent_db)
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    with intent_db.cursor() as cur:
        cur.execute("UPDATE workflows SET status = 'archived' WHERE id = %s", (WF,))
    intent_db.commit()
    counts = examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    assert counts["workflow"] == 0 and counts["removed"] > 0
    assert _examples(intent_db, f"workflow:{WF}") == []


def test_a_failed_refresh_never_raises_into_the_activation():
    def _broken():
        raise RuntimeError("pool down")

    assert examples.refresh_workflow_examples_safely(
        tenant_id=TENANT, workflow_id=WF, connection=_broken) is None


def test_the_teach_activation_route_calls_the_example_refresh():
    """RED when activation stops grounding the router (the T-30 hook)."""
    from services.api import routes_teach

    tree = ast.parse(inspect.getsource(routes_teach.activate_taught_workflow))
    called = {node.func.id if isinstance(node.func, ast.Name) else
              getattr(node.func, "attr", "") for node in ast.walk(tree)
              if isinstance(node, ast.Call)}
    names = {getattr(arg, "id", "") for node in ast.walk(tree)
             if isinstance(node, ast.Call) for arg in node.args}
    # Registry R-2: activation publishes through ``set_published``; the route runs its
    # post-commit half (``refresh_published_examples`` → ``…_safely``).
    assert {"refresh_workflow_examples_safely", "refresh_published_examples"} & (called | names)


# ── the gateway end to end (mock embedder + T1 double) ───────────────────────

def _route(conn, text, monkeypatch, *, choose=None, noul=None):
    calls = {"choose": 0, "noul": 0}

    def _choose(**kw):
        calls["choose"] += 1
        options = kw["options"]
        label = choose or next(iter(options.values()))
        return t1.T1Choice(label=label, probs={label: 0.95}, raw_mass=0.99,
                           calibrated=True, model="double", latency_ms=1.0,
                           symbol_map=dict(options))

    def _noul(**kw):
        calls["noul"] += 1
        return noul

    monkeypatch.setattr(t1, "choose_label", _choose)
    monkeypatch.setattr(t1, "wants_action", _noul)
    # The double stands for a DEPLOYED decision tier (Stage B); with the tier off the
    # gateway decides on Stage A alone (spec capability-registry-orchestrator R-0).
    monkeypatch.setattr(stage_b, "tier_enabled", lambda: True)
    # … switched on for the tenant (intent.decision_enabled, T-21; default off)
    from services.runtime.intent import config as intent_config_
    monkeypatch.setattr(intent_config_, "DEFAULT_DECISION_ENABLED", True)
    outcome = intent_gateway.gateway_turn(
        conn, principal=FakePrincipal(), surface="kb_chat", text=text,
        tenant_id=TENANT)
    return outcome, calls


def test_run_command_with_procedure_noun_routes_to_the_workflow(intent_db, monkeypatch):
    """"chạy quy trình <existing name>" ⇒ workflow — RED when the noun forces KB."""
    _workflow(intent_db)
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    outcome, calls = _route(intent_db, "chạy quy trình đối soát sao kê ngân hàng",
                            monkeypatch, choose=f"workflow:{WF}", noul=0.0)
    assert outcome.plan.kind == "run_workflow"
    assert outcome.plan.target == f"workflow:{WF}"
    # No mood veto on a command. The decision tier is no longer consulted either:
    # the command names exactly one allowed workflow, so name grounding routes it
    # (``router._command_target``, overnight-debt-burndown S1).
    assert calls == {"choose": 0, "noul": 0}


def test_how_question_about_the_procedure_stays_kb(intent_db, monkeypatch):
    """"quy trình <name> làm thế nào" ⇒ KB, never a run (false-run = 0)."""
    _workflow(intent_db)
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    # Make the workflow the nearest neighbour on purpose: the mood check is
    # what must keep it a question.
    from services.runtime.intent import events

    question = "quy trình đối soát sao kê ngân hàng làm thế nào"
    events.upsert_example(intent_db, tenant_id=TENANT, label=f"workflow:{WF}",
                          text=question, embedding=router.embed(question))
    outcome, calls = _route(intent_db, question, monkeypatch,
                            choose=f"workflow:{WF}", noul=0.1)
    assert outcome.plan.kind == "kb_answer"
    # not separated from the KB reading (intent.effectful_margin) ⇒ KB decided in
    # Stage B deterministically, before (instead of) the mood readout
    assert calls["noul"] == 0


def test_teach_phrase_routes_to_teach(intent_db, monkeypatch):
    _workflow(intent_db)
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    outcome, _calls = _route(intent_db, "dạy em một quy trình mới", monkeypatch)
    assert outcome.plan.kind == "teach" and outcome.plan.gate == "allow"


def test_progress_question_routes_to_status_of_that_workflow(intent_db, monkeypatch):
    _workflow(intent_db)
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    outcome, _calls = _route(intent_db, "đối soát sao kê ngân hàng chạy tới đâu rồi",
                             monkeypatch)
    assert outcome.plan.kind == "status"
    assert outcome.plan.target == f"status:{WF}"
    assert outcome.plan.gate == "allow"        # a read never needs a human


# ── the shared renderer ──────────────────────────────────────────────────────

def test_teach_reply_links_the_opened_session():
    reply = chat_kinds.teach_reply("ts_0123456789ab")
    (card,) = reply.cards
    assert card["card"] == "next_steps"
    assert card["options"] == [{"id": "/workflows/new/ts_0123456789ab",
                                "label": "Mở phiên Dạy việc", "kind": "link"}]


def test_status_reply_lists_only_the_callers_own_runs(intent_db):
    from services.runtime.intent.context import allowed_labels

    _workflow(intent_db)
    with intent_db.cursor() as cur:
        for run_id, who, status in (("run_mine_1", OWNER, "running"),
                                    ("run_other_1", "someone.else", "failed")):
            cur.execute(
                "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator)"
                " VALUES (%s, %s, %s, %s, %s)", (run_id, TENANT, WF, status, who))
    intent_db.commit()
    allowed = allowed_labels(intent_db, FakePrincipal(), tenant_id=TENANT)
    plan = type("P", (), {"kind": "status", "target": f"status:{WF}"})()
    reply = chat_kinds.reply_for_plan(
        intent_db, plan=plan, principal=FakePrincipal(), tenant_id=TENANT,
        allowed=allowed, text="x", open_teach=None)
    assert [c["run_id"] for c in reply.cards] == ["run_mine_1"]
    assert reply.cards[0]["phase"] == "running"
    assert WF_NAME in reply.text


def test_status_reply_with_no_runs_offers_the_run_list(intent_db):
    from services.runtime.intent.context import allowed_labels

    _workflow(intent_db)
    allowed = allowed_labels(intent_db, FakePrincipal(), tenant_id=TENANT)
    plan = type("P", (), {"kind": "status", "target": "status"})()
    reply = chat_kinds.reply_for_plan(
        intent_db, plan=plan, principal=FakePrincipal(), tenant_id=TENANT,
        allowed=allowed, text="x", open_teach=None)
    assert reply.cards[0]["options"][0]["id"] == chat_kinds.RUNS_PATH


def _stage_a_t1(*pairs):
    """A Stage-A resolution that asks Stage B, over ``(label, score)`` pairs."""
    from services.runtime.intent import stage_a, stage_a_decide

    short = tuple(stage_a.Scored(lab, sim, stage_a.family_of(lab), sim, sim)
                  for lab, sim in pairs)
    return stage_a_decide.Resolution(stage_a_decide.DECISION_T1, pairs[0][0], pairs[0][1],
                                     0.005, short, "ambiguous", short[0].family)


def test_the_decision_tier_can_always_choose_the_kb_answer(monkeypatch):
    """RED when T1 is offered only run/status twins: a policy question near a
    workflow must keep "answer it" as a choice (R-2, false-run = 0)."""
    seen: dict = {}

    def _choose(**kw):
        seen.update(kw["options"])
        return None                                  # tier down ⇒ clarify

    monkeypatch.setattr(t1, "choose_label", _choose)
    from services.runtime.intent.context import AllowedLabels

    verdict = _stage_a_t1((f"workflow:{WF}", 0.93), (f"status:{WF}", 0.925))
    intent_gateway._run_t1(None, verdict, AllowedLabels(labels=()), "x", IntentSettings(),
                           tenant_id=TENANT)
    assert "kb:default" in seen.values()


def test_a_command_is_not_offered_the_read_only_status_twin(monkeypatch):
    """RED when ``_run_t1`` offers ``status:<id>`` on a command: the twin shares the
    workflow's name and T1 chose it for "chay quy trinh sao ke ngan hang" (intent
    golden over the ingress, 2026-10-20). A progress question keeps the twin."""
    seen: dict = {}

    def _choose(**kw):
        seen.clear()
        seen.update(kw["options"])
        return None

    monkeypatch.setattr(t1, "choose_label", _choose)
    from services.runtime.intent.context import AllowedLabels

    verdict = _stage_a_t1((f"workflow:{WF}", 0.93), (f"status:{WF}", 0.925))
    intent_gateway._run_t1(None, verdict, AllowedLabels(labels=()),
                           "chay quy trinh sao ke ngan hang", IntentSettings(),
                           tenant_id=TENANT)
    assert f"status:{WF}" not in seen.values() and f"workflow:{WF}" in seen.values()
    intent_gateway._run_t1(None, verdict, AllowedLabels(labels=()),
                           "chạy tới đâu rồi em", IntentSettings(), tenant_id=TENANT)
    assert f"status:{WF}" in seen.values()


# ── Cowork surface: teach + status kinds ─────────────────────────────────────

def test_cowork_teach_turn_links_the_session_the_route_opened(intent_db):
    from datetime import date

    from services.runtime.ai import surface_cowork

    _workflow(intent_db)
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    opened: list[str] = []
    result = surface_cowork.run_turn(
        intent_db, principal=FakePrincipal(), tenant_id=TENANT, kind="text",
        text="dạy em một quy trình mới", today=date(2026, 10, 20),
        open_teach=lambda text: opened.append(text) or "ts_00000000abcd")
    assert opened == ["dạy em một quy trình mới"]
    assert result.cards[0]["options"][0]["id"] == "/workflows/new/ts_00000000abcd"
    assert "Dạy việc" in result.text


def test_cowork_status_turn_returns_run_cards(intent_db):
    from datetime import date

    from services.runtime.ai import surface_cowork

    _workflow(intent_db)
    examples.refresh_workflow_examples(intent_db, tenant_id=TENANT, workflow_id=WF)
    with intent_db.cursor() as cur:
        cur.execute("INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator)"
                    " VALUES ('run_cw_1', %s, %s, 'succeeded', %s)", (TENANT, WF, OWNER))
    intent_db.commit()
    result = surface_cowork.run_turn(
        intent_db, principal=FakePrincipal(), tenant_id=TENANT, kind="text",
        text="đối soát sao kê ngân hàng chạy tới đâu rồi", today=date(2026, 10, 20))
    assert [c["card"] for c in result.cards] == ["run_status"]
    assert result.cards[0]["phase"] == "succeeded"


def test_the_kb_corpus_is_mirrored_so_kb_can_compete_in_the_knn(intent_db):
    """RED when ``kb:default`` has no examples in the gateway corpus (R-2): the
    tenant's grounded KB questions are copied with their vectors, an ``action:*``
    row from the v2 closed set is NOT (an effect needs a real workflow/tool)."""
    from services.runtime.knowledge import intent_seed

    intent_seed.ensure_intent_seed(intent_db, TENANT, examples={
        "policy_question": ("thời hạn nộp chứng từ là bao lâu",),
        "action:leave_request": ("xin nghỉ phép giúp tôi",),
        "smalltalk": ("xin chào",)})
    intent_db.commit()
    added = examples.sync_kb_examples(intent_db, tenant_id=TENANT)
    rows = {(label, text) for label, text, _o in _examples(intent_db, "")}
    assert ("kb:default", "thời hạn nộp chứng từ là bao lâu") in rows
    assert ("smalltalk", "xin chào") in rows
    assert not any(label.startswith("action:") for label, _t in rows)
    assert added == 2 and examples.sync_kb_examples(intent_db, tenant_id=TENANT) == 0


def test_the_missing_inputs_reply_names_each_input_by_its_label(monkeypatch):
    """Stage 3b (spec mcp-aegis-jira-confluence R-13): the chat asks for the run form's
    own labels, never raw input keys ("em cần thêm: issue_key, …"); an input without a
    label keeps its name."""
    from types import SimpleNamespace

    from services.api import _intent_chat
    from services.runtime.ai import surface_cowork

    definition = {"inputs": [{"name": "issue_key", "label": "Mã ticket Jira"},
                             {"name": "username",
                              "label": "Mã nhân viên (tên đăng nhập Jira/Confluence)"},
                             {"name": "raw_key"}]}
    monkeypatch.setattr(surface_cowork, "definition_of", lambda conn, target, tenant: {
        "name": "Phân quyền", "definition": definition})
    plan = SimpleNamespace(target="workflow:wf_x", missing=("issue_key", "username", "raw_key"))
    text, _cards = _intent_chat._missing_inputs(plan, conn=None, tenant_id="t")
    assert "em cần thêm: Mã ticket Jira, Mã nhân viên (tên đăng nhập Jira/Confluence), " \
        "raw_key." in text
    assert "issue_key" not in text
