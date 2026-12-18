"""#2201 phase 2 (K5, spec ams-use-case-contract R-8): a chat turn that is only a ticket key /
link starts W1-01 with ``ticket = {key}``; AMS confirms ONE card before anything is written or
handed off.

Root (reproduced 2026-11-19 on ci-agentos, FADS-52331): "FADS-52331" / its ``/browse/`` link
went to the KB / a wrong picker — no step read the ticket. Phase 1 (!658) routes such a turn
to W1-01 (``intent/ticket_ref``) and stamps the server-owned ``_trigger = {kind: chat}`` +
``_on_behalf_of`` (``intent/dispatch.start_run``). Phase 2 (W1-01 1.50.0, this file):

* input ``ticket`` declares ``x-agentos-derive`` ``into: key`` (projects = the tenant's
  ``ams_projects``, verified as the asker on ``jira-requester-read``);
* ``s00_run_mode`` — ``chat = 1`` only for ``_trigger.kind == 'chat'`` (scanner / Portal /
  golden ⇒ 0);
* ``s06_chat_confirm`` — the ONE approval guarded by it, ``approver_role ams.approver`` (Pass 3,
  2026-11-20: the asker IS the run's initiator and separation of duties —
  ``routes_approvals._assert_not_initiator``, TD-0465 — refuses them on their own run; the card
  names the asker); every write / hand-off / other approval depends on it; guard false ⇒
  skipped (scanner runs unchanged), rejected ⇒ break (nothing written).

Red when reverted: every test below except the ticket_ref ``None`` cases (no ``s00_run_mode`` /
``s06_chat_confirm`` / derive declaration ⇒ the structure, run-mode, chat-run, card, decider and
derive tests fail). Offline, no DB: the shared pack-driven fake engine + the real interpreter.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK_PATH = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
TENANT = "long_chau"
WF = "wf_ams_w1_01"
CONFIRM = "s06_chat_confirm"
CONFIRM_MON = "s06m_chat_confirm_monitor"  # #2380
GATED = ("s04_approval", "s05_jira_add_comment", "s07c_action", "s07c_order_action", "s07e_fields_handoff",
         "s07f_transition_handoff")
ASKER = "finance.lead"  # the golden's requester = the run's initiator (no ams.approver)
AMS = "ams.approver"  # the golden's approver user (realm role ams.approver)
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads(PACK_PATH.read_text(encoding="utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _ancestors(steps: dict[str, dict], sid: str) -> set[str]:
    seen, todo = set(), list(steps[sid].get("depends_on") or [])
    while todo:
        cur = todo.pop()
        if cur not in seen:
            seen.add(cur)
            todo += steps[cur].get("depends_on") or []
    return seen


def _is_write_or_handoff(step: dict) -> bool:
    ref = str((step.get("skill_ref") or {}).get("skill_id") or "")
    return "_write_" in ref or ref == "workflow_handoff"


# ── structure ─────────────────────────────────────────────────────────────────


def test_one_chat_approval_and_every_write_handoff_and_approval_waits_for_it():
    steps = _steps()
    order = list(steps)
    assert _wf()["version"] == "1.171.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2377: W1-01 1.55.1 (ams_required_fields 1.1.0); #2345: W1-01 1.53.0 (s03v_requester_version); #2357: W1-01 1.52.0 (fields_plan@1.2.0); 1.50.0 = #2201 (s06_chat_confirm); 1.51.0 = #2053 (+ wf_ams_inc_02_3 target)
    chat = [s for s in steps.values() if s["type"] == "approval"
            and "s00_run_mode" in str(s.get("guard"))]
    # #2380: exactly one of two chat cards fires (the second one also picks the Monitor)
    assert [s["id"] for s in chat] == [CONFIRM, CONFIRM_MON]
    s06 = steps[CONFIRM]
    assert s06["guard"].startswith("s00_run_mode.rows_derived.0.chat == 1 and not (")
    assert s06["approver_role"] == "ams.approver"  # Pass 3: AMS decides (SoD TD-0465)
    assert "approver_from" not in s06  # never the asker: they are the run's initiator
    assert s06["approver_role"] == steps["s04_approval"]["approver_role"]
    assert steps[CONFIRM_MON]["depends_on"] == s06["depends_on"]
    assert steps[CONFIRM_MON]["approver_role"] == s06["approver_role"]
    assert s06["depends_on"] == ["s00_run_mode", "s03_evaluator", "s05a_ask_text", "s07b_route",
                                 "s07d_fields", "s08k_confirm_gate"]
    # every step the guard reads is decided before the barrier (else barrier_skip fails closed
    # and a scanner run would wait for a human)
    import re

    read = {m for m in re.findall(r"\b([a-z][a-z0-9_]*)\.", s06["guard"]) if m in steps}
    assert read and read <= _ancestors(steps, CONFIRM), read - _ancestors(steps, CONFIRM)
    for sid in GATED:
        assert CONFIRM in steps[sid]["depends_on"], sid
        assert CONFIRM_MON in steps[sid]["depends_on"], sid
    # every write, hand-off and other approval is (transitively) after the confirmation
    after = [sid for sid, s in steps.items()
             if sid not in (CONFIRM, CONFIRM_MON, "s07r_refused_handoff") and
             (s["type"] == "approval" or _is_write_or_handoff(s))]
    assert set(GATED) <= set(after)
    for sid in after:
        assert {CONFIRM, CONFIRM_MON} <= _ancestors(steps, sid), sid
    # s00 first, no parent; list order stays topological (the in-order engines rely on it)
    assert order[0] == "s00_run_mode" and steps["s00_run_mode"]["depends_on"] == []
    for sid, s in steps.items():
        assert all(order.index(d) < order.index(sid) for d in s.get("depends_on") or []), sid


def test_ticket_input_is_filled_from_a_pasted_key_or_link_and_verified_as_the_asker():
    ticket = next(i for i in _wf()["definition"]["inputs"] if i["name"] == "ticket")
    assert ticket["type"] == "object" and ticket["required"] is True
    assert ticket["x-agentos-derive"] == {
        "into": "key", "projects": "${tenant.ams_projects}",
        "from_url": {"hosts_config": "jira", "path": ["/browse/{value}"]},
        "from_tool": [{"server": "jira-requester-read", "tool": "jira_get_issue",
                       "args": {"issue_key": "{value}"}, "take": "/key", "verify": True}]}
    server = next(s for s in _pack()["mcp_servers"] if s["server_key"] == "jira-requester-read")
    cfg = json.loads((ROOT / "scripts/_pack_from_template_config.json").read_text("utf-8"))
    declared = cfg["workflow_inputs"]["read_servers"]["jira-requester-read"]  # one source
    assert {k: server[k] for k in declared} == declared
    assert server["allow_tools"] == ["jira_get_issue"] and server["token_strategy"] == "runner_pat"


@pytest.mark.parametrize("tenant,text,want", [
    ("fptshop", "FADS-52331", "FADS-52331"),
    ("fptshop", "https://jira.example.test/browse/FADS-52331", "FADS-52331"),
    ("fptshop", "TADS-1", None),          # prefix of another tenant
    ("long_chau", "TADS-9101", "TADS-9101"),
    ("long_chau", "INC-08", None),        # a use-case code, not a ticket
    ("long_chau", "TADS-9101 giúp em", None),
])
def test_ticket_ref_reads_the_bound_declaration(tenant, text, want):
    """``intent/ticket_ref`` reads THIS declaration (projects bound per instance)."""
    from services.runtime.intent import ticket_ref
    from services.runtime.workforce_seed import pack_v2

    wf = next(w for w in pack_v2.pack_workflows(pack_v2.instance_view(_pack(), tenant))
              if w["id"] == f"{WF}.{tenant}")
    decl = {i["name"]: i["x-agentos-derive"] for i in wf["definition"]["inputs"]
            if "x-agentos-derive" in i}
    got = ticket_ref.candidate(text, label=f"workflow:{WF}", declarations=decl,
                               hosts_of=lambda _n: frozenset({"jira.example.test"}))
    assert (got.inputs if got else None) == ({"ticket": {"key": want}} if want else None)


def test_the_pack_validates_with_the_derive_declaration():
    """``pack_checks.check_derive_declarations`` (seed) + the data-flow lint accept it."""
    from services.runtime.workforce_seed import loader, pack_v2
    from services.tests._golden_fake_engine import _resolve_usages

    resolve_usages, ctx = _resolve_usages()
    for tenant in ("fptshop", "long_chau"):
        view = pack_v2.instance_view(_pack(), tenant)
        wf = next(w for w in pack_v2.pack_workflows(view) if w["id"] == f"{WF}.{tenant}")
        steps, findings = resolve_usages(wf, ctx, wf["id"])
        assert not findings, findings
        loader._validate_workflow(view, wf, steps)
    from pack_lint import lint_pack

    found = [f.as_dict() for f in lint_pack(_pack(), ctx)
             if f.check == "data_flow" or "s00_run_mode" in f.where or CONFIRM in f.where]
    assert found == []


# ── s00_run_mode: a positive flag ──────────────────────────────────────────────


def _derive(step: dict, vars_: dict) -> dict:
    from services.runtime.executor import _resolve_value
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    row = _resolve_value(step["inputs"]["rows"][0], vars_)
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


@pytest.mark.parametrize("trigger,chat", [
    ({"kind": "chat"}, 1), ({"kind": "ticket", "interval_s": 180}, 0), (None, 0),
    ({"kind": "Chat"}, 0), ({}, 0)])
def test_run_mode_is_chat_only_for_the_server_chat_stamp(trigger, chat):
    from services.runtime.specs.guard import eval_guard_tristate

    steps = _steps()
    vars_ = {"ticket": {"key": "TADS-1"}, **({"_trigger": trigger} if trigger is not None else {})}
    row = _derive(steps["s00_run_mode"], vars_)
    assert row["chat"] == chat
    # the guard is cleanly True / False on every branch (never "unknown" ⇒ a human card)
    got = eval_guard_tristate(steps[CONFIRM]["guard"], {"s00_run_mode": {"rows_derived": [row]}})
    assert got is bool(chat)


# ── runs on the fake engine ────────────────────────────────────────────────────


def _model(vars_, step, spec):
    from services.tests import test_s1_w1_pack as w1

    return w1._model(vars_, step, spec)


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_pack(), TENANT)


@pytest.fixture
def ocr(monkeypatch):
    from services.runtime.operations import _ref_document
    from services.tests import test_ams_w1_access_confirmation as access

    monkeypatch.setattr(_ref_document, "read_document", access.fake_read_document)


def _run(definitions, tmp_path, lines: list[str], name: str):
    from services.tests._golden_fake_engine import run_golden

    golden = tmp_path / f"{name}.jsonl"
    golden.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return run_golden(golden, tmp_path / f"out_{name}", definitions, tenant=TENANT, model=_model)


def test_scanner_golden_unchanged_and_the_chat_card_skipped_on_every_case(definitions, tmp_path,
                                                                         ocr):
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant
    from services.tests.test_ams_w1_access_confirmation import scanner_lines

    lines = scanner_lines()
    results = run_golden_by_tenant(lines, tmp_path, _pack(), model=_model)  # per-case tenant
    assert set(results) == {"fptshop", "long_chau"}
    assert sum(len(engine.runs) for _, _, engine in results.values()) == len(lines) - 1
    assert_all_strict(results)
    for _, _, engine in results.values():
        for run in engine.runs.values():
            assert not [a for a in run["approvals"] if a["step_id"] == CONFIRM]
            rec = [s for s in run["steps"] if s.get("step_id", s.get("id")) == CONFIRM]
            assert rec and rec[-1]["status"] == "skipped", run["run_id"]


#: evidence of a chat run stopped at s06: the run mode was read, the ticket was read
CHAT_EVIDENCE = [{"conclusion": "outputs.s00_run_mode.rows_derived.0.chat",
                  "tools": ["jira.jira_get_issue"]}]


def _chat_case(base: dict, cid: str, approvals: list[dict], decisions: dict,
               evidence: list[dict] | None = None) -> str:
    """A golden case as a CHAT run: ticket = {key} only + the stamps dispatch.start_run puts
    on a chat run (``_trigger``, ``_on_behalf_of``)."""
    key = base["trigger"]["inputs"]["ticket"]["key"]
    case = {**base, "id": cid, "approvals": approvals,
            "trigger": {"type": "run", "inputs": {"ticket": {"key": key},
                                                  "_trigger": {"kind": "chat"},
                                                  "_on_behalf_of": ASKER}},
            "expect": {"decisions": decisions,
                       "evidence": evidence or base["expect"]["evidence"]}}
    return json.dumps(case, ensure_ascii=False)


def _golden_cases() -> tuple[str, dict[str, dict]]:
    lines = [ln for ln in GOLDEN.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return lines[0], {json.loads(ln)["id"]: json.loads(ln) for ln in lines[1:]}


ASK_BACK = "inc16_2_missing_return_order_asks_back"
HAND_OFF = "inc01_complete_hands_to_use_case"


def test_chat_run_rejected_writes_nothing(definitions, tmp_path, ocr):
    config, cases = _golden_cases()
    no_write = {"calls.jira-write.jira_add_comment": 0, "calls.jira-write.jira_update_issue": 0,
                "human_approvals": 1, "writes_before_approval": 0}
    lines = [config,
             _chat_case(cases[ASK_BACK], "chat_reject_ask_back",
                        [{"step_id": CONFIRM, "decision": "rejected", "as_user": "approver"}],
                        no_write, CHAT_EVIDENCE),
             _chat_case(cases[HAND_OFF], "chat_reject_hand_off",
                        [{"step_id": CONFIRM, "decision": "rejected", "as_user": "approver"}],
                        no_write, CHAT_EVIDENCE)]
    rc, scores, engine = _run(definitions, tmp_path, lines, "reject")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    for run in engine.runs.values():
        ran = {s.get("step_id", s.get("id")) for s in run["steps"]
               if s["status"] not in ("skipped",)}
        assert not ran & set(GATED), (run["run_id"], ran & set(GATED))
        assert [a["step_id"] for a in run["approvals"]] == [CONFIRM]
        assert run["outcome"] == "rejected"


def test_chat_run_with_only_the_key_runs_through_after_the_confirmation(definitions, tmp_path,
                                                                       ocr):
    """ticket = {key}: every step reads the ticket through s01a (no break); approved ⇒ the
    same result as the scanner case (ask-back comment / hand-off to the use case)."""
    config, cases = _golden_cases()
    ask = cases[ASK_BACK]["expect"]["decisions"]
    hand = cases[HAND_OFF]["expect"]["decisions"]
    lines = [config,
             _chat_case(cases[ASK_BACK], "chat_ask_back",
                        [{"step_id": CONFIRM, "decision": "approved", "as_user": "approver"},
                         {"step_id": "s04_approval", "decision": "approved",
                          "as_user": "approver"}],
                        {**ask, "human_approvals": 2}),
             _chat_case(cases[HAND_OFF], "chat_hand_off",
                        [{"step_id": CONFIRM, "decision": "approved", "as_user": "approver"}],
                        {**hand, "human_approvals": 1})]
    rc, scores, engine = _run(definitions, tmp_path, lines, "approve")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    runs = list(engine.runs.values())
    assert all(r["status"] != "failed" for r in runs), [r["error"] for r in runs]
    # s07c item_version on a chat run = s01a's updated (the chat ticket has no `updated`)
    act = runs[1]["outputs"]["s07c_action"]
    issue = cases[HAND_OFF]["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
    assert act["target_workflow"] == "wf_ams_inc_01_1"
    from services.runtime.executor import _resolve_value

    state = engine._state[runs[1]["run_id"]]
    step = next(s for s in state["compiled"].definition["steps"] if s["id"] == "s07c_action")
    assert "updated" not in state["vars"]["ticket"]
    # #2451: #2375 — item_version is s03v_requester_version's content version (sha256), not
    # the raw `updated`; on a chat run s03v reads s01a, so it is set and drives s07c
    version = state["vars"]["s03v_requester_version"]["rows_derived"][0]["version"]
    assert version.startswith("sha256:") and version != issue["updated"]
    assert _resolve_value(step["inputs"], state["vars"])["item_version"] == version


def test_chat_card_shows_ticket_use_case_missing_data_and_monitor():
    from services.runtime.tools.option_exclusions import card_text
    from services.runtime.workflow_resolve import _resolve

    vars_ = {"ticket": {"key": "TADS-1"}, "_on_behalf_of": ASKER,
             "s01a_jira_get_issue": {"summary": "Thiếu mã đơn trả", "status": "Open",
                                     "priority": "High", "reporter": "nv.mau02"},
             "s07a_project_key": {"rows_derived": [{"use_case": "INC-16.2",
                                                    "route_reason": "mã use case trên ticket"}]},
             "s07b_route": {"rows_mapped": [{"workflow_id": "wf_ams_inc_16_2"}]},
             "s03b_ask_reasons": {"rows_derived": [{"ask_text": "mã đơn trả hàng"}]},
             "s07d_fields": {"rows_derived": [{"monitor": "70480"}]}}
    card = card_text(_steps()[CONFIRM], vars_, _wf()["definition"], _resolve)
    text = card["summary"]
    for want in (f"Người hỏi: {ASKER}", "TADS-1", "Thiếu mã đơn trả", "INC-16.2", "wf_ams_inc_16_2",
                 "mã use case trên ticket", "mã đơn trả hàng", "Monitor: 70480", "Chạy không?"):
        assert want in text, want
    assert card["title"] == "Chạy tiếp ticket TADS-1 → INC-16.2?"  # #2521: the use case on the card
    assert "PL: quy trình tự kết luận sau khi kiểm (ghi lên Jira ở bước kết luận)" in text  # no configured PL yet


# ── who decides ────────────────────────────────────────────────────────────────


def test_s06_is_decided_by_ams_not_by_the_asker():
    """Pass 3: the asker (= initiator) is refused by SoD; another person holding ams.approver
    passes the role gate (the approve run above shows the run then goes on)."""
    from services.api.errors import AppException
    from services.api.routes_approvals import _assert_not_initiator, approver_role_required
    from services.tests._golden_fake_engine import realm_roles

    appr = {"approver_role": _steps()[CONFIRM]["approver_role"]}

    class _Store:
        def get_run(self, run_id):
            return {"run_id": run_id, "initiator": ASKER}

    class _P:
        def __init__(self, username):
            self.username = username
            self.roles = sorted(realm_roles().get(username, set()))

    with pytest.raises(AppException, match="APPROVAL_SELF_DECISION"):
        _assert_not_initiator(_Store(), "run_x", _P(ASKER), "appr_x")
    assert approver_role_required(appr, _P(ASKER)) == "ams.approver"  # no AMS role either
    _assert_not_initiator(_Store(), "run_x", _P(AMS), "appr_x")  # not the initiator
    assert approver_role_required(appr, _P(AMS)) == ""


def test_the_asker_cannot_decide_their_chat_card_on_the_engine(definitions, tmp_path, ocr):
    """The fake engine's decide door: the initiator's decision is refused, s06 stays pending."""
    config, cases = _golden_cases()
    lines = [config, _chat_case(cases[HAND_OFF], "chat_self_decide",
                                [{"step_id": CONFIRM, "decision": "approved",
                                  "as_user": "requester"}],
                                {"human_approvals": 1}, CHAT_EVIDENCE)]
    from services.tests._golden_fake_engine import run_golden

    golden = tmp_path / "self.jsonl"
    golden.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rc, scores, engine = run_golden(golden, tmp_path / "out_self", definitions, tenant=TENANT,
                                    model=_model)
    assert rc == 1
    assert "initiator may not decide" in str(scores["cases"][0]["error"])
    run = next(iter(engine.runs.values()))
    assert [(a["step_id"], a["status"]) for a in run["approvals"]] == [(CONFIRM, "pending")]


def test_fads_sr231_chat_hands_off_the_comment_number_only_after_ams_confirmation():
    from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks, compile_workflows
    from services.tests.test_ams_w1_access_confirmation import _model as intake_model

    header, cases = _golden_cases()
    case = cases["sr231_comment_so_dispatch_only_dedicated"]
    config = json.loads(header)["golden_config"]
    tenant = "fptshop"
    definitions = compile_workflows(_pack(), tenant)
    for decision in ("approved", "rejected"):
        mocks = GoldenMocks(config["mock_servers"])
        mocks.state("jira").seed_records(case["mock"]["records"]["jira"])
        engine = GoldenEngine(definitions, mocks, tenant=tenant, model=intake_model)
        response = engine._start({"workflow_id": f"{WF}.{tenant}", "inputs": {
            "ticket": {"key": case["trigger"]["inputs"]["ticket"]["key"]},
            "_trigger": {"kind": "chat"}, "_on_behalf_of": ASKER,
        }}, ASKER)
        run = engine.runs[response.json()["run_id"]]
        (card,) = run["approvals"]
        assert card["step_id"] == CONFIRM and card["approver_role"] == "ams.approver"
        assert "s07c_order_action" not in run["outputs"]
        reply = engine._decide(card["approval_id"], {"status": decision}, AMS)
        assert reply.status_code == 200
        assert not mocks.state("jira-write").stats()["writes"]
        assert "s07c_action" not in run["outputs"]
        hand = run["outputs"].get("s07c_order_action")
        if decision == "approved":
            assert hand["target_workflow"] == "wf_ams_sr_23_1"
            assert not hand["inputs"].get("order_code")  # #3354: SR-23.1 reads its own code (required_in_use_case), W1-01 passes none
        else:
            assert hand is None
