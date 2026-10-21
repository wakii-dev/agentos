"""T-1.2a — platform catalog context + chat toolbox (teams-new-ai-native-redesign R-03).

Covers:
  * build_platform_context renders the REAL registry catalog (no DB needed —
    registry fallback) and contains the grounding smoke anchors
    ('An Quang' + 'cqt' — the chị-Trang question from F-03).
  * Per-source degradation: one failing source renders '(không tải được)'
    without killing the rest of the context.
  * CHAT_TOOLS definitions (Anthropic ``input_schema`` envelope) ↔
    TOOL_EXECUTORS registry are consistent.
  * Each read-only list_* executor returns the documented shape.
  * get_current_draft reads teams_session_store with a no-oracle tenant gate.
  * apply_draft_operations / ask_user stay stubs (wired in chat_worker stage).
"""
from __future__ import annotations

import pytest

from services.runtime.ai import platform_context as pc


# ── build_platform_context ───────────────────────────────────────────────────


def test_context_contains_real_catalog_grounding():
    ctx = pc.build_platform_context("fptshop")
    # Smoke grounding anchors (spec T-1.2a §3): persona + portal/capability slug.
    assert "An Quang" in ctx
    assert "cqt" in ctx
    # SkillType section renders the VN display names from list_skill_types().
    assert "Thu thập dữ liệu" in ctx       # fetch
    assert "Đối soát" in ctx               # reconcile
    assert "form_upload" in ctx
    # MCP tools section.
    assert "http_fetch" in ctx
    # All five section headers present.
    for header in (
        "Loại kỹ năng (skill_type)",
        "Năng lực đã đăng ký (capability)",
        "Đội ngũ nhân viên số có sẵn (persona)",
        "Công cụ MCP",
        "Cổng dữ liệu (portal) và thực thể",
    ):
        assert f"### {header}" in ctx


def test_context_degrades_per_source_without_dying(monkeypatch):
    def boom():
        raise RuntimeError("source down")

    monkeypatch.setattr(pc, "_load_skill_types", boom)
    ctx = pc.build_platform_context("fptshop")
    # The failed source is marked, the others still render.
    assert pc.UNAVAILABLE_VI in ctx
    assert "An Quang" in ctx
    assert "http_fetch" in ctx


def test_context_tolerates_systemexit_from_vault(monkeypatch):
    """SessionVault raises SystemExit when AGENTOPS_VAULT_KEY is missing — the
    context builder must degrade, never kill the API process."""
    def boom():
        raise SystemExit("AGENTOPS_VAULT_KEY must be set")

    monkeypatch.setattr(pc, "_load_portals", boom)
    ctx = pc.build_platform_context("fptshop")
    assert pc.UNAVAILABLE_VI in ctx
    assert "Loại kỹ năng" in ctx


# ── CHAT_TOOLS definitions ───────────────────────────────────────────────────

EXPECTED_TOOL_NAMES = {
    "list_skill_types", "list_capabilities", "list_workers", "list_tools",
    "list_portals", "get_current_draft", "apply_draft_operations",
    "edit_skill_operations", "ask_user",
}


#: CHAT_TOOLS also carries the MUTATING ``apply_requirement_change`` definition
#: (chat_worker_contract.APPLY_REQUIREMENT_CHANGE_TOOL); it is dispatched by
#: chat_worker_tools._MUTATING_EXECUTORS, not by the read-only TOOL_EXECUTORS.
EXPECTED_CHAT_TOOL_NAMES = EXPECTED_TOOL_NAMES | {"apply_requirement_change"}


def test_chat_tools_definitions_shape():
    assert {t["name"] for t in pc.CHAT_TOOLS} == EXPECTED_CHAT_TOOL_NAMES
    assert len(pc.CHAT_TOOLS) == len(EXPECTED_CHAT_TOOL_NAMES)
    for tool in pc.CHAT_TOOLS:
        # Anthropic tool envelope: name + description + input_schema (JSON Schema).
        assert tool["description"].strip()
        assert tool["input_schema"]["type"] == "object"
        assert isinstance(tool["input_schema"].get("properties", {}), dict)


def test_tool_executors_registry_matches_definitions():
    assert set(pc.TOOL_EXECUTORS) == EXPECTED_TOOL_NAMES
    for fn in pc.TOOL_EXECUTORS.values():
        assert callable(fn)


def test_every_chat_tool_has_a_dispatcher():
    # A tool the model is offered but nothing dispatches would surface as UNKNOWN_TOOL.
    from services.runtime.ai.chat_worker_tools import _MUTATING_EXECUTORS

    dispatchable = set(pc.TOOL_EXECUTORS) | set(_MUTATING_EXECUTORS)
    assert {t["name"] for t in pc.CHAT_TOOLS} <= dispatchable


def test_apply_draft_operations_schema_mirrors_directive_vocab():
    tool = next(t for t in pc.CHAT_TOOLS if t["name"] == "apply_draft_operations")
    op_schema = tool["input_schema"]["properties"]["operations"]["items"]
    assert set(op_schema["properties"]["type"]["enum"]) == {
        "reorder", "add_skill", "remove_skill", "update_config",
        "add_branch", "update_schedule",
    }
    assert "operations" in tool["input_schema"]["required"]


# ── list_* executors — shape checks against the real registry ───────────────


def _call(name: str, tool_input: dict | None = None, *, session_id: str = "ts_none",
          tenant_id: str = "fptshop") -> dict:
    return pc.TOOL_EXECUTORS[name](tool_input or {}, session_id=session_id,
                                   tenant_id=tenant_id)


def test_exec_list_skill_types_shape():
    out = _call("list_skill_types")
    # The registry is the SoT for the count (TD-0311: was a stale literal 14 — the
    # registry holds 17 since extractor + dataset_sink/dataset_source registered).
    from services.runtime.skill_types import list_skill_types

    assert out["count"] == len(out["skill_types"]) == len(list_skill_types())
    by_id = {t["type_id"]: t for t in out["skill_types"]}
    assert "fetch" in by_id and "reconcile" in by_id and "evaluator" in by_id
    fetch = by_id["fetch"]
    assert fetch["display_name"] == "Thu thập dữ liệu"
    assert isinstance(fetch["delegation_level"], int)
    assert "source_url" in fetch["config_fields"]
    assert "http_fetch" in fetch["default_tools"]


def test_exec_list_capabilities_shape():
    out = _call("list_capabilities")
    assert out["count"] == len(out["capabilities"]) > 0
    names = {c["name"] for c in out["capabilities"]}
    assert any("cqt" in n for n in names)
    for cap in out["capabilities"]:
        assert "name" in cap and "description" in cap


def test_exec_list_workers_shape_and_persona():
    out = _call("list_workers")
    assert out["count"] == len(out["workers"]) > 0
    by_name = {a["display_name"]: a for a in out["workers"] if a["display_name"]}
    assert "An Quang" in by_name
    assert "fetch.cqt" in by_name["An Quang"]["capabilities"]


def test_exec_list_workers_capability_filter():
    out = _call("list_workers", {"capability": "fetch.cqt"})
    assert out["count"] >= 1
    assert all("fetch.cqt" in a["capabilities"] for a in out["workers"])
    assert any(a["worker_id"] == "automation_cqt_browser" for a in out["workers"])


def test_exec_list_tools_shape():
    out = _call("list_tools")
    names = {t["name"] for t in out["tools"]}
    assert {"http_fetch", "db_query", "redact_text"} <= names
    for t in out["tools"]:
        assert "description" in t and "risk_level" in t


def test_exec_list_portals_shape():
    out = _call("list_portals")
    # No Postgres in unit tests → the unavailable envelope is a VALID shape;
    # with a live portal_catalog the data shape applies. Both carry 'portals'.
    assert isinstance(out["portals"], list)
    if out.get("unavailable"):
        assert out["message_vi"]
    else:
        for p in out["portals"]:
            assert "source_system" in p and "entities" in p


def test_exec_list_unavailable_envelope(monkeypatch):
    def boom():
        raise RuntimeError("catalog down")

    monkeypatch.setattr(pc, "_load_tools", boom)
    out = _call("list_tools")
    assert out == {"tools": [], "unavailable": True,
                   "message_vi": "Danh mục công cụ hiện không tải được."}


# ── get_current_draft ────────────────────────────────────────────────────────


@pytest.fixture()
def teams_session():
    from services.api.teams_session_store import get_teams_session_store
    store = get_teams_session_store()
    session_id = store.create_session("fptshop", owner="user1", name="Đội thử")
    store.update(
        session_id,
        phase="orchestrate",
        analysis={"summary": "Đối soát hoá đơn CQT"},
        team_proposal={
            "skills": [
                {"id": "a1", "name": "An Quang", "skill_type": "fetch",
                 "mission": "Tải hoá đơn từ cổng CQT", "config_draft": {"x": 1}},
            ],
            "new_types_needed": [],
        },
        current_graph={"nodes": ["a1"], "edges": []},
    )
    return session_id


def test_exec_get_current_draft_projection(teams_session):
    out = _call("get_current_draft", session_id=teams_session, tenant_id="fptshop")
    assert out["session_id"] == teams_session
    assert out["phase"] == "orchestrate"
    assert out["analysis"] == {"summary": "Đối soát hoá đơn CQT"}
    assert out["graph"] == {"nodes": ["a1"], "edges": []}
    assert out["skills"] == [
        {"id": "a1", "name": "An Quang", "skill_type": "fetch",
         "mission": "Tải hoá đơn từ cổng CQT", "operations": []},
    ]
    # Projection: internal config_draft is NOT exposed to the model.
    assert "config_draft" not in out["skills"][0]


def test_exec_get_current_draft_tenant_gate_no_oracle(teams_session):
    cross = _call("get_current_draft", session_id=teams_session, tenant_id="long_chau")
    missing = _call("get_current_draft", session_id="ts_does_not_exist",
                    tenant_id="fptshop")
    # Cross-tenant must be INDISTINGUISHABLE from missing (no oracle).
    assert cross == missing == {"error": "SESSION_NOT_FOUND",
                                "message_vi": "Không tìm thấy phiên tạo đội."}


# ── Stubs (wired in the chat_worker stage) ────────────────────────────────────


def test_apply_draft_operations_is_stub():
    with pytest.raises(NotImplementedError, match="chat_worker"):
        _call("apply_draft_operations", {"operations": []})


def test_edit_skill_operations_is_stub():
    with pytest.raises(NotImplementedError, match="chat_worker_tools"):
        _call("edit_skill_operations", {"skill_id": "a1", "operations": []})


def test_ask_user_is_stub():
    with pytest.raises(NotImplementedError, match="chat_worker"):
        _call("ask_user", {"question": "Bạn cần lấy dữ liệu từ cổng nào?"})
