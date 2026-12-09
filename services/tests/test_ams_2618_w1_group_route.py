"""#2618 — spec ams-w1-01-group-route (owner decision item 135, case FADS-53225):
W1-01 recognises the use-case GROUP from the ticket code first, then scores
keywords only inside that group (``ams_use_case_route`` 1.2.2, W1-01 1.100.4 — the
review fixes of MR !1137 are pinned in ``test_ams_2618_w1_route_review``).

Decisions pinned here (each through the pack's own ``s07a_project_key`` params on
the real ``column_derive`` op + ``ExprEngine``, the pack's real tables — no DB):

* group from the code: ``INC-12.01`` / ``inc_12.1`` / ``[INC-12]`` / ``INC 12`` /
  ``INC-02.2 1.3.0 E2E-1`` all give ``INC-NN`` (the trailing junk keeps the head);
* inside the group only that group's rows score; a unique top wins even when it
  differs from the code — the code is noted on ``route_note`` (decision 3);
* no keyword pick in the group ⇒ the normalised code is the fallback when it
  canonically matches a route-table key (``SR-24.01`` and ``SR-02.1-VAC`` stay
  verbatim keys — canon never collapses them to ``SR-24.1`` / ``SR-02.1``);
* still nothing ⇒ ``use_case = ''`` with «đã nhận nhóm <nhóm> nhưng chưa xác định
  được use case con» — AMS picks (a tie adds «mơ hồ giữa A / B», decision OQ-3);
* a code no group can be read from (``E2E-1``, ``XYZ``) is treated as NO code —
  whole-table scoring + a note, never a winning «code» (decision OQ-1);
* no code on the ticket: whole-table scoring exactly as 1.1.0 (decision 5).

Red when reverted: the same FADS-53225 row under the still-shipped 1.1.0 keeps
``use_case = INC-12.01`` — not a route-table key, so s07b left-joins to nothing
and the run degrades «mã use case không có trong bảng quy trình».
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_s1_w1_pack import _pack, _table, effective_step

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
AUTHORING = PACKS / "authoring" / "ams-w1-ticket-coordination.json"
LIB = PACKS / "library-ams-intake.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
W1_01 = "wf_ams_w1_01"

TOPUP = "Đơn thẻ nạp pending"                       # INC-12.1 (score 3, no shop 30298)
COD_30298 = "phiếu thu hộ shop 30298 đang xử lý"    # INC-12.4 (thu hộ + shop 30298)
NOTHING = "Kiểm tra giúp em"                         # no keyword of any use case
#: the two no-code regressions the spec keeps (FADS-51179 / FADS-51180 shapes)
NO_CODE = ["Đơn thẻ nạp chưa hoàn tất",
           "Thẻ nạp đang xử lý, chưa có kết quả cho đơn 99001000000000000000001"]
#: spellings of the same group the owner accepted (decision 1)
GROUP_SPELLINGS = ["INC-12.01", "inc_12.1", "[INC-12]", "INC 12", "inc-12.1", "INC-12"]
#: a code carrying junk behind it still yields its head (decision 6 / OQ-2)
JUNKED = "INC-02.2 1.3.0 E2E-1"


def _wf(pack: dict) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == W1_01)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_pack())["definition"]["steps"]}


def _rules() -> list[dict]:
    return _table(_pack(), "ams_use_case_keywords")


def _routes() -> list[dict]:
    return _table(_pack(), "ams_use_case_routes")


def _derived(key: str, text: str, code: str, rules: list | None = None,
             route_keys: list | None = None) -> dict:
    """``s07a_project_key`` on one synthetic ticket — the pack's derivations, real op."""
    row = {"key": key, "text": text, "use_case_code": code, "target_user": "",
           "comments": None, "attachments": None,
           "kw_rules": _rules() if rules is None else rules,
           "route_keys": _routes() if route_keys is None else route_keys}
    step = effective_step(_steps()["s07a_project_key"])
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


# ── wiring: version, skill pin, the new input ───────────────────────────────────


def test_s07a_binds_the_group_route_skill_and_feeds_the_route_keys():
    auth = json.loads(AUTHORING.read_text("utf-8"))
    assert _wf(_pack())["version"] == auth["workflows"][W1_01]["version"] == "1.109.3"  # #2681: W1-01 1.107.0 (route@1.3.0 + issue_type/variants, trên 1.106.0 của ci)
    step = _steps()["s07a_project_key"]
    assert step["skill_ref"] == {"skill_id": "ams_use_case_route", "version": "1.3.0"}
    inputs = step["inputs"]["rows"][0]
    assert inputs["route_keys"] == "${table.ams_use_case_routes}"
    assert inputs["kw_rules"] == "${table.ams_use_case_keywords}"
    # 1.2.2 (group route) + 1.3.0 (#2681 variants) ship in the library next to the versions the other packs still pin (1.2.0
    # lived only on this branch — never on ci — and is replaced, not kept)
    versions = [(s["skill_id"], s["version"])
                for s in json.loads(LIB.read_text("utf-8"))["skills"]]
    for kept in (("ams_use_case_route", "1.0.0"), ("ams_use_case_route", "1.1.0"),
                 ("ams_use_case_route", "1.2.2")):
        assert kept in versions
    assert not {("ams_use_case_route", "1.2.0"), ("ams_use_case_route", "1.2.1")} & set(versions)


# ── decision 1: the group comes from the code first ────────────────────────────


@pytest.mark.parametrize("code", GROUP_SPELLINGS)
def test_every_accepted_spelling_yields_the_group(code):
    got = _derived("FADS-1", NOTHING, code)
    assert got["use_case_group"] == "INC-12", code


def test_no_code_and_no_group_scorable_code_leave_the_group_blank():
    for code in ("", "E2E-1", "XYZ", "N/A", "12.1"):
        assert _derived("FADS-1", TOPUP, code)["use_case_group"] == "", code


# ── decisions 2+3: keywords inside the group beat the code ─────────────────────


def test_the_root_case_inc_12_01_routes_to_inc_12_1():
    """FADS-53225: «[INC-12.01] …thẻ nạp…» degraded on 1.97.0; now INC-12.1."""
    got = _derived("FADS-53225", "[AI Test] [INC-12.01] Đơn thẻ nạp pending", "INC-12.01")
    assert (got["use_case_group"], got["use_case"]) == ("INC-12", "INC-12.1")
    assert got["use_case_code_norm"] == "INC-12.1"   # canon: the real table key
    assert got["route_reason"] == got["route_note"] == ""


def test_keywords_win_over_a_different_code_and_the_code_is_noted():
    got = _derived("FADS-1", TOPUP, "INC-12.2")
    assert got["use_case"] == "INC-12.1"
    assert "Ticket ghi mã INC-12.2 nhưng nội dung chỉ ra INC-12.1" in got["route_note"]


def test_shop_30298_splits_inc_12_into_inc_12_4():
    got = _derived("FADS-2", COD_30298, "INC-12")
    assert (got["use_case_group"], got["use_case"]) == ("INC-12", "INC-12.4")


def test_a_keyword_outside_the_group_cannot_win():
    """«thu hộ + shop 30298» out-scores anything INC-02's rows could add — the
    INC-02 code must not stop the INC-12 rows from scoring, and vice versa."""
    got = _derived("FADS-3", COD_30298, "INC-02")
    assert got["use_case"] == "" and got["use_case_group"] == "INC-02"
    assert got["route_reason"].startswith("đã nhận nhóm INC-02")


# ── decision 4: the code is the fallback — via a real table key ────────────────


@pytest.mark.parametrize(("code", "want"), [
    ("SR-24.01", "SR-24.01"),   # the table key is verbatim «SR-24.01», not SR-24.1
    ("SR-02.1", "SR-02.1"),     # … and SR-02.1 never collapses into SR-02.1-VAC
    ("SR-02.1-VAC", "SR-02.1-VAC"),
    ("INC-19.01", "INC-19.1"),  # canon: «19.01» means the table's «INC-19.1»
])
def test_a_table_exact_code_is_the_fallback_when_keywords_say_nothing(code, want):
    got = _derived("FADS-4", NOTHING, code)
    assert (got["use_case"], got["use_case_code_in_table"]) == (want, want)
    assert "theo mã trên ticket" in got["route_note"]


def test_junk_behind_the_code_keeps_its_head_as_the_fallback():
    """OQ-2: «INC-02.2 1.3.0 E2E-1» — group INC-02, no keywords ⇒ INC-02.2 + note."""
    got = _derived("FADS-6", NOTHING, JUNKED)
    assert (got["use_case_group"], got["use_case_code_norm"]) == ("INC-02", "INC-02.2")
    assert got["use_case"] == "INC-02.2" and "mã kèm phần dư" in got["route_note"]


def test_a_code_in_table_breaks_a_keyword_tie():
    """Tie inside the group + a usable code ⇒ the code resolves it (decision 4)."""
    tie = [{"use_case": "INC-12.1", "all_of": ["thẻ nạp"], "weight": 2, "project": ""},
           {"use_case": "INC-12.2", "all_of": ["thẻ nạp"], "weight": 2, "project": ""}]
    got = _derived("FADS-7", TOPUP, "INC-12.1", rules=tie)
    assert (got["use_case"], got["use_case_code_in_table"]) == ("INC-12.1", "INC-12.1")


# ── decision 4 tail + OQ-3: nothing usable ⇒ AMS picks, the reason names the group ──


def test_a_group_only_code_degrades_with_the_group_reason():
    got = _derived("FADS-8", NOTHING, "INC-99.1")
    assert got["use_case"] == ""
    assert got["route_reason"] == \
        "đã nhận nhóm INC-99 nhưng chưa xác định được use case con"
    assert "AMS chọn quy trình và chạy tay" in got["route_note"]


def test_a_known_group_without_keywords_degrades_the_same_way():
    got = _derived("FADS-8", NOTHING, "INC-12")
    assert got["use_case"] == ""
    assert got["route_reason"] == \
        "đã nhận nhóm INC-12 nhưng chưa xác định được use case con"


def test_a_keyword_tie_in_the_group_names_the_contenders():
    """OQ-3: equal scores inside the group ⇒ «mơ hồ giữa A / B» in the reason."""
    tie = [{"use_case": "INC-12.1", "all_of": ["thẻ nạp"], "weight": 2, "project": ""},
           {"use_case": "INC-12.2", "all_of": ["thẻ nạp"], "weight": 2, "project": ""}]
    got = _derived("FADS-9", TOPUP, "INC-12.9", rules=tie)
    assert got["use_case"] == ""
    assert got["route_reason"] == ("đã nhận nhóm INC-12 nhưng chưa xác định được use "
                                   "case con (mơ hồ giữa INC-12.1 / INC-12.2 — điểm từ "
                                   "khoá bằng nhau)")


# ── OQ-1 + decision 5: unreadable / absent code ⇒ whole-table scoring ──────────


@pytest.mark.parametrize("code", ["E2E-1", "XYZ"])
def test_an_unparseable_code_scores_the_whole_table_and_is_noted(code):
    got = _derived("FADS-10", TOPUP, code)
    assert (got["use_case_group"], got["use_case"]) == ("", "INC-12.1")
    assert f"Mã trên ticket ({code}) không đọc được" in got["route_note"]


@pytest.mark.parametrize("text", NO_CODE)
def test_no_code_keeps_the_1_1_0_whole_table_behaviour(text):
    got = _derived("FADS-11", text, "")
    assert (got["use_case_group"], got["use_case"], got["route_note"]) == \
        ("", "INC-12.1", "")


def test_a_row_without_route_keys_behaves_like_1_1_0():
    """Compatibility: a caller not feeding ``route_keys`` still scores keywords
    (the code fallback simply has nothing to check — no hard failure)."""
    row = {"key": "FADS-12", "text": TOPUP, "use_case_code": "INC-12.01",
           "target_user": "", "comments": None, "attachments": None,
           "kw_rules": _rules()}
    step = effective_step(_steps()["s07a_project_key"])
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    got = out.iloc[0].to_dict()
    assert (got["use_case_group"], got["use_case"]) == ("INC-12", "INC-12.1")


def test_the_pick_is_always_a_route_table_key_or_empty():
    """Downstream contract for s07b_route's verbatim left-join: every non-empty
    ``use_case`` — keyword pick or code fallback — exists in the table."""
    keys = {r["use_case"] for r in _routes()}
    for key, text, code in [("FADS-1", TOPUP, "INC-12.2"), ("FADS-2", COD_30298, "INC-12"),
                            ("TADS-3", NOTHING, "SR-24.01"), ("FADS-4", NOTHING, JUNKED),
                            ("FADS-5", TOPUP, "E2E-1"), ("FADS-6", NOTHING, "INC-99.1")]:
        got = _derived(key, text, code)
        assert got["use_case"] in keys or got["use_case"] == "", (code, got["use_case"])


# ── red when reverted: 1.1.0 on the same row degrades ──────────────────────────


def test_under_1_1_0_the_same_ticket_keeps_the_bare_code_and_degrades():
    """The still-shipped 1.1.0 proves the new behaviour is what fixes FADS-53225:
    it returns ``INC-12.01`` — never a table key, so s07b cannot route it."""
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    lib = json.loads(LIB.read_text("utf-8"))["skills"]
    old = next(e for e in lib
               if (e["skill_id"], e["version"]) == ("ams_use_case_route", "1.1.0"))
    row = {"key": "FADS-53225", "text": "[AI Test] [INC-12.01] Đơn thẻ nạp pending",
           "use_case_code": "INC-12.01", "target_user": "", "comments": None,
           "attachments": None, "kw_rules": _rules()}
    out = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(old, {}), {"rows": pd.DataFrame([row])},
        extra={"run_id": "t", "step_id": "t"}))
    r = out.outputs["rows_derived"].to_dict("records")[0]
    assert r["use_case"] == "INC-12.01" and r["use_case"] not in {
        x["use_case"] for x in _routes()}
    assert _derived("FADS-53225", row["text"], row["use_case_code"])["use_case"] == \
        "INC-12.1"


# ── end-to-end: W1-01 on the golden engine, AI codes vary (spec §R-9) ──────────

DETECT: dict[str, dict] = {}


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    got = DETECT.get(str(vars_["ticket"]["key"]), {})
    return {"extraction": {"data": {f["name"]: got.get(f["name"]) for f in op["params"]["fields"]}}}


def _case(cid: str, key: str, text: str, code: str, expect: dict) -> dict:
    # s07a's input use_case_code binds extraction.data.use_case — the AI's code field
    DETECT[key] = {"use_case": code}
    ticket = {"key": key, "summary": text, "status": "To Do", "priority": "High",
              "duedate": None, "updated": "2026-12-07T09:00:00.000+0700",
              "assignee": None, "reporter": "nv.mau02"}
    issue = {"key": key, "summary": text, "issuetype": "Incident", "status": "Open",
             "priority": "High", "assignee": None, "reporter": "nv.mau02",
             "created": "2026-12-07T08:00:00.000+0700",
             "updated": "2026-12-07T09:00:00.000+0700", "duedate": "2026-12-14",
             "labels": [], "description": text, "comments": [], "attachments": [],
             "links": [], "reporter_name": "nvmau02", "pl": []}
    return {"id": cid, "kind": "routing", "tenant": "fptshop",
            "trigger": {"type": "run", "inputs": {"ticket": ticket}}, "as_user": "requester",
            "mock": {"fixtures": {}, "records": {"jira": [{"key": key, "outputs": {
                "jira_get_issue": issue}}]}},
            "approvals": [{"step_id": "s04_approval", "decision": "approved",
                           "as_user": "approver"}],
            "expect": {"decisions": expect, "evidence": [{
                "conclusion": "outputs.s07a_project_key.rows_derived.0.use_case",
                "tools": ["jira.jira_get_issue"]}]}}


UC = "outputs.s07a_project_key.rows_derived.0.use_case"


def test_w1_01_golden_cases_with_ai_code_variants(tmp_path):
    """The AI's ``use_case_code`` answer is untrusted input: empty, unknown, junked
    and unparseable values all reach the same step through the real engine."""
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant

    cases = [
        # r9a: the root case — AI reads «INC-12.01», the group + keywords give INC-12.1
        _case("r9a_inc_12_01", "FADS-96201", "[AI Test] [INC-12.01] Đơn thẻ nạp pending",
              "INC-12.01", {UC: "INC-12.1"}),
        # r9b: AI returns nothing — whole-table scoring as before
        _case("r9b_no_code", "FADS-96202", "Đơn thẻ nạp chưa hoàn tất", "", {UC: "INC-12.1"}),
        # r9c: a group that exists in no use case degrades for AMS, reason names the group
        _case("r9c_unknown_group", "FADS-96203", "Kiểm tra giúp em", "INC-99.1",
              {UC: "", "run.status": "degraded",
               "outputs.s07a_project_key.rows_derived.0.route_reason":
                   "đã nhận nhóm INC-99 nhưng chưa xác định được use case con"}),
        # r9d: a code with junk behind it keeps its head — INC-02.2 is a table key
        _case("r9d_junked_code", "FADS-96204", "Kiểm tra giúp em", JUNKED,
              {UC: "INC-02.2"}),
        # r9e: an AI-test tag is not a code at all — whole-table + a note, no degrade
        _case("r9e_unparseable_code", "FADS-96205", "Đơn thẻ nạp pending", "E2E-1",
              {UC: "INC-12.1"}),
    ]
    header = GOLDEN.read_text("utf-8").splitlines()[0]
    lines = [header] + [json.dumps(c, ensure_ascii=False) for c in cases]
    res = run_golden_by_tenant(lines, tmp_path / "r9", _pack(), model=_model)
    failed = [(c["id"], c["failed_fields"], c.get("error"))
              for _, (_, scores, _) in res.items() for c in scores["cases"]
              if c["failed_fields"] or c.get("error")]
    assert failed == []
    assert_all_strict(res)
