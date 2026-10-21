"""Tests for the ``/teach`` analyze + propose routes (routes_teams).

Upload / description-only analyze, LLM-unavailable degradation, propose (+ idempotency),
re-analyze in place and the async analyze path. Sibling suites (TD-0194 split):
``test_routes_teams_edits.py`` (directive/approve/undo + skill-spec edits),
``test_routes_teams_activate.py`` (trial/activate/contract/publish gate),
``test_routes_teams_drafts.py`` (drafts, cross-tenant, rate limit, admin view).
Requires LLM_MOCK=1 (set by the autouse ``_env_setup`` fixture).
"""
from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import pytest

# Re-exported: ``test_tenant_isolation.py`` imports ``_refine_scaffolds`` from this module.
from services.tests._teams_flow_helpers import _refine_scaffolds  # noqa: F401

# Shared fixtures/helpers (TD-0194: moved out of this module so the suite could be split
# by endpoint without copies). Importing a fixture registers it for this module.
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    DOCX_PATH,
    _auth_headers_admin,
    _env_setup,
    _load_golden_spec,
    _seed_session_with_spec,
    _upload_requirement,
    auth_headers,
    auth_headers_operator,
    auth_headers_same_tenant,
    client,
)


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
                "/teach/from-requirement",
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
            "/teach/from-requirement",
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
            "/teach/from-requirement",
            files={"file": ("big.docx", io.BytesIO(big_content), "application/octet-stream")},
            data={"description": "", "name": "Team test"},
            headers=auth_headers,
        )
        assert resp.status_code == 413

    def test_unsupported_format_returns_400(self, client, auth_headers):
        # .xlsx is a DATA format, not a requirement doc — the requirement upload
        # rejects it (data samples go through the intake sampling endpoint instead).
        resp = client.post(
            "/teach/from-requirement",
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
            "/teach/from-requirement",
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
            "/teach/from-requirement",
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
            "/teach/from-requirement",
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
                "/teach/from-requirement",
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
                    "/teach/from-requirement",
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
            "/teach/from-requirement",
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
            "/teach/from-requirement",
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
            "/teach/from-requirement",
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
            "/teach/from-requirement",
            data={"description": "Đối soát ví điện tử hằng ngày", "name": "Team OK"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["ok"] is True
        assert "analysis" in body["data"]


# ── 2. Propose → returns skills + orchestration ────────────────────────────

class TestPropose:
    def test_propose_returns_skills_and_orchestration(self, client, auth_headers):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        resp = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "skills" in data
        assert len(data["skills"]) >= 1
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
            r1 = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
            assert r1.status_code == 200, r1.text
            r2 = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
            assert r2.status_code == 200, r2.text

        # The composer ran exactly once — the 2nd call hit the cache.
        assert spy.call_count == 1, "second propose must not re-invoke the LLM composer"
        # The cached response still carries the skills + orchestration shape.
        assert r2.json()["data"]["skills"] == r1.json()["data"]["skills"]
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
            r1 = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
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

            r2 = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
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
            r1 = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
            assert r1.status_code == 200, r1.text

            # Mutate the stored analysis → the input hash no longer matches.
            from services.api._teams_session import get_store
            store = get_store()
            sess = store.get(session_id)
            analysis = dict(sess["analysis"])
            analysis["summary"] = (analysis.get("summary") or "") + " CHANGED"
            store.update(session_id, analysis=analysis)

            r2 = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
            assert r2.status_code == 200, r2.text

        # Changed analysis → composer re-invoked (no stale cache returned).
        assert spy.call_count == 2, "a changed analysis must re-invoke the composer"

    def test_propose_stores_input_hash_as_text(self, client, auth_headers):
        """The proposal_input_hash is persisted as a TEXT hash string (never an
        int/bool — the recurring typed-column gotcha)."""
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)

        from services.api._teams_session import get_store
        sess = get_store().get(session_id)
        h = sess.get("proposal_input_hash")
        assert isinstance(h, str) and len(h) == 64  # sha256 hexdigest

    def test_cached_propose_backfills_missing_specs_without_reproposing(self, client, auth_headers):
        """R-1 root fix: a cached /propose (input hash unchanged) must NOT re-run the
        team composer (idempotency), but when sess.skill_specs is missing it MUST run
        the spec-generation sub-step over the EXISTING cached skills, populate
        sess.skill_specs, AND embed each spec on its proposal card — so the Đặc tả tab
        never 404s. Reproduces the latent bug: specs were dropped on the cached path."""
        from services.api._teams_session import get_store
        store = get_store()

        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        # First propose populates the cache + specs.
        r1 = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        assert r1.status_code == 200, r1.text

        # Simulate the latent-bug state: a cached proposal whose specs were lost
        # (skill_specs cleared + the embedded card spec stripped) but the input hash
        # still matches → the cached short-circuit fires.
        sess = store.get(session_id)
        proposal = dict(sess["team_proposal"])
        skills = [
            {k: v for k, v in a.items() if k != "skill_spec"}
            for a in proposal.get("skills", [])
        ]
        proposal["skills"] = skills
        store.update(session_id, team_proposal=proposal, skill_specs=None)
        assert not store.get(session_id).get("skill_specs")

        import services.runtime.ai.team_composer as composer
        real_propose = composer.propose_team
        with patch.object(composer, "propose_team", side_effect=real_propose) as spy:
            r2 = client.post(f"/teach/{session_id}/propose", headers=auth_headers)
            assert r2.status_code == 200, r2.text

        # Idempotency preserved: the cached path did NOT re-run the team composer.
        assert spy.call_count == 0, "cached propose must not re-run the team proposal"

        # The response now carries embedded specs again …
        returned = r2.json()["data"]["skills"]
        assert returned, "propose must return the cached skills"
        assert any(a.get("skill_spec") for a in returned), (
            "cached propose must (re)embed skill_spec on the proposal cards"
        )

        # … and sess.skill_specs is repopulated (the flat list the spec endpoints read).
        sess_after = store.get(session_id)
        assert sess_after.get("skill_specs"), "cached propose must backfill sess.skill_specs"

        # End-to-end: the spec tab GET resolves for a skill that carries a spec
        # (no more 404 SPEC_NOT_FOUND).
        with_spec = next(a for a in returned if a.get("skill_spec"))
        got = client.get(
            f"/teach/{session_id}/skills/{with_spec['id']}/spec", headers=auth_headers,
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
            f"/teach/{session_id}", json={"form_draft": seeded_form}, headers=auth_headers,
        )
        assert patch_resp.status_code == 200, patch_resp.text
        # Seed a proposal so we can prove the re-analyze resets downstream state.
        client.post(f"/teach/{session_id}/propose", headers=auth_headers)
        before = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
        assert before["team_proposal"] is not None
        assert before["form_draft"] == seeded_form

        full_path = Path(__file__).parent.parent.parent / DOCX_PATH
        if not full_path.exists():
            pytest.skip(f"fixture missing: {full_path}")
        with open(full_path, "rb") as f:
            resp = client.post(
                "/teach/from-requirement",
                files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "re-analyze", "name": "Team đối soát ví", "session_id": session_id},
                headers=auth_headers,
            )
        assert resp.status_code == 200, resp.text
        # SAME session id — no new session minted.
        assert resp.json()["data"]["session_id"] == session_id

        after = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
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
        rows = client.get("/teach", headers=auth_headers).json()["data"]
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
            "/teach/from-requirement",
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
                "/teach/from-requirement",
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
                "/teach/from-requirement",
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
                "/teach/from-requirement",
                files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "x", "name": "Ghost", "session_id": "ts_does_not_exist"},
                headers=auth_headers,
            )
        assert resp.status_code == 404, resp.text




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
            "/teach/from-requirement",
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
