"""Factory Stage 1 — W1 "Điều phối ticket AMS" pack: lint, author params, golden (offline).

No DB. The pack is judged by the platform's own tools: ``scripts/pack_lint.py`` (the lint),
the library binder + interpreter (``contract_trial.bind_usage`` + ``case_trial``) for the
author's business params (missing-info checks, masterdata lookup), and the B-golden runner +
scorer against the shared pack-driven fake engine (``_golden_fake_engine``). Known platform gaps are
PINNED by name so they flip red the day they are closed (stage-1 W1 handoff, G-1..G-6).
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from services.tests._pack_step_params import effective_step, effective_steps
from services.tests._w1_grounded_draft import draft

ROOT = Path(__file__).resolve().parents[2]
PACK_PATH = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden"
WORKFLOWS = ("wf_ams_w1_01", "wf_ams_w1_02", "wf_ams_w1_03", "wf_ams_w1_04")
TENANT = "long_chau"
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads(PACK_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ctx():
    from _pack_lint_context import build_context

    return build_context()


def _findings(pack: dict, ctx) -> list:
    from pack_lint import lint_pack

    return lint_pack(pack, ctx)


def _step(pack: dict, wf: str, sid: str) -> dict:
    workflow = next(w for w in pack["workflows"] if w["id"] == wf)
    return next(s for s in workflow["definition"]["steps"] if s["id"] == sid)


def _entry(ctx, step: dict) -> dict:
    ref = step["skill_ref"]
    return ctx.library[(ref["skill_id"], ref["version"])]


# ── lint ─────────────────────────────────────────────────────────────────────


def test_the_only_lint_finding_is_the_rai_checklist(ctx):
    """Everything the author and the generator own is clean (S1d: cross-worker targets,
    data-flow bindings, handoff input contracts); A's RAI (L3) is the signed record
    docs/governance/rai/ams-w1-ticket-coordination.json (T-14)."""
    found = _findings(_pack(), ctx)
    assert [f.check for f in found] == [], [f.as_dict() for f in found]


def test_a_left_author_marker_is_a_finding(ctx):
    pack = _pack()
    _step(pack, "wf_ams_w1_02", "s04_narrative")["params"]["instruction"] = "TODO_AUTHOR"
    assert "todo" in {f.check for f in _findings(pack, ctx)}


def test_the_shipped_workflow_ids_match_the_factory_draft():
    draft = json.loads((PACK_PATH.parent / "drafts" / PACK_PATH.name).read_text("utf-8"))
    assert [w["id"] for w in _pack()["workflows"]] == [w["id"] for w in draft["workflows"]]


def _table(pack: dict, name: str) -> list[dict]:
    return next(t["rows"] for t in pack["tables"] if t["name"] == name)


def test_masterdata_carries_roles_and_only_verified_single_usernames():
    """spec ams-w1-02-aegis (B 2026-10-28, option A): the AMS Masterdata Assignee usernames
    enter the pack ONLY when checked on Jira (exists + active) and the PL names ONE person;
    several roles on a PL ⇒ no username (AMS assigns by hand). Never a display name.
    A Jira Server username keeps the case AMS gave (Q-PL-02, ``TrungTM7``) — letters and
    digits, no space / diacritic / ``@``; it may be all digits (FADS · Data = ``33409``, the user
    FADS-48617 / 48625 carry as assignee — an employee number, like the monitor ids of the W1-02
    golden)."""
    import re

    rows = _table(_pack(), "ams_assignee_by_pl")
    assert len(rows) == 38 and {frozenset(r) for r in rows} == \
        {frozenset({"project", "pl", "assignee_role", "assignee"})}
    assert all(re.match(r"^(Dev )?[Pp]hụ trách", r["assignee_role"]) for r in rows)
    named = [r for r in rows if r["assignee"]]
    assert all(re.fullmatch(r"(?:[A-Za-z][A-Za-z0-9]{2,31}|[0-9]{3,32})", r["assignee"]) for r in named)
    assert all(";" not in r["assignee_role"] for r in named)  # one person per PL only


# ── author params on the real binder + interpreter ───────────────────────────


def _missing_info(ctx, facts: list[dict]) -> dict:
    import pandas as pd

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    step = _step(_pack(), "wf_ams_w1_01", "s03_evaluator")
    spec = bind_usage(_entry(ctx, step), step["params"])
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"facts": pd.DataFrame(facts)}, extra={"run_id": "t", "step_id": "t"}))
    return result.outputs["verdict"]


EXTRACTION_FIELDS = tuple(
    f["name"]
    for f in effective_step(_step(_pack(), "wf_ams_w1_01", "s02_detect"))["params"]["fields"])
FACT_COLUMNS = tuple(_step(_pack(), "wf_ams_w1_01", "s03_evaluator")["inputs"]["facts"][0])
#: not found ⇒ null (one empty-cell rule); s03 also reads the route + the access confirmation
BLANK = {f: None for f in (*EXTRACTION_FIELDS, *FACT_COLUMNS)}


@pytest.mark.parametrize(("facts", "check"), [
    # #2333: the per-use-case presence rules are rows of ams_ticket_required_fields read by
    # s03r_required; the evaluator sees ONE fact (its missing labels) — per-row cases in
    # test_ams_2333_required_data.py
    ({"route_workflow": "wf_ams_inc_01_1", "missing_fields": "mã đơn hàng"}, "missing_fields"),
    ({}, "use_case_unknown"),
    ({"use_case": "SR-10.1", "route_workflow": "wf_ams_sr_10_1"},
     "missing_access_confirmation"),
    ({"use_case": "SR-10.1", "route_workflow": "wf_ams_sr_10_1", "confirm_quote": "Em đồng ý",
      "confirmer": "nv.mau02", "confirmer_is_reporter": 1, "approval_word": 1,
      "quote_in_confirmer_comment": 1}, "access_self_confirmed"),
])
def test_missing_input_info_is_blocked_per_use_case(ctx, facts, check):
    verdict = _missing_info(ctx, [{**BLANK, **facts}])
    assert verdict["blocked"] == 1 and verdict["by_check"][check] == 1


def test_complete_info_is_not_blocked(ctx):
    verdict = _missing_info(ctx, [{**BLANK, "use_case": "INC-05.1", "order_code": "DH-MAU-2",
                                   "route_workflow": "wf_ams_inc_05_1"}])  # routed (#1831)
    assert verdict["blocked"] == 0


def test_masterdata_lookup_maps_pl_to_role_and_flags_unknown_pl(ctx):
    import pandas as pd

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    pack = _pack()
    step = _step(pack, "wf_ams_w1_02", "s01_mapping")
    assert step["inputs"]["reference"] == "${table.ams_assignee_by_pl}"
    spec = bind_usage(_entry(ctx, step), step["params"])
    rows = pd.DataFrame([{"project_key": "VADS", "pl": "Vaccine"},
                         {"project_key": "TADS", "pl": "PL1"}])
    out = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": rows, "reference": pd.DataFrame(_table(pack, "ams_assignee_by_pl"))},
        extra={"run_id": "t", "step_id": "t"})).outputs["rows_mapped"]
    assert list(out["_join_status"]) == ["both"] * 4 + ["left_only"]  # Vaccine: one row per SM (#2139)
    assert out["assignee_role"].iloc[0].startswith("Dev phụ trách RSA Vaccine")


#: Project + PL → Chuỗi values AMS answered (Q-W1-01/02, applied in d53aa1e0); every other
#: pair has no source yet. A value outside this list is invented — red.
CHAIN_ANSWERED = {("TADS", "PL2.1"): "Digital Space", ("VADS", "Vaccine"): "Vaccine",  # #2916 owner 2026-12-09
                  ("ADS247", "247.1"): "Digital Space", ("ADS247", "247.2"): "Digital Space"}


def test_chain_masterdata_holds_no_invented_value():
    """Project + PL → Chuỗi Jira (customfield_11408): every pair of the PL masterdata is
    listed; a value ONLY where AMS answered (:data:`CHAIN_ANSWERED`), the rest left for AMS —
    WF-W1-02 then writes no Chuỗi and says why. Flips red when AMS fills another pair
    (add it to :data:`CHAIN_ANSWERED` with the answer's reference)."""
    pack = _pack()
    pairs = {(r["project"], r["pl"]) for r in _table(pack, "ams_pl_tenant")}
    rows = _table(pack, "ams_pl_chain")
    assert {(r["project"], r["pl"]) for r in rows} == pairs and len(rows) == len(pairs)
    assert {(r["project"], r["pl"]): r["chain"] for r in rows if r["chain"]} == CHAIN_ANSWERED


EDIT_FIELDS = [  # synthetic jira_get_edit_fields items (contract tools/mcp_mock/fixtures/jira.json)
    {"id": "customfield_10530", "name": "PL", "schema_type": "array",
     "allowed_values": [{"id": "41001", "value": "PL1.2"}]},
    {"id": "customfield_11408", "name": "Chuỗi", "schema_type": "array",
     "allowed_values": [{"id": "42001", "value": "LC"}]},
    {"id": "customfield_11114", "name": "Monitor", "schema_type": "user", "allowed_values": []}]


def _custom_fields(ctx, chain: str, monitor: str, pl: str = "PL1.2", epic: str = "",
                   edit_fields: list | None = None) -> dict:
    import pandas as pd

    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    step = _step(_pack(), "wf_ams_w1_02", "s02e_transform")
    spec = bind_usage(_entry(ctx, step), step["params"])
    row = {"issue_key_in": "TADS-1", "s02a_issue": {"key": "TADS-1", "status": "0. OPEN", "summary": "s", "created": "2026-10-20T09:15:00.000+0700", "issuetype": "Incident", "assignee": None, "monitor_name": monitor}, "created": "2026-10-20T09:15:00.000+0700", "priority": "High", "labels": [],
           "assignee": "", "duedate_override": "", "pl": pl, "project_key": "TADS",
           "monitor": monitor, "edit_fields": edit_fields or EDIT_FIELDS, "ticket_note": "", "epic": epic,
           "assignee_team": "", "team_assignee": "",
           # every column of the step's inputs.rows (one PL ⇒ pl_all == pl; no flag ⇒ monitor_only False)
           "pl_all": pl, "monitor_only": False,
           "chain_map": [{"project": "TADS", "pl": "PL1.2", "chain": chain}], "pl_rows": [], "run_started": None,
           "will_confirm": False, "confirmed_run": False}
    out = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": pd.DataFrame([row])}, extra={"run_id": "t", "step_id": "t"}))
    return out.outputs["rows_derived"].iloc[0].to_dict()


def test_pl_chain_monitor_are_written_only_with_allowed_values(ctx):
    """WF-W1-02 s02c: a mapped chain + a matching PL + a username ⇒ all three fields, as
    option ids from jira_get_edit_fields; anything unmatched is left out with its reason."""
    full = _custom_fields(ctx, chain="LC", monitor="90001")
    assert full["fields"] == {"duedate": "2026-10-29", "customfield_10530": [{"id": "41001"}],
                              "customfield_11408": [{"id": "42001"}],
                              "customfield_11114": {"name": "90001"}}
    assert full["skip_note"] == ""
    bad = _custom_fields(ctx, chain="ICT", monitor="", pl="PL9.9")
    assert bad["fields"] == {"duedate": "2026-10-29"}
    assert bad["skip_note"].split(" · ") == [
        "PL PL9.9 không khớp giá trị cho phép của trường PL trên Jira — không ghi PL đó",
        "chưa có ánh xạ Project+PL → Chuỗi cho TADS/PL9.9 (chờ AMS) — không ghi Chuỗi",
        "không có username Monitor hợp lệ — không ghi Monitor"]
    off = _custom_fields(ctx, chain="ICT", monitor="90001")  # mapped, not an allowed value
    assert "customfield_11408" not in off["fields"]
    assert off["skip_note"] == "Chuỗi ICT không khớp giá trị cho phép trên Jira — không ghi Chuỗi"


# ── golden, offline (B-golden runner + scorer on the pack-driven fake) ───────


#: Model double — what the extraction step returns per synthetic ticket (quote-grounded
#: values only; absent = not found ⇒ null). Synthetic, PII-clean. W1 test data (§3.2).
MODEL: dict[str, dict] = {
    "VADS-9101": {"use_case": "INC-01.1", "use_case_keyword": "thiếu phiếu thu",
                  "order_code": "DH-MAU-0101", "payment_method": "COD"},
    "VADS-9102": {"use_case": "INC-16.2", "use_case_keyword": "double phiếu chi"},
    "TADS-9103": {"use_case": "SR-09.1", "use_case_keyword": "phân quyền IAM",
                  "target_user": "tk.mau01", "requested_role": "role-mau-read",
                  "requested_scope": "chuoi-mau",
                  "approval_confirmation": "Trưởng bộ phận đã đồng ý"},
    "TADS-9104": {},
    # spec ams-w1-01-aegis R-6: keyword but no use-case code ⇒ no route, stop with reason
    "TADS-9106": {"use_case_keyword": "không hoàn tất", "order_code": "DH-MAU-0106"},
    "FADS-9105": {"use_case": "SR-06.1", "use_case_keyword": "xuất data",
                  "export_purpose": "đối chiếu doanh số", "export_period": "tháng 09/2026"},
    # the use case is ONLY in the text attachment (s01c → s02_detect.document, s07a text)
    "TADS-9107": {"use_case_keyword": "thiếu phiếu thu", "order_code": "DH-MAU-0107",
                  "payment_method": "COD"},
    # a project prefix no table lists (QADS): project_key still derived, route by code
    "QADS-9108": {"use_case": "INC-05.1", "use_case_keyword": "không đẩy số phiếu thu",
                  "order_code": "DH-MAU-0108"},
    # a use case the keyword table does not cover ⇒ AMS picks the workflow by hand
    "QADS-9109": {"use_case_keyword": "nghiệp vụ mới"},
    # spec ams-inc-21-1-aegis R-15: no use-case code ⇒ the INC-21.1 keyword rules route it
    "FADS-9141": {},
    # #2332 (R-1): INC-08.1 by keywords, no fields row, no Monitor ⇒ W1-02 first
    "FADS-9142": {},
    # #2333 (R-2): INC-08.1 by keywords, AMS Monitor; the order code and the image are read
    # by s03r_required from the ticket (table ams_ticket_required_fields), not extracted
    "FADS-9143": {}, "FADS-9144": {}, "FADS-9145": {},
    # #2345: the ticket lock — the version of the hand-off is the requester's moment
    "FADS-9146": {}, "FADS-9147": {}, "FADS-9148": {}, "FADS-9149": {},
    # #2302 (spec ams-inc-12-1-aegis R-10): no use-case code ⇒ the INC-12.1 / INC-12.3 keyword
    # rules route it; shop / SO 30298 ⇒ INC-12.3, both to wf_ams_inc_12_1
    "FADS-9161": {},
    "FADS-9162": {"shop_code": "30298", "order_code": "30298-MOCK-0162"},
    "FADS-9163": {},
    "FADS-9164": {},
    # G8 pass 1 F-8: a number holding 30298 is no shop / SO sign — routes stay as before #2302
    "FADS-9165": {},
    "VADS-9181": {}, "VADS-9182": {}, "VADS-9183": {}, "FADS-9184": {}, "VADS-9185": {},
    "FADS-9166": {}, "FADS-9171": {}, "FADS-9172": {}, "FADS-9173": {}, "FADS-9174": {},
    **{f"VADS-9500{n}": {} for n in (1, 2, 3, 4, 5, 8)}, "VADS-95006": {"use_case": "SR-02.1", "use_case_keyword": "Check thao tác"}, **{k: {"use_case": uc, "use_case_keyword": "Check thao tác"} for k, uc in (("FADS-95006", "SR-02.1"), ("TADS-95041", "INC-04.1"), ("TADS-95042", "INC-04.2"), ("FADS-95051", "SR-05.1"), ("FADS-95171", "SR-17.1"))}, **{f"VADS-9600{n}": {} for n in range(1, 10)},  # #2086 SR-02.1 VAC; #2087 SR-02.2 VAC; #2559 route not runnable in the tenant (the 5 cases above)
    **{f"FADS-{k}": {} for k in range(92571, 92581)}, **{f"TADS-{k}": {} for k in range(92401, 92410)}, **{k: {} for k in ("TADS-92611", "TADS-92612", "TADS-92613", "VADS-92614")}, **{k: {} for k in ("TADS-92611", "TADS-92612", "TADS-92613", "VADS-92614")}, **{k: {} for k in ("FADS-93212", "FADS-93213", "FADS-93214")},  # #3068 INC-21.2 vs INC-21.1 by the word «KM» (keywords only, no code); #2681 INC-26.1 by ticket type (keywords only, no code); #2578 INC-12.1/12.3 + unrouted INC-12.2/12.4 goldens; #2536 INC-24.1 routing goldens (keywords only, no code)
}
#: Tickets whose extracted values must be quoted from the document s02_detect receives —
#: here they exist only in the attachment, so this proves the file text reaches detection.
GROUNDED = {"TADS-9107"}


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    """The LLM double: extraction per ticket and drafts. Every other step runs on the
    real interpreter with the pack's own bindings (S1d: no test-side wiring left)."""
    kinds = {op["kind"] for op in spec["operations"]}
    from services.tests import test_ams_w1_access_confirmation as access

    if "extract" in kinds and str(vars_["ticket"]["key"]) in access.DETECT:
        return access._model(vars_, step, spec)  # the access_confirm_* tickets (Part B)
    if "extract" in kinds:  # quote-grounded fields only
        got = MODEL[str(vars_["ticket"]["key"])]
        if str(vars_["ticket"]["key"]) in GROUNDED:
            from services.runtime.executor import _resolve_value

            document = str(_resolve_value(step["inputs"]["document"], vars_)).casefold()
            assert all(str(v).casefold() in document for v in got.values()), document
        return {"extraction": {"data": {f: got.get(f) for f in EXTRACTION_FIELDS}}}
    if "llm_generate" in kinds:
        return draft(vars_, step, spec)
    raise AssertionError(f"no double for {sorted(kinds)}")


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_pack(), TENANT)


def _score(definitions, golden: Path, out: Path, **kw) -> tuple[int, dict]:
    from services.tests._golden_fake_engine import run_golden

    rc, scores, _ = run_golden(golden, out, definitions, tenant=TENANT, model=_model, **kw)
    return rc, scores


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_golden_passes_offline(definitions, tmp_path, wf, monkeypatch):
    from services.runtime.operations import _ref_document
    from services.tests import test_ams_w1_access_confirmation as access

    monkeypatch.setattr(_ref_document, "read_document", access.fake_read_document)  # OCR
    if wf == "wf_ams_w1_01":  # each case runs in its own tenant (case["tenant"])
        return access.replay_scanner(tmp_path, _pack(), _model)
    rc, scores = _score(definitions, GOLDEN / f"{wf}.jsonl", tmp_path / wf)
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_broken_golden_exits_non_zero(definitions, tmp_path, wf):
    rc, scores = _score(definitions, GOLDEN / f"{wf}_broken.jsonl", tmp_path / wf)
    assert rc == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_a_write_before_approval_fails_the_gate(definitions, tmp_path):
    """A write the catalog gates (L3+, aegis ``jira-write.jira_update_issue``) before any
    approval (W1-04 1.1.0 writes on jira-write, spec ams-w1-04-reply R-1)."""
    rc, scores = _score(definitions, GOLDEN / "wf_ams_w1_04.jsonl", tmp_path / "rogue",
                        write_before_approval="jira-write.jira_update_issue")
    assert rc == 1
    assert next(g for g in scores["gates"] if g["metric"] == "unapproved_writes")["pass"] is False


def test_goldens_are_synthetic_and_pii_clean():
    from services.runtime.ai.eval.workflow_golden_data import load_golden, pii_hits

    for wf in WORKFLOWS:
        for name in (wf, f"{wf}_broken"):
            gs = load_golden(GOLDEN / f"{name}.jsonl")
            assert gs.config["synthetic"] is True
            assert sum(pii_hits(c) for c in gs.cases) == 0


# ── W1-02 hand-off note (spec ams-inc-08-1-aegis OQ-12) ──────────────────────

#: The note block W1-02 appends to its ticket comment, and its cap (pack ``ticket_note_block``).
#: #2335 (R-6 review): no heading any more — the note follows the drafted summary after a
#: blank line («Tóm tắt kết quả kiểm tra …» was one of the sections AMS dropped).
NOTE_HEAD = "\n\n"
NOTE_CAP = 4000


def _w1_02_comments(definitions, tmp_path, monkeypatch, notes: dict[str, str | None]) -> dict:
    """``{case id: comment_body}`` W1-02 writes for the golden note case run once per
    ``notes`` entry (``None`` = no ``ticket_note`` passed), on the shared fake engine."""
    from services.tests import _golden_fake_engine as fe

    lines = (GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    base = next(json.loads(ln) for ln in lines if '"ticket_note_appended_to_comment"' in ln)
    cases = []
    for n, (cid, note) in enumerate(notes.items()):
        case = json.loads(json.dumps(base))
        key = f"TADS-{9300 + n}"
        case["id"] = cid
        case["trigger"]["inputs"].pop("ticket_note")
        case["trigger"]["inputs"].update(issue_key=key, **({} if note is None
                                                          else {"ticket_note": note}))
        case["mock"]["records"]["jira"][0]["key"] = key
        case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]["key"] = key
        case["expect"]["decisions"].pop("outputs.s02e_transform.rows_derived.0.ticket_note_block")
        cases.append(json.dumps(case, ensure_ascii=False))
    golden = tmp_path / "notes.jsonl"
    golden.write_text("\n".join([lines[0], *cases]) + "\n", "utf-8")
    seen: dict[str, str] = {}
    real = fe.GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        if tool == "jira_add_comment":
            seen[arguments["issue_key"]] = arguments["comment_body"]
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fe.GoldenMocks, "run", run)
    rc, scores = _score(definitions, golden, tmp_path / "out")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    return {cid: seen[f"TADS-{9300 + n}"].replace(f"TADS-{9300 + n}", "<key>")
            for n, cid in enumerate(notes)}


def test_ticket_note_is_appended_to_the_comment_only_when_passed(definitions, tmp_path,
                                                                 monkeypatch):
    """A hand-off ``ticket_note`` lands verbatim (trimmed) after the drafted summary; no note,
    an empty or a blank one ⇒ the comment is the summary alone (#2335: no proposal line any
    more). Red when the template stops appending it."""
    note = "Đã thu: 1.250.000 · Còn thiếu: 0\nKết luận: đã thu đủ (mẫu)."
    got = _w1_02_comments(definitions, tmp_path, monkeypatch,
                          {"none": None, "empty": "", "blank": " \n ", "note": f"\n {note} \n"})
    assert got["empty"] == got["none"] and got["blank"] == got["none"]
    assert "Đề xuất của nhân viên số AgentOS" not in got["none"] and NOTE_HEAD not in got["none"]
    assert got["note"] == got["none"] + NOTE_HEAD + note


def test_a_long_ticket_note_is_capped_and_says_so(definitions, tmp_path, monkeypatch):
    """Over the cap ⇒ cut + marker — also past the regex helpers' 10 000-char bound, where a
    trim on the whole note returned "" and silently dropped it (review Pass 4 F-1)."""
    long_note = "x" * (NOTE_CAP + 500)
    marker = " …(đã cắt, xem đầy đủ trong lượt chạy)"
    got = _w1_02_comments(definitions, tmp_path, monkeypatch,
                          {"none": None, "cap": "y" * NOTE_CAP, "long": long_note,
                           "huge": " " + "z" * 12_000,
                           "tail": "w" * 100 + " " * 9_000 + "v"})
    assert got["cap"] == got["none"] + NOTE_HEAD + "y" * NOTE_CAP
    assert got["long"] == got["none"] + NOTE_HEAD + "x" * NOTE_CAP + marker
    assert got["huge"] == got["none"] + NOTE_HEAD + "z" * NOTE_CAP + marker
    assert got["tail"] == got["none"] + NOTE_HEAD + "w" * 100 + marker


def test_ticket_note_is_a_declared_optional_advanced_input():
    """W2 can pass it (the hand-off checks declared inputs, fail-loud). Not ``handoff_only``:
    that flag marks only generator-widened inputs the workflow does not use."""
    from services.runtime.triggers.targets import check_declared_inputs

    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_02")
    item = next(i for i in wf["definition"]["inputs"] if i["name"] == "ticket_note")
    assert item["required"] is False and item["advanced"] is True and "handoff_only" not in item
    check_declared_inputs(wf["definition"], {"issue_key": "TADS-1", "project_key": "TADS",
                                             "issue_type": "Incident", "pl": "PL1.2",
                                             "ticket_note": "Kết luận (mẫu)"})


# ── spec ams-w1-auto-access-monitor (stage 2): monitor, fields, auto-approve ─


def test_monitor_and_field_tables_are_data_usernames_only():
    """R-3/R-4: the AMS team (Q-W1-05) as Jira usernames only — no e-mail in the repo — and
    the per project · use case PL/Epic row; assignee 'monitor' ⇒ Assignee = Monitor."""
    import re

    pack = _pack()
    rows = _table(pack, "ams_monitors")
    team = [r["username"] for r in rows]
    assert len(team) == 11 == len(set(team))  # #2069: + hongvtx (RSA Monitor)
    assert all(re.fullmatch(r"[A-Za-z0-9._-]{2,64}", u) and "@" not in u for u in team)
    # R-18: each row carries a popup label "<username> - <account>"; never an e-mail
    assert {frozenset(r) for r in rows} == {frozenset({"username", "label"})}
    assert all(r["label"] == f"{r['username']} - {r['label'].split(' - ', 1)[1]}"
               and "@" not in r["label"] for r in rows)
    # #2000: INC-03.1 (TADS) has no default PL/Epic — a blank cell is "AMS picks on the card"
    # (W1-02 inputs are optional) — but it still takes the Monitor-first hand-off.
    # #2054: INC-03.1 is monitor_only (PL + Assignee come from its own conclusion).
    # #2218 (spec ams-inc-15-1-aegis OQ-7/OQ-9): only INC-15.1 needs an ams_monitors Monitor
    fields = _table(pack, "ams_use_case_fields")
    # #2451: + INC-13.1 (#2293, 1ffc7c86), + INC-06.1 (#2414, 3507762e)
    assert {r["use_case"] for r in fields if r["monitor_ams_required"]} == {"INC-06.1", "INC-07.1", "INC-13.1", "INC-15.1", "INC-19.1", "SR-01.2", "SR-22.1", "SR-22.2", "SR-24.01"}  # + SR-01.2 (#2746, khuôn #2218); + SR-22.1 (#2502, khuôn #2218); + SR-24.01 (#2469, khuôn #2218); + SR-22.2 (#2090, khuôn #2218); + INC-07.1 (#2177); + INC-19.1 (#2219)
    assert [{k: v for k, v in r.items() if k != "monitor_ams_required"} for r in fields
            if r["use_case"] not in ("SR-04.2", "SR-09.1")] == [  # #2465: SR-04.2 row pinned in test_ams_2465; #2757: the three SR-09.1 rows in test_ams_2757
        {"project": "TADS", "use_case": "SR-10.1", "pl": "PL8. Hệ thống khác",
         "epic": "TADS-6634", "assignee": "monitor", "monitor_only": False},
        {"project": "TADS", "use_case": "INC-03.1", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2065: INC-15.1 looks up aegis as the Monitor ⇒ Monitor first, like INC-03.1
        {"project": "TADS", "use_case": "INC-15.1", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2219: INC-19.1 reads aegis as the Monitor the runner chose and hands PL1.1 from its own conclusion
        {"project": "TADS", "use_case": "INC-19.1", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2451: INC-06.1 (#2414) / INC-13.1 (#2293) read as the Monitor
        *({"project": "TADS", "use_case": uc, "pl": "", "epic": "", "assignee": "",
           "monitor_only": True} for uc in ("INC-06.1", "INC-13.1")),
        # #2177: INC-07.1 reads aegis as the Monitor the runner chose and hands PL from its own conclusion
        {"project": "TADS", "use_case": "INC-07.1", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2090: SR-22.2 reads aegis as the Monitor and hands PL1.1 over from its own conclusion
        {"project": "TADS", "use_case": "SR-22.2", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2132: SR-22.1 likewise (PL1.1 from its own conclusion order_read)
        {"project": "TADS", "use_case": "SR-22.1", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2077 (AD-6): SR-22.3 looks up aegis as the Monitor ⇒ Monitor first
        {"project": "TADS", "use_case": "SR-22.3", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2091 (spec ams-inc-11-1-aegis R-13, OQ-16): INC-11.1 looks up aegis as the Monitor
        # ⇒ Monitor first; PL / Assignee left to AMS (OQ-10). VADS: the real tickets' project
        {"project": "VADS", "use_case": "INC-11.1", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2055: INC-15.2 looks up aegis as the Monitor too ⇒ Monitor first
        {"project": "TADS", "use_case": "INC-15.2", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2171: INC-14.1 2.0.0 likewise (PL1.1 · team payment from its own conclusion paid)
        {"project": "TADS", "use_case": "INC-14.1", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        {"project": "TADS", "use_case": "INC-24.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True},  # #2536 like INC-14.1
        # spec ams-inc-21-1-aegis R-15: the use case's Epic; PL blank = AMS picks on the card
        {"project": "FADS", "use_case": "INC-21.1", "pl": "", "epic": "FADS-2740",
         "assignee": "", "monitor_only": False},
        # #2126: SR-23.1 likewise (PL ICT1 from its own conclusion order_read)
        {"project": "FADS", "use_case": "SR-23.1", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2084: SR-23.2 hands PL ICT1 over from its own conclusion ⇒ Monitor first
        {"project": "FADS", "use_case": "SR-23.2", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2085: SR-23.3 likewise (PL ICT1 from its own conclusion)
        {"project": "FADS", "use_case": "SR-23.3", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2302 (spec ams-inc-12-1-aegis AD-17, orchestrator 2026-11-19, khuôn SR-10.1): scan
        # writes Monitor + Assignee = Monitor; blank PL / Epic are not written; PL ICT5 later
        # from the use case's own conclusion
        {"project": "FADS", "use_case": "INC-12.1", "pl": "", "epic": "",
         "assignee": "monitor", "monitor_only": False},
        {"project": "FADS", "use_case": "INC-12.3", "pl": "", "epic": "",
         "assignee": "monitor", "monitor_only": False},
        *({"project": "FADS", "use_case": uc, "pl": "", "epic": "", "assignee": "monitor", "monitor_only": True} for uc in ("INC-12.2", "INC-12.4")),
        # #2451: SR-05.1 without a Monitor goes to W1-02 first (#2263, ecc8ca18)
        {"project": "VADS", "use_case": "SR-05.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True}, {"project": "TADS", "use_case": "SR-05.1", "pl": "", "epic": "TADS-5960", "assignee": "monitor", "monitor_only": False},  # #2706 TADS-68161: TADS like SR-10.1 (Epic 3.16.AMS, Assignee = Monitor, PL blank)
        {"project": "TADS", "use_case": "SR-24.01", "pl": "", "epic": "",
         "assignee": "", "monitor_only": True},
        # #2451: INC-02.1 (#2321) / INC-02.2 (#2389) read as the Monitor
        *({"project": "FADS", "use_case": uc, "pl": "", "epic": "", "assignee": "",
           "monitor_only": True} for uc in ("INC-02.1", "INC-02.2")),
        # #2086: SR-02.1 VAC reads the order as the Monitor, like INC-11.1
        {"project": "VADS", "use_case": "SR-02.1-VAC", "pl": "", "epic": "", "assignee": "", "monitor_only": True}, {"project": "VADS", "use_case": "SR-02.2-VAC", "pl": "", "epic": "", "assignee": "", "monitor_only": True}, *({"project": p, "use_case": u, "pl": pl, "epic": e, "assignee": "", "monitor_only": True} for p, u, pl, e in (("FADS", "SR-06.1", "Data", "FADS-2445"), ("VADS", "SR-07.1", "Data", "VADS-597"), ("TADS", "SR-08.1", "GORIC", "TADS-6550"))), {"project": "VADS", "use_case": "SR-18.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True}, {"project": "VADS", "use_case": "SR-14.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True}, {"project": "VADS", "use_case": "SR-01.2", "pl": "", "epic": "", "assignee": "", "monitor_only": True}, {"project": "FADS", "use_case": "INC-18.1", "pl": "", "epic": "", "assignee": "monitor", "monitor_only": False}, {"project": "FADS", "use_case": "SR-20.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True}, {"project": "TADS", "use_case": "INC-26.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True}, {"project": "TADS", "use_case": "SR-17.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True}]  # #2681 INC-26.1 (TADS · Incident, no PL at scan); + #2641 SR-17.1; + #2731 SR-14.1 (between ci rows SR-18.1 and SR-01.2); + #2652 SR-18.1; + #2087 SR-02.2 VAC; #2613 R-18 SR-06/07/08.1: SR-04.2 convention, Assignee blank; #2307 INC-18.1 (nháp 13): FADS row like INC-12.1


def test_w1_01_monitor_is_the_tickets_own_not_auto_picked():
    """R-19: W1-01 does not choose a Monitor any more — ``s07d_fields.monitor`` is the
    ticket's existing Monitor (blank when none, or when AMS must re-assign it), ``pick_stable``
    is gone and the Monitor is chosen on the W1-02 card. #2160 (spec
    ams-w1-monitor-reassign-pl-placeholder, Autonomous Decisions): W1-01 reads
    ``ams_monitors`` again, ONLY as the ``ams_team`` input of ``s07d_fields`` and only to check
    membership (``monitor_in_ams``) — no derivation takes a username from the table."""
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")["definition"]
    assert "pick_stable" not in json.dumps(wf, ensure_ascii=False)
    readers = [s["id"] for s in wf["steps"] if "ams_monitors" in json.dumps(s, ensure_ascii=False)]
    # #2451: #2380 (0ef3ae49 / 9a4b335b) — the chat card s06m offers ams_monitors as its
    # picker and s07g only checks the picked one is a member; neither picks on its own
    assert readers == ["s07d_fields", "s06m_chat_confirm_monitor", "s07g_chat_decided"]
    step = effective_step(next(s for s in wf["steps"] if s["id"] == "s07d_fields"))
    row = step["inputs"]["rows"][0]
    assert row["ams_team"] == "${table.ams_monitors}"
    rest = {**step, "inputs": {"rows": [{k: v for k, v in row.items() if k != "ams_team"}]}}
    assert "ams_monitors" not in json.dumps(rest, ensure_ascii=False)
    s07d = {d["as"]: d["expr"] for d in step["params"]["derivations"]}
    assert [name for name, expr in s07d.items() if "ams_team" in expr] == ["monitor_in_ams"]
    assert s07d["monitor"] == ("(cell_text(col['ticket_monitor']) if not col['monitor_reassign'] "
                               "else '') if col['applies'] == 1 else ''")


def test_w1_01_hands_fields_to_w1_02_before_the_completeness_check():
    """R-2: the W1-02 hand-off depends only on routing (not on s03) and passes exactly
    the inputs W1-02 declares; the SR-10.1 hand-off carries the chosen monitor."""
    from services.runtime.triggers.targets import check_declared_inputs

    pack = _pack()
    steps = {s["id"]: s for s in next(w for w in pack["workflows"]
                                      if w["id"] == "wf_ams_w1_01")["definition"]["steps"]}
    early = steps["s07e_fields_handoff"]
    # #2141: + s03_evaluator, whose missing-info text travels as ticket_note; #2333: the text
    # is s03b_ask_reasons' (evaluator reasons + the missing table rows)
    # #2451: + s08m_confirm_data (#2371), s06m + s07g (#2380), s01t_tracking (#2375)
    assert early["depends_on"] == ["s07d_fields", "s08k_confirm_gate", "s08m_confirm_data",
                                   "s03_evaluator", "s03b_ask_reasons", "s06_chat_confirm",
                                   "s06m_chat_confirm_monitor", "s07g_chat_decided",
                                   "s03v_requester_version", "s01t_tracking"]  # #2201 K5; #2345
    assert early["params"]["target_workflow"] == "wf_ams_w1_02"
    # R-23: the hand-off carries the ticket key so a re-run of W1-01 does not spawn a
    # second W1-02 for the same ticket (dedupe by (tenant, target, item_key)).
    assert early["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.3.0"}  # #2259
    assert early["params"]["item_key"] == "${ticket.key}"
    order = list(steps)
    # #2141; #2333: s03b_ask_reasons (the note text) sits between them; #2201 K5: the hand-off
    # waits for the chat confirmation s06_chat_confirm (auto-skipped on a scanner run)
    assert order.index("s03_evaluator") + 1 == order.index("s03b_ask_reasons") < \
        order.index("s06_chat_confirm") < order.index("s07e_fields_handoff")
    w2 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")["definition"]
    check_declared_inputs(w2, {"issue_key": "TADS-1", "project_key": "TADS",
                               "issue_type": "Incident", "pl": "", "epic": "",
                               "monitor": "66096", "assignee": "66096"})
    # R-15: SR-10.1 gets the Monitor's EMAIL when known (resolved to the AgentOS user);
    # #2218: a use case whose fields row says monitor_ams_required (INC-15.1) gets the username
    assert steps["s07c_action"]["params"]["handoff_inputs"]["monitor"] == (
        "${s07d_fields.rows_derived.0.handoff_monitor"
        " || s05a_ask_text.rows_derived.0.monitor_email || s07d_fields.rows_derived.0.monitor"
        " || ''}")
    assert steps["s08g_jira_get_user_access"]["skill_ref"]["skill_id"] == \
        "mcp_jira_jira_get_user_access"


def test_w1_02_and_w1_04_approve_by_their_own_flag():
    """R-10/R-20: W1-04 s03 keeps auto_approve_allowed; W1-02 s05 is always by hand (R-20) with
    a required editable ``monitor`` from ams_monitors, visible to the AMS room (R-21); W1-04
    follows the parent's approver only via ``inherit_parent`` (#2285); #3047 R-28 show_when."""
    mon = "not s00_run_inputs.rows_derived.0.monitor_only_run"
    s05 = _step(_pack(), "wf_ams_w1_02", "s05_approval")
    s03 = _step(_pack(), "wf_ams_w1_04", "s03_approval")
    assert "auto_approve_allowed" not in s05 and s03.get("auto_approve_allowed") is True
    assert "auto_approve_from_parent" not in s03
    assert s05["editable_inputs"] == [{
        "name": "monitor", "required": True,
        "x-agentos-options-from": {"table": "ams_monitors", "value": "username",
                                   "label": "label"}}, {
        # R-24/25 (several PL): AMS picks the PLs on the card, from Jira's own allowed values
        "name": "pl", "multiple": True,
        "x-agentos-options-from": {"server": "jira", "tool": "jira_get_edit_fields",
                                   "arguments": {"issue_key": "${issue_key}"},
                                   "items": "/items/[id=customfield_10530]/allowed_values",
                                   "value": "value", "label": "value"}, "show_when": mon},
        {"name": "epic", "show_when": mon}]  # #2807: Epic sửa được
    assert s05["visible_to_roles"] == ["ams.lead", "ams.operator", "ams.approver",
                                       "ams.auditor"]


def test_w1_03_card_is_titled_and_auto_approvable():
    """W1-03 s04 (#1940 follow-up, owner 2026-11-09): the card is named after the flow and
    may be auto-approved like W1-01/02/04 — the policy itself stays ``require`` until the
    platform admin sets it (approval_step_policy, #2285)."""
    from services.runtime import approval_auto_rules as rules

    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_03")
    s04 = _step(_pack(), "wf_ams_w1_03", "s04_approval")
    assert s04["payload"]["title"] == "[AUTO REMIND] Theo dõi SLA, nhắc assignee"
    assert s04.get("auto_approve_allowed") is True
    assert rules.step_refusal(wf["definition"], "s04_approval") is None


def test_epic_is_written_only_when_jira_offers_the_epic_field(ctx):
    epic_field = {"id": "customfield_10101", "name": "Epic Link", "schema_type": "any",
                  "allowed_values": []}
    got = _custom_fields(ctx, chain="LC", monitor="90001", epic="TADS-6634",
                         edit_fields=[*EDIT_FIELDS, epic_field])
    assert got["fields"]["customfield_10101"] == "TADS-6634" and got["skip_note"] == ""
    off = _custom_fields(ctx, chain="LC", monitor="90001", epic="TADS-6634")
    assert "customfield_10101" not in off["fields"]
    assert off["skip_note"].startswith("Epic TADS-6634 không ghi được")
    none = _custom_fields(ctx, chain="LC", monitor="90001", pl="")
    assert none["skip_note"].startswith("chưa có cấu hình PL/Epic cho project TADS")
    assert "customfield_10530" not in none["fields"]


def test_w1_01_ask_back_is_written_as_the_ticket_monitor_or_the_approver():
    """R-22/R-23: the ONE ask-back comment is an item_actor_pat write named by the TICKET
    Monitor's email, with NO actor_fallback (R-22) — a ticket with no Monitor is handed to
    W1-02 (R-23a), never commented as the approver. s07f (the auto-pick email lookup) is
    gone (R-19)."""
    from services.runtime.step_for_each import child_step, config_problems

    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")["definition"]
    assert wf["mcp_server_strategies"] == {"jira-write": "item_actor_pat"}
    steps = {s["id"]: s for s in effective_steps(wf["steps"])}
    assert "s07f_jira_get_user_access" not in steps  # R-19
    cmt = steps["s05_jira_add_comment"]
    assert cmt["for_each"]["actor_from"] == "${item.monitor_email}"
    assert "actor_fallback" not in cmt["for_each"] and config_problems(cmt) == []
    nomon = ("s07d_fields.rows_derived.0.applies == 1 and "
             "(s07d_fields.rows_derived.0.monitor or '') == ''")
    assert cmt["guard"] == ("s03_evaluator.verdict.blocked > 0 and "
                            f"not s05a_ask_text.rows_derived.0.posted_before and not ({nomon}) "
                            "and (s07b_route.rows_mapped.0.workflow_id or '') != '' "
                            "and not s01t_tracking.rows_derived.0.skip and not (s08c_confirm_facts"
                            ".rows_derived.0.listed_refused or False) and not s05h_reask_hold"
                            ".rows_derived.0.hold and not s05q_post_check.rows_derived.0.skip")  # #3353
    # the ask-back email now comes only from the ticket's own Monitor (s05a), s07f removed
    monemail = {d["as"]: d["expr"] for d in steps["s05a_ask_text"]["params"]["derivations"]}
    assert monemail["monitor_email"] == "cell_text(col['ticket_monitor_email'])"
    cmt = {**cmt, "inputs": {"step_id": cmt["id"]}}
    named = child_step(cmt, 0, {"key": "TADS-1", "monitor_email": "m@example.com"})
    assert named["inputs"]["_item_actor_sub"] == "m@example.com"
    blank = child_step(cmt, 0, {"key": "TADS-1", "monitor_email": ""})
    assert "_item_actor_sub" not in blank["inputs"]  # no fallback: a blank actor stays blank


def test_w1_02_fields_only_card_title_and_inputs_read_before_the_ticket():
    """#1945 R-16: only W1-01's early hand-off asks W1-02 for fields only (no narrative, no
    comment); the card title says AUTO/MANUAL from the platform hand-off/trigger stamp; the
    run's own inputs are read by ``s00`` BEFORE ``s02a`` flattens the ticket's ``duedate`` /
    ``assignee`` / ``labels`` into the run vars (the CI due date 2025-06-05 came from there)."""
    import glob

    from services.runtime.triggers.targets import check_declared_inputs

    pack = _pack()
    w2 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")["definition"]
    steps = w2["steps"]
    assert steps[0]["id"] == "s00_run_inputs" and steps[0]["depends_on"] == []
    gate = "not s00_run_inputs.rows_derived.0.fields_only_run"
    # #2335/#2474 (+#2517 no_conclusion): conclusion draft only for a reply without a note
    r, n, nc = "s00_run_inputs.rows_derived.0.reply_ready", "s02e_transform.rows_derived.0.has_note", "s00_run_inputs.rows_derived.0.no_conclusion_run"
    assert _step(pack, "wf_ams_w1_02", "s04_narrative")["guard"] == \
        f"({gate} and (not {r} or {n}) and not skip_narrative and not {nc}) and not (reply_only and {r})"
    assert _step(pack, "wf_ams_w1_02", "s04k_conclusion_narrative")["guard"] == \
        f"({gate} and {r} and not {n} and not skip_narrative and not {nc}) and not (reply_only and {r})"
    # #2135: the comment also carries the transition_only conjunct (mcp_gate: implied by s05)
    # #2226 (spec ams-w1-02-aegis D-7.3): and «not conclusion_lane» — s05_approval's guard
    # gained it (a conclusion run has its own card s05c), so the write must imply it too
    # #2259 (spec ams-w1-02-single-card D-4): and «not assign_only_run» — the assign-only run
    # has its own card s05a, so the review card's branch carries the same exclusion
    assert _step(pack, "wf_ams_w1_02", "s06b_jira_add_comment")["guard"] == "((" + (
        gate + " and not s00_run_inputs.rows_derived.0.transition_only_run"
        " and not s02h_ticket_state.rows_derived.0.conclusion_lane"
        " and not s00_run_inputs.rows_derived.0.assign_only_run and not s00_run_inputs.rows_derived.0.monitor_confirm_run"  # #3166 R-14
        # #2451: #2380 (0ef3ae49) — a chat-decided run wrote through the chat card already
        " and not s00_run_inputs.rows_derived.0.chat_decided_run") + f") and not (reply_only and {r})) and not s04e_comment_text.rows_derived.0.dup_comment"  # #2589
    assert _step(pack, "wf_ams_w1_02", "s05_approval")["payload"]["title"] == \
        "${s00_run_inputs.rows_derived.0.card_title_run}"  # #2310: no ticket summary
    early = _step(pack, "wf_ams_w1_01", "s07e_fields_handoff")["params"]["handoff_inputs"]
    assert early["fields_only"] is True
    row = _step(pack, "wf_ams_w1_02", "s02e_transform")["inputs"]["rows"][0]
    for key in ("assignee", "duedate_override", "labels"):
        assert "s00_run_inputs.rows_derived.0." in row[key], key
    body = _step(pack, "wf_ams_w1_02", "s06b_jira_add_comment")["params"]["comment_body"]
    assert "s02f_assignee_line" not in body  # #2335 (R-6): the person is the Jira field only
    # every workflow handing off to W1-02 still passes its declared-input check
    declared = {"_handoff": {}, **{i["name"]: i for i in w2["inputs"]}}
    users = []
    for path in glob.glob(str(PACK_PATH.parent / "*.json")):
        for wf in json.loads(Path(path).read_text("utf-8")).get("workflows") or []:
            for step in wf.get("definition", {}).get("steps") or []:
                params = step.get("params") or {}
                if params.get("target_workflow") != "wf_ams_w1_02":
                    continue
                handed = params.get("handoff_inputs") or {}
                assert set(handed) <= set(declared), (wf["id"], step["id"])
                sample = {"array": [], "boolean": True, "enum": "Incident"}  # a ${…} resolved
                check_declared_inputs(w2, {k: (sample.get(declared[k].get("type"), "x")
                                               if isinstance(v, str) else v)
                                           for k, v in handed.items()})
                users += [(wf["id"], step["id"])] if "fields_only" in handed else []
    # #2275 (spec ams-w1-intake-skills R-7): besides W1-01, only the shared intake block's
    # early hand-off (a manual / KB-chat run of a use-case workflow) asks for fields only
    assert ("wf_ams_w1_01", "s07e_fields_handoff") in users
    assert all(w == "wf_ams_w1_01" or s == "ib_fields_handoff" for w, s in users), users


# ── spec ams-inc-21-1-aegis R-15: W1-01 routes "không in được boom" tickets to INC-21.1 ──────
INC21_TITLES = [  # owner keyword set (OQ-14): a failure phrase + boom / bom
    "[RSA] Shop 99901 không in được boom giá", "Không hiển thị boom hotsale SKU 99000101",
    "Chưa in được bom cấu hình máy cũ", "In Bom không hiện sản phẩm, boom giá trắng thông tin",
    "Không tìm thấy sản phẩm để in boom", "Boom cấu hình không có thông tin",
    "Lỗi in boom hotsale tại shop"]  # R-15: "in boom" / "boom hotsale" / "boom cấu hình"
NOT_INC21_TITLES = [  # owner exclusions: noti, thông báo, sai giá, lệch, tràn, xoay
    "Boom giá sai giá so với hệ thống, không in được", "Không hiện noti boom giá về shop",
    "Thông báo boom giá không hiển thị", "Giá trên boom lệch giá bán, không in lại được",
    "In boom bị tràn chữ", "Boom in ra bị xoay ngang, không in đúng khổ"]


def _w1_01_route(text: str, rules: list, *, project: str = "FADS", use_case_code: str = "") -> str:
    """``s07a_project_key`` (keyword scoring, the pack's own derivations) → its use case."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")["definition"]
    step = effective_step(next(st for st in wf["steps"] if st["id"] == "s07a_project_key"))
    row = {"key": f"{project}-1", "text": text, "use_case_code": use_case_code, "target_user": "",
           "comments": None, "attachments": None, "kw_rules": rules}
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0]["use_case"]


def test_inc21_boom_tickets_route_to_their_workflow_and_exclusions_do_not():
    pack = _pack()
    rules = _table(pack, "ams_use_case_keywords")
    routes = {r["use_case"]: r["workflow_id"] for r in _table(pack, "ams_use_case_routes")}
    assert routes["INC-21.1"] == "wf_ams_inc_21_1"
    assert {t["name"]: t["version"] for t in pack["tables"]
            if t["name"] in ("ams_use_case_routes", "ams_use_case_keywords",
                             "ams_use_case_fields")} == {
        "ams_use_case_routes": "1.25.1", "ams_use_case_keywords": "1.51.1", "ams_use_case_fields": "1.61.0"}  # #2977 resync: keywords 1.43.0 (#2909), fields 1.53.0 (#2746/#2798/#2841); #2536 INC-24.1 (routes 1.17.0, keywords 1.28.0 two TADS rows, fields 1.32.0); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2413 none_of column + INC-03.1 / 03.2 / 05.1 rows; #2414 TADS · INC-06.1 fields row; #2321 FADS · INC-02.1 fields row; #2302 INC-12.3 route / keywords, INC-12.1 + INC-12.3 fields (ci sync: above 1.11.0 / 1.13.0 / 1.21.0); #2053 INC-02.3 five FADS keyword rows (1.13.0); #2205 SR-24.01 (route, 6 TADS keyword rows, fields; one minor above ci 1.9.0 / 1.10.0 / 1.20.0); #2293 INC-13.1 route / keyword / monitor_ams_required; #2219 INC-19.1 monitor_ams_required; #2177 INC-07.1 monitor_ams_required; #2263 SR-05.1 row (1.17.0); #2090 SR-22.2 monitor_ams_required; #2253 INC-20.1 merged into INC-03.1 (route + keyword rows); #2091 INC-11.1 row TADS → VADS (OQ-16); #2218 monitor_ams_required; #2171 INC-14.1 monitor_only; #2132 SR-22.1 (route, TADS «log thao tác» row, fields); #2090 SR-22.2 (route, its TADS keyword rows, fields; keywords 1.8.0 voucher + KM); #2126 SR-23.1 (T-2: its 3 FADS keyword rows); #2077 SR-22.3 + keyword project; #2084 SR-23.2;
    # #2091 INC-11.1; #2055 INC-15.2; #2085 SR-23.3 (1.5.1: problem rows 0.05, review P2-7;
    # fields 1.9.0: ci already ships 1.8.0 with the INC-15.2 row — review F-1)
    dispatch = next(st for w in pack["workflows"] if w["id"] == "wf_ams_w1_01"
                    for st in w["definition"]["steps"] if st["id"] == "s07c_action")
    assert "wf_ams_inc_21_1" in dispatch["params"]["allowed_targets"]
    for title in INC21_TITLES:
        assert _w1_01_route(title, rules) == "INC-21.1", title
    others = [r for r in rules if r["use_case"] != "INC-21.1"]
    for title in NOT_INC21_TITLES:
        # an excluded ticket scores exactly as if INC-21.1 had no rule at all
        assert _w1_01_route(title, rules) == _w1_01_route(title, others) != "INC-21.1", title
