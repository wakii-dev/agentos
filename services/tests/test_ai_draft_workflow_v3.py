"""Tests for WS 2.3 — AI Draft Workflow v3 multi-turn + PEC integration."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def auth_headers():
    from services.api.auth import make_dev_token
    token = make_dev_token("builder.finance")
    return {"Authorization": f"Bearer {token}"}


class TestMultiTurnRefinement:
    """Multi-turn refinement: user feedback → AI revise."""

    def test_session_persists_across_turns(self, client, auth_headers):
        # Turn 1
        r1 = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Tạo workflow đối soát thuế"},
            headers=auth_headers,
        )
        assert r1.status_code == 200
        sid = r1.json()["session_id"]

        # Turn 2 with same session
        r2 = client.post(
            "/api/ai/draft-workflow-v3",
            json={"session_id": sid, "message": "Thêm bước kiểm tra"},
            headers=auth_headers,
        )
        assert r2.status_code == 200
        assert r2.json()["session_id"] == sid

        # Turn 3
        r3 = client.post(
            "/api/ai/draft-workflow-v3",
            json={"session_id": sid, "message": "Bỏ bước cuối"},
            headers=auth_headers,
        )
        assert r3.status_code == 200
        assert r3.json()["session_id"] == sid

    def test_refinement_produces_diff(self, client, auth_headers):
        """Each turn produces a revised DSL (diff is implicit — FE compares)."""
        r1 = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Workflow đối soát"},
            headers=auth_headers,
        )
        dsl1 = r1.json()["revised_dsl"]
        assert dsl1 is not None
        assert "steps" in dsl1

        r2 = client.post(
            "/api/ai/draft-workflow-v3",
            json={"session_id": r1.json()["session_id"], "message": "Thêm bước"},
            headers=auth_headers,
        )
        dsl2 = r2.json()["revised_dsl"]
        assert dsl2 is not None


class TestPECIntegration:
    """PEC pattern is used for draft generation."""

    def test_cycle_count_reported(self, client, auth_headers):
        resp = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Tạo workflow"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["cycle_count"] >= 1

    def test_graph_dsl_has_nodes_and_edges(self, client, auth_headers):
        resp = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Đối soát thuế CQT vs BI"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        graph = resp.json()["graph_dsl"]
        assert len(graph["nodes"]) >= 2
        assert "edges" in graph


class TestCitationPresence:
    """Citations from knowledge layer are included."""

    def test_citations_is_list(self, client, auth_headers):
        resp = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Đối soát thuế"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        citations = resp.json()["citations"]
        assert isinstance(citations, list)

    def test_explain_step_has_citations(self, client, auth_headers):
        resp = client.post(
            "/api/ai/explain-step",
            json={"step": {"type": "reconcile", "title": "Đối soát"}},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert "citations" in resp.json()


class TestCopilotMockResponsive:
    """R-A1 — the copilot draft responds to the message (add/remove step intent),
    not a hardcoded skeleton. Exercised through the HTTP endpoint in auto-mock mode."""

    def test_add_step_via_endpoint_grows_dsl(self, client, auth_headers):
        r1 = client.post(
            "/api/ai/draft-workflow-v3",
            json={"message": "Tạo workflow đối soát thuế"},
            headers=auth_headers,
        )
        assert r1.status_code == 200
        sid = r1.json()["session_id"]
        n1 = len(r1.json()["revised_dsl"]["steps"])

        r2 = client.post(
            "/api/ai/draft-workflow-v3",
            json={"session_id": sid, "message": "Thêm bước gửi email thông báo"},
            headers=auth_headers,
        )
        assert r2.status_code == 200
        n2 = len(r2.json()["revised_dsl"]["steps"])
        assert n2 == n1 + 1


class TestCriticReasonsSurfaced:
    """R-A2 — when the critic rejects, its reasons surface in the user-facing reply
    (today critic feedback was invisible)."""

    def test_reasons_appear_in_reply(self, client, auth_headers):
        from unittest.mock import patch

        def _fake_pec(task, tenant_id, *, history, last_dsl, locale):
            dsl = {"steps": [{"id": "s1", "type": "transform", "title": "T",
                              "config": {}, "depends_on": []}]}
            critique = {"approved": False, "reasons": ["Thiếu bước báo cáo"],
                        "fixes": ["Thêm một bước report cuối chuỗi"]}
            return dsl, 2, critique, []

        with patch("services.api.routes_builder_v3._run_pec_draft", _fake_pec):
            resp = client.post(
                "/api/ai/draft-workflow-v3",
                json={"message": "Tạo workflow"},
                headers=auth_headers,
            )
        assert resp.status_code == 200
        reply = resp.json()["reply"]
        assert "Thiếu bước báo cáo" in reply
        assert "Thêm một bước report cuối chuỗi" in reply
