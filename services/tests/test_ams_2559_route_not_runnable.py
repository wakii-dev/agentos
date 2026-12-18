"""#2559 — a ticket whose route workflow cannot run in the ticket's tenant degrades to AMS's hand.

W1-01 ``s07b_route`` reads ``table_lookup@1.1.0``: the lookup is followed by the platform op
``target_readiness`` (THE hand-off rule: tenant, then ``published``). A target that is not published
(``not_published``: tested / archived) or not installed in the run's tenant (``not_found``) becomes
an exact LEFT-ONLY row — the existing "no route" state the 23 consumers already handle — plus the
cause. Nothing else changes: no card, no comment, no hand-off, no other workflow picked; the run
ends ``degraded`` with exactly ONE route sentence in business Vietnamese.

Offline, no DB: the real interpreter runs the compiled W1-01 steps; the ``workflows`` table is the
golden double (``_golden_fake_workflows``); the terminal sentences come from ``specs.run_terminal``.
Red when reverted: see the table in the report (``s07b_route`` back to 1.0.0, a degrade case or its
``and not skip`` dropped, ``route_cause`` dropped from ``use_case_unknown``, ...).
"""
from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import pytest

from services.tests import _golden_fake_engine as engine
from services.tests._golden_fake_workflows import WorkflowStore, pack_rows

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
LIBRARY = PACKS / "library-table.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
WF = "wf_ams_w1_01"

NOT_PUBLISHED = ("Quy trình xử lý cho mã {uc} chưa được phát hành — AMS chọn quy trình và chạy "
                 "tay.")  # #2939: the cause is the release state, not the project
NOT_FOUND = ("Quy trình xử lý cho mã {uc} chưa được cài đặt cho dự án {pk} — AMS chọn quy trình "
             "và chạy tay.")
NO_ROUTE = ("Chưa nhận diện được quy trình xử lý cho ticket này ({why}) — AMS chọn quy trình "
            "và chạy tay.")
TRACKED = ("Ticket đã giao team dự án (nhãn {label}) và đang Re-Open — không tự chạy lại; muốn "
           "kiểm lại thì chạy tay từ chat.")
MONITOR_MISSING = "Ticket chưa có Monitor — đã chuyển AMS gắn Monitor."
MISSING_INFO = ("Ticket còn thiếu thông tin — đã hỏi lại requester, chưa chuyển sang workflow "
                "use case.")
#: words a person on AMS must never read in the route sentence (the cause is technical)
BANNED = re.compile(r"archived|tested|published|tenant|workflow|wf_|TargetNot|not_found|"
                    r"not_published|id\b", re.I)
UC, PK, LABEL = "SR-02.1", "VADS", "ams-team-vads"


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _definition(tenant: str = "long_chau") -> dict:
    return engine.compile_workflows(_pack(), tenant)[f"{WF}.{tenant}"].definition


def _step(step_id: str, tenant: str = "long_chau") -> dict:
    return next(s for s in _definition(tenant)["steps"] if s["id"] == step_id)


def _routes() -> dict[str, str]:
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_use_case_routes")
    return {r["use_case"]: r["workflow_id"] for r in table["rows"] if r["workflow_id"]}


def _store(**status: str | None) -> WorkflowStore:
    """The ``workflows`` double + overrides ``{row id: status|None}`` (``.`` written as ``__``)."""
    store = WorkflowStore()
    store.seed_records([{"id": k.replace("__", "."), "status": v} for k, v in status.items()])
    return store


def _route(use_case: str, tenant: str, store: WorkflowStore | None, step_id: str = "s07b_route",
           ) -> dict:
    """The REAL ``s07b_route`` step (compiled spec, the pack's own table) for one ticket."""
    from services.runtime.executor import _resolve_value

    step = _step(step_id, tenant)
    vars_ = {"s07a_project_key": {"rows_derived": [{"use_case": use_case}]}}
    data = _resolve_value(step["inputs"], vars_, fail_loud=True)
    extra = {"tenant_id": tenant, **({"store": store} if store is not None else {})}
    return engine._interpret(step["config"]["skill_spec"], data, "r1", step_id, extra)["rows_mapped"][0]


# ── (1) the op on the real route step: one decision per cause ───────────────────────────────────


def test_a_published_target_keeps_its_route_and_writes_empty_columns():
    row = _route("INC-01.1", "long_chau", _store())
    assert row["workflow_id"] == "wf_ams_inc_01_1" == _routes()["INC-01.1"]
    assert (row["target_cause"], row["target_unready_id"]) == ("", "")
    assert row["_join_status"] == "both"


@pytest.mark.parametrize("status", ["archived", "tested", "draft"])
def test_a_target_that_is_not_published_in_the_tenant_blanks_the_route(status):
    row = _route(UC, "long_chau", _store(wf_ams_sr_02_1__long_chau=status))
    assert not row["workflow_id"]
    assert (row["target_cause"], row["target_unready_id"]) == ("not_published", "wf_ams_sr_02_1")
    assert row["use_case"] == UC and row["_join_status"] == "left_only"


def test_a_target_that_is_not_installed_in_the_tenant_blanks_the_route():
    # the pack deploys wf_ams_sr_02_1 to fptshop only: no row at all in long_chau
    row = _route(UC, "long_chau", _store())
    assert not row["workflow_id"] and row["target_cause"] == "not_found"
    # ... and another tenant's published copy never makes the run's tenant ready
    row = _route(UC, "long_chau", _store(wf_ams_sr_02_1__fptshop="published"))
    assert row["target_cause"] == "not_found"
    # the same ticket in the tenant that has it published keeps its route
    assert _route(UC, "fptshop", _store())["workflow_id"] == "wf_ams_sr_02_1"


def test_an_unready_row_is_the_exact_left_only_row_a_missing_route_already_is():
    unready = _route(UC, "long_chau", _store(wf_ams_sr_02_1__long_chau="archived"))
    no_row = _route("XX-99.9", "long_chau", _store())
    assert not no_row["workflow_id"] and no_row["target_cause"] == ""
    assert {k: v for k, v in unready.items() if k not in ("use_case", "target_unready_id", "target_cause")} \
        == {k: v for k, v in no_row.items() if k not in ("use_case", "target_unready_id", "target_cause")}


def test_version_1_0_0_callers_never_see_the_op():
    """A usage of table_lookup@1.0.0 needs no store, writes no readiness column, and keeps its route."""
    from services.runtime.skills.contract_trial import bind_usage

    entry = next(e for e in json.loads(LIBRARY.read_text("utf-8"))["skills"]
                 if (e["skill_id"], e["version"]) == ("table_lookup", "1.0.0"))
    spec = bind_usage(entry, {"left_on": ["use_case"], "right_on": ["use_case"]})
    reference = [{"use_case": UC, "workflow_id": "wf_ams_sr_02_1"}]
    out = engine._interpret(spec, {"rows": [{"use_case": UC}], "reference": reference}, "r", "s",
                            {"tenant_id": "long_chau"})["rows_mapped"][0]
    assert out == {"use_case": UC, "workflow_id": "wf_ams_sr_02_1", "_join_status": "both"}


def test_the_readiness_op_is_loud_without_a_store():
    from services.runtime.operations.base import OperationError

    with pytest.raises(Exception) as err:
        _route(UC, "long_chau", None)
    assert isinstance(err.value, OperationError) or "target_readiness" in str(err.value)


# ── (2) the skill: 1.1.0 = the 1.0.0 lookup + the op; nobody else moves ─────────────────────────


def _skills(version: str) -> dict:
    return next(e for e in json.loads(LIBRARY.read_text("utf-8"))["skills"]
                if (e["skill_id"], e["version"]) == ("table_lookup", version))


def test_the_1_1_0_merge_op_equals_the_1_0_0_merge_op():
    old, new = _skills("1.0.0")["spec"]["operations"], _skills("1.1.0")["spec"]["operations"]
    assert new[0] == old[0] and len(old) == 1
    assert [(o["id"], o["kind"], o["input_ref"]) for o in new[1:]] == [
        ("readiness", "target_readiness", ["lookup", "rows"])]
    assert new[1]["params"] == {"workflow_column": "${workflow_column}"}
    required = [p["name"] for p in _skills("1.1.0")["parameters"] if p["required"]]
    assert required == ["left_on", "right_on"]  # workflow_column is OPTIONAL: a compatible minor (R-20)
    assert next(p for p in _skills("1.1.0")["parameters"] if p["name"] == "workflow_column")["default"] == "workflow_id"
    from services.runtime.skills.versioning import infer_bump

    assert infer_bump(_skills("1.0.0")["spec"], _skills("1.1.0")["spec"]) == "minor"
    assert "library_key" not in json.dumps(_skills("1.1.0")["spec"].get("provenance"))  # generator keeps 1.0.0
    assert _skills("1.0.0")["spec"]["outputs"] == _skills("1.1.0")["spec"]["outputs"]


def _usages(node):
    if isinstance(node, dict):
        ref = node.get("skill_ref")
        if isinstance(ref, dict) and ref.get("skill_id") == "table_lookup":
            yield node
        for v in node.values():
            yield from _usages(v)
    elif isinstance(node, list):
        for v in node:
            yield from _usages(v)


def test_only_the_w1_01_route_step_uses_table_lookup_1_1_0():
    found = {}
    for path in sorted(PACKS.rglob("*.json")):
        for usage in _usages(json.loads(path.read_text("utf-8"))):
            version = usage["skill_ref"]["version"]
            if version != "1.0.0":
                found[f"{path.relative_to(PACKS)}::{usage.get('id')}"] = (
                    version, usage["params"].get("workflow_column"))
    assert found == {"ams-w1-ticket-coordination.json::s07b_route": ("1.1.0", "workflow_id")}


def test_every_route_workflow_exists_in_some_pack():
    """A typo or a seed lag in the route table would degrade as not_installed, never crash."""
    installed = {row["canonical"] for row in pack_rows().values()}
    assert sorted(set(_routes().values()) - installed) == []


# ── (3) the terminal sentence: one ROUTE sentence per case, never with the old one ──────────────


def _vars(*, route: bool, cause: str, skip: int, monitor_missing: int, reassign: int = 0,
          blocked: int = 1) -> dict:
    return {
        "s03_evaluator": {"verdict": {"blocked": blocked}},
        "s07a_project_key": {"rows_derived": [{"use_case": UC, "project_key": PK,
                                               "route_reason": "mã use case không có trong bảng quy trình"}]},
        "s07b_route": {"rows_mapped": [{"use_case": UC, "target_cause": cause,
                                        "workflow_id": "wf_ams_inc_01_1" if route else None}]},
        "s01t_tracking": {"rows_derived": [{"skip": skip, "tracked_label": LABEL}]},
        "s01a_jira_get_issue": {"status": "Open"},
        "s07d_fields": {"rows_derived": [{"applies": 1 if monitor_missing or reassign else 0,
                                          "monitor": "" if monitor_missing else "70480",
                                          "monitor_reassign": reassign, "monitor_prev": "55555"}]},
    }


def _reasons(vars_: dict, step_id: str = "s07c_action") -> list[str]:
    from services.runtime.specs.run_terminal import degrade_causes

    step = _step(step_id)
    return [t for t, _ in degrade_causes(
        [step], {step_id: {"skipped": True, "guard": step.get("guard")}}, vars_=vars_)]


def _expected(*, route: bool, cause: str, skip: int, monitor_missing: int, blocked: int) -> list[str]:
    """The oracle of the table: what AMS must read, in order."""
    if skip:
        return [TRACKED.format(label=LABEL)]
    out = []
    if not route:
        out.append({"": NO_ROUTE.format(why="mã use case không có trong bảng quy trình"),
                    "not_published": NOT_PUBLISHED.format(uc=UC, pk=PK),
                    "not_found": NOT_FOUND.format(uc=UC, pk=PK)}[cause])
    if monitor_missing:
        out.append(MONITOR_MISSING)
    if route and blocked and not monitor_missing:
        out.append(MISSING_INFO)
    return out or ["Chưa chuyển sang quy trình xử lý."]  # the step's own reason when no case fires


CASES = [(route, cause, skip, miss, blocked)
         for route, cause, skip, miss, blocked in itertools.product(
             (True, False), ("", "not_published", "not_found"), (0, 1), (0, 1), (0, 1))
         if route is False or cause == ""]  # a route and a cause never come together (the op blanks it)


@pytest.mark.parametrize(("route", "cause", "skip", "miss", "blocked"), CASES)
def test_the_terminal_case_truth_table(route, cause, skip, miss, blocked):
    vars_ = _vars(route=route, cause=cause, skip=skip, monitor_missing=miss, blocked=blocked)
    got = _reasons(vars_)
    assert got == _expected(route=route, cause=cause, skip=skip, monitor_missing=miss, blocked=blocked)
    route_sentences = [t for t in got if t.startswith(("Quy trình xử lý cho mã", "Chưa nhận diện được quy trình"))]
    assert len(route_sentences) == (1 if not route and not skip else 0)  # exactly ONE route sentence
    for text in route_sentences[:1] if cause else []:
        assert not BANNED.search(text) and "Chưa nhận diện được" not in text, text


def test_an_unrunnable_target_on_a_reopened_tracked_ticket_says_only_that_it_is_tracked():
    for cause in ("not_published", "not_found"):
        vars_ = _vars(route=False, cause=cause, skip=1, monitor_missing=1)
        assert _reasons(vars_) == [TRACKED.format(label=LABEL)]


def test_the_exam_and_order_copies_stay_silent_off_the_route():
    for step_id in ("s07c_exam_action", "s07c_order_action"):
        for cause in ("", "not_published", "not_found"):
            assert _reasons(_vars(route=False, cause=cause, skip=0, monitor_missing=0), step_id) == []


@pytest.mark.parametrize(("cause", "text"), [("not_published", NOT_PUBLISHED), ("not_found", NOT_FOUND)])
def test_the_sentence_is_business_vietnamese_and_names_the_code_and_the_project(cause, text):
    sentence = _reasons(_vars(route=False, cause=cause, skip=0, monitor_missing=0, blocked=0))[0]
    assert sentence == text.format(uc=UC, pk=PK)
    assert not BANNED.search(sentence) and "Chưa nhận diện được" not in sentence
    assert sentence.endswith("AMS chọn quy trình và chạy tay.")


def test_an_unrunnable_target_gets_no_card_no_comment_no_hand_off():
    steps = {s["id"]: s for s in _definition()["steps"]}
    from services.runtime.specs.guard import eval_guard_tristate

    vars_ = _vars(route=False, cause="not_published", skip=0, monitor_missing=0)
    vars_["s05a_ask_text"] = {"rows_derived": [{"posted_before": 0}]}
    for sid in ("s04_approval", "s05_jira_add_comment", "s07c_action", "s07c_exam_action", "s07c_order_action"):
        assert eval_guard_tristate(steps[sid]["guard"], vars_) is False, sid


# ── (4) the evaluator: a recognised code is never "chưa nhận diện được use case" ────────────────

FACTS = ("missing_fields", "route_workflow", "route_cause", "confirm_quote", "confirmer",
         "confirmer_is_reporter", "approval_word", "quote_in_confirmer_comment", "target_username",
         "jira_user_name", "jira_never_logged_in", "jira_state", "confluence_state", "any_system_ready")


def _verdict(**facts) -> dict:
    step = _step("s03_evaluator")
    assert set(step["inputs"]["facts"][0]) == set(FACTS)
    row = {f: None for f in FACTS} | facts
    return engine._interpret(step["config"]["skill_spec"], {"facts": [row]}, "r", "s03",
                             {"tenant_id": "long_chau"})["verdict"]


def test_the_evaluator_names_the_unavailable_route_not_an_unknown_use_case():
    got = _verdict(route_workflow="", route_cause="not_published")
    assert got["by_check"]["use_case_unavailable"] == 1 and got["by_check"]["use_case_unknown"] == 0
    assert got["blocked"] == 1
    assert got["reasons"] == ["mã use case của phiếu chưa có quy trình đang áp dụng cho dự án này"]
    got = _verdict(route_workflow="", route_cause="not_found")
    assert got["by_check"]["use_case_unavailable"] == 1


@pytest.mark.parametrize("cause", ["", None])
def test_no_route_and_no_cause_is_still_an_unknown_use_case(cause):
    """null (a column an older 1.0.0 run never wrote) reads as '' — the 1.0.0 behaviour."""
    got = _verdict(route_workflow="", route_cause=cause)
    assert got["by_check"]["use_case_unknown"] == 1 and got["by_check"]["use_case_unavailable"] == 0
    assert got["reasons"] == ["chưa nhận diện được use case"]


def test_a_route_is_neither_unknown_nor_unavailable():
    got = _verdict(route_workflow="wf_ams_inc_01_1", route_cause="")
    assert got["by_check"]["use_case_unknown"] == 0 and got["by_check"]["use_case_unavailable"] == 0


def test_the_ticket_note_of_the_w1_02_card_carries_the_unavailable_reason():
    reasons = _verdict(route_workflow="", route_cause="not_published")["reasons"]
    step = _step("s03b_ask_reasons")
    row = {"rules": [], "present": [], "reasons": reasons, "missing_hit": 0, "mention": "",
           "key": "VADS-1", "route_note": "", "styles": [], "use_case": UC, "reporter_name": "x",
           "unlisted_note": ""}
    note = engine._interpret(step["config"]["skill_spec"], {"rows": [row]}, "r", "s03b",
                             {"tenant_id": "long_chau"})["rows_derived"]["records"][0]["ask_text"]
    assert "mã use case của phiếu chưa có quy trình đang áp dụng cho dự án này" in note
    assert "chưa nhận diện được use case" not in note


# ── (5) the golden: exactly these cases end on a route sentence, each says why ──────────────────

READINESS = "outputs.s07b_route.rows_mapped.0.target_cause"


def _cases() -> list[dict]:
    return [json.loads(ln) for ln in GOLDEN.read_text("utf-8").splitlines()[1:] if ln.strip()]


def test_only_the_intended_goldens_end_on_a_route_sentence_and_each_asserts_the_check():
    flagged = {c["id"]: c for c in _cases() if c["expect"]["decisions"].get(READINESS)}
    assert sorted(flagged) == sorted([
        # #2618: the old sr021v VADS case left this set — its VADS keywords now win inside
        # group SR-02 (kw > code) and it hands to wf_ams_sr_02_1_vac instead of degrading.
        "route_other_use_case_with_30298_number_keeps_its_route",         # FADS · not installed
        "route_inc04_1_tested_is_not_published", "route_inc04_2_tested_is_not_published",
        "route_sr05_1_archived_on_fptshop_is_not_published",
        "route_sr17_1_archived_on_fptshop_is_not_published"])
    for cid, case in flagged.items():
        d = case["expect"]["decisions"]
        cause = d[READINESS]
        assert d["run.status"] == "degraded" and d["steps.s07c_action.status"] == "skipped", cid
        assert d["outputs.s03_evaluator.verdict.by_check.use_case_unavailable"] == 1, cid
        assert d["outputs.s03_evaluator.verdict.by_check.use_case_unknown"] == 0, cid
        assert d["outputs.s07b_route.rows_mapped.0.workflow_id"] is None, cid
        assert d["calls.jira-write.jira_add_comment"] == 0 and d["human_approvals"] == 0, cid
        uc, pk = d["outputs.s07a_project_key.rows_derived.0.use_case"], case["trigger"]["inputs"]["ticket"]["key"].split("-")[0]
        assert d["run.error"].startswith((NOT_PUBLISHED if cause == "not_published" else NOT_FOUND).format(uc=uc, pk=pk)), cid


def test_the_vads_case_and_its_fads_twin_each_hand_to_their_lane():
    """#2618 (kw wins inside the group): the VADS case now hands to the vaccine lane
    ``wf_ams_sr_02_1_vac`` — the VADS «check thao tác đơn» rules beat the ticket's
    SR-02.1 code, which is kept in ``route_note``. The archived ICT lane override stays
    in place: it no longer decides the outcome, it only proves the pick is keyword-made.
    The FADS twin keeps the ICT hand-off to ``wf_ams_sr_02_1``."""
    by_id = {c["id"]: c for c in _cases()}
    flip = by_id["sr021v_vads_keywords_route_to_the_vaccine_workflow"]
    twin = by_id["sr021v_explicit_sr021_code_on_fads_keeps_the_ict_hand_off"]
    assert flip["workflows"] == [{"id": "wf_ams_sr_02_1.long_chau", "status": "archived"}]
    assert (flip["tenant"], twin["tenant"]) == ("long_chau", "fptshop")
    f = flip["expect"]["decisions"]
    assert f["outputs.s07b_route.rows_mapped.0.workflow_id"] == "wf_ams_sr_02_1_vac" and f[READINESS] == ""
    assert f["steps.s07c_exam_action.status"] == "succeeded"
    assert f["outputs.s07a_project_key.rows_derived.0.use_case_code_norm"] == "SR-02.1"
    d = twin["expect"]["decisions"]
    assert d["outputs.s07b_route.rows_mapped.0.workflow_id"] == "wf_ams_sr_02_1" and d[READINESS] == ""
    assert d["steps.s07c_action.status"] == "succeeded"


def test_a_workflow_override_row_of_a_case_belongs_to_the_cases_tenant():
    for case in _cases():
        for row in case.get("workflows", []):
            assert row["id"].rsplit(".", 1)[1] == case["tenant"], case["id"]


def test_a_ticket_key_with_overrides_is_unique_in_the_golden():
    """The engine seeds a case's ``workflows`` by the ticket key of the run: a second case with
    the same key would silently share (or lose) them."""
    keys = [c["trigger"]["inputs"]["ticket"]["key"] for c in _cases()]
    for case in _cases():
        if case.get("workflows"):
            assert keys.count(case["trigger"]["inputs"]["ticket"]["key"]) == 1, case["id"]


def test_the_three_route_sentences_are_pairwise_distinct():
    old = NO_ROUTE.format(why="mã use case không có trong bảng quy trình")
    sentences = {NOT_PUBLISHED.format(uc=UC, pk=PK), NOT_FOUND.format(uc=UC, pk=PK), old}
    assert len(sentences) == 3
    assert "ghi trên phiếu" not in NOT_PUBLISHED  # untrue when the use case came from keywords


def test_no_ams_visible_string_of_this_change_says_ghi_tren_phieu():
    """The use case may come from keywords: «ghi trên phiếu» would be untrue. Every sentence AMS reads
    from this change (degrade cases, evaluator reasons, goldens' run.error) is free of it."""
    pack_steps = {s["id"]: s for w in _pack()["workflows"] if w["id"] == WF for s in w["definition"]["steps"]}
    texts = [c["reason"] for c in pack_steps["s07c_action"]["degrade_when_skipped"]["cases"]]
    texts += [c["reason"] for c in pack_steps["s03_evaluator"]["params"]["checks"]]
    texts += [str(c["expect"]["decisions"].get("run.error") or "") for c in _cases()]
    assert [t for t in texts if "ghi trên phiếu" in t] == []
