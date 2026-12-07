"""spec ams-w1-auto-access-monitor R-24..R-27 (#1966) — the parts that need no database.

R-26 the multi-value editable input (amendment normalisation + required), the options
pointer's ``[key=value]`` selector, and the pack's own expressions evaluated by the real
expression engine on representative rows (R-24 Assignee = Monitor, R-25 PL kept / default /
several). The run-level golden replays live in the PG suite on EKS.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._pack_step_params import effective_steps

PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"


def _wf(wid: str) -> dict:
    data = json.loads(PACK.read_text(encoding="utf-8"))
    w = next(x for x in data["workflows"] if x["id"] == wid)
    return w.get("definition", w)


def _step(wid: str, sid: str) -> dict:
    return next(s for s in effective_steps(_wf(wid)["steps"]) if s["id"] == sid)


def _derive(step: dict, row: dict) -> dict:
    """Run a column_derive step's derivations in order on one row, like the op does."""
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


# ── R-26: multi-value editable input ─────────────────────────────────────────

DEF = {"inputs": [{"name": "pl", "type": "string", "required": False}],
       "steps": [{"id": "ap", "type": "approval",
                  "editable_inputs": [{"name": "pl", "multiple": True, "required": True}]}]}


def test_multi_value_amendment_is_normalised_one_per_line():
    from services.runtime.approval_amendments import amendment_problems

    changes, problems = amendment_problems(DEF, "ap", {"pl": " PL3 \n\nPL8\nPL3 "},
                                           current={"pl": "PL8"})
    assert problems == {}
    assert changes == {"pl": ("PL8", "PL3\nPL8")}


def test_multi_value_same_list_reordered_spaces_is_no_change():
    from services.runtime.approval_amendments import amendment_problems

    changes, problems = amendment_problems(DEF, "ap", {"pl": "PL8\n PL3"},
                                           current={"pl": "PL8\nPL3"})
    assert changes == {} and problems == {}


def test_multi_value_required_empty_and_too_many_are_refused():
    from services.runtime.approval_amendments import MAX_MULTI_ITEMS, amendment_problems

    _c, problems = amendment_problems(DEF, "ap", {"pl": "\n \n"}, current={"pl": "PL8"})
    assert "pl" in problems
    many = "\n".join(f"PL{i}" for i in range(MAX_MULTI_ITEMS + 1))
    _c, problems = amendment_problems(DEF, "ap", {"pl": many}, current={})
    assert "pl" in problems


# ── options pointer: [key=value] selects one element of an array ────────────

def test_pointer_selects_the_element_by_key():
    from services.runtime.tools.mcp_options import _pointer

    doc = {"items": [{"id": "duedate"},
                     {"id": "customfield_10530", "allowed_values": [{"id": "1", "value": "PL8"}]}]}
    assert _pointer(doc, "/items/[id=customfield_10530]/allowed_values") == [
        {"id": "1", "value": "PL8"}]


def test_pointer_selector_without_match_fails_loud():
    from services.runtime.tools.mcp_options import OptionsSourceError, _pointer

    with pytest.raises(OptionsSourceError):
        _pointer({"items": [{"id": "x"}]}, "/items/[id=customfield_10530]/allowed_values")


# ── W1-01 s07d_fields: PL kept / default, Assignee follows Monitor (R-24/25) ─

CFG = [{"project": "TADS", "use_case": "SR-10.1", "pl": "PL8. Hệ thống khác",
        "epic": "TADS-6634", "assignee": "monitor"}]


def _w1_01(ticket_pl, monitor=""):
    return _derive(_step("wf_ams_w1_01", "s07d_fields"),
                   {"key": "TADS-1", "project_key": "TADS", "use_case": "SR-10.1",
                    "route": "wf_ams_sr_10_1", "ticket_monitor": monitor,
                    "ticket_pl": ticket_pl, "fields_cfg": CFG})


def test_w1_01_ticket_without_pl_gets_the_use_case_default():
    out = _w1_01("")
    assert out["pl"] == "PL8. Hệ thống khác"
    assert out["pl_source"] == "PL mặc định của use case"


def test_w1_01_ticket_pl_is_kept_all_values():
    out = _w1_01(["PL3. Bán hàng", "PL5. Kho"])
    assert out["pl"] == "PL3. Bán hàng\nPL5. Kho"
    assert out["pl_source"] == "giữ PL đang có trên ticket"


def test_w1_01_assignee_follows_monitor_flag_even_without_monitor():
    out = _w1_01("", monitor="")
    assert out["assignee_from_monitor"] is True and out["monitor"] == ""


# ── W1-02: Assignee = Monitor on the card; several PL written (R-24/25) ─────

def _w1_02_inputs(**kw):
    row = {"issue_key": "TADS-1", "monitor": "", "assignee": "", "duedate": "", "labels": None,
           "fields_only": True, "handoff_parent": "run_p", "assignee_from_monitor": "",
           "pl": ""}
    row.update(kw)
    return _derive(_step("wf_ams_w1_02", "s00_run_inputs"), row)


def test_w1_02_assignee_is_the_card_monitor_when_flagged():
    out = _w1_02_inputs(monitor="39668", assignee_from_monitor=True)
    assert out["assignee_in"] == "39668"


def test_w1_02_explicit_assignee_wins_and_no_flag_means_masterdata():
    assert _w1_02_inputs(monitor="39668", assignee="111",
                         assignee_from_monitor=True)["assignee_in"] == "111"
    assert _w1_02_inputs(monitor="39668")["assignee_in"] is None


def test_w1_02_pl_lines_first_and_all():
    out = _w1_02_inputs(pl="PL3. Bán hàng\n\nPL8. Hệ thống khác\n")
    assert out["pl_first"] == "PL3. Bán hàng"
    assert out["pl_all"] == "PL3. Bán hàng\nPL8. Hệ thống khác"


def test_w1_02_writes_every_matched_pl_and_names_the_unmatched():
    step = _step("wf_ams_w1_02", "s02e_transform")
    keep = {"pl_list", "pl_options", "pl_unmatched", "pl_option"}
    derivs = [d for d in step["params"]["derivations"] if d["as"] in keep]
    from services.runtime.specs.expr_engine import evaluate

    ef = {"customfield_10530": {"allowed_values": [{"id": "10", "value": "PL3. Bán hàng"},
                                                   {"id": "18", "value": "PL8. Hệ thống khác"}]}}
    col = {"pl": "PL3. Bán hàng", "pl_all": "PL3. Bán hàng\nPL8. Hệ thống khác\nPLX",
           "ef": ef}
    for d in derivs:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    assert [o["id"] for o in col["pl_options"]] == ["10", "18"]
    assert col["pl_unmatched"] == ["PLX"]


def test_w1_02_card_offers_pl_as_a_multi_value_jira_list():
    ap = _step("wf_ams_w1_02", "s05_approval")
    pl = next(e for e in ap["editable_inputs"] if isinstance(e, dict) and e["name"] == "pl")
    assert pl["multiple"] is True
    src = pl["x-agentos-options-from"]
    assert src["tool"] == "jira_get_edit_fields"
    assert src["items"] == "/items/[id=customfield_10530]/allowed_values"


# ── load-time validation: what pack sync runs (the CI failure of 2026-11-10) ──

def test_every_w1_step_passes_the_pack_sync_param_validation():
    """``apply_params`` (strict expression vocabulary — no ``.strip``/``.split``) on every
    library-backed step of the W1 pack: a pack that fails here is refused at sync."""
    import glob

    from services.runtime.workforce_seed.skill_library import apply_params

    lib = {}
    for f in glob.glob(str(PACK.parent / "library-*.json")):
        for sk in json.loads(Path(f).read_text(encoding="utf-8")).get("skills", []):
            lib[(sk["skill_id"], sk["version"])] = sk["spec"]
    data = json.loads(PACK.read_text(encoding="utf-8"))
    for w in data["workflows"]:
        for st in w.get("definition", w)["steps"]:
            ref = st.get("skill_ref")
            if ref:
                apply_params(lib[(ref["skill_id"], ref["version"])], st.get("params") or {},
                             f"{w['id']}/{st['id']}")


def test_split_text_is_the_mirror_of_join_text():
    from services.runtime.specs.expr_engine import evaluate

    assert evaluate(r"split_text(' a \n\nb ', '\n')") == ["a", "b"]
    assert evaluate(r"split_text(None, '\n')") == []
    assert evaluate("split_text(['a, b', 'c'], ', ')") == ["a", "b", "c"]


@pytest.mark.parametrize("extracted,expected", [
    ("User 42113", "42113"), ("User: 42113", "42113"), ("Tài khoản 75986", "75986"),
    ("username anhhh30", "anhhh30"), ("42113", "42113"), ("Nguyễn Văn A", "Nguyễn Văn A"),
])
def test_w1_01_label_is_stripped_from_the_extracted_account(extracted, expected):
    """#1968 (TADS-66731): the extractor returned «User 42113» with its label ⇒ the
    account check refused it ⇒ "thiếu tài khoản" on a complete ticket. The deterministic
    layer strips a leading User/Username/Tài khoản/Account label; a person's NAME stays
    as is so the account check still refuses it (fail-loud)."""
    from services.runtime.specs.expr_engine import evaluate

    step = _step("wf_ams_w1_01", "s07a_project_key")
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "ticket_username")
    assert evaluate(expr, {"col": {"text": "", "target_user": extracted}}) == expected


def test_w1_01_every_handoff_dedupes_per_ticket():
    """#1975 (TADS-66736): the use-case handoff (s07c_action) had no item_key, so each
    ticket edit re-ran W1-01 and minted ANOTHER SR-10.1 run + approval card. Every
    handoff of W1-01 must carry the ticket key (``live_handoff`` dedupes on it)."""
    for step in _wf("wf_ams_w1_01")["steps"]:
        ref = step.get("skill_ref") or {}
        if ref.get("skill_id") == "workflow_handoff":
            assert ref["version"] >= "1.1.0", step["id"]
            assert step["params"].get("item_key", "").startswith("${ticket.key}"), step["id"]
