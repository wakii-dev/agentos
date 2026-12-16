"""spec approval-ux-wave-3 A-1 / A-2 / A-3 (#3240): each approval card row carries ONE ordinary
sentence of what approving does (``action_text``) and, for a guarded write, the plain words of
when it may not happen (``condition_text``). DB-free.

Red when reverted:
  * ``action_text`` order (approval_text → title → plain → "")     → test_action_text_*
  * ``condition_text`` from ``approval_condition``                → test_condition_text_*
  * a labeled tool with no argument value gets no sentence (the
    FADS-53943 row: ``jira_update_issue`` with ``issue_key`` only) → test_labeled_tool_without_*
  * the candidate does not carry the step's card words            → test_candidates_carry_*
  * ``agentos_approval_unlabeled_total`` not counted              → test_unlabeled_row_is_counted
  * a write tool a pack can put on a card has no ``plain``         → test_every_pack_write_tool_*
  * a system / tool name back in the reader words                 → test_reader_words_name_*
  * a W1-02 card write without its own sentence                   → test_w1_02_every_card_write_*
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.tools import approval_preview as ap
from services.runtime.tools.approval_preview import describe_action
from services.runtime.tools.mcp_egress_bindings import egress_candidates
from services.runtime.workflow_resolve import _resolve

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
#: Names of systems / connectors the approver must not read on the main line (A-1) — the SAME
#: data the card reads (``approval_labels.json`` ``not_reader_words``).
SYSTEM_NAMES = re.compile(json.loads(ap.LABELS_PATH.read_text("utf-8"))["not_reader_words"],
                          re.IGNORECASE)


def _row(candidate: dict) -> dict:
    return describe_action({"step_id": "s06", "server": "jira-write", "arguments": {},
                            **candidate}, strategy="item_actor_pat", owner="o", runner="r",
                           browse_url="https://reqs.test/browse/{key}")


def test_action_text_prefers_the_step_sentence_then_the_title_then_the_tool_plain():
    base = {"tool": "jira_update_issue", "arguments": {"issue_key": "FADS-1"}}
    assert _row({**base, "approval_text": "Gắn Monitor cho ticket", "title": "T (6.3)"}
                )["action_text"] == "Gắn Monitor cho ticket"
    assert _row({**base, "title": "Cập nhật ticket"})["action_text"] == "Cập nhật ticket"
    assert _row(base)["action_text"] == "Cập nhật thông tin của ticket"
    assert _row({**base, "approval_text": "  ", "title": ""})["action_text"] \
        == "Cập nhật thông tin của ticket"  # blank words never win


@pytest.mark.parametrize("title", [
    "Ghi kết quả + bằng chứng lên ticket → WF-W1-04 (4.1)",
    "Thực hiện: Ticket về FIM",
    "Import người phụ thuộc hợp lệ vào Inside",
    "Cấp quyền space Confluence cho đúng người (đã duyệt)",
])
def test_a_title_naming_a_system_or_code_falls_through_to_the_plain_sentence(title):
    """AD-A5: the 12 workflows whose write-step titles still carry system names / step codes
    reach the approver as the tool's plain sentence, never as the raw title."""
    row = _row({"tool": "jira_add_comment", "title": title, "arguments": {"issue_key": "X-1"}})
    assert row["action_text"] == json.loads(ap.LABELS_PATH.read_text("utf-8")
                                            )["tools"]["jira_add_comment"]["plain"]
    assert not SYSTEM_NAMES.search(row["action_text"])


def test_every_shipped_write_step_reaches_the_card_without_system_words():
    """Every write step of every shipped pack: the sentence the card would show (approval_text →
    a reader title → plain) names no system and no step code."""
    writes = _library_write_tools()
    labels = json.loads(ap.LABELS_PATH.read_text("utf-8"))["tools"]
    bad = []
    for path in PACKS.glob("*.json"):
        if path.name.startswith("library-"):
            continue
        for wf in json.loads(path.read_text("utf-8")).get("workflows") or ():
            for step in (wf.get("definition") or {}).get("steps") or ():
                tool = writes.get((step.get("skill_ref") or {}).get("skill_id"))
                if not tool:
                    continue
                row = _row({"tool": tool, "title": step.get("title"),
                            "approval_text": step.get("approval_text")})
                if not row["action_text"] or SYSTEM_NAMES.search(row["action_text"]):
                    bad.append((wf.get("id"), step.get("id"), row["action_text"]))
    assert labels and bad == []


def test_action_text_is_empty_when_nothing_declares_it_and_the_row_is_unlabeled():
    row = _row({"tool": "brand_new_write", "server": "other"})
    assert row["action_text"] == "" and row["unlabeled"] is True
    assert _row({"tool": "brand_new_write", "server": "other", "title": "Ghi hồ sơ"}
                )["action_text"] == "Ghi hồ sơ"


def test_condition_text_is_the_declared_words_only():
    base = {"tool": "jira_transition", "conditional": True, "arguments": {"issue_key": "X-1"}}
    assert _row({**base, "approval_condition": "Chỉ khi ticket còn mở"})["condition_text"] \
        == "Chỉ khi ticket còn mở"
    assert _row(base)["condition_text"] == ""  # undeclared: the Portal shows its generic words


def test_labeled_tool_without_an_argument_value_still_has_a_sentence():
    """FADS-53943: ``jira_update_issue`` with ``issue_key`` only had no line ⇒ raw tool name."""
    row = _row({"tool": "jira_update_issue", "arguments": {"issue_key": "FADS-53943"}})
    assert row["lines"] == [] and row["action_text"] == "Cập nhật thông tin của ticket"
    assert row["ticket"] == "FADS-53943" and not row.get("unlabeled")
    # the shape is unchanged — keys only added
    assert {"step_id", "server", "tool", "conditional", "arguments", "actor", "actor_name",
            "ticket", "ticket_url", "label", "lines"} <= set(row)


def test_candidates_carry_the_steps_card_words_plain_and_for_each():
    steps = [{"id": "s04", "type": "approval"},
             {"id": "s05", "depends_on": ["s04"], "activity": "mcp_call", "guard": "x",
              "title": "Ghi (6.3)", "approval_text": "Gắn Monitor", "approval_condition": "Khi thiếu",
              "inputs": {"server": "jira-write", "tool": "jira_update_issue",
                         "arguments": {"issue_key": "${k}"}}},
             {"id": "s06", "depends_on": ["s04"], "activity": "mcp_call",
              "for_each": {"over": "${items}", "as": "item"}, "approval_text": "Bình luận",
              "inputs": {"server": "jira-write", "tool": "jira_add_comment",
                         "arguments": {"issue_key": "${item.k}"}}}]
    rows = egress_candidates(steps, "s04", {"k": "A-1", "items": [{"k": "B-1"}]}, _resolve)
    one, item = rows
    assert (one["title"], one["approval_text"], one["approval_condition"]) == (
        "Ghi (6.3)", "Gắn Monitor", "Khi thiếu")
    assert item["approval_text"] == "Bình luận" and "title" not in item
    shown = describe_action(one, strategy=None, owner="", runner="", browse_url="")
    assert (shown["action_text"], shown["condition_text"]) == ("Gắn Monitor", "Khi thiếu")


def test_unlabeled_row_is_counted():
    metric = ap.UNLABELED_TOTAL.labels("brand_new_write")
    before = metric._value.get()  # noqa: SLF001
    _row({"tool": "brand_new_write", "server": "other"})
    assert metric._value.get() == before + 1  # noqa: SLF001
    labeled = ap.UNLABELED_TOTAL.labels("jira_add_comment")
    before = labeled._value.get()  # noqa: SLF001
    _row({"tool": "jira_add_comment"})
    assert labeled._value.get() == before  # noqa: SLF001


def _library_write_tools() -> dict[str, str]:
    """``{skill_id: tool}`` of every library definition whose op writes (``tool_call``)."""
    out = {}
    for path in PACKS.glob("library-*.json"):
        for skill in json.loads(path.read_text("utf-8")).get("skills") or ():
            for op in (skill.get("spec") or {}).get("operations") or ():
                if op.get("kind") == "tool_call":
                    out[skill["skill_id"]] = str((op.get("params") or {}).get("tool"))
    return out


def _pack_write_tools() -> set[str]:
    """Every write tool a shipped pack can put on an approval card: the library write
    definitions (what a pack step pins) + the write tools a worker pack declares itself."""
    tools = set(_library_write_tools().values())
    for path in PACKS.glob("*.json"):
        if path.name.startswith("library-"):
            continue
        for server in json.loads(path.read_text("utf-8")).get("mcp_servers") or ():
            for tool in server.get("tools") or ():
                if isinstance(tool, dict) and tool.get("effects") == "write":
                    tools.add(str(tool["name"]))
    return tools


def test_every_pack_write_tool_has_a_plain_sentence():
    labels = json.loads(ap.LABELS_PATH.read_text("utf-8"))["tools"]
    tools = _pack_write_tools()
    assert {"jira_update_issue", "jira_add_comment", "updateDsmsShop"} <= tools  # scan is live
    missing = sorted(t for t in tools if not str((labels.get(t) or {}).get("plain") or "").strip())
    assert missing == [], f"thêm `plain` vào approval_labels.json cho: {missing}"


def test_reader_words_name_no_system_and_no_tool():
    labels = json.loads(ap.LABELS_PATH.read_text("utf-8"))
    for name, tool in labels["tools"].items():
        words = [tool.get("plain") or "", tool.get("label") or ""]
        for line in tool.get("lines") or ():
            words += [line["text"], (line.get("when") or {}).get("text", "")]
        for text in words:
            assert not SYSTEM_NAMES.search(text) and name not in text, (name, text)


def _w1_02_steps() -> list[dict]:
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")
    return wf["definition"]["steps"]


def test_w1_02_every_card_write_has_its_own_plain_sentence():
    writes = _library_write_tools()
    steps = [s for s in _w1_02_steps() if (s.get("skill_ref") or {}).get("skill_id") in writes]
    assert len(steps) >= 20
    for step in steps:
        text = step.get("approval_text") or ""
        assert text.strip() and not SYSTEM_NAMES.search(text), (step["id"], text)
        cond = step.get("approval_condition")
        if cond is not None:
            assert step.get("guard") and cond.strip() and not SYSTEM_NAMES.search(cond), step["id"]


@pytest.mark.parametrize("key", ["approval_text", "approval_condition"])
def test_the_pack_schema_admits_the_card_word_keys(key):
    schema = json.loads((PACKS.parents[3] / "contracts/schemas/worker-pack.schema.json"
                         ).read_text("utf-8"))
    step = schema["$defs"]["WorkerPackSkillUsageStep"]
    assert step["additionalProperties"] is False and step["properties"][key]["type"] == "string"
