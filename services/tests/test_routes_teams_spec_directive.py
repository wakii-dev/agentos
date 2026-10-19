"""Route tests for spec-scoped chat directives (G5).

POST /teach/{id}/directive (scope="spec") edits a generated skill_spec; the
parked, validated preview is committed by /directive/approve. A fail-closed edit
(broken expr) must surface validation_errors and never be approvable.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"
DOCX_PATH = "docs/requirements/af/long-chau/F-TranBTH-AI_Ready_DoiSoatViDienTu.docx"


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history
    from services.api.teams_session_store import reset_store
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    import services.api.app as app_mod
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def auth_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_session_with_spec(client: TestClient, headers: dict) -> str:
    """Create a real session (correct tenant + owner) then inject a skill_spec."""
    full_path = Path(__file__).parent.parent.parent / DOCX_PATH
    if not full_path.exists():
        pytest.skip(f"Test fixture not found: {full_path}")
    with open(full_path, "rb") as f:
        resp = client.post(
            "/teach/from-requirement",
            files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"description": "Đối soát ví điện tử", "name": "Team đối soát ví"},
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    session_id = resp.json()["data"]["session_id"]
    # Propose to establish a current_graph (not strictly needed for spec scope).
    client.post(f"/teach/{session_id}/propose", headers=headers)

    spec = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    from services.api.teams_session_store import get_teams_session_store
    get_teams_session_store().update(session_id, skill_specs=[spec])
    return session_id


class TestSpecDirectiveRoute:
    # spec: llm-skill-edit-spec-reproposal — the spec-scope directive now re-proposes
    # the WHOLE spec and returns a FeedbackState + diff (no field-level micro-ops).
    def test_post_spec_directive_proposes_diff(self, client, auth_headers):
        sid = _seed_session_with_spec(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/directive",
            json={
                "directive": "Cập nhật nhiệm vụ: thêm bước kiểm tra file sau khi gộp",
                "scope": "spec",
                "skill_id": "an_khoa_001",
            },
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["status"] == "proposed", data
        assert data["directive_id"]
        assert data["validation_errors"] == []
        # A real, reviewable diff (mission changed) — not a silent no-op.
        assert "mission" in data["diff"]["changed"][0]["path"] or data["diff"]["changed"]

    def test_post_then_approve_commits_spec(self, client, auth_headers):
        sid = _seed_session_with_spec(client, auth_headers)
        post = client.post(
            f"/teach/{sid}/directive",
            json={
                "directive": "Đổi nhiệm vụ: gộp và chuẩn hoá rồi xuất báo cáo",
                "scope": "spec",
                "skill_id": "an_khoa_001",
            },
            headers=auth_headers,
        )
        assert post.status_code == 200, post.text
        assert post.json()["data"]["status"] == "proposed"
        directive_id = post.json()["data"]["directive_id"]

        approve = client.post(
            f"/teach/{sid}/directive/approve",
            json={"directive_id": directive_id},
            headers=auth_headers,
        )
        assert approve.status_code == 200, approve.text
        committed = approve.json()["data"]["skill_spec"]
        # R-04: version bumped + provenance stamped + change applied + visible.
        assert committed["version"] == 2
        assert committed["provenance"]["last_edit"]["via"] == "chat"
        assert "[chỉnh qua chat]" in committed["mission"]

        from services.api.teams_session_store import get_teams_session_store
        sess = get_teams_session_store().get(sid)
        assert sess["skill_specs"][0]["version"] == 2
        assert "[chỉnh qua chat]" in sess["skill_specs"][0]["mission"]

    def test_decompose_proposes_and_commits_team_change(self, client, auth_headers):
        """Wave 3: splitting into per-entity skills proposes a team-level change (skills
        +N/-1) and approving it updates skill_specs + current_graph + team_proposal."""
        sid = _seed_session_with_spec(client, auth_headers)
        post = client.post(
            f"/teach/{sid}/directive",
            json={
                # The directive is USER-TYPED Vietnamese: the v3 decompose hints are Vietnamese
                # ("nhiều kỹ năng" / "kỹ năng riêng" — ai/spec_edit_proposer._DECOMPOSE_HINTS,
                # runtime-ai D-10), so the mixed "nhiều skill" matched nothing.
                "directive": "Tách An Khoa thành nhiều kỹ năng riêng cho HCM HNI DAG",
                "scope": "spec",
                "skill_id": "an_khoa_001",
            },
            headers=auth_headers,
        )
        assert post.status_code == 200, post.text
        data = post.json()["data"]
        assert data["status"] == "proposed", data
        assert data["directive_id"]
        # Team-level diff: original removed, 3 per-entity skills added.
        assert data["diff"]["removed"] == ["skill[an_khoa_001]"]
        assert len(data["diff"]["added"]) == 3

        approve = client.post(
            f"/teach/{sid}/directive/approve",
            json={"directive_id": data["directive_id"]},
            headers=auth_headers,
        )
        assert approve.status_code == 200, approve.text
        adata = approve.json()["data"]
        assert adata["decomposed"] == "an_khoa_001"
        assert len(adata["into"]) == 3

        from services.api.teams_session_store import get_teams_session_store
        sess = get_teams_session_store().get(sid)
        spec_ids = [s["skill_id"] for s in sess["skill_specs"]]
        assert "an_khoa_001" not in spec_ids  # original replaced
        assert "an_khoa_001_hcm" in spec_ids and "an_khoa_001_dag" in spec_ids
        # Graph + proposal updated in lockstep (no orphan skill ids).
        node_ids = {n["id"] for n in sess["current_graph"]["nodes"]}
        assert "an_khoa_001" not in node_ids and "an_khoa_001_hni" in node_ids
        from services.runtime.ai.directive_engine import validate_graph
        assert validate_graph(sess["current_graph"]) == []
        proposal_ids = {a["id"] for a in sess["team_proposal"]["skills"]}
        assert "an_khoa_001" not in proposal_ids and "an_khoa_001_hcm" in proposal_ids

    def test_iteration_edit_proposed_and_committed(self, client, auth_headers):
        """Wave 2: the per-entity loop request now PROPOSES an iteration block (no longer
        a dead-end), and approving it commits the iteration into the skill_spec."""
        sid = _seed_session_with_spec(client, auth_headers)
        post = client.post(
            f"/teach/{sid}/directive",
            json={
                "directive": "Lặp qua 3 entity HCM HNI DAG, mỗi entity một session, xuất kết quả theo entity",
                "scope": "spec",
                "skill_id": "an_khoa_001",
            },
            headers=auth_headers,
        )
        assert post.status_code == 200, post.text
        data = post.json()["data"]
        assert data["status"] == "proposed", data
        assert "iteration" in [*data["diff"]["added"], *(c["path"] for c in data["diff"]["changed"])]

        approve = client.post(
            f"/teach/{sid}/directive/approve",
            json={"directive_id": data["directive_id"]},
            headers=auth_headers,
        )
        assert approve.status_code == 200, approve.text
        committed = approve.json()["data"]["skill_spec"]
        assert committed["iteration"]["over"] == ["HCM", "HNI", "DAG"]
        assert committed["iteration"]["bind_session_by"] == "entity"

    def test_unknown_skill_id_returns_404(self, client, auth_headers):
        sid = _seed_session_with_spec(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/directive",
            json={"directive": "set mission to x", "scope": "spec", "skill_id": "no_such_skill"},
            headers=auth_headers,
        )
        assert resp.status_code == 404, resp.text

    def test_graph_scope_still_works(self, client, auth_headers):
        """Additive: the existing graph-directive flow must keep working."""
        sid = _seed_session_with_spec(client, auth_headers)
        resp = client.post(
            f"/teach/{sid}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert "preview_graph" in resp.json()["data"]
