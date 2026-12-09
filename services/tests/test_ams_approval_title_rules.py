"""#2310 T-10 — pack-level title rules for AMS approval cards (spec ams-approval-card-ticket-info
R-1 / R-6 / R-9, D-6, D-7, OQ-5).

Owner decision b (2026-11-21): an AMS approval title MAY carry the ticket KEY (#2361 R-12 of
ams-use-case-contract: "<KEY> · Gắn PL và chuyển team dự án") but MUST NOT carry the ticket NAME
(Jira ``summary`` / ``ticket.summary`` / ``ticket_summary`` / the removed #2145 step
``s02g_card_title``). This scan covers every ``type: "approval"`` step of every AMS
workflow in ``workforce_seed/packs/*.json`` (not ``drafts/``, not ``authoring/``). Red when any
title regains a ticket-name ref, when a new AMS workflow names its ticket-key input outside
``TICKET_KEY_INPUTS`` (OQ-5: the list is closed; extend it deliberately), or when an R-9
``ticket_view`` block loses its shape.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.approval_ticket import TICKET_KEY_INPUTS, default_title

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1_PACK = PACKS / "ams-w1-ticket-coordination.json"
MIN_AMS_APPROVAL_STEPS = 35  # W5 redesigns 42 → 35: SR-01.1 (#2724: 2.2.0 is read-only, its approval card is gone), SR-01.2 (#2746), SR-15.1 (#2655), SR-18.1 (#2652) dropped their notice / human-task cards; #2613: W7 SR-06.1 / 07.1 / 08.1 2 cards → 1 (one AMS card before the mail, no export), 45 → 42; #2465: SR-04.2 3 → 1 card (notice + person step dropped, one card before the write); measured 46 on 85118346, 49 on 8df5e280 (+ s05h, s06, s06m); >= so a new pack does not break the test

#: AMS workflows with an approval step but NO ticket-key run input, by design.
#: wf_ams_w1_03 is the scheduled stale-ticket scan (W1-03): it has no inputs; its card carries
#: ``ticket_view.issue_keys`` (a set of tickets) instead of one key.
NO_TICKET_KEY_INPUT_EXCEPTIONS = {"wf_ams_w1_03"}

#: References that put the ticket NAME in a title. issue_key / ticket_key / ticket.key are allowed.
_FORBIDDEN_NAME_REFS = (r"ticket_summary", r"ticket\.summary", r"s02g_card_title")
_REF = re.compile(r"\$\{([^}]*)\}")


def _workflows() -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for pack in sorted(PACKS.glob("*.json")):
        data = json.loads(pack.read_text(encoding="utf-8"))
        for w in data.get("workflows", []):
            df = w.get("definition", w)
            if df.get("domain") == "ams":
                out.append((w["id"], df))
    return out


def _approvals() -> list[tuple[str, dict, dict]]:
    return [(wid, df, s) for wid, df in _workflows() for s in df["steps"] if s.get("type") == "approval"]


def _input_names(df: dict) -> list[str]:
    ins = df.get("inputs") or []
    return [i if isinstance(i, str) else i.get("name") for i in ins]


def _jira_get_issue_ids(df: dict) -> set[str]:
    ids = set()
    for s in df["steps"]:
        sid = (s.get("skill_ref") or {}).get("skill_id", "")
        if s.get("tool") == "jira_get_issue" or s.get("skill") == "jira_get_issue" or sid.endswith("jira_get_issue"):
            ids.add(s["id"])
    return ids


def _effective_title(step: dict) -> str | None:
    payload = step.get("payload") or {}
    title = payload.get("title")
    return title if isinstance(title, str) and title else default_title(step)


def _forbidden_refs(title: str, jira_steps: set[str]) -> list[str]:
    bad = []
    for body in _REF.findall(title):
        if any(re.search(rf"(?<![\w.]){p}(?!\w)", body) for p in _FORBIDDEN_NAME_REFS):
            bad.append(body)
            continue
        for sid in jira_steps:
            if re.search(rf"(?<![\w.]){re.escape(sid)}\.summary\b", body):
                bad.append(body)
    return bad
def test_scan_covers_at_least_35_ams_approval_steps() -> None:
    count = len(_approvals())
    assert count >= MIN_AMS_APPROVAL_STEPS, f"only {count} AMS approval steps found"


def test_effective_title_never_references_the_ticket_name() -> None:
    offenders = []
    for wid, df, step in _approvals():
        title = _effective_title(step)
        if not title:
            continue
        bad = _forbidden_refs(title, _jira_get_issue_ids(df))
        if bad:
            offenders.append((wid, step["id"], title, bad))
    assert not offenders, f"approval titles repeat the ticket name: {offenders}"
def test_forbidden_refs_reject_the_name_and_allow_the_key() -> None:
    jira = {"s02a_jira_get_issue"}
    for body in ("${s02a_jira_get_issue.summary}", "${ticket.summary}", "${ticket_summary}",
                 "${s02g_card_title.rows_derived.0.card_title}"):
        assert _forbidden_refs(body, jira), body
    for body in ("${issue_key} · Gắn", "${ticket_key}", "${ticket.key}"):
        assert not _forbidden_refs(body, jira), body
def test_every_ams_approval_workflow_declares_a_known_ticket_key_input() -> None:
    allowed = set(TICKET_KEY_INPUTS) | {n.split(".")[0] for n in TICKET_KEY_INPUTS}
    unknown, stale_exceptions = [], []
    seen_no_input = set()
    for wid, df in _workflows():
        if not any(s.get("type") == "approval" for s in df["steps"]):
            continue
        if allowed & set(_input_names(df)):
            continue
        seen_no_input.add(wid)
        if wid not in NO_TICKET_KEY_INPUT_EXCEPTIONS:
            unknown.append((wid, _input_names(df)[:6]))
    stale_exceptions = sorted(NO_TICKET_KEY_INPUT_EXCEPTIONS - seen_no_input)
    assert not unknown, f"ticket-key input outside TICKET_KEY_INPUTS (OQ-5): {unknown}"
    assert not stale_exceptions, f"exception no longer needed, remove it: {stale_exceptions}"


def test_default_title_of_every_ams_approval_step_is_clean() -> None:
    bad = []
    for wid, _df, step in _approvals():
        t = default_title(step)
        if t is None:
            continue
        if "${" in t or t.startswith("Lấy duyệt:") or len(t) > 120:
            bad.append((wid, step["id"], t))
    assert not bad, bad


# ── W1-02 s00 titles evaluated with the engine's own evaluator ────────────────────────────

def _w1(wid: str) -> dict:
    data = json.loads(W1_PACK.read_text(encoding="utf-8"))
    return next(w for w in data["workflows"] if w["id"] == wid).get("definition")


def _step(wid: str, sid: str) -> dict:
    return next(s for s in _w1(wid)["steps"] if s["id"] == sid)


@pytest.mark.parametrize("handoff", ["wfr_parent", ""])
@pytest.mark.parametrize("conclusion", [False, True])
def test_w1_02_run_titles_evaluated_hold_the_key_and_no_name(handoff: str, conclusion: bool) -> None:
    from services.runtime.specs.expr_engine import evaluate
    d = {x["as"]: x["expr"] for x in _step("wf_ams_w1_02", "s00_run_inputs")["params"]["derivations"]}
    col = {"issue_key": "TADS-1", "handoff_parent": handoff, "conclusion_run": conclusion,
           "ticket_summary": "Lỗi thanh toán ví", "summary": "Lỗi thanh toán ví"}
    col["run_mode"] = evaluate(d["run_mode"], {"col": col})
    col["card_title"] = evaluate(d["card_title"], {"col": col})
    run_title = evaluate(d["card_title_run"], {"col": col})
    # #2361 R-12 (upstream): "<KEY> · …", no mode tag, no step number
    assert col["card_title"] == "TADS-1 · Gắn Monitor và chuyển team dự án"
    assert run_title == ("TADS-1 · Gắn PL và chuyển team dự án" if conclusion else col["card_title"])
    for t in (col["card_title"], run_title):
        assert "Lỗi thanh toán ví" not in t
# ── D-7: the W1-02 card titles, exactly ────────────────────────────────────────────────────
def _title(path: str, wid: str, sid: str) -> str:
    data = json.loads((PACKS / path).read_text(encoding="utf-8"))
    df = next(w for w in data["workflows"] if w["id"] == wid).get("definition")
    return next(s for s in df["steps"] if s["id"] == sid)["payload"]["title"]
@pytest.mark.parametrize(("path", "wid", "sid", "expected"), [
    ("ams-w1-ticket-coordination.json", "wf_ams_w1_02", "s05_approval",
     "${s00_run_inputs.rows_derived.0.card_title_run}"),
    ("ams-w1-ticket-coordination.json", "wf_ams_w1_02", "s05c_conclusion_approval",
     "${s00_run_inputs.rows_derived.0.card_title_run}"),
    ("ams-w1-ticket-coordination.json", "wf_ams_w1_02", "s05h_chat_approval",
     "${s00_run_inputs.rows_derived.0.card_title_run}"),
    ("ams-w1-ticket-coordination.json", "wf_ams_w1_02", "s05t_confirm_approval",
     "Kéo ticket ${issue_key} sang 1. Confirm (đã có xác nhận của TBP)"),
    ("ams-w1-ticket-coordination.json", "wf_ams_w1_02", "s05a_assign_approval",
     "Gắn Assignee = Monitor cho ticket ${issue_key}"),
])
def test_d7_target_titles_are_exact(path: str, wid: str, sid: str, expected: str) -> None:
    assert _title(path, wid, sid) == expected


# ── R-9: ticket_view description (W1-02) / issue_keys without description (W1-03) ────────

@pytest.mark.parametrize("sid", ["s05_approval", "s05t_confirm_approval", "s05a_assign_approval",
                                 "s05c_conclusion_approval", "s05h_chat_approval"])
def test_r9_w1_02_ticket_view_carries_the_description(sid: str) -> None:
    view = _step("wf_ams_w1_02", sid)["payload"]["ticket_view"]
    assert view["description"] == "${s02a_jira_get_issue.description?}"


def test_r9_w1_03_ticket_view_is_a_key_set_without_description() -> None:
    view = _step("wf_ams_w1_03", "s04_approval")["payload"]["ticket_view"]
    assert view["issue_keys"] == "${s03_stale.stale.*.key}"
    assert "description" not in view
