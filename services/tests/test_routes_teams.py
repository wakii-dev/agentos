"""Tests for G5 — AI Team Creation API routes (routes_teams).

Covers all 7 endpoint scenarios + error cases + cross-tenant + rate limiting.
Requires LLM_MOCK=1 (set in conftest via env).
"""
from __future__ import annotations

import copy
import json
import os
import io
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


_GOLDEN_SPEC_PATH = Path(__file__).parent / "fixtures" / "an_khoa_agent_spec.json"


def _load_golden_spec() -> dict:
    return json.loads(_GOLDEN_SPEC_PATH.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    """Set up env for all tests."""
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOPS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AGENT_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    """Fresh TestClient with clean session store and rate limits."""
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
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_operator(client: TestClient) -> dict:
    """Different user from a DIFFERENT chain/tenant (long_chau vs fptshop).
    admin.platform is in chain=long_chau; finance.lead is in chain=fptshop.
    This fixture provides a user that should be denied access to fptshop sessions.
    """
    resp = client.post("/auth/login", json={"username": "builder.longchau", "password": "demo"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ── Helpers ─────────────────────────────────────────────────────────────────

DOCX_PATH = "docs/requirements/af/long-chau/F-TranBTH-AI_Ready_DoiSoatViDienTu.docx"


def _upload_requirement(client: TestClient, headers: dict, docx_path: str = DOCX_PATH) -> dict:
    """Upload a real .docx and return the response JSON."""
    full_path = Path(__file__).parent.parent.parent / docx_path
    if not full_path.exists():
        pytest.skip(f"Test fixture not found: {full_path}")
    with open(full_path, "rb") as f:
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"description": "Đối soát ví điện tử", "name": "Team đối soát ví"},
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ── 1. Upload → 200, returns session_id + analysis ─────────────────────────

class TestUploadRequirement:
    def test_upload_docx_returns_session_and_analysis(self, client, auth_headers):
        result = _upload_requirement(client, auth_headers)
        assert result["ok"] is True
        assert "session_id" in result["data"]
        assert "analysis" in result["data"]
        analysis = result["data"]["analysis"]
        assert analysis["confidence"] >= 0.6
        from services.api._teams_session import get_store

        sess = get_store().get(result["data"]["session_id"])
        assert sess["uploaded_file_name"] == "test.docx"
        assert sess["uploaded_file_backend"] == "local"
        assert sess["uploaded_file_key"] == sess["uploaded_file_path"]

    def test_minio_upload_persists_locator_without_pod_local_copy(
        self, client, auth_headers, tmp_path
    ):
        from services.api.teams_storage import TeamsFileStorage

        brd = b"Daily revenue reconciliation with transaction-level matching."
        key = "fptshop/requirements/session/brd.txt"
        with patch.object(
            TeamsFileStorage,
            "put",
            return_value={"path": key, "backend": "minio"},
        ):
            resp = client.post(
                "/v1/teams/from-requirement",
                files={"file": ("brd.txt", io.BytesIO(brd), "text/plain")},
                data={"description": "", "name": "Team durable source"},
                headers=auth_headers,
            )

        assert resp.status_code == 200, resp.text
        from services.api._teams_session import get_store

        session_id = resp.json()["data"]["session_id"]
        sess = get_store().get(session_id)
        assert sess["uploaded_file_name"] == "brd.txt"
        assert sess["uploaded_file_key"] == key
        assert sess["uploaded_file_backend"] == "minio"
        assert sess["uploaded_file_path"] is None
        assert not (tmp_path / "uploads" / "fptshop" / "requirements" / session_id / "brd.txt").exists()

    def test_windows_client_path_is_reduced_to_safe_basename(self, client, auth_headers):
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": (r"C:\fakepath\requirement.txt", io.BytesIO(b"Daily report"), "text/plain")},
            data={"description": "", "name": "Windows filename"},
            headers=auth_headers,
        )

        assert resp.status_code == 200, resp.text
        from services.api._teams_session import get_store

        sess = get_store().get(resp.json()["data"]["session_id"])
        assert sess["uploaded_file_name"] == "requirement.txt"
        assert "fakepath" not in sess["uploaded_file_key"]

    def test_file_too_large_returns_413(self, client, auth_headers):
        # Create a file > 10MB
        big_content = b"x" * (10 * 1024 * 1024 + 1)
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": ("big.docx", io.BytesIO(big_content), "application/octet-stream")},
            data={"description": "", "name": "Team test"},
            headers=auth_headers,
        )
        assert resp.status_code == 413

    def test_unsupported_format_returns_400(self, client, auth_headers):
        # .xlsx is a DATA format, not a requirement doc — the requirement upload
        # rejects it (data samples go through the intake sampling endpoint instead).
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": ("data.xlsx", io.BytesIO(b"PK\x03\x04fake"),
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"description": "", "name": "Team test"},
            headers=auth_headers,
        )
        assert resp.status_code == 400
        assert resp.json()["code"] == "UNSUPPORTED_FILE_FORMAT"

    def test_txt_requirement_returns_session_and_analysis(self, client, auth_headers):
        # FE↔BE alignment: a .txt BRD is now accepted (read as UTF-8, analyzed like a
        # docx/pdf). Vietnamese finance content → a finance analysis, not a 400.
        brd = (
            "Quy trình đối soát doanh thu ví điện tử hằng ngày.\n"
            "Nguồn 1: cổng thanh toán (đăng nhập tải file).\n"
            "Nguồn 2: sổ quỹ nội bộ (upload).\n"
            "Đối chiếu theo mã giao dịch, tính chênh lệch, kế toán trưởng duyệt."
        )
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": ("brd.txt", io.BytesIO(brd.encode("utf-8")), "text/plain")},
            data={"description": "", "name": "Team đối soát txt"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "session_id" in data
        assert "analysis" in data

    def test_md_requirement_returns_session_and_analysis(self, client, auth_headers):
        # A Markdown BRD (e.g. from the BU BRD template) is accepted; its inline
        # pipe-table stays in the analysed text.
        brd = (
            "# BRD Đối soát\n\n"
            "| Bước | Hành động |\n| --- | --- |\n"
            "| 1 | Lọc giao dịch ví điện tử ngày D-1 |\n"
            "| 2 | Đối chiếu 2 nguồn theo mã, tính chênh lệch |\n"
        )
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": ("brd.md", io.BytesIO(brd.encode("utf-8")), "text/markdown")},
            data={"description": "", "name": "Team đối soát md"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert "analysis" in resp.json()["data"]

    def test_empty_txt_returns_422_empty_document(self, client, auth_headers):
        # A whitespace-only doc parses OK but has no analysable text → fail-loud
        # EMPTY_DOCUMENT (never a silent 0-grounded analysis), same as an empty docx.
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": ("empty.txt", io.BytesIO(b"   \n  "), "text/plain")},
            data={"description": "", "name": "Team rỗng"},
            headers=auth_headers,
        )
        assert resp.status_code == 422
        assert "EMPTY_DOCUMENT" in str(resp.json())


# ── 1c. R-2 (Issue 2): file is OPTIONAL — description-only analyze ───────────

class TestFileOptional:
    """R-2 / AC-2.1–2.3: the file is optional. A non-empty typed description is a
    valid input on its own (200 + persists typed_description + audits the input
    sources). Both file AND description empty → 422 (name is still required)."""

    def test_description_only_returns_200_and_persists_typed_description(self, client, auth_headers):
        # No file part at all — just a name + a non-empty description.
        with patch("services.api.routes_teams._record_audit") as audit_spy:
            resp = client.post(
                "/v1/teams/from-requirement",
                data={"description": "Đối soát ví điện tử hằng ngày", "name": "Team mô tả"},
                headers=auth_headers,
            )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        session_id = data["session_id"]
        assert "analysis" in data

        # typed_description persisted on the session draft.
        from services.api._teams_session import get_store
        sess = get_store().get(session_id)
        assert sess.get("typed_description") == "Đối soát ví điện tử hằng ngày"
        # No file → uploaded_file_path stays falsy (default empty string / None).
        assert not sess.get("uploaded_file_path")
        assert not sess.get("uploaded_file_name")
        assert not sess.get("uploaded_file_key")
        assert not sess.get("uploaded_file_backend")

        # Audit after_state records the input sources (file=false, typed present).
        assert audit_spy.called
        after_state = audit_spy.call_args.kwargs["after_state"]
        sources = after_state["input_sources"]
        assert sources["file"] is False
        assert sources["file_name"] is None
        assert sources["typed_description_present"] is True

    def test_file_with_description_records_file_input_source(self, client, auth_headers):
        full_path = Path(__file__).parent.parent.parent / DOCX_PATH
        if not full_path.exists():
            pytest.skip(f"Test fixture not found: {full_path}")
        with patch("services.api.routes_teams._record_audit") as audit_spy:
            with open(full_path, "rb") as f:
                resp = client.post(
                    "/v1/teams/from-requirement",
                    files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                    data={"description": "Đối soát ví", "name": "Team có file"},
                    headers=auth_headers,
                )
        assert resp.status_code == 200, resp.text
        after_state = audit_spy.call_args.kwargs["after_state"]
        sources = after_state["input_sources"]
        assert sources["file"] is True
        assert sources["file_name"] == "test.docx"
        assert sources["typed_description_present"] is True

    def test_neither_file_nor_description_returns_422(self, client, auth_headers):
        # A fresh (non-reanalyze) request with no file and a blank description is a
        # validation error the FE renders inline as the `input` field.
        resp = client.post(
            "/v1/teams/from-requirement",
            data={"description": "   ", "name": "Team rỗng"},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert "VALIDATION_ERROR" in str(body)
        assert "input" in str(body)

    def test_missing_name_still_422_first(self, client, auth_headers):
        # Name remains required and is checked BEFORE the input OR-gate.
        resp = client.post(
            "/v1/teams/from-requirement",
            data={"description": "có mô tả", "name": "   "},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        assert "name" in str(resp.json())


# ── 1d. T-3.4 / F-10: friendly degradation when the LLM is unavailable ──────

class TestAnalyzeLLMUnavailableDegradation:
    """T-3.4 / F-10: analyze must degrade FRIENDLY + EXPLICIT when the AI is not
    configured / temporarily unreachable — a structured 503 (LLM_UNAVAILABLE +
    human copy), NOT a raw 500 stack and NOT a silent mock. Behaviour is
    unchanged when a key IS present (the mock path keeps returning 200)."""

    def test_analyze_without_llm_returns_503_llm_unavailable(
        self, client, auth_headers, monkeypatch
    ):
        # Simulate "no key / unavailable": turn OFF mock mode (the autouse fixture
        # sets LLM_MOCK=1) so the analyzer takes the real LLM path, then make the
        # single LLM door raise LLMUnavailableError — exactly what an empty
        # ANTHROPIC_API_KEY (or an open breaker / unreachable API) produces after
        # retries. No network is touched.
        monkeypatch.setenv("LLM_MOCK", "0")
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        import services.runtime.ai.job_analyzer as ja

        def _boom(*_a, **_k):
            raise ja.LLMUnavailableError("LLM unavailable after 3 attempts: no api key")

        monkeypatch.setattr(ja, "_call_llm", _boom)

        resp = client.post(
            "/v1/teams/from-requirement",
            data={"description": "Đối soát ví điện tử hằng ngày", "name": "Team đối soát"},
            headers=auth_headers,
        )
        assert resp.status_code == 503, resp.text
        body = resp.json()
        # The machine code is the stable FE contract; the human copy is friendly VN.
        assert body["code"] == "LLM_UNAVAILABLE", resp.text
        assert "AI chưa được cấu hình" in body["detail"]
        # NOT a misleading timeout code and NOT a raw 500.
        assert "ANALYSIS_TIMEOUT" not in str(body)

    def test_analyzer_unit_without_llm_returns_structured_llm_unavailable(
        self, monkeypatch
    ):
        # Unit-level: analyze_requirement itself returns ok=False + LLM_UNAVAILABLE
        # + friendly message (locale-aware), never raising / never ANALYSIS_TIMEOUT.
        monkeypatch.setenv("LLM_MOCK", "0")
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        import services.runtime.ai.job_analyzer as ja

        def _boom(*_a, **_k):
            raise ja.LLMUnavailableError("no api key")

        monkeypatch.setattr(ja, "_call_llm", _boom)

        result = ja.analyze_requirement("đối soát ví", tenant_id="fptshop", locale="vi")
        assert result["ok"] is False
        assert result["error"] == "LLM_UNAVAILABLE"
        assert "AI chưa được cấu hình" in result["message"]
        assert "AI chưa được cấu hình" in result["message_vi"]

        result_en = ja.analyze_requirement("reconcile wallet", tenant_id="fptshop", locale="en")
        assert result_en["error"] == "LLM_UNAVAILABLE"
        assert "AI assistant is not configured" in result_en["message"]

    def test_analyze_with_llm_mock_still_returns_200(self, client, auth_headers):
        # Behaviour UNCHANGED when the AI is available (mock path, key-present
        # equivalent): the analyze endpoint still returns 200 + analysis.
        resp = client.post(
            "/v1/teams/from-requirement",
            data={"description": "Đối soát ví điện tử hằng ngày", "name": "Team OK"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["ok"] is True
        assert "analysis" in body["data"]


# ── 2. Propose → returns agents + orchestration ────────────────────────────

class TestPropose:
    def test_propose_returns_agents_and_orchestration(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        resp = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "agents" in data
        assert len(data["agents"]) >= 1
        assert "orchestration" in data


# ── 2a. Propose idempotency (Task 2.2) ──────────────────────────────────────

class TestProposeIdempotency:
    """A second /propose with the SAME analysis must return the CACHED proposal
    WITHOUT invoking the LLM (propose_team). A changed analysis re-invokes it.
    Defence-in-depth for the FE proposeStale flag — re-entering recruit + 'Tiếp'
    must not silently discard directive edits by re-running the composer."""

    def test_second_propose_unchanged_analysis_uses_cache(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        import services.runtime.ai.team_compose as composer
        real_propose = composer.compose_team_from_analysis
        with patch.object(composer, "compose_team_from_analysis", side_effect=real_propose) as spy:
            r1 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r1.status_code == 200, r1.text
            r2 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r2.status_code == 200, r2.text

        # The composer ran exactly once — the 2nd call hit the cache.
        assert spy.call_count == 1, "second propose must not re-invoke the LLM composer"
        # The cached response still carries the agents + orchestration shape.
        assert r2.json()["data"]["agents"] == r1.json()["data"]["agents"]
        assert "orchestration" in r2.json()["data"]

    def test_second_propose_preserves_directive_edits_to_graph(self, client, auth_headers):
        """The real user-facing invariant behind the cache (Task 2.2): re-entering
        recruit + 'Tiếp' must NOT discard directive edits made to current_graph in
        steps 2/3. After a directive edits the graph, a second /propose must return
        the EDITED orchestration (read from the cached current_graph) WITHOUT
        re-invoking the composer (which would regenerate a fresh graph and clobber
        the edit)."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        from services.api._teams_session import get_store
        store = get_store()

        import services.runtime.ai.team_compose as composer
        real_propose = composer.compose_team_from_analysis
        with patch.object(composer, "compose_team_from_analysis", side_effect=real_propose) as spy:
            r1 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r1.status_code == 200, r1.text

            # Simulate a directive edit: mutate current_graph in place (add a new
            # edge that the freshly-composed graph would NOT contain). This stands
            # in for an approved directive — the cache must return THIS graph.
            sess = store.get(session_id)
            graph = dict(sess["current_graph"])
            edges = list(graph.get("edges") or [])
            sentinel_edge = {"id": "e_directive_edit", "source": "__edit_src__", "target": "__edit_tgt__"}
            edges.append(sentinel_edge)
            graph["edges"] = edges
            store.update(session_id, current_graph=graph)

            r2 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r2.status_code == 200, r2.text

        # Composer ran exactly once — the 2nd propose did NOT regenerate the graph.
        assert spy.call_count == 1, "second propose must not re-invoke the composer (would clobber the edit)"
        # The cached propose returns the EDITED orchestration, not a regenerated one.
        returned_edges = r2.json()["data"]["orchestration"]["edges"]
        assert sentinel_edge in returned_edges, (
            "second propose must reflect the directive edit to current_graph, not a regenerated graph"
        )

    def test_propose_after_analysis_change_reinvokes(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        import services.runtime.ai.team_compose as composer
        real_propose = composer.compose_team_from_analysis
        with patch.object(composer, "compose_team_from_analysis", side_effect=real_propose) as spy:
            r1 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r1.status_code == 200, r1.text

            # Mutate the stored analysis → the input hash no longer matches.
            from services.api._teams_session import get_store
            store = get_store()
            sess = store.get(session_id)
            analysis = dict(sess["analysis"])
            analysis["summary"] = (analysis.get("summary") or "") + " CHANGED"
            store.update(session_id, analysis=analysis)

            r2 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r2.status_code == 200, r2.text

        # Changed analysis → composer re-invoked (no stale cache returned).
        assert spy.call_count == 2, "a changed analysis must re-invoke the composer"

    def test_propose_stores_input_hash_as_text(self, client, auth_headers):
        """The proposal_input_hash is persisted as a TEXT hash string (never an
        int/bool — the recurring typed-column gotcha)."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)

        from services.api._teams_session import get_store
        sess = get_store().get(session_id)
        h = sess.get("proposal_input_hash")
        assert isinstance(h, str) and len(h) == 64  # sha256 hexdigest

    def test_cached_propose_backfills_missing_specs_without_reproposing(self, client, auth_headers):
        """R-1 root fix: a cached /propose (input hash unchanged) must NOT re-run the
        team composer (idempotency), but when sess.agent_specs is missing it MUST run
        the spec-generation sub-step over the EXISTING cached agents, populate
        sess.agent_specs, AND embed each spec on its proposal card — so the Đặc tả tab
        never 404s. Reproduces the latent bug: specs were dropped on the cached path."""
        from services.api._teams_session import get_store
        store = get_store()

        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        # First propose populates the cache + specs.
        r1 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        assert r1.status_code == 200, r1.text

        # Simulate the latent-bug state: a cached proposal whose specs were lost
        # (agent_specs cleared + the embedded card spec stripped) but the input hash
        # still matches → the cached short-circuit fires.
        sess = store.get(session_id)
        proposal = dict(sess["team_proposal"])
        agents = [
            {k: v for k, v in a.items() if k != "agent_spec"}
            for a in proposal.get("agents", [])
        ]
        proposal["agents"] = agents
        store.update(session_id, team_proposal=proposal, agent_specs=None)
        assert not store.get(session_id).get("agent_specs")

        import services.runtime.ai.team_composer as composer
        real_propose = composer.propose_team
        with patch.object(composer, "propose_team", side_effect=real_propose) as spy:
            r2 = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
            assert r2.status_code == 200, r2.text

        # Idempotency preserved: the cached path did NOT re-run the team composer.
        assert spy.call_count == 0, "cached propose must not re-run the team proposal"

        # The response now carries embedded specs again …
        returned = r2.json()["data"]["agents"]
        assert returned, "propose must return the cached agents"
        assert any(a.get("agent_spec") for a in returned), (
            "cached propose must (re)embed agent_spec on the proposal cards"
        )

        # … and sess.agent_specs is repopulated (the flat list the spec endpoints read).
        sess_after = store.get(session_id)
        assert sess_after.get("agent_specs"), "cached propose must backfill sess.agent_specs"

        # End-to-end: the spec tab GET resolves for an agent that carries a spec
        # (no more 404 SPEC_NOT_FOUND).
        with_spec = next(a for a in returned if a.get("agent_spec"))
        got = client.get(
            f"/v1/teams/{session_id}/agents/{with_spec['id']}/spec", headers=auth_headers,
        )
        assert got.status_code == 200, got.text


# ── 2b. Re-analyze in place via /from-requirement session_id (Task 2.1) ──────

class TestReanalyzeInPlace:
    """POST /from-requirement with an OWNED session_id re-analyzes IN PLACE on that
    row (no new session, downstream reset). A session_id owned by another user /
    tenant is rejected. The client cannot re-target an arbitrary session."""

    def test_reanalyze_with_own_session_reuses_row(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        # Seed a Phase-5 form draft so we can prove a re-analyze does NOT wipe it
        # (the reset set intentionally excludes form_draft — the user's
        # schedule/departments/notify/supervisor must survive an analysis change).
        seeded_form = {
            "schedule": "0 9 * * 1", "departments": "Kế toán",
            "notifyOn": ["fail"], "supervisor": "an.tax_lead",
            "workflow_name": "Đối soát ví",
        }
        patch_resp = client.patch(
            f"/v1/teams/{session_id}", json={"form_draft": seeded_form}, headers=auth_headers,
        )
        assert patch_resp.status_code == 200, patch_resp.text
        # Seed a proposal so we can prove the re-analyze resets downstream state.
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        before = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert before["team_proposal"] is not None
        assert before["form_draft"] == seeded_form

        full_path = Path(__file__).parent.parent.parent / DOCX_PATH
        if not full_path.exists():
            pytest.skip(f"fixture missing: {full_path}")
        with open(full_path, "rb") as f:
            resp = client.post(
                "/v1/teams/from-requirement",
                files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "re-analyze", "name": "Team đối soát ví", "session_id": session_id},
                headers=auth_headers,
            )
        assert resp.status_code == 200, resp.text
        # SAME session id — no new session minted.
        assert resp.json()["data"]["session_id"] == session_id

        after = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        # Downstream reset: proposal/graph/trial cleared, phase back to recruit.
        assert after["team_proposal"] is None
        assert after["current_graph"] is None
        assert after["phase"] == "recruit"
        assert after["status"] == "draft"
        # …but the Phase-5 form draft is INTENTIONALLY preserved across the
        # re-analyze (it is not in the reset set). A future change to the reset
        # that silently wipes the user's form must fail here.
        assert after["form_draft"] == seeded_form

        # Only ONE session exists for the owner (re-analyze did not create another).
        rows = client.get("/v1/teams", headers=auth_headers).json()["data"]
        assert len([r for r in rows if r["session_id"] == session_id]) == 1
        assert len(rows) == 1

    def test_text_only_reanalyze_clears_previous_upload_metadata(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        from services.api._teams_session import get_store

        before = get_store().get(session_id)
        assert before.get("uploaded_file_name") == "test.docx"
        assert before.get("uploaded_file_key")
        assert before.get("uploaded_file_backend")

        resp = client.post(
            "/v1/teams/from-requirement",
            data={
                "description": "Yêu cầu mới chỉ nhập bằng văn bản",
                "name": "Team đổi nguồn",
                "session_id": session_id,
            },
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text

        after = get_store().get(session_id)
        assert after.get("typed_description") == "Yêu cầu mới chỉ nhập bằng văn bản"
        assert after.get("uploaded_file_name") is None
        assert after.get("uploaded_file_key") is None
        assert after.get("uploaded_file_backend") is None
        assert after.get("uploaded_file_path") is None

    def test_reanalyze_other_tenant_session_denied(self, client, auth_headers, auth_headers_operator):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        full_path = Path(__file__).parent.parent.parent / DOCX_PATH
        if not full_path.exists():
            pytest.skip(f"fixture missing: {full_path}")
        with open(full_path, "rb") as f:
            resp = client.post(
                "/v1/teams/from-requirement",
                files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "x", "name": "Hijack", "session_id": session_id},
                headers=auth_headers_operator,  # different chain/tenant
            )
        assert resp.status_code == 403, resp.text

    def test_reanalyze_other_user_same_tenant_denied(self, client, auth_headers, auth_headers_same_tenant):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        full_path = Path(__file__).parent.parent.parent / DOCX_PATH
        if not full_path.exists():
            pytest.skip(f"fixture missing: {full_path}")
        with open(full_path, "rb") as f:
            resp = client.post(
                "/v1/teams/from-requirement",
                files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "x", "name": "Hijack", "session_id": session_id},
                headers=auth_headers_same_tenant,  # same tenant, different owner
            )
        assert resp.status_code == 403, resp.text

    def test_reanalyze_nonexistent_session_404(self, client, auth_headers):
        full_path = Path(__file__).parent.parent.parent / DOCX_PATH
        if not full_path.exists():
            pytest.skip(f"fixture missing: {full_path}")
        with open(full_path, "rb") as f:
            resp = client.post(
                "/v1/teams/from-requirement",
                files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "x", "name": "Ghost", "session_id": "ts_does_not_exist"},
                headers=auth_headers,
            )
        assert resp.status_code == 404, resp.text


# ── 3. Directive → returns directive_id + preview ───────────────────────────

class TestDirective:
    def test_directive_returns_preview(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)

        resp = client.post(
            f"/v1/teams/{session_id}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "directive_id" in data
        assert "preview_graph" in data


# ── 4. Approve → applies ───────────────────────────────────────────────────

class TestApprove:
    def test_approve_applies_graph(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)

        dir_resp = client.post(
            f"/v1/teams/{session_id}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        directive_id = dir_resp.json()["data"]["directive_id"]

        resp = client.post(
            f"/v1/teams/{session_id}/directive/approve",
            json={"directive_id": directive_id},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["applied"] is True
        assert "current_graph" in data

    def test_approve_syncs_config_draft_to_proposal(self, client, auth_headers):
        """An approved config directive must also update the proposal card's
        config_draft (which the Đề xuất view reads), not just current_graph."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        prop = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers).json()["data"]
        agent_id = prop["agents"][0]["id"]

        dir_resp = client.post(
            f"/v1/teams/{session_id}/directive",
            json={"directive": "set schedule to weekly", "scope": "agent", "agent_id": agent_id},
            headers=auth_headers,
        )
        directive_id = dir_resp.json()["data"]["directive_id"]
        approve = client.post(
            f"/v1/teams/{session_id}/directive/approve",
            json={"directive_id": directive_id}, headers=auth_headers,
        )
        assert approve.status_code == 200, approve.text

        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        agent = next(a for a in detail["team_proposal"]["agents"] if a["id"] == agent_id)
        assert agent["config_draft"].get("schedule") == "weekly", agent["config_draft"]


# ── 4a. GET reconciles recording binding from agents.config_json (F-31) ──────

@pytest.mark.xdist_group("recording_binding_hydration")
class TestRecordingBindingHydration:
    """F-31 (docs/specs/teams-new-ux-functional-fixes.html).

    A recording taught after propose is written to the standalone agent's
    ``agents.config_json`` (PUT /agents/{id}/config), never back into the frozen
    team_proposal snapshot. GET /v1/teams/{id} must reconcile the two so a taught
    agent never resurfaces as the upload form ("needs teaching") on resume/reload.

    Grouped onto one xdist worker: both tests touch the shared (un-reset-between-tests)
    agents table under the same deterministic mock agent id, so they must run serially.
    """

    def test_get_draft_hydrates_recording_id_from_config_json(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        prop = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers).json()["data"]
        agent_id = prop["agents"][0]["id"]
        # The proposal snapshot carries no recording binding.
        assert not (prop["agents"][0].get("config_draft") or {}).get("recording_id")

        # Simulate teaching: persist the binding to the standalone agent's config_json.
        import services.api.app as app_mod
        st = app_mod.get_store()
        with st._conn() as c:
            st._exec(c, "DELETE FROM agents WHERE agent_id=%s", (agent_id,))
            st._exec(
                c, "INSERT INTO agents (agent_id, archetype, config_json) VALUES (%s, %s, %s)",
                (agent_id, "action",
                 st._json({"recording_id": "rec_hydrate_1", "access_method": "browser_recording"})),
            )

        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        agent = next(a for a in detail["team_proposal"]["agents"] if a["id"] == agent_id)
        assert agent["config_draft"].get("recording_id") == "rec_hydrate_1", agent["config_draft"]
        assert agent["config_draft"].get("access_method") == "browser_recording"

        # Cleanup so the row does not leak into sibling tests (agents table is not
        # reset between tests — only the session store is).
        with st._conn() as c:
            st._exec(c, "DELETE FROM agents WHERE agent_id=%s", (agent_id,))

    def test_get_draft_without_binding_leaves_proposal_untouched(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        prop = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers).json()["data"]
        # Clean slate: ensure no leftover agent rows for these ids (the agents table is
        # not reset between tests), so we truly verify the no-binding path.
        import services.api.app as app_mod
        st = app_mod.get_store()
        with st._conn() as c:
            for a in prop["agents"]:
                st._exec(c, "DELETE FROM agents WHERE agent_id=%s", (a["id"],))
        # No agent rows with a recording_id → no injection, no crash.
        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        for a in detail["team_proposal"]["agents"]:
            assert not (a.get("config_draft") or {}).get("recording_id")


# ── 4b. Approve rejects graph with orphan edges (R-01 regression guard) ─────

class TestApproveGraphIntegrity:
    """R-01 regression guard (docs/specs/teams-new-ux-functional-fixes.html).

    A directive whose after_graph contains orphan edges (edge source/target not
    present in the node set) MUST be rejected at approve time with 422
    GRAPH_INVALID — never persisted. Reproduces the original P0 where activating
    a flow built from such a graph failed downstream with HTTP 400.
    """

    def _seed_session_with_graph(self, client, headers):
        upload = _upload_requirement(client, headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=headers)
        return session_id

    def test_approve_orphan_edge_returns_422_and_does_not_persist(self, client, auth_headers):
        from services.api._teams_session import get_directive_history, get_store

        session_id = self._seed_session_with_graph(client, auth_headers)

        store = get_store()
        sess = store.get(session_id)
        before_graph = sess["current_graph"]

        # Craft an after_graph that references a node that does not exist.
        orphan_after = {
            "nodes": [{"id": "a", "type": "fetch", "position": {"x": 0, "y": 0},
                       "data": {"label": "A", "stepType": "fetch", "title": "A", "config": {}}}],
            "edges": [{"id": "e_a_ghost", "source": "a", "target": "ghost_node"}],
            "parallel_groups": [],
        }

        history = get_directive_history()
        history.record(
            session_id=session_id,
            directive_id="dir_orphan_test",
            before_graph=before_graph,
            after_graph=orphan_after,
            operations=[{"type": "add_branch", "from_agent_id": "a", "true_target": "ghost_node"}],
            interpretation="seed orphan edge",
        )

        resp = client.post(
            f"/v1/teams/{session_id}/directive/approve",
            json={"directive_id": "dir_orphan_test"},
            headers=auth_headers,
        )

        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        assert any(e["code"] == "GRAPH_INVALID" for e in body["errors"])

        # Pending directive must be rejected (removed) — nothing persisted.
        assert history.get_pending(session_id) is None
        # Stored graph must remain the original, valid one.
        assert store.get(session_id)["current_graph"] == before_graph


# ── 5. Undo → reverts ─────────────────────────────────────────────────────

class TestUndo:
    def test_undo_reverts_graph(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)

        # Apply a directive
        dir_resp = client.post(
            f"/v1/teams/{session_id}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        directive_id = dir_resp.json()["data"]["directive_id"]
        client.post(
            f"/v1/teams/{session_id}/directive/approve",
            json={"directive_id": directive_id},
            headers=auth_headers,
        )

        # Undo
        resp = client.post(
            f"/v1/teams/{session_id}/directive/undo",
            json={},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["reverted"] is True
        assert "current_graph" in data


# ── 6. Trial → returns HONEST real results (R-11: no false-green) ──────────

class TestTrial:
    def test_trial_returns_real_honest_results(self, client, auth_headers):
        """R-11 (D1 fixed): the trial now runs the REAL interpreter on real input
        frames instead of the old ``generate_sample_data`` singular-"input" sketch
        that left every spec'd agent on a blanket mock "pass". The contract this
        pins is the HONEST one:
          • per-agent ``status``/``mode`` are real (fetch-free ⇒ "simulated", else "executed"),
          • the sample path is never a publish-pass (``real_pass`` False, ``mode``
            "sample"), so a green here can never satisfy the activate gate.
        Any of pass/partial/fail/simulated is valid here — what is pinned is that none of
        them can be reached by fabricating data (spec trial-sample-grounding R-2/R-4)."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        _seed_upload_samples(session_id)  # R-2: no sample ⇒ refusal, not the honest run

        resp = client.post(
            f"/v1/teams/{session_id}/trial",
            json={"mode": "sample"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # Honest roll-up over a REAL run — any of these is valid; NEVER a false green.
        assert data["overall_status"] in ("pass", "partial", "fail", "simulated")
        assert "results" in data
        assert len(data["results"]) >= 1
        # The sample (Mode A) path can NEVER be a publish-pass on its own.
        assert data["mode"] == "sample"
        assert data["real_pass"] is False
        # Honest {status, mode} per agent; R-4 adds ``skipped`` (upstream produced nothing).
        for r in data["results"]:
            assert r.get("status") in ("pass", "fail", "error", "simulated", "warning", "skipped")
            assert r.get("mode") in ("executed", "simulated", "skipped")

    def test_trial_results_persist_for_resume(self, client, auth_headers):
        """B1: trial results are saved server-side so a resumed draft shows them
        (were client-only and lost after the sessionStorage TTL)."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        _seed_upload_samples(session_id)  # R-2: a refusal persists no rows to resume
        trial = client.post(f"/v1/teams/{session_id}/trial",
                            json={"mode": "sample"}, headers=auth_headers).json()["data"]

        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert detail["trial_results"], "trial_results must survive on the session"
        assert len(detail["trial_results"]) == len(trial["results"])


# ── 7. Activate → returns workflow_id ──────────────────────────────────────

# Shared teams-flow helper — moved to services/tests/_teams_flow_helpers.py so the
# suites that drive the recruit→propose→trial→activate flow reuse ONE copy instead of
# importing a private helper out of this TEST module. Re-exported here so existing
# ``from ...test_routes_teams import _refine_scaffolds`` importers stay green.
from services.tests._teams_flow_helpers import (  # noqa: E402,F401
    _refine_scaffolds, _seed_upload_samples)


class TestActivate:
    """Activate → workflow_id happy path + fail-closed gates.

    TD-0039 regression pin: these activation cases run SEQUENTIALLY in the same xdist
    worker and each performs a real ``INSERT INTO workflows`` on its OWN per-test PG clone
    (conftest ``_pg_flip_per_test_isolation``). If per-test store isolation ever regresses
    (a later test's store bound to a dropped/unmigrated clone → ``UndefinedTable: workflows``
    at activate INSERT — the original TD-0039 symptom), the 2nd+ activation case here goes
    red LOUD. Keep ≥2 activating cases in this class (or TestPublishGate) so the invariant
    stays covered without a bespoke duplicate test."""

    def test_activate_returns_workflow_id(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        _refine_scaffolds(session_id)  # R-05: refine the composer's needs_detail scaffold before activate

        resp = client.post(
            f"/v1/teams/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "department_scope": ["finance"], "notify_on": ["error"], "supervisor": "lead", "workflow_name": "Test Workflow"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "workflow_id" in data
        assert data["status"] == "active"
        assert "next_run" in data

    def test_activate_empty_schedule_422_not_activated(self, client, auth_headers):
        """Fail-closed: a missing schedule returns 422 with a structured fields map
        and must NOT flip the session to activated or persist an activation blob."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)

        resp = client.post(
            f"/v1/teams/{session_id}/activate",
            json={"schedule": "", "department_scope": ["finance"]},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "VALIDATION_ERROR", resp.text
        assert any(e["location"]["field"] == "schedule" for e in body["errors"])

        # Nothing persisted: session stays a draft, no activation blob.
        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert detail["status"] == "draft"
        assert detail["activation"] is None

    def test_activate_graph_without_specs_returns_not_runnable_422(self, client, auth_headers):
        """R-2 (AC-2.1): a session with a graph but NO agent_specs compiles to a bare
        graph (no executable steps). Activating it would silently no-op on run, so the
        gate returns 422 NOT_RUNNABLE and persists NOTHING (session stays a draft)."""
        from services.api._teams_session import get_store
        store = get_store()
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        # Seed a valid graph but force agent_specs empty (the latent-bug state).
        graph = {
            "nodes": [{"id": "a", "type": "fetch", "data": {}},
                      {"id": "b", "type": "transform", "data": {}}],
            "edges": [{"source": "a", "target": "b"}],
        }
        store.update(session_id, current_graph=graph, agent_specs=None, team_proposal={"agents": []})

        resp = client.post(
            f"/v1/teams/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF noop"},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        assert resp.json()["code"] == "WORKFLOW_CONTRACT_INVALID", resp.text

        # Nothing persisted — session stays a draft, no activation blob.
        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert detail["status"] == "draft"
        assert detail["activation"] is None


# ── 6b. Front-door contract validator (R-04 / RC-4) ─────────────────────────

def _contract_spec(agent_id: str, *, inputs=None, output="out", operations=None) -> dict:
    return {
        "agent_id": agent_id, "name": agent_id, "archetype": "transform",
        "mission": agent_id, "inputs": inputs or [],
        "outputs": [{"name": output, "type": "table"}],
        "operations": operations or [{"id": f"op_{agent_id}", "kind": "transform",
                                      "input_ref": (inputs or [{}])[0].get("name"),
                                      "params": {}}],
        "version": 1,
    }


def _seed_contract_session(client, headers, *, graph, specs) -> str:
    """Force graph+specs; drop op-attribution so the coverage drift gate is N/A here."""
    from services.api._teams_session import get_store
    sid = _upload_requirement(client, headers)["data"]["session_id"]
    analysis = {**((get_store().get(sid) or {}).get("analysis") or {}), "detailed_operations": []}
    get_store().update(sid, current_graph=graph, agent_specs=specs,
                       team_proposal={"agents": []}, analysis=analysis)
    return sid


class TestContractValidate:
    """R-04 / RC-4: POST /{sid}/validate (FE readiness checklist) + the activate
    contract gate share one issue source — verify both block the hard classes and
    stay green for a clean proposed team."""

    def _clean_graph_specs(self):
        graph = {"nodes": [{"id": "a", "type": "agent", "data": {"label": "a"}},
                           {"id": "b", "type": "agent", "data": {"label": "b"}}],
                 "edges": [{"id": "e_a_b", "source": "a", "target": "b"}],
                 "parallel_groups": []}
        specs = [
            _contract_spec("a", inputs=[], output="raw",
                           operations=[{"id": "make_raw", "kind": "transform",
                                        "input_ref": None, "params": {"rules": []}}]),
            _contract_spec("b", inputs=[{"name": "raw", "type": "table"}], output="final"),
        ]
        return graph, specs

    def test_validate_clean_session_is_ok(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/v1/teams/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True
        assert data["blocking"] == []
        assert data["counts"]["blocking"] == 0

    def test_validate_proposed_session_is_ok(self, client, auth_headers):
        # R-05 (no-silent): the composer emits a `needs_detail` detect scaffold that the
        # readiness gate INTENTIONALLY flags until refined. After the user refines it (the
        # per-agent edit form), the normal flow validates OK — no false positive on a
        # REFINED team.
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        _refine_scaffolds(session_id)
        resp = client.post(f"/v1/teams/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True, data
        assert data["blocking"] == []

    def test_validate_no_graph_yet_is_ok_nothing_to_validate(self, client, auth_headers):
        # Before propose there is no graph/specs — the contract is N/A (activate's
        # own NO_GRAPH / NEEDS_SPEC gates own that state), so the checklist is green.
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        resp = client.post(f"/v1/teams/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True
        assert data["issues"] == []

    def test_validate_missing_op_param_blocks(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        # Break b: merge mode=join with no join_key (MISSING_OP_PARAM — always hard).
        specs[1]["operations"] = [{"id": "join_it", "kind": "merge", "input_ref": "raw",
                                   "params": {"mode": "join"}}]
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/v1/teams/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is False
        # The build gate rejects it (GRAPH_INVALID wrapping MISSING_OP_PARAM).
        assert any("MISSING_OP_PARAM" in (i.get("message") or "") or
                   i.get("code") == "MISSING_OP_PARAM" for i in data["blocking"])

    def test_validate_orphan_node_blocks(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        # Add a truly disconnected node alongside the real DAG (the wf_7c3a1adf-2f4
        # add_agent-without-insert_after defect).
        graph["nodes"].append({"id": "c", "type": "agent", "data": {"label": "c"}})
        specs.append(_contract_spec("c", inputs=[], output="nobody_reads",
                                    operations=[{"id": "op_c", "kind": "transform",
                                                 "input_ref": None, "params": {}}]))
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/v1/teams/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is False
        assert any("ORPHAN_NODE" in (i.get("message") or "") or
                   i.get("code") == "ORPHAN_NODE" for i in data["blocking"])

    def test_validate_undeclared_session_blocks(self, client, auth_headers):
        # A real (taught, non-pending) recording-fetch with NO live bound login
        # session must be a blocking UNDECLARED_SESSION at the activate door.
        graph, specs = self._clean_graph_specs()
        specs[0]["operations"] = [{"id": "op_fetch", "kind": "fetch",
                                   "params": {"source": "recording",
                                              "access_method": "browser_recording",
                                              "recording_id": "rec_realabc123"}}]
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/v1/teams/{session_id}/validate", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is False
        assert any(i.get("code") == "UNDECLARED_SESSION" for i in data["blocking"])

    def test_activate_blocked_by_contract_gate_stays_draft(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        specs[1]["operations"] = [{"id": "join_it", "kind": "merge", "input_ref": "raw",
                                   "params": {"mode": "join"}}]
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(
            f"/v1/teams/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF contract"},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID", resp.text
        # The blocking contract issue (missing op param) now rides in errors[].detail.
        assert any("MISSING_OP_PARAM" in e["detail"] for e in body["errors"]), resp.text
        # Nothing persisted — session stays a draft.
        info = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert info["status"] == "draft"
        assert info["activation"] is None

    def test_activate_clean_session_passes_contract_gate(self, client, auth_headers):
        graph, specs = self._clean_graph_specs()
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(
            f"/v1/teams/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "WF clean"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    def test_validate_cross_tenant_denied(self, client, auth_headers, auth_headers_operator):
        # Same deny shape as every other session endpoint (TestCrossTenant): 403.
        graph, specs = self._clean_graph_specs()
        session_id = _seed_contract_session(client, auth_headers, graph=graph, specs=specs)
        resp = client.post(f"/v1/teams/{session_id}/validate", headers=auth_headers_operator)
        assert resp.status_code == 403


# ── 7b. Publish gate (R-11 / R-13): activate requires a REAL Mode B green ───

class TestPublishGate:
    """R-11 / R-13: when the per-tenant ``teams.publish_gate`` flag is ON, activate
    is blocked until the latest REAL (Mode B) trial is a genuine green — a "simulated"
    result NEVER qualifies, and a green Mode A is required first when a sample run
    happened. The flag is opt-in (default OFF) so one-click teams keep working; the
    pre-existing ``TestActivate`` cases prove the OFF (back-compat) path."""

    @staticmethod
    def _enable_gate(monkeypatch) -> None:
        # Monkeypatch the route's gate-enabled helper (worker-local) rather than
        # writing the per-tenant ``teams.publish_gate`` flag into the SHARED sqlite
        # tenant_config — which would leak across xdist workers running other fptshop
        # tests. _publish_gate_block_reason (the logic under test) is unchanged; only
        # the flag read is forced ON for this test's process.
        # P6c-BE: the activate route moved to ``routes_teams_activate`` (split of the
        # 1390-LOC routes_teams.py); ``_publish_gate_enabled`` now lives in
        # ``_teams_gates`` and is resolved through the activate module's namespace, so
        # patch it THERE (where ``activate`` looks it up) — same forced-ON behavior.
        import services.api.routes_teams_activate as rta
        monkeypatch.setattr(rta, "_publish_gate_enabled", lambda tenant_id: True)

    @staticmethod
    def _seed(session_id: str, trial_status: dict) -> None:
        from services.api._teams_session import get_store
        get_store().update(session_id, trial_status=trial_status)

    def _ready_session(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        _refine_scaffolds(session_id)  # R-05: refine the composer's needs_detail scaffold so activate reaches the publish gate
        return session_id

    def _activate(self, client, auth_headers, session_id):
        return client.post(
            f"/v1/teams/{session_id}/activate",
            json={"schedule": "0 9 * * 1-5", "workflow_name": "Gated WF"},
            headers=auth_headers,
        )

    def test_gate_off_activates_without_trial(self, client, auth_headers):
        """Default (flag OFF): the gate is a no-op — a proposed team activates with
        no trial run at all (back-compat with one-click teams)."""
        session_id = self._ready_session(client, auth_headers)
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    def test_gate_on_blocks_without_real_trial(self, client, auth_headers, monkeypatch):
        """Flag ON + no Mode B trial → 409 TRIAL_REAL_REQUIRED; nothing persisted."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        # Canonical migration: the trial-gate reason (was TRIAL_REAL_REQUIRED) is now
        # carried in the user-safe detail; no real Mode B trial happened.
        assert "Cần chạy thử thật" in body["detail"]
        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert detail["status"] == "draft"
        assert detail["activation"] is None

    def test_gate_on_blocks_on_simulated_mode_b(self, client, auth_headers, monkeypatch):
        """A Mode B run with a simulated agent is NOT a real green → 409, never bypass."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {"mode_b": {
            "overall_status": "simulated", "mode": "real_end_to_end",
            "real_pass": False, "any_simulated": True, "agents": []}})
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        # (was TRIAL_REAL_NOT_GREEN) — a simulated Mode B is not a real green.
        assert "giả lập" in body["detail"]

    def test_gate_on_requires_mode_a_green_first(self, client, auth_headers, monkeypatch):
        """When a sample (Mode A) run happened it must be green BEFORE publish even if
        Mode B is real-green — the two-stage 'cho chắc ăn'."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {
            "mode_a": {"overall_status": "fail", "mode": "sample",
                       "real_pass": False, "any_simulated": False, "agents": []},
            "mode_b": {"overall_status": "pass", "mode": "real_end_to_end",
                       "real_pass": True, "any_simulated": False, "agents": []}})
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        # (was TRIAL_MODE_A_NOT_GREEN) — the Mode A sample run must be green first.
        assert "Mode A" in body["detail"]

    def test_gate_on_allows_real_green_mode_b(self, client, auth_headers, monkeypatch):
        """A genuine Mode B real green (+ green Mode A) satisfies the gate → activate."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {
            "mode_a": {"overall_status": "pass", "mode": "sample",
                       "real_pass": False, "any_simulated": False, "agents": []},
            "mode_b": {"overall_status": "pass", "mode": "real_end_to_end",
                       "real_pass": True, "any_simulated": False, "agents": []}})
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    def test_gate_on_tolerates_by_design_simulated_in_mode_a(self, client, auth_headers, monkeypatch):
        """Senior-review fix: Mode A is fetch-free BY DESIGN — a recording/LLM agent
        always reports "simulated" there, so a clean simulated Mode A (no failures)
        must NOT block publish when Mode B is a genuine real green. Demanding
        zero-simulated in stage 1 made publish PERMANENTLY impossible for any
        recording-backed team that ever ran Mode A (the trap this pins shut). The
        simulated-never-green invariant stays enforced in stage 2 (Mode B)."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {
            "mode_a": {"overall_status": "simulated", "mode": "sample",
                       "real_pass": False, "any_simulated": True, "agents": []},
            "mode_b": {"overall_status": "pass", "mode": "real_end_to_end",
                       "real_pass": True, "any_simulated": False, "agents": []}})
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == "active"

    def test_gate_on_spec_edit_invalidates_stale_green(self, client, auth_headers, monkeypatch):
        """Senior-review fix (stale-green hole): a spec edit AFTER a real Mode B green
        invalidates the persisted verdict — the gate must never publish an edited
        team on a green earned by the pre-edit team."""
        self._enable_gate(monkeypatch)
        session_id = self._ready_session(client, auth_headers)
        self._seed(session_id, {"mode_b": {
            "overall_status": "pass", "mode": "real_end_to_end",
            "real_pass": True, "any_simulated": False, "agents": []}})
        # Mutate the team via the validated spec-edit door (PATCH the spec back —
        # still a version-bumping edit, exactly what must clear the verdict).
        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        agent_id = detail["team_proposal"]["agents"][0]["id"]
        spec_resp = client.get(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec", headers=auth_headers)
        assert spec_resp.status_code == 200, spec_resp.text
        edit_resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": spec_resp.json()["data"]["spec"]},
            headers=auth_headers,
        )
        assert edit_resp.status_code == 200, edit_resp.text
        resp = self._activate(client, auth_headers, session_id)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        # (was TRIAL_REAL_REQUIRED) — the spec edit invalidated the stale green.
        assert "Cần chạy thử thật" in body["detail"]

    def test_detail_exposes_trial_status_for_fe_gate(self, client, auth_headers):
        """The GET detail returns the persisted trial_status verbatim so the FE gate
        hydrates from the SAME facts the activate gate reads (no row-tag inference)."""
        session_id = self._ready_session(client, auth_headers)
        seeded = {"mode_b": {"overall_status": "pass", "mode": "real_end_to_end",
                             "real_pass": True, "any_simulated": False, "agents": []}}
        self._seed(session_id, seeded)
        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert detail["trial_status"] == seeded


# ── Cross-tenant access blocked ────────────────────────────────────────────

class TestCrossTenant:
    def test_tenant_a_cannot_access_tenant_b_session(self, client, auth_headers, auth_headers_operator):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        # Operator (different user = different tenant_id) tries to access
        resp = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers_operator)
        assert resp.status_code == 403


# ── Rate limiting ──────────────────────────────────────────────────────────

class TestRateLimiting:
    def test_21st_session_returns_429(self, client, auth_headers, tmp_path, monkeypatch):
        """Per-tenant rate limit: the configured N sessions/hr → N+1 returns 429. The limit
        is configurable (settings.teams_session_create_limit_per_hour, default 100); pin it
        to 20 here so the test stays fast + independent of the default."""
        from services.api.config import settings
        monkeypatch.setattr(settings, "teams_session_create_limit_per_hour", 20)
        # Create a minimal valid docx for fast uploads
        from docx import Document
        doc = Document()
        doc.add_paragraph("Đối soát ví điện tử e-wallet reconciliation")
        docx_path = tmp_path / "small.docx"
        doc.save(str(docx_path))

        for i in range(20):
            with open(docx_path, "rb") as f:
                resp = client.post(
                    "/v1/teams/from-requirement",
                    files={"file": (f"test_{i}.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                    data={"description": "test", "name": f"Team {i}"},
                    headers=auth_headers,
                )
            assert resp.status_code == 200, f"Upload {i} failed: {resp.text}"

        # 21st should be rate limited
        with open(docx_path, "rb") as f:
            resp = client.post(
                "/v1/teams/from-requirement",
                files={"file": ("test_21.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "test"},
                headers=auth_headers,
            )
        assert resp.status_code == 429


# ── Full chain smoke test ──────────────────────────────────────────────────

class TestFullChain:
    def test_upload_propose_directive_approve_undo(self, client, auth_headers):
        """Chain: upload → propose → directive → approve → undo."""
        # Upload
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        assert upload["data"]["analysis"]["confidence"] >= 0.6

        # Propose
        resp = client.post(f"/v1/teams/{session_id}/propose", headers=auth_headers)
        assert resp.status_code == 200
        agents = resp.json()["data"]["agents"]
        assert len(agents) >= 1

        # Directive
        resp = client.post(
            f"/v1/teams/{session_id}/directive",
            json={"directive": "add validation step after fetch", "scope": "team"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        directive_id = resp.json()["data"]["directive_id"]

        # Approve
        resp = client.post(
            f"/v1/teams/{session_id}/directive/approve",
            json={"directive_id": directive_id},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["applied"] is True

        # Undo
        resp = client.post(
            f"/v1/teams/{session_id}/directive/undo",
            json={},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["reverted"] is True


# ── Drafts: naming, list, detail, meta, delete, owner-scoping ──────────────

@pytest.fixture
def auth_headers_same_tenant(client: TestClient) -> dict:
    """A DIFFERENT user in the SAME tenant (fptshop) as finance.lead.
    Used to prove per-user owner scoping: same tenant, must NOT see/touch
    another user's owned draft."""
    resp = client.post("/auth/login", json={"username": "finance.approver", "password": "demo"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


class TestDraftsLifecycle:
    def test_upload_without_name_returns_422(self, client, auth_headers):
        full_path = Path(__file__).parent.parent.parent / DOCX_PATH
        if not full_path.exists():
            pytest.skip(f"fixture missing: {full_path}")
        with open(full_path, "rb") as f:
            resp = client.post(
                "/v1/teams/from-requirement",
                files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "x"},  # no name
                headers=auth_headers,
            )
        assert resp.status_code == 422
        body = resp.json()
        assert body["code"] == "VALIDATION_ERROR"
        assert any(e["location"]["field"] == "name" for e in body["errors"])

    def test_list_returns_own_drafts_newest_first(self, client, auth_headers):
        _upload_requirement(client, auth_headers)
        _upload_requirement(client, auth_headers)
        resp = client.get("/v1/teams", headers=auth_headers)
        assert resp.status_code == 200
        rows = resp.json()["data"]
        assert len(rows) == 2
        for r in rows:
            assert r["name"] == "Team đối soát ví"
            assert r["status"] == "draft"
            assert "session_id" in r and "phase" in r

    def test_list_is_per_user(self, client, auth_headers, auth_headers_same_tenant):
        # finance.lead owns a draft; finance.approver (same tenant) sees none.
        _upload_requirement(client, auth_headers)
        resp = client.get("/v1/teams", headers=auth_headers_same_tenant)
        assert resp.status_code == 200
        assert resp.json()["data"] == []
        # owner still sees their own
        resp_owner = client.get("/v1/teams", headers=auth_headers)
        assert len(resp_owner.json()["data"]) == 1

    def test_get_detail_returns_full_state(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.get(f"/v1/teams/{sid}", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["session_id"] == sid
        assert data["name"] == "Team đối soát ví"
        assert data["analysis"] is not None  # rehydratable

    def test_patch_meta_updates_phase_and_name(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/v1/teams/{sid}", json={"phase": "propose", "name": "Tên mới"}, headers=auth_headers)
        assert resp.status_code == 200
        detail = client.get(f"/v1/teams/{sid}", headers=auth_headers).json()["data"]
        assert detail["phase"] == "propose"
        assert detail["name"] == "Tên mới"

    def test_patch_invalid_phase_returns_422(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/v1/teams/{sid}", json={"phase": "bogus"}, headers=auth_headers)
        assert resp.status_code == 422

    def test_patch_form_draft_persists_and_whitelists(self, client, auth_headers):
        """B2: Phase-5 form draft persists server-side (survives resume) and only
        whitelisted keys are stored — a stray client key never lands in the blob."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/v1/teams/{sid}", headers=auth_headers, json={"form_draft": {
            "schedule": "0 9 * * 1", "departments": "Kế toán", "notifyOn": ["fail"],
            "supervisor": "an.tax_lead", "evil": "should-be-dropped",
        }})
        assert resp.status_code == 200, resp.text
        detail = client.get(f"/v1/teams/{sid}", headers=auth_headers).json()["data"]
        fd = detail["form_draft"]
        assert fd["schedule"] == "0 9 * * 1"
        assert fd["departments"] == "Kế toán"
        assert fd["notifyOn"] == ["fail"]
        assert fd["supervisor"] == "an.tax_lead"
        assert "evil" not in fd  # whitelist dropped the stray key

    def test_patch_form_draft_schedule_mode_round_trips(self, client, auth_headers):
        """R-3/AC-4.1 (P1 regression): the step-5 run mode (scheduleMode) MUST survive
        PATCH→GET so a 'manual' selection is not lost on resume. Without scheduleMode in
        the whitelist the BE silently strips it and the FE hydrates back to 'auto'."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/v1/teams/{sid}", headers=auth_headers, json={"form_draft": {
            "scheduleMode": "manual", "schedule": "0 8 * * *",
        }})
        assert resp.status_code == 200, resp.text
        fd = client.get(f"/v1/teams/{sid}", headers=auth_headers).json()["data"]["form_draft"]
        assert fd["scheduleMode"] == "manual"  # survived the round-trip
        assert fd["schedule"] == "0 8 * * *"

    def test_patch_form_draft_schedule_mode_clamps_bad_value(self, client, auth_headers):
        """A scheduleMode outside {'auto','manual'} is defensively dropped, not persisted,
        so a bad client value can't poison resume hydration."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/v1/teams/{sid}", headers=auth_headers, json={"form_draft": {
            "scheduleMode": "bogus", "schedule": "0 8 * * *",
        }})
        assert resp.status_code == 200, resp.text
        fd = client.get(f"/v1/teams/{sid}", headers=auth_headers).json()["data"]["form_draft"]
        assert "scheduleMode" not in fd  # clamp dropped the out-of-range value
        assert fd["schedule"] == "0 8 * * *"

    def test_patch_domain_override_persists_and_surfaces_on_resume(self, client, auth_headers):
        """Feature B: a valid domain-override is persisted and folded into the
        analysis blob on GET so a resumed draft shows the corrected domain."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/v1/teams/{sid}", json={"domain": "hr"}, headers=auth_headers)
        assert resp.status_code == 200, resp.text
        detail = client.get(f"/v1/teams/{sid}", headers=auth_headers).json()["data"]
        # The override wins — the FE mapper reads analysis.domain_detected.
        assert detail["analysis"]["domain_detected"] == "hr"

    def test_patch_unknown_domain_returns_422(self, client, auth_headers):
        """Only active Domain-SoT slugs are accepted — no free text."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/v1/teams/{sid}", json={"domain": "not-a-real-domain"}, headers=auth_headers)
        assert resp.status_code == 422
        assert resp.json()["detail"]["fields"]["domain"] == "unknown_domain"

    def test_patch_blank_name_returns_422(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/v1/teams/{sid}", json={"name": "   "}, headers=auth_headers)
        assert resp.status_code == 422

    def test_delete_removes_draft(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        assert client.delete(f"/v1/teams/{sid}", headers=auth_headers).status_code == 200
        assert client.get(f"/v1/teams/{sid}", headers=auth_headers).status_code == 404
        assert client.get("/v1/teams", headers=auth_headers).json()["data"] == []

    def test_other_user_same_tenant_denied(self, client, auth_headers, auth_headers_same_tenant):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        # finance.approver (same tenant fptshop) must be denied on the owned draft
        assert client.get(f"/v1/teams/{sid}", headers=auth_headers_same_tenant).status_code == 403
        assert client.patch(f"/v1/teams/{sid}", json={"phase": "propose"}, headers=auth_headers_same_tenant).status_code == 403
        assert client.delete(f"/v1/teams/{sid}", headers=auth_headers_same_tenant).status_code == 403


# ── 10. Agent spec read / edit ─────────────────────────────────────────────


def _seed_session_with_spec(client: TestClient, headers: dict) -> tuple[str, str, dict]:
    """Create a session (via upload) and attach the golden spec to one agent.

    Returns (session_id, agent_id, spec). Writes directly to the store so the
    test does not depend on the LLM-mock proposal producing a validator-clean
    spec — the API surface under test is the GET/PATCH spec endpoints.
    """
    up = _upload_requirement(client, headers)
    session_id = up["data"]["session_id"]
    spec = _load_golden_spec()
    agent_id = spec["agent_id"]

    from services.api._teams_session import get_store
    store = get_store()
    team_proposal = {
        "agents": [{"id": agent_id, "name": spec["name"], "archetype": spec["archetype"], "agent_spec": spec}],
        "new_types_needed": [],
    }
    store.update(session_id, agent_specs=[spec], team_proposal=team_proposal)
    return session_id, agent_id, spec


class TestAgentSpecRead:
    def test_get_returns_spec(self, client, auth_headers):
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(f"/v1/teams/{session_id}/agents/{agent_id}/spec", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["spec"]["agent_id"] == agent_id
        assert data["version"] == spec["version"]

    def test_get_missing_spec_returns_404(self, client, auth_headers):
        session_id, _agent_id, _spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(f"/v1/teams/{session_id}/agents/nope_999/spec", headers=auth_headers)
        assert resp.status_code == 404
        assert "SPEC_NOT_FOUND" in str(resp.json())

    def test_get_other_tenant_denied(self, client, auth_headers, auth_headers_operator):
        session_id, agent_id, _spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(f"/v1/teams/{session_id}/agents/{agent_id}/spec", headers=auth_headers_operator)
        assert resp.status_code == 403

    def test_get_other_user_same_tenant_denied(self, client, auth_headers, auth_headers_same_tenant):
        session_id, agent_id, _spec = _seed_session_with_spec(client, auth_headers)
        resp = client.get(f"/v1/teams/{session_id}/agents/{agent_id}/spec", headers=auth_headers_same_tenant)
        assert resp.status_code == 403

    def test_get_spec_unknown_session_returns_404(self, client, auth_headers):
        """A spec GET on a session that does not exist must 404 (session-not-found),
        not 500 or leak a different session's spec."""
        resp = client.get("/v1/teams/ghost_session_zzz/agents/a1/spec", headers=auth_headers)
        assert resp.status_code == 404


class TestAgentSpecEdit:
    def test_valid_edit_bumps_version_and_persists(self, client, auth_headers):
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["mission"] = "Mission updated by editor."

        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": edited}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["version"] == spec["version"] + 1
        assert data["spec"]["mission"] == "Mission updated by editor."

        # Persisted: GET reflects the new version + content.
        got = client.get(f"/v1/teams/{session_id}/agents/{agent_id}/spec", headers=auth_headers)
        assert got.json()["data"]["version"] == spec["version"] + 1
        assert got.json()["data"]["spec"]["mission"] == "Mission updated by editor."

    def test_valid_edit_syncs_proposal_card(self, client, auth_headers):
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["mission"] = "Synced into proposal card."
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": edited}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text

        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        card = next(a for a in detail["team_proposal"]["agents"] if a["id"] == agent_id)
        assert card["agent_spec"]["mission"] == "Synced into proposal card."
        assert card["agent_spec"]["version"] == spec["version"] + 1

    def test_invalid_edit_returns_422_and_does_not_persist(self, client, auth_headers):
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        broken = copy.deepcopy(spec)
        # Remove a structurally-required field → validator fails closed.
        del broken["operations"]

        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": broken}, headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "VALIDATION_ERROR"
        # Structured errors list present (canonical ValidationIssue shape).
        errors = body["errors"]
        assert isinstance(errors, list) and len(errors) >= 1
        assert {"code", "detail", "pointer"} <= set(errors[0].keys())

        # Nothing persisted: version unchanged, operations intact.
        got = client.get(f"/v1/teams/{session_id}/agents/{agent_id}/spec", headers=auth_headers)
        assert got.json()["data"]["version"] == spec["version"]
        assert "operations" in got.json()["data"]["spec"]

    def test_invalid_expr_returns_422(self, client, auth_headers):
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        broken = copy.deepcopy(spec)
        broken["inputs"][0]["constraint"] = "expr: len(cqt_files =="  # unparseable
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": broken}, headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        assert resp.json()["code"] == "VALIDATION_ERROR", resp.text

    def test_path_agent_id_is_authoritative(self, client, auth_headers):
        """A client-supplied agent_id mismatch must be overwritten by the path."""
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        edited = copy.deepcopy(spec)
        edited["agent_id"] = "client_tampered_id"
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": edited}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["spec"]["agent_id"] == agent_id

    def test_edit_missing_agent_returns_404(self, client, auth_headers):
        session_id, _agent_id, spec = _seed_session_with_spec(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/ghost_404/spec",
            json={"spec": spec}, headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_edit_other_tenant_denied(self, client, auth_headers, auth_headers_operator):
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": spec}, headers=auth_headers_operator,
        )
        assert resp.status_code == 403

    def test_edit_other_user_same_tenant_denied(self, client, auth_headers, auth_headers_same_tenant):
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": spec}, headers=auth_headers_same_tenant,
        )
        assert resp.status_code == 403

    def test_edit_spec_unknown_session_returns_404(self, client, auth_headers):
        """A spec PATCH on a non-existent session must fail-closed with 404 before
        any validation/persist — session ownership is checked first."""
        resp = client.patch(
            "/v1/teams/ghost_session_zzz/agents/a1/spec",
            json={"spec": {}}, headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_consecutive_edits_bump_version_monotonically(self, client, auth_headers):
        """Each successful edit bumps version on top of the *persisted* version, so
        two consecutive edits land at base+1 then base+2 (no reset to base)."""
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)
        base = spec["version"]

        first = copy.deepcopy(spec)
        first["mission"] = "First edit."
        r1 = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": first}, headers=auth_headers,
        )
        assert r1.status_code == 200, r1.text
        assert r1.json()["data"]["version"] == base + 1

        # Re-fetch persisted spec; the next edit must build on base+1.
        persisted = client.get(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec", headers=auth_headers,
        ).json()["data"]["spec"]
        second = copy.deepcopy(persisted)
        second["mission"] = "Second edit."
        r2 = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": second}, headers=auth_headers,
        )
        assert r2.status_code == 200, r2.text
        assert r2.json()["data"]["version"] == base + 2

    def test_invalid_edit_does_not_corrupt_proposal_card(self, client, auth_headers):
        """An invalid PATCH must leave BOTH the flat spec list AND the proposal
        card's embedded spec untouched (version + operations intact)."""
        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)

        # Land one valid edit first so the card is at base+1.
        good = copy.deepcopy(spec)
        good["mission"] = "Card baseline."
        ok = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": good}, headers=auth_headers,
        )
        assert ok.status_code == 200, ok.text
        bumped = spec["version"] + 1

        # Now a structurally-broken edit must be rejected without side effects.
        broken = copy.deepcopy(good)
        del broken["operations"]
        bad = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": broken}, headers=auth_headers,
        )
        assert bad.status_code == 422, bad.text

        detail = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        card = next(a for a in detail["team_proposal"]["agents"] if a["id"] == agent_id)
        assert card["agent_spec"]["version"] == bumped
        assert "operations" in card["agent_spec"]

    def test_edit_spec_clears_both_trial_status_and_trial_results(self, client, auth_headers):
        """TD-0030: a spec edit invalidates BOTH persisted trial fields — the
        publish gate reads ``trial_status`` (R-11/R-13) and the FE resume banner
        reads ``trial_results`` (B1). Clearing only one lets the FE render a stale
        red banner citing a column the user just fixed.

        The rule is enforced at the persistence boundary (see
        ``teams_session_store._apply_trial_verdict_invariant`` +
        ``test_teams_session_store_invariants``) so PATCH /spec need only reset
        ``trial_status={}``; the store auto-clears the sibling half. This route-
        level regression pins the END-TO-END guarantee (FE resume payload
        actually receives an empty list) so a future refactor of either the
        store invariant OR the route logic surfaces here."""
        from services.api._teams_session import get_store

        session_id, agent_id, spec = _seed_session_with_spec(client, auth_headers)

        # Populate BOTH halves as if a prior trial had run and failed. Shape is not
        # important — non-empty is what makes the stale-render bug reproducible.
        store = get_store()
        store.update(
            session_id,
            trial_status={"latest": {"status": "fail"}, "mode_b": {"status": "fail"}},
            trial_results=[{
                "agent_id": agent_id,
                "status": "fail",
                "error_meta": {"detail": "col X not present in sample"},
            }],
        )
        pre = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert pre["trial_results"], "precondition: trial_results must be non-empty before the edit"

        # Edit the spec (any valid change works — mission mutation keeps it simple).
        edited = copy.deepcopy(spec)
        edited["mission"] = "Mission bumped to invalidate trial."
        resp = client.patch(
            f"/v1/teams/{session_id}/agents/{agent_id}/spec",
            json={"spec": edited}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text

        # Post-edit: BOTH fields must be cleared. Not one, not the other — both.
        # A future refactor that clears only trial_status will re-open TD-0030.
        post = client.get(f"/v1/teams/{session_id}", headers=auth_headers).json()["data"]
        assert post["trial_results"] == [], (
            "trial_results must be cleared on spec edit (TD-0030). Got: "
            f"{post['trial_results']!r}"
        )
        # trial_status is not always echoed on the team-detail payload; read from
        # the store directly to assert the invariant at the source of truth.
        sess = store.get(session_id) or {}
        assert sess.get("trial_status") in ({}, None), (
            "trial_status must be cleared on spec edit (TD-0030). Got: "
            f"{sess.get('trial_status')!r}"
        )

    def test_reset_trial_results_alone_clears_status_on_pg(self, client, auth_headers):
        """TD-0030 Rule B (reverse direction) on the REAL PostgreSQL backend.

        The re-analyze reset (``routes_teams.create_from_requirement`` with a
        ``reanalyze_session_id``) wipes derived state and sets ``trial_results=[]``
        but not ``trial_status``. The store's SYMMETRIC invariant must auto-clear
        the sibling ``trial_status`` half in the SAME persist — otherwise a verdict
        for a team that no longer exists lingers (mirror of the original TD-0030
        hole). Rule A is E2E-covered above; this pins Rule B on PG (the in-memory
        lane is in ``test_teams_session_store_invariants``) so the invariant is
        proven on the backend that ships, through the real ``data || jsonb`` merge."""
        from services.api._teams_session import get_store

        session_id, agent_id, _spec = _seed_session_with_spec(client, auth_headers)
        store = get_store()
        # Seed BOTH halves as if a prior trial ran.
        store.update(
            session_id,
            trial_status={"latest": {"status": "fail"}},
            trial_results=[{"agent_id": agent_id, "status": "fail"}],
        )
        pre = store.get(session_id) or {}
        assert pre.get("trial_status") and pre.get("trial_results"), "precondition: both halves set"

        # Chiều B: clear ONLY trial_results (the re-analyze reset shape) → the store
        # must auto-clear trial_status too.
        store.update(session_id, trial_results=[])

        post = store.get(session_id) or {}
        assert post.get("trial_results") == []
        assert post.get("trial_status") in ({}, None), (
            "trial_status must be auto-cleared when trial_results resets to empty "
            f"(TD-0030 Rule B, PG backend). Got: {post.get('trial_status')!r}"
        )


# ── 1e. R-1 async analyze: the hybrid sync/async path ───────────────────────

import asyncio as _asyncio  # noqa: E402
import time as _time  # noqa: E402


class TestAsyncAnalyzeEndpoint:
    """R-1: a SLOW analyze (exceeds the in-request budget) returns ``analyzing``
    immediately — the path that dodges the upstream LB timeout. Background
    completion is covered deterministically by TestRunAnalysisUnit below."""

    def test_slow_analyze_returns_analyzing_without_blocking(
        self, client, auth_headers, monkeypatch
    ):
        monkeypatch.setattr("services.api.routes_teams.ANALYZE_SYNC_BUDGET_SECONDS", 0.05)

        def _slow_ok(*_a, **_k):
            _time.sleep(0.5)  # exceeds the 0.05s budget → request returns first
            return {"ok": True, "data": {"analysis": {
                "confidence": 0.9, "data_sources": [], "business_rules": []}}}

        monkeypatch.setattr("services.runtime.ai.job_analyzer.analyze_requirement", _slow_ok)
        resp = client.post(
            "/v1/teams/from-requirement",
            data={"description": "Đối soát ví điện tử hằng ngày", "name": "Team async"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # analyze_status "analyzing" + NO analysis proves the request returned BEFORE
        # the 0.5s analyze finished — had it blocked, it would be "analyzed" with the
        # analysis inline. This is the LB-timeout-dodging behaviour.
        assert data["analyze_status"] == "analyzing"
        assert "analysis" not in data


class TestRunAnalysisUnit:
    """Deterministic coverage of the background worker `_run_analysis` itself —
    driven directly (no dependence on TestClient background-task scheduling)."""

    def _new_session(self):
        from services.api._teams_session import get_store
        store = get_store()
        sid = store.create_session("fptshop", owner="finance.lead", name="UT")
        store.update(sid, analyze_status="analyzing")
        return store, sid

    def test_persists_analyzed_and_emits_phase_complete(self, client, monkeypatch):
        import services.api.routes_teams as rt
        monkeypatch.setattr(rt, "_record_audit", lambda *a, **k: None)
        monkeypatch.setattr(
            "services.runtime.ai.job_analyzer.analyze_requirement",
            lambda *a, **k: {"ok": True, "data": {"analysis": {
                "confidence": 0.8, "data_sources": [], "business_rules": []}}},
        )
        emitted = []
        monkeypatch.setattr(rt, "_emit_sse", lambda sid, ev, data: emitted.append((ev, data)))
        store, sid = self._new_session()
        _asyncio.run(rt._run_analysis(
            session_id=sid, text="đối soát", tenant_id="fptshop", locale="vi",
            principal=None, audit_sources={"file": False, "file_name": None,
                                           "typed_description_present": True}))
        sess = store.get(sid)
        assert sess["analyze_status"] == "analyzed"
        assert sess["analysis"]["confidence"] == 0.8
        assert sess.get("analysis_error") in (None,)
        assert any(ev == "phase_complete" and d.get("phase") == "analysis"
                   for ev, d in emitted)

    def test_persists_llm_unavailable_with_friendly_code(self, client, monkeypatch):
        import services.api.routes_teams as rt
        monkeypatch.setattr(
            "services.runtime.ai.job_analyzer.analyze_requirement",
            lambda *a, **k: {"ok": False, "error": "LLM_UNAVAILABLE",
                             "message_vi": "AI chưa được cấu hình."},
        )
        emitted = []
        monkeypatch.setattr("services.api._teams_analysis_error._emit_sse", lambda sid, ev, data: emitted.append((ev, data)))
        store, sid = self._new_session()
        _asyncio.run(rt._run_analysis(
            session_id=sid, text="x", tenant_id="fptshop", locale="vi",
            principal=None, audit_sources={}))
        sess = store.get(sid)
        assert sess["analyze_status"] == "failed"
        assert sess["analysis_error"]["code"] == "LLM_UNAVAILABLE"
        assert "AI" in sess["analysis_error"]["message_vi"]
        assert any(ev == "analysis_failed" for ev, _ in emitted)

    def test_timeout_persists_analysis_timeout(self, client, monkeypatch):
        import services.api.routes_teams as rt
        monkeypatch.setattr(rt, "ANALYZE_DEADLINE_SECONDS", 0.1)

        def _slow(*_a, **_k):
            _time.sleep(0.6)
            return {"ok": True, "data": {"analysis": {}}}

        monkeypatch.setattr("services.runtime.ai.job_analyzer.analyze_requirement", _slow)
        store, sid = self._new_session()
        _asyncio.run(rt._run_analysis(
            session_id=sid, text="x", tenant_id="fptshop", locale="vi",
            principal=None, audit_sources={}))
        sess = store.get(sid)
        assert sess["analyze_status"] == "failed"
        assert sess["analysis_error"]["code"] == "ANALYSIS_TIMEOUT"


# ── 1f. Admin cross-tenant VIEW (oversight) — platform.admin sees any draft ──

def _auth_headers_admin(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


class TestAdminCrossTenantView:
    """platform.admin may VIEW any team draft across tenants/users for oversight
    (parity with the drafts list_all + runs/workflows). Non-admins stay scoped."""

    def test_admin_can_view_another_users_draft(self, client, auth_headers):
        # finance.lead (fptshop) creates a draft.
        created = client.post(
            "/v1/teams/from-requirement",
            data={"description": "Đối soát ví điện tử hằng ngày", "name": "Owned by lead"},
            headers=auth_headers,
        )
        assert created.status_code == 200, created.text
        sid = created.json()["data"]["session_id"]

        # platform.admin GETs the SAME draft → 200 (not 403), despite not owning it.
        admin_h = _auth_headers_admin(client)
        r = client.get(f"/v1/teams/{sid}", headers=admin_h)
        assert r.status_code == 200, r.text
        assert r.json()["data"]["session_id"] == sid

    def test_non_admin_other_user_still_forbidden(self, client, auth_headers, auth_headers_operator):
        created = client.post(
            "/v1/teams/from-requirement",
            data={"description": "Đối soát ví điện tử", "name": "Owned by lead 2"},
            headers=auth_headers,
        )
        assert created.status_code == 200, created.text
        sid = created.json()["data"]["session_id"]

        # A different non-admin user must NOT see it (owner/tenant gate still holds).
        r = client.get(f"/v1/teams/{sid}", headers=auth_headers_operator)
        assert r.status_code == 403, r.text
