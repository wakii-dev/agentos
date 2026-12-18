"""#2335 K6 (spec ams-use-case-contract R-5 / R-6) — the W1-02 card and ticket comment, lean.

* R-6 comment: ``s06b`` / ``s06kb`` write the drafted summary + the check note the use case
  handed over (``ticket_note_block``, no heading any more). The fixed proposal line «Đề xuất của
  nhân viên số AgentOS — PL · Chuỗi · Hạn xử lý · Người phụ trách · Epic · Trường chưa ghi» is
  gone (the project's info is on the Jira fields).
* R-6 draft, deterministic (coordinator decision, G0): what the model SEES decides what it can
  write. ``s04_narrative`` (no conclusion on the run) gets the ticket's key / summary /
  description and asks for the problem only; ``s04k_conclusion_narrative`` (a use case's conclusion,
  ``reply_ready``) adds ``conclusion {result, cause}``. No PL / due / assignee / check note.
* R-6 notes: a use case's ``ticket_note`` is checked by pack_lint ``ticket_note``
  (``scripts/_pack_lint_ticket_note.py``, ratchet ``scripts/.ticket-note-baseline.tsv``);
  INC-08.1 (the acceptance use case) is clean and absent from the baseline.
* R-5 card: ``s05`` / ``s05c`` drop ``ticket_note_block`` (order codes, shown again by the
  comment row of the card's planned writes) and the Assignee line; they keep PL · due date ·
  fields not written (``s02e.card_plan_note``) and the Epic note (``epic_card_note``).

Offline, no DB: pack expressions through ``specs.expr_engine``, refs through
``executor._resolve_value``, guards through ``specs.guard``, the composed comment and the
model's context through the shared golden engine. Red when reverted: each test.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from services.tests.test_ams_w1_02_conclusion_approval import _guard, _resolve, _steps, _wf

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
AMS_PACKS = sorted(PACKS.glob("ams-*.json"))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
#: The four sections AMS asked to drop (2026-11-19) + the fixed proposal line they came from;
#: compared case-insensitively (casefold).
SECTIONS = ("Kết quả kiểm tra từ AgentOS", "Kết quả kiểm tra của nhân viên số AgentOS",
            "Việc cần team dự án làm", "Thông tin đọc từ ảnh đính kèm",
            "Thông tin của dự án", "Đề xuất của nhân viên số AgentOS",
            "Tóm tắt kết quả kiểm tra")
COMMENTS = ("s06b_jira_add_comment", "s06kb_jira_add_comment")
CARDS = ("s05_approval", "s05c_conclusion_approval")
DRAFTS = ("s04_narrative", "s04k_conclusion_narrative")
COMMENT = ("${s04k_conclusion_narrative.text || s04_narrative.text || ''}"
           "${s02e_transform.rows_derived.0.ticket_note_block || ''}")


def _forbidden_in(text: str) -> list[str]:
    """Dropped sections + the pack check's patterns (case-insensitive) found in ``text``."""
    from _pack_lint_ticket_note import _PATTERNS

    low = text.casefold()
    return ([s for s in SECTIONS if s.casefold() in low]
            + [label for label, rx in _PATTERNS if rx.search(text)])


def test_w1_02_is_republished():
    assert _wf()["version"] == "2.6.0"  # #3378  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443: W1-02 1.43.1 (Start Date + nhãn thẻ, kiểu date); #2411: W1-02 1.42.0; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2366: W1-02 1.35.0 (lane by ticket Monitor); #2310: W1-02 1.39.0


@pytest.mark.parametrize("sid", COMMENTS)
def test_the_comment_is_the_summary_and_the_check_note_only(sid):
    # #2451: #2360 (85959f95) — the comment row is built once in s04e_comment_text (old_body);
    # #2587: s06kb allows post-approval fixed-tail narrowing via s05cz_actor.override_comment ||
    want = ("${s05cz_actor.rows_derived.0.override_comment || "
            "s04e_comment_text.rows_derived.0.comment_body}"
            if sid == "s06kb_jira_add_comment"
            else "${s04e_comment_text.rows_derived.0.comment_body}")
    assert _steps()[sid]["params"]["comment_body"] == want
    body = _steps()["s04e_comment_text"]["inputs"]["rows"][0]["old_body"]
    assert body == COMMENT
    for word in ("PL:", "Chuỗi", "Hạn xử lý", "Epic", "s02f_assignee_line"):
        assert word not in body, word


def test_the_check_note_block_has_no_heading():
    expr = next(d for d in _steps()["s02e_transform"]["params"]["derivations"]
                if d["as"] == "ticket_note_block")["expr"]
    assert expr.startswith("('\\n\\n' + col['note_text']") and _forbidden_in(expr) == []


def test_without_a_conclusion_the_draft_states_the_problem_only():
    """Every use case but INC-08.1 sends no reply today: the model is asked for the problem
    alone (no data checked, no conclusion it could invent) — and given nothing else."""
    s04 = _steps()["s04_narrative"]
    assert s04["inputs"] == {"context": PROBLEM_CONTEXT}
    instruction = s04["params"]["instruction"]
    assert instruction.startswith("Tóm tắt vấn đề requester gặp")
    assert "Không nêu dữ liệu đã kiểm hay kết luận" in instruction


def test_with_a_conclusion_the_draft_adds_data_and_conclusion_from_it():
    s04k = _steps()["s04k_conclusion_narrative"]
    assert s04k["inputs"] == {"context": {**PROBLEM_CONTEXT, "conclusion": {
        "result": "${reply_result?}", "cause": "${reply_cause?}"}},
        # #2570: the deterministic tail of the fallback sentence (never in the model context)
        "fallback_tail": "${s02e_transform.rows_derived.0.fallback_tail?}"}
    assert "dữ liệu đã kiểm và kết luận (chỉ từ mục conclusion)" in \
        s04k["params"]["instruction"]
    assert s04k["skill_ref"] == _steps()["s04_narrative"]["skill_ref"]


@pytest.mark.parametrize(("ready", "fields_only"), [(True, False), (False, False),
                                                    (True, True), (False, True)])
def test_exactly_one_draft_runs_unless_the_run_writes_fields_only(ready, fields_only):
    # #2474: a run without a use-case note (with one ⇒ s04_narrative only, see
    # test_ams_2474_comment_one_conclusion)
    vars_ = {"s00_run_inputs": {"rows_derived": [{"reply_ready": ready,
                                                  "fields_only_run": fields_only}]},
             "s02e_transform": {"rows_derived": [{"has_note": False}]}}
    got = {sid: _guard(_steps()[sid]["guard"], vars_) for sid in DRAFTS}
    if fields_only:
        assert got == {"s04_narrative": False, "s04k_conclusion_narrative": False}
    else:
        assert got == {"s04_narrative": not ready, "s04k_conclusion_narrative": ready}
    for card in CARDS:
        assert set(DRAFTS) <= set(_steps()[card]["depends_on"]), card


def test_no_ams_pack_text_carries_a_dropped_section_heading():
    """The heading text of a dropped section exists nowhere a comment is composed from (the
    use-case notes included); the drafts' own «không nêu …» instructions are the exception."""
    hits = []
    for path in AMS_PACKS:
        for wf in json.loads(path.read_text("utf-8")).get("workflows") or []:
            for step in wf["definition"]["steps"]:
                if step["id"] in DRAFTS:
                    continue
                low = json.dumps(step, ensure_ascii=False).casefold()
                hits += [(path.name, wf["id"], step["id"], s) for s in SECTIONS
                         if s.casefold() in low]
    assert hits == []


def test_the_composed_comment_has_no_dropped_section(tmp_path, monkeypatch):
    """The comment W1-02 really sends (golden engine, drafting double) with a clean note."""
    from services.tests._golden_fake_engine import compile_workflows
    from services.tests.test_s1_w1_pack import NOTE_HEAD, TENANT, _pack, _w1_02_comments

    note = "Đơn 80202665961794886875008 — tổng hoá đơn 184.000 đ. Kết luận: đã được thu đủ tiền."
    got = _w1_02_comments(compile_workflows(_pack(), TENANT), tmp_path, monkeypatch,
                          {"none": None, "note": note})
    assert got["note"] == got["none"] + NOTE_HEAD + note
    for text in got.values():
        assert _forbidden_in(text) == [], text


# ── R-5: the card ─────────────────────────────────────────────────────────────

def _card_vars() -> dict:
    return {"s02e_transform": {"rows_derived": [{
        "ticket_note_block": "\n\nTóm tắt kết quả kiểm tra:\nĐơn 80202665961794886875008 — khớp",
        "card_plan_note": "\n\nPL: PL1.2 · Hạn xử lý: 2026-11-26",
        "epic_card_note": "\n\nEpic: kết luận chưa có — AMS gắn nếu ticket chưa có Epic",
        "monitor_only_block": ""}]},
        "s02h_ticket_state": {"rows_derived": [{"monitor_note": ""}]},
        "s02f_assignee_line": {"rows_derived": [{"assignee_written": "TrungTM7",
                                                  "assignee_source": "SM team RSA Ecom BE"}]}}


@pytest.mark.parametrize("card", CARDS)
def test_the_card_drops_order_codes_and_assignee_detail_and_keeps_pl_due_epic(card):
    summary = _resolve(_steps()[card]["payload"]["summary"], _card_vars())
    for gone in ("80202665961794886875008", "SM team RSA Ecom BE", "TrungTM7"):
        assert gone not in summary, gone
    assert "PL: PL1.2 · Hạn xử lý: 2026-11-26" in summary
    assert "Epic: kết luận chưa có" in summary


def _plan(**row) -> str:
    from services.runtime.specs.expr_engine import evaluate

    expr = next(d for d in _steps()["s02e_transform"]["params"]["derivations"]
                if d["as"] == "card_plan_note")["expr"]
    return evaluate(expr, {"col": {"monitor_only": "", "pl_all": "", "due_write": None,
                                   "skip_note": "", **row}})


def test_the_card_plan_note_names_pl_due_and_what_was_not_written():
    assert _plan(pl_all="PL1.2", due_write="2026-11-26") == \
        "\n\nPL: PL1.2 · Hạn xử lý: 2026-11-26"
    # #2361 (R-12): what the system could not map is a system matter (skip_note stays in the
    # run's rows_derived for logs) — the approver's card never carries it.
    assert _plan(skip_note="chưa có người phụ trách đội ict — không gán Người phụ trách") == \
        "\n\nPL: chưa có · Hạn xử lý: chưa ghi"
    assert _plan(monitor_only="true", pl_all="PL1.2") == ""


# ── K4 review P3: INC-08.1's requester sentences are complete ────────────────

def test_every_inc08_fads_conclusion_row_has_both_requester_sentences():
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    rows = [r for r in table["rows"] if (r["use_case"], r["project"]) == ("INC-08.1", "FADS")]
    assert rows
    for r in rows:
        assert r["requester_reply_result"].strip() and r["requester_reply_cause"].strip(), r


# ── R-6 deterministic: what the drafting model can see (coordinator decision, G0) ─────────

PROBLEM_CONTEXT = {"issue_key": "${issue_key}", "summary": "${s02a_jira_get_issue.summary}",
                   "description": "${s02a_jira_get_issue.description}"}


def _context_seen(tmp_path, monkeypatch, case_id: str, step_id: str, *, inputs=None,
                  expect=None) -> dict:
    """The context ``step_id`` hands the drafting model on one golden case, as resolved."""
    from services.runtime.executor import _resolve_value
    from services.tests import test_s1_w1_pack as base
    from services.tests._golden_fake_engine import compile_workflows

    seen: dict = {}
    real = base._model

    def model(vars_, step, spec):
        if step["id"] == step_id:
            seen.update(_resolve_value(step["inputs"]["context"], vars_))
        return real(vars_, step, spec)

    monkeypatch.setattr(base, "_model", model)
    lines = (base.GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:]) if c["id"] == case_id)
    case["trigger"]["inputs"].update(inputs or {})
    case["expect"]["decisions"].update(expect or {})
    golden = tmp_path / "ctx.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    rc, scores = base._score(compile_workflows(base._pack(), base.TENANT), golden, tmp_path / "o")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    assert seen, f"{step_id} did not run"
    return seen


def test_the_context_the_model_receives_carries_no_dropped_field(tmp_path, monkeypatch):
    """Resolved by the engine on a conclusion run WITH a check note, a PL, a due date and a
    reply: none of the note, the PL, the due date or a system label reaches the model. #2474:
    with a note the draft is the problem only (s04_narrative) — the note is the one place the
    conclusion is said."""
    from services.tests.test_s1_w1_pack import NOTE_HEAD

    note = "Đơn 1 (RSA Long Châu qua aegis): số tiền trên ảnh 184000; AMS kiểm tra lại"
    context = _context_seen(tmp_path, monkeypatch, "reply_conclusion_lane_hands_to_w1_04",
                            "s04_narrative", inputs={"ticket_note": note},
                            expect={"outputs.s02e_transform.rows_derived.0.ticket_note_block":
                                    NOTE_HEAD + note})
    text = json.dumps(context, ensure_ascii=False, default=str)
    for gone in (note, "qua aegis", "184000", "PL1.2", "2026-10-", "TrungTM7", "90001"):
        assert gone not in text, gone
    assert set(context) == {"issue_key", "summary", "description"}


def test_a_reply_without_a_note_gives_the_model_the_conclusion_and_nothing_dropped(
        tmp_path, monkeypatch):
    """#2474 twin: a reply WITHOUT a use-case note ⇒ s04k_conclusion_narrative gets the
    conclusion {result, cause}; still no PL, due date or assignee."""
    context = _context_seen(tmp_path, monkeypatch, "reply_conclusion_lane_hands_to_w1_04",
                            "s04k_conclusion_narrative")
    text = json.dumps(context, ensure_ascii=False, default=str)
    for gone in ("PL1.2", "2026-10-", "TrungTM7", "90001"):
        assert gone not in text, gone
    assert set(context) == {"issue_key", "summary", "description", "conclusion"}
    assert context["conclusion"]["result"] and context["conclusion"]["cause"]


def test_without_a_reply_the_model_sees_the_ticket_text_only(tmp_path, monkeypatch):
    context = _context_seen(tmp_path, monkeypatch, "conclusion_run_uses_auto_approvable_card",
                            "s04_narrative")
    assert set(context) == {"issue_key", "summary", "description"}


# ── R-6: the use cases' ticket_note — one generic pack check, ratcheted ──────

def _w2() -> dict:
    return json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))


def test_no_ams_pack_adds_a_ticket_note_violation_and_the_baseline_is_current():
    from _pack_lint_ticket_note import check_ticket_notes

    for path in AMS_PACKS:
        assert check_ticket_notes(json.loads(path.read_text("utf-8"))) == [], path.name


def test_inc08_ticket_note_is_clean_and_not_in_the_baseline():
    from _pack_lint_ticket_note import load_baseline, note_hits

    assert not [r for r in load_baseline() if r[1] == "wf_ams_inc_08_1"]
    inc08 = next(w for w in _w2()["workflows"] if w["id"] == "wf_ams_inc_08_1")
    assert note_hits(inc08) == []


@pytest.mark.parametrize(("text", "label"), [
    ("AMS kiểm tra quyền rồi chạy lại", "AMS + việc"),
    ("NGƯỜI PHỤ TRÁCH: X", "người phụ trách"),  # P3: case-insensitive
    ("Chuyển PL1.1 cho đội", "chuyển PL"),
    ("số tiền trên ảnh 184000", "đọc từ ảnh"),
    ("kết luận isPayment = true", "isPayment"),
    ("đơn trên RSA ICT", "RSA"),
])
def test_a_new_violation_in_a_note_derivation_is_a_finding(text, label):
    """Red-check: one forbidden phrase added to INC-08.1's note line ⇒ a finding."""
    from _pack_lint_ticket_note import check_ticket_notes

    pack = _w2()
    inc08 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_08_1")
    line = next(d for s in inc08["definition"]["steps"] if s["id"] == "s03d_order_lines"
                for d in s["params"]["derivations"] if d["as"] == "note_line")
    line["expr"] = f"'{text} ' + " + line["expr"]
    found = check_ticket_notes({**pack, "workflows": [inc08]}, baseline=set())
    assert [f.check for f in found] == ["ticket_note"] and label in found[0].message


def test_a_baseline_row_that_no_longer_hits_is_a_finding():
    from _pack_lint_ticket_note import check_ticket_notes

    stale = ("ams-w2-order-payment-investigation", "wf_ams_inc_08_1", "s03h_handoff", "RSA")
    pack = _w2()
    workflow = next(w for w in pack["workflows"] if w["id"] == stale[1])
    found = check_ticket_notes({**pack, "workflows": [workflow]}, baseline={stale})
    assert len(found) == 1 and "xoá dòng" in found[0].message
