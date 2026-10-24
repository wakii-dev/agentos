"""REV3-7 (spec ``teach-recorded-workflow-e2e`` R-10): activation waits on the composer's
open BLOCKING ``rule_questions`` — a rule held back as a question is a step NOT built, a
missing node. A note (``blocking: false``) and a map's list question (``map_step_id``: the
activation form carries the list, ``rows_required`` gates it) never block.

Red when reverted: drop the gate from ``routes_teams_activate.activate`` ⇒ the held case
activates (200); drop ``blocking: False`` from ``_sample_sources`` ⇒ its card counts as open.
Requires LLM_MOCK=1 (the autouse ``_env_setup`` fixture).
"""
from __future__ import annotations

from services.tests._teams_flow_helpers import _refine_scaffolds
from services.tests._workflow_owner_support import activate_owner
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    _upload_requirement,
    auth_headers,
    client,
)

HELD = {"op_index": 3, "kind": "transform", "reason": "rule_not_executable",
        "rule": "lọc dòng hủy", "question": "Bước “lọc dòng hủy” chưa dựng được — cột nào?"}
NOTE = {"op_index": None, "kind": "write_target", "reason": "write_target_not_source",
        "blocking": False, "question": "“Sheet tổng” được hiểu là nơi ghi kết quả."}
LIST = {"op_index": None, "kind": "map_items", "reason": "items_missing",
        "map_step_id": "fetch_0_map", "question": "Chạy cho những kho nào?"}


def _session_with(client, auth_headers, questions: list[dict]) -> str:
    from services.api._teams_session import get_store

    session_id = _upload_requirement(client, auth_headers)["data"]["session_id"]
    client.post(f"/teach/{session_id}/propose", headers=auth_headers)
    _refine_scaffolds(session_id)
    store = get_store()
    proposal = dict(store.get(session_id).get("team_proposal") or {})
    store.update(session_id, team_proposal={**proposal, "rule_questions": questions})
    return session_id


def _activate(client, auth_headers, session_id: str):
    return client.post(
        f"/teach/{session_id}/activate",
        json={"schedule_mode": "manual", "workflow_name": "WF câu hỏi",
              "worker_id": activate_owner()},
        headers=auth_headers,
    )


def test_open_blocking_question_refuses_activation_and_names_it(client, auth_headers):
    session_id = _session_with(client, auth_headers, [NOTE, HELD, {**HELD, "op_index": 5}])
    resp = _activate(client, auth_headers, session_id)
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
    assert body["reason"] == "open_questions"
    assert [q["op_index"] for q in body["open_questions"]] == [3, 5]
    assert [e["code"] for e in body["errors"]] == ["OPEN_RULE_QUESTION", "OPEN_RULE_QUESTION"]
    assert "Còn 2 câu hỏi" in body["detail"]
    detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
    assert detail["status"] == "draft" and detail["activation"] is None


def test_notes_and_map_list_question_never_block(client, auth_headers):
    session_id = _session_with(client, auth_headers, [NOTE, LIST])
    resp = _activate(client, auth_headers, session_id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["workflow_id"]


def test_pending_node_without_a_card_refuses_activation(client, auth_headers):
    """teach-compose-v2 D-6: the server gate reads the GRAPH too — a pending node holds
    activation even when no ``rule_questions`` card names it (Portal parity)."""
    from services.api._teams_session import get_store

    session_id = _session_with(client, auth_headers, [NOTE])
    store = get_store()
    graph = dict(store.get(session_id).get("current_graph") or {})
    pending = {"id": "stp_wait", "type": "pending", "kind": "pending", "status": "pending",
               "reason": "rule_needs_values", "question": "Giữ những dòng nào?",
               "data": {"label": "Lọc dòng", "ir_element": "stp_wait"}}
    store.update(session_id, current_graph={**graph,
                                            "nodes": [*(graph.get("nodes") or []), pending]})
    resp = _activate(client, auth_headers, session_id)
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["reason"] == "open_questions"
    assert [e["code"] for e in body["errors"]] == ["OPEN_RULE_QUESTION"]
    assert [q["question"] for q in body["open_questions"]] == ["Giữ những dòng nào?"]


def test_open_rule_questions_rule():
    from services.api._teams_contract import open_rule_questions

    assert open_rule_questions({"rule_questions": [NOTE, HELD, LIST, "x"]}) == [HELD]
    assert open_rule_questions(None) == [] and open_rule_questions({}) == []


def test_sample_file_card_is_a_note():
    """The team IS built with the file read as a source's sample ⇒ a note, not a question."""
    from services.runtime.ai._sample_sources import fold_sample_sources

    analysis = {
        "data_sources": [
            {"name": "Trang quản trị", "type": "file", "role": "input",
             "access_method": "device_recording", "description": "Tải trên máy"},
            {"name": "File mẫu don.csv", "type": "file", "role": "input",
             "access_method": "upload", "description": "File mẫu để tham chiếu cấu trúc"},
        ],
        "detailed_operations": [{"kind": "fetch", "description": "xuất đơn"}],
        "grounding": {"version": 1, "headers": [{"file": "don.csv", "columns": ["Mã đơn"]}]},
    }
    _, cards = fold_sample_sources(analysis)
    assert cards, "fixture must hit the sample-file fold"
    assert all(card["blocking"] is False for card in cards)
