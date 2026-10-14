"""Tests for Phase 4 — structured intake API (routes_intake).

Spec: ``docs/specs/teams-new-intake-mapping-layer.html`` (R-01 deterministic
builder, R-04 validate gate, R-09 IntakeSpec persisted SoT).

Covers:
* flag OFF → the endpoints do not exist for the tenant (404);
* flag ON → ``POST /intake`` extracts + maps + returns the proposal (+ persists);
* ``POST /intake/confirm`` with valid (user-edited) overrides BUILDS + persists the
  WorkflowDefinition;
* ``POST /intake/confirm`` with an unbuilt-op override REFUSES (issues, no definition);
* persistence round-trips (``GET /intake`` restores the IntakeSpec, R-09).

Requires LLM_MOCK=1 (set in the env fixture) so the extractor's deterministic mock
runs without an API key.
"""
from __future__ import annotations

import copy
import io
import tempfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOPS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AGENT_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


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
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def flag_on(monkeypatch):
    """Force the per-tenant ``intake.structured`` flag ON for this test process.

    Monkeypatch the route's flag-read helper (worker-local) rather than writing the
    flag into the SHARED sqlite tenant_config — which would leak across xdist workers.
    Mirrors ``TestPublishGate._enable_gate`` in test_routes_teams.py."""
    import services.api.routes_intake as ri

    monkeypatch.setattr(ri, "_intake_structured_enabled", lambda tenant_id: True)


@pytest.fixture
def flag_off(monkeypatch):
    """Force the per-tenant ``intake.structured`` flag OFF (explicit per-tenant
    opt-out). Structured intake now DEFAULTS ON, so a test exercising the
    404-behind-the-flag path must opt the tenant OUT explicitly. Mirrors ``flag_on``
    (worker-local monkeypatch, no shared-sqlite write that would leak across xdist)."""
    import services.api.routes_intake as ri

    monkeypatch.setattr(ri, "_intake_structured_enabled", lambda tenant_id: False)


_DOC = (
    "Đối soát hóa đơn từ cổng BI FPT (đăng nhập một lần) với file CQT. "
    "Join theo Số hóa đơn. Nhóm theo ngày, tính tổng tiền. Xuất file Excel chênh lệch."
)


def _new_session(client: TestClient, headers: dict) -> str:
    """Create a team session via the description-only ``from-requirement`` path and
    return its session_id (intake attaches to an existing team session)."""
    resp = client.post(
        "/v1/teams/from-requirement",
        data={"description": _DOC, "name": "Đội intake test"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["session_id"]


# A representative requirement doc (combine→group→derive→filter) used by the GENERIC
# confirm-mechanics tests below. The confirm path is now generic for every intent (the
# per-case reconciliation bridge was removed — a reconciliation reaches its golden by the
# user editing the auto-proposed team via the Đặc tả form, then dry-run → golden-gate).
# Mirrors _DOC's portal+file shape so the extracted source/transform structure is equivalent.
_DOC_GENERIC = (
    "Lấy dữ liệu từ cổng nội bộ (đăng nhập một lần) và ghép với file đính kèm theo số đơn "
    "hàng. Nhóm theo ngày, tính tổng tiền. Tính hiệu hai cột tiền. Lọc các dòng có hiệu "
    "khác 0. Xuất file Excel kết quả."
)


def _new_generic_session(client: TestClient, headers: dict) -> str:
    """A session whose description is a NON-reconciliation process (:data:`_DOC_GENERIC`)
    so the description exercises the generic confirm-mechanics path. Returns the session_id."""
    resp = client.post(
        "/v1/teams/from-requirement",
        data={"description": _DOC_GENERIC, "name": "Đội intake test (generic)"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["session_id"]


def _example_intake() -> tuple[dict, dict]:
    """The worked, schema-valid pilot intake + its DETERMINISTIC mapped proposal —
    the well-formed SoT a user would confirm after filling join_key/group_by (R-03).
    The mock extraction omits op params by design, so a real confirm-to-build supplies
    them; this fixture stands in for that user-corrected proposal."""
    from services.runtime.ai import intake_schema as s
    from services.runtime.ai.intake_mapper import map_intake

    intake = s.example()
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    return intake, mapped


def _example_intake_with_unbuilt_capability() -> tuple[dict, dict]:
    """The pilot intake + a STILL-UNBUILT capability so the map-or-refuse gate fires.

    Every transform verb in the extractor vocabulary is now buildable (``derive`` /
    ``pivot`` were the last two and are now wired to the ``derive_column`` / ``pivot``
    ops), so a transform can no longer stand in for "an unbuilt capability". The
    ``email`` source kind is the remaining map-or-refuse case (no email-trigger
    connector is built — see ``intake_mapper._SOURCE_KIND_TO_PRIMITIVE``), so we add
    one to exercise the refusal path WITHOUT depending on a transform op being unbuilt
    (the exact fragility that previously coupled these tests to ``derive`` being unbuilt).

    The mapper marks the email source ``unknown=True`` (the builder would simply SKIP an
    unknown entry); we flip it to ``unknown=False`` to model the user CONFIRMING a source
    the engine cannot actually build — which is what forces the builder to REFUSE
    (definition=None + a clear "email chưa dựng được" issue), the original test's intent.
    """
    from services.runtime.ai import intake_schema as s
    from services.runtime.ai.intake_mapper import map_intake

    intake = s.example()
    intake["sources"].append({
        "name": "Hộp thư kế toán",
        "kind": "email",  # NOT BUILT → email-trigger connector → map-or-refuse
        "role": "input",
        "auth": "login",
        "description": "Email đính kèm bảng kê cần xử lý.",
    })
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    email_ref = f"sources[{len(intake['sources']) - 1}]"
    for m in mapped["mapped"]:
        if m["element_ref"] == email_ref:  # user CONFIRMS the unbuildable source
            m["unknown"] = False
            m["primitive_kind"] = "source"
            m["primitive"] = "upload"
            m["confidence"] = 0.9
    return intake, mapped


# ── 1. Flag OFF → endpoints do not exist (404) ────────────────────────────────


class TestFlagOff:
    """Behind the flag: with ``intake.structured`` explicitly OFF (a per-tenant
    opt-out — structured intake now defaults ON), the structured intake endpoints
    behave as if they do not exist (404) — the legacy analyze→propose→activate path
    is untouched for an opted-out tenant."""

    def test_intake_404_when_flag_off(self, client, auth_headers, flag_off):
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC}, headers=auth_headers
        )
        assert resp.status_code == 404, resp.text

    def test_confirm_404_when_flag_off(self, client, auth_headers, flag_off):
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/confirm", json={}, headers=auth_headers
        )
        assert resp.status_code == 404, resp.text

    def test_get_intake_404_when_flag_off(self, client, auth_headers, flag_off):
        session_id = _new_session(client, auth_headers)
        resp = client.get(f"/v1/teams/{session_id}/intake", headers=auth_headers)
        assert resp.status_code == 404, resp.text


# ── 2. Flag ON → POST /intake returns the mapped proposal + persists ──────────


class TestRunIntake:
    def test_intake_returns_proposal(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC}, headers=auth_headers
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # R-01: an intake schema (never a graph).
        assert "intake" in data and isinstance(data["intake"], dict)
        assert "sources" in data["intake"]
        assert "graph" not in data["intake"] and "nodes" not in data["intake"]
        # R-02: a mapped proposal with element→primitive entries + readiness.
        assert "mapped" in data and isinstance(data["mapped"]["mapped"], list)
        assert len(data["mapped"]["mapped"]) >= 1
        assert "readiness" in data and "ok" in data["readiness"]

    def test_intake_uses_session_text_when_doc_omitted(self, client, auth_headers, flag_on):
        # The description from from-requirement is persisted (typed_description) → a
        # doc-less intake call falls back to it.
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake", json={}, headers=auth_headers
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["intake"].get("sources") is not None
        from services.api._teams_session import get_store

        assert get_store().get(session_id)["intake_source"] == {
            "mode": "typed_description",
            "fallback_reason": None,
        }

    def test_intake_persists_uploaded_document_provenance(
        self, client, auth_headers, flag_on, monkeypatch,
    ):
        from services.api._teams_session import get_store
        from services.api.teams_storage import TeamsFileStorage
        import services.runtime.onboarding.doc_parser as parser_mod

        session_id = _new_session(client, auth_headers)
        get_store().update(
            session_id,
            typed_description="",
            uploaded_file_name="requirement.txt",
            uploaded_file_key=f"fptshop/requirements/{session_id}/requirement.txt",
            uploaded_file_backend="minio",
            uploaded_file_path=None,
        )
        monkeypatch.setattr(TeamsFileStorage, "get", lambda *_a: _DOC.encode("utf-8"))
        monkeypatch.setattr(
            parser_mod,
            "parse_document_bytes",
            lambda *_a, **_kw: {"ok": True, "content": {"text": _DOC, "tables": []}},
        )

        resp = client.post(
            f"/v1/teams/{session_id}/intake", json={}, headers=auth_headers,
        )

        assert resp.status_code == 200, resp.text
        assert get_store().get(session_id)["intake_source"] == {
            "mode": "uploaded_document",
            "fallback_reason": None,
        }

    def test_intake_persists_spec(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC}, headers=auth_headers
        )
        # R-09: the IntakeSpec is persisted on the session.
        from services.api._teams_session import get_store

        sess = get_store().get(session_id)
        assert sess is not None
        spec = sess.get("intake_spec")
        assert isinstance(spec, dict)
        assert isinstance(spec.get("intake"), dict)
        assert isinstance(spec.get("mapped"), dict)


# ── 3. Flag ON → POST /confirm with valid overrides BUILDS + persists ─────────


class TestConfirmBuilds:
    def test_confirm_with_overrides_builds_and_persists(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        # Establish the persisted IntakeSpec first.
        client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC}, headers=auth_headers
        )

        # The user confirms a well-formed (params-filled) proposal — exactly the FE
        # round-trip of the edited MappedProposal (R-03 locked choices).
        intake, mapped = _example_intake()
        resp = client.post(
            f"/v1/teams/{session_id}/intake/confirm",
            json={"intake": intake, "mapped": mapped, "name": "Pilot đối soát"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["built"] is True
        # A runnable WorkflowDefinition (R-01 deterministic build, R-04 contract-valid).
        definition = data["definition"]
        assert definition["id"] == "pilot_doi_soat" or definition["id"]
        assert isinstance(definition.get("steps"), list) and definition["steps"]
        assert isinstance(definition.get("inputs"), list)
        # R-04: the readiness checklist is attached and unblocked.
        assert data["readiness"]["ok"] is True
        # Issue-1: no readiness issue surfaces a technical ``where`` (op/agent id path) to
        # the FE — the boundary scrub folded any locator onto ``detail``.
        for issue in data["readiness"].get("issues") or []:
            assert not (isinstance(issue, dict) and issue.get("where"))

        # Persisted: the built definition round-trips on the session (R-09).
        from services.api._teams_session import get_store

        spec = get_store().get(session_id)["intake_spec"]
        assert spec["definition"]["id"] == definition["id"]
        assert spec["overrides"].get("confirmed") is True

    def test_confirm_without_prior_intake_returns_409(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/confirm", json={}, headers=auth_headers
        )
        assert resp.status_code == 409, resp.text


# ── 4. Flag ON → POST /confirm with an unbuilt-op override REFUSES (issues) ────


class TestConfirmRefuses:
    def test_confirm_unbuilt_op_returns_issues(self, client, auth_headers, flag_on):
        session_id = _new_generic_session(client, auth_headers)
        client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_GENERIC}, headers=auth_headers
        )

        # The intake carries a STILL-UNBUILT capability (an ``email`` source — no
        # email-trigger connector is built), so the map-or-refuse gate fires at build
        # (R-07). (Every transform verb is buildable now — ``derive``/``pivot`` are the
        # ``derive_column``/``pivot`` ops — so the refusal is driven by the unbuilt
        # SOURCE connector, not by a transform op being unbuilt.)
        intake, mapped = _example_intake_with_unbuilt_capability()
        # The schema example's goal is itself an "đối soát" — override it so the Stage-2
        # this test exercises the GENERIC map-or-refuse lane on an unbuilt email source.
        intake = {**intake, "goal": "Xử lý dữ liệu kiểm thử nguồn email chưa dựng."}

        resp = client.post(
            f"/v1/teams/{session_id}/intake/confirm",
            json={"intake": intake, "mapped": mapped, "name": "Email source confirmed"},
            headers=auth_headers,
        )
        # A refusal is a normal user-facing outcome (HTTP 200, built=False + issues),
        # NOT a 500 (R-04 fail-closed gate).
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["built"] is False
        assert "definition" not in data
        assert isinstance(data["issues"], list) and data["issues"]
        assert any("email" in str(i).lower() for i in data["issues"])

        # The refusal still persisted the user's edited SoT (R-09) with a not-ok readiness.
        from services.api._teams_session import get_store

        spec = get_store().get(session_id)["intake_spec"]
        assert spec["definition"] is None
        assert spec["readiness"]["ok"] is False


# ── 4a-bis. Issue-1: the surfaced refusal issues are FRIENDLY VI (no technical leaks) ─


# Tokens that must NEVER reach the accountant in a /confirm refusal "issues" list.
_TECHNICAL_LEAK_TOKENS = (
    "MISSING_OP_PARAM", "UNRESOLVED_REF", "ORPHAN_NODE", "UNDECLARED_SESSION",
    "GRAPH_INVALID", "join_key", "group_by", "left_ref", "right_ref",
    "${", "<op>", ".output", "op_join", "transform_0", "operations/", "agent_id",
)


class TestConfirmIssuesAreFriendly:
    """Issue-1: a build refusal surfaced via POST /intake/confirm must read as FRIENDLY
    Vietnamese (the IntakePanel renders these) — never a raw contract code / op-param name /
    ${ref} / <op>.output / agent_id."""

    def test_missing_param_refusal_is_friendly_no_leaks(self, client, auth_headers, flag_on):
        session_id = _new_generic_session(client, auth_headers)
        client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_GENERIC}, headers=auth_headers
        )
        # Confirm AS-IS (the mock fills the join/derive/filter defaults but leaves
        # the genuinely doc-specific group columns empty for the user) → a
        # MISSING_OP_PARAM refusal on those remaining steps. The whole point is the refusal
        # reads as FRIENDLY VI with NO technical leaks — which step is incomplete is
        # secondary, so assert on the friendly group/reconcile guidance present.
        resp = client.post(
            f"/v1/teams/{session_id}/intake/confirm", json={}, headers=auth_headers
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["built"] is False
        joined = " ".join(str(i) for i in data["issues"])
        # The user-facing refusal names an incomplete step in plain Vietnamese (the group
        # columns and/or the reconcile tables the doc did not pin down).
        assert "Bước nhóm" in joined or "Bước đối soát" in joined
        for tok in _TECHNICAL_LEAK_TOKENS:
            assert tok not in joined, f"technical token {tok!r} leaked to the user"
        # The persisted readiness issues are friendly too (the FE reads readiness on re-open).
        from services.api._teams_session import get_store

        spec = get_store().get(session_id)["intake_spec"]
        readiness_text = " ".join(str(i) for i in (spec["readiness"].get("issues") or []))
        for tok in _TECHNICAL_LEAK_TOKENS:
            assert tok not in readiness_text


# ── 4a-ter. Issue-1 root fix: a reconcile naming a SOURCE display-name builds ────────


class TestUserFacingReadinessScrub:
    """Issue-1: ``user_facing_readiness`` strips the technical ``where`` (op/agent id path)
    off each structured readiness issue so the FE's "(where)" append can't re-leak it — the
    friendly ``message`` stays, the locator is folded onto ``detail`` for devs."""

    def test_where_scrubbed_into_detail(self):
        from services.api._intake_helpers import user_facing_readiness

        readiness = {
            "ok": False,
            "issues": [
                {"code": "UNRESOLVED_REF", "severity": "error",
                 "where": "step:transform_2_reconcile:op:op_rec",
                 "message": "Có bước chưa nhận đúng dữ liệu đầu vào.", "detail": "left_ref x"},
                "Một dòng thân thiện dạng chuỗi.",  # plain string passes through
            ],
            "blocking": [
                {"code": "UNRESOLVED_REF", "where": "step:transform_2_reconcile:op:op_rec",
                 "message": "x"},
            ],
        }
        before = copy.deepcopy(readiness)
        out = user_facing_readiness(readiness)
        assert readiness == before  # pure: input untouched
        row = out["issues"][0]
        assert "where" not in row  # the op/agent path is gone from the user row
        assert "transform_2_reconcile" not in row["message"]
        # The technical locator is preserved on detail for devs.
        assert "transform_2_reconcile" in row["detail"]
        assert out["issues"][1] == "Một dòng thân thiện dạng chuỗi."
        assert "where" not in out["blocking"][0]

    def test_non_dict_passes_through(self):
        from services.api._intake_helpers import user_facing_readiness

        assert user_facing_readiness(None) is None
        assert user_facing_readiness({"ok": True}) == {"ok": True}


class TestReconcileSourceNameBuildsViaConfirm:
    """Issue-1 root fix, end-to-end over HTTP: a reconcile whose left/right NAME a source
    by its display-name ("BI FPTShop") resolves to that source's produced output and BUILDS
    — instead of refusing "left_ref 'BI FPTShop' does not resolve to an input …"."""

    def test_reconcile_by_source_display_name_builds(self, client, auth_headers, flag_on):
        session_id = _new_generic_session(client, auth_headers)
        client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_GENERIC}, headers=auth_headers
        )
        # A clean 2-source → reconcile(by display-name) → report intake (the exact case).
        # The goal avoids the đối-soát/BI↔CQT trigger words on purpose: this test exercises
        # the GENERIC builder's display-name → produced-output ref resolution, which is only
        # the generic confirm path builds from the op-chain; a neutral goal keeps the
        # generic build while the reconcile OP itself still drives the display-name resolution).
        intake = {
            "goal": "Ghép hai nguồn theo số hóa đơn và liệt kê khác biệt.",
            "sources": [
                {"name": "BI FPTShop", "kind": "file", "auth": "none", "role": "input",
                 "match": "*.xlsx", "description": "Dữ liệu BI."},
                {"name": "File CQT", "kind": "file", "auth": "none", "role": "input",
                 "match": "*.xlsx", "description": "Dữ liệu CQT."},
            ],
            "sessions": [],
            "transforms": [
                {"op": "reconcile",
                 "params": {"left": "BI FPTShop", "right": "File CQT", "key": ["So_HD"]},
                 "description": "Đối soát hai nguồn."},
            ],
            "output": [{"name": "Chênh lệch", "format": "xlsx", "description": "Lệch."}],
            "schedule": {"mode": "manual"},
        }
        from services.runtime.ai.intake_mapper import map_intake

        mapped = map_intake(intake, tenant_id="fptshop").as_dict()
        resp = client.post(
            f"/v1/teams/{session_id}/intake/confirm",
            json={"intake": intake, "mapped": mapped, "name": "Đối soát theo tên nguồn"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # It BUILDS — the display-names resolved to the produced output refs at the root.
        assert data["built"] is True, data.get("issues")
        recon = next(
            s for s in data["definition"]["steps"]
            if s["id"].startswith("transform_0_reconcile")
        )
        op = recon["config"]["agent_spec"]["operations"][0]
        assert op["params"]["left_ref"] == "bi_fptshop_data"
        assert op["params"]["right_ref"] == "file_cqt_data"


# ── 4b. Phase 6 end-to-end: a param fill in intake.transforms CLEARS the
#        MISSING_OP_PARAM readiness via /confirm (the OpChainEditor's exact lane) ─


class TestConfirmParamFillClearsReadiness:
    """The WHOLE POINT of the Phase-6 editor, proven end-to-end over HTTP: the user
    edits ONLY ``intake.transforms[].params`` (the OpChainEditor round-trips ``{intake}``
    with NO ``mapped``), /confirm rebuilds DETERMINISTICALLY from the edited intake +
    the PERSISTED mapped, and the MISSING_OP_PARAM issues CLEAR. A param written into
    the unread ``overrides`` bag (or under a key the builder doesn't read) would leave
    the refusal in place — this test fails on any such regression."""

    def test_intake_only_param_fill_clears_missing_op_param(self, client, auth_headers, flag_on):
        session_id = _new_generic_session(client, auth_headers)
        r0 = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_GENERIC}, headers=auth_headers
        )
        assert r0.status_code == 200, r0.text
        intake = r0.json()["data"]["intake"]

        # 1) Confirm AS-IS: the mock fills the đối-soát join/derive/filter defaults but
        #    leaves the doc-specific group columns / reconcile tables empty by design, so
        #    the build REFUSES on those. Issue-1: the surfaced issues are FRIENDLY VI an
        #    accountant reads — the precise "Bước nhóm cần chọn cột …" / "Bước đối soát cần
        #    chọn 2 bảng …" guidance, with NO raw code / op-param tokens / ${refs} leaking.
        r1 = client.post(
            f"/v1/teams/{session_id}/intake/confirm", json={}, headers=auth_headers
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()["data"]
        assert d1["built"] is False
        joined = " ".join(str(i) for i in d1["issues"])
        # The user-facing refusal names an incomplete step in plain Vietnamese.
        assert "Bước nhóm" in joined or "Bước đối soát" in joined
        # No engineer-only tokens reach the accountant.
        for tok in ("MISSING_OP_PARAM", "group_by", "left_ref", "${", "<op>", "transform_0", "op_join"):
            assert tok not in joined, f"technical token {tok!r} leaked to the user"

        # 2) The editor's edit: fill the params in intake.transforms ONLY — the exact
        #    keys the pickers write (join `on`/`how`, group `by`/`agg`, reconcile
        #    `left`/`right`/`key`, derive `field`/`expr` — the IntakeSchema's own
        #    vocabulary, mirroring what each OpChainEditor picker round-trips).
        for tr in intake["transforms"]:
            if tr["op"] == "join":
                tr["params"] = {**tr["params"], "on": ["So_hoa_don"], "how": "inner"}
            elif tr["op"] == "group":
                tr["params"] = {**tr["params"], "by": ["So_hoa_don"], "agg": {"Tien": "sum"}}
            elif tr["op"] == "reconcile":
                tr["params"] = {
                    **tr["params"],
                    "left": "transform_0_join_out", "right": "transform_1_group_out",
                    "key": ["So_hoa_don"],
                }
            elif tr["op"] == "derive":
                # ``derive`` is BUILT now (the ``derive_column`` op) so it ENFORCES its
                # params: the DerivePicker writes {field, expr} (the đối-soát
                # CL = Tien_BI − Tien_CQT). Without this fill the op fail-closes with
                # "chưa được cấu hình đầy đủ" (an empty derivations list) — exactly the
                # MISSING_OP_PARAM-style refusal this test then proves the fill clears.
                tr["params"] = {**tr["params"], "field": "CL", "expr": "Tien_BI - Tien_CQT"}
        r2 = client.post(
            f"/v1/teams/{session_id}/intake/confirm",
            json={"intake": intake, "name": "Đối soát pilot"},
            headers=auth_headers,
        )
        assert r2.status_code == 200, r2.text
        d2 = r2.json()["data"]
        # The rebuild now SUCCEEDS — every MISSING_OP_PARAM cleared by the param fill.
        assert d2["built"] is True, d2
        assert isinstance(d2.get("definition"), dict) and d2["definition"].get("steps")
        readiness_text = " ".join(str(i) for i in (d2["readiness"].get("issues") or []))
        assert "MISSING_OP_PARAM" not in readiness_text
        assert "join_key" not in readiness_text

        # 3) R-09: the edited intake (with the filled params) is the persisted SoT, so
        #    a later dry-run / re-open rebuilds from the SAME filled chain.
        from services.api._teams_session import get_store

        spec = get_store().get(session_id)["intake_spec"]
        joins = [t for t in spec["intake"]["transforms"] if t["op"] == "join"]
        assert joins and joins[0]["params"]["on"] == ["So_hoa_don"]
        assert spec["definition"] is not None


# ── 5. Persistence round-trip via GET /intake (R-09) ──────────────────────────


class TestPersistenceRoundTrip:
    def test_get_intake_restores_spec(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        post = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC}, headers=auth_headers
        )
        posted = post.json()["data"]

        got = client.get(f"/v1/teams/{session_id}/intake", headers=auth_headers)
        assert got.status_code == 200, got.text
        restored = got.json()["data"]
        # The persisted intake + mapped survive a re-open (R-09 editable SoT).
        assert restored["intake"] == posted["intake"]
        assert restored["mapped"] == posted["mapped"]

    def test_get_intake_empty_before_run(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        got = client.get(f"/v1/teams/{session_id}/intake", headers=auth_headers)
        assert got.status_code == 200, got.text
        assert got.json()["data"]["intake"] is None

    def test_confirm_definition_round_trips(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC}, headers=auth_headers
        )
        intake, mapped = _example_intake()
        client.post(
            f"/v1/teams/{session_id}/intake/confirm",
            json={"intake": intake, "mapped": mapped, "name": "RT team"},
            headers=auth_headers,
        )
        got = client.get(f"/v1/teams/{session_id}/intake", headers=auth_headers)
        data = got.json()["data"]
        # The built definition is restorable from the persisted IntakeSpec (R-09).
        assert data["definition"] is not None
        assert isinstance(data["definition"].get("steps"), list)
        assert data["readiness"]["ok"] is True


# ── 6. Session source-text fallback (doc-only sessions, senior-review patch) ──


class TestSessionSourceText:
    """``from-requirement`` persists the uploaded doc's PATH, not its parsed text —
    a doc-only session must re-parse the FULL doc for intake, not degrade to the
    lossy analysis summary."""

    def test_doc_upload_fallback_reparses_full_text(self, monkeypatch):
        import services.runtime.onboarding.doc_parser as dp
        from services.api.routes_intake import _session_source_text

        monkeypatch.setattr(
            dp, "parse_document",
            lambda p, max_pages=50: {"ok": True, "content": {"text": "FULL DOC TEXT"}},
        )
        sess = {
            "uploaded_file_path": "/uploads/req.docx",
            "typed_description": "",
            "analysis": {"goal": "lossy summary"},
        }
        assert _session_source_text(sess) == "FULL DOC TEXT"

    def test_unparsable_doc_degrades_to_analysis_summary(self, tmp_path):
        from services.api.routes_intake import _session_source_text

        sess = {
            "uploaded_file_path": str(tmp_path / "gone.docx"),  # does not exist
            "typed_description": "",
            "analysis": {"goal": "kế hoạch đối soát"},
        }
        # Best-effort: a stale/unreadable path never raises — falls back to analysis.
        assert _session_source_text(sess) == "kế hoạch đối soát"

    def test_typed_description_precedes_doc_text(self, monkeypatch):
        import services.runtime.onboarding.doc_parser as dp
        from services.api.routes_intake import _session_source_text

        monkeypatch.setattr(
            dp, "parse_document",
            lambda p, max_pages=50: {"ok": True, "content": {"text": "DOC"}},
        )
        sess = {"uploaded_file_path": "/uploads/req.docx", "typed_description": "TYPED"}
        assert _session_source_text(sess) == "TYPED\n\nDOC"

    def test_durable_storage_wins_when_pod_local_path_is_missing(self, monkeypatch):
        from services.api._intake_helpers import resolve_session_source
        import services.api.teams_storage as storage_mod
        import services.runtime.onboarding.doc_parser as parser_mod

        monkeypatch.setattr(storage_mod.TeamsFileStorage, "get", lambda *_a: b"durable")
        monkeypatch.setattr(
            parser_mod,
            "parse_document_bytes",
            lambda content, filename, max_pages=50: {
                "ok": True,
                "content": {"text": "FULL DURABLE DOC", "tables": []},
            },
        )
        sess = {
            "session_id": "ts_cross_pod",
            "tenant_id": "tenant_a",
            "uploaded_file_name": "Mô tả.docx",
            "uploaded_file_path": "/missing/on/this/pod.docx",
            "typed_description": "",
            "analysis": {"summary": "lossy"},
        }

        source = resolve_session_source(sess)

        assert source.text == "FULL DURABLE DOC"
        assert source.provenance() == {
            "mode": "uploaded_document", "fallback_reason": None,
        }

    def test_durable_lookup_normalizes_windows_style_filename(self, monkeypatch):
        from services.api._intake_helpers import resolve_session_source
        import services.api.teams_storage as storage_mod
        import services.runtime.onboarding.doc_parser as parser_mod

        looked_up: list[tuple[str, str, str]] = []
        monkeypatch.setattr(
            storage_mod.TeamsFileStorage,
            "get",
            lambda _self, tenant, session, filename: (
                looked_up.append((tenant, session, filename)) or b"doc"
            ),
        )
        monkeypatch.setattr(
            parser_mod,
            "parse_document_bytes",
            lambda *_a, **_kw: {"ok": True, "content": {"text": "FULL DOC", "tables": []}},
        )

        source = resolve_session_source({
            "session_id": "ts_windows",
            "tenant_id": "tenant_a",
            "uploaded_file_name": r"C:\fakepath\requirement.docx",
        })

        assert source.text == "FULL DOC"
        assert looked_up == [("tenant_a", "ts_windows", "requirement.docx")]

    def test_total_document_miss_warns_and_falls_back_to_summary(
        self, monkeypatch, caplog,
    ):
        from services.api._intake_helpers import resolve_session_source
        import services.api._intake_helpers as helpers
        import services.api.teams_storage as storage_mod
        import services.api.intake_source_metrics as metrics

        recorded: list[str] = []
        monkeypatch.setattr(storage_mod.TeamsFileStorage, "get", lambda *_a: None)
        monkeypatch.setattr(helpers, "parse_uploaded_doc", lambda _p: "")
        monkeypatch.setattr(metrics, "record_intake_source_fallback", recorded.append)
        sess = {
            "session_id": "ts_missing",
            "tenant_id": "tenant_a",
            "uploaded_file_name": "safe.docx",
            "uploaded_file_key": "must/not/appear/in/log",
            "uploaded_file_path": "/missing/safe.docx",
            "typed_description": "",
            "analysis": {"summary": "PRIVATE SUMMARY"},
        }

        with caplog.at_level("WARNING", logger="agentops.api.routes_intake"):
            source = resolve_session_source(sess)

        assert source.text == "PRIVATE SUMMARY"
        assert source.provenance() == {
            "mode": "analysis_summary_fallback",
            "fallback_reason": "uploaded_document_unavailable",
        }
        assert recorded == ["uploaded_document_unavailable"]
        assert len(caplog.records) == 1
        message = caplog.records[0].getMessage()
        assert "ts_missing" in message and "safe.docx" in message
        assert "PRIVATE SUMMARY" not in message
        assert "must/not/appear" not in message

    def test_typed_text_survives_missing_document_with_degradation_reason(
        self, monkeypatch,
    ):
        from services.api._intake_helpers import resolve_session_source
        import services.api._intake_helpers as helpers
        import services.api.teams_storage as storage_mod
        import services.api.intake_source_metrics as metrics

        monkeypatch.setattr(storage_mod.TeamsFileStorage, "get", lambda *_a: None)
        monkeypatch.setattr(helpers, "parse_uploaded_doc", lambda _p: "")
        monkeypatch.setattr(metrics, "record_intake_source_fallback", lambda _r: None)
        source = resolve_session_source({
            "session_id": "ts_typed",
            "tenant_id": "tenant_a",
            "uploaded_file_name": "gone.docx",
            "typed_description": "RAW TYPED REQUIREMENT",
            "analysis": {"summary": "lossy"},
        })

        assert source.text == "RAW TYPED REQUIREMENT"
        assert source.provenance() == {
            "mode": "typed_description",
            "fallback_reason": "uploaded_document_unavailable",
        }

    @pytest.mark.parametrize("failure_at", ["storage", "parser"])
    def test_durable_source_exception_warns_and_falls_back_without_500(
        self, monkeypatch, caplog, failure_at,
    ):
        from services.api._intake_helpers import resolve_session_source
        import services.api._intake_helpers as helpers
        import services.api.teams_storage as storage_mod
        import services.runtime.onboarding.doc_parser as parser_mod
        import services.api.intake_source_metrics as metrics

        if failure_at == "storage":
            monkeypatch.setattr(
                storage_mod.TeamsFileStorage,
                "get",
                lambda *_a: (_ for _ in ()).throw(OSError("storage unavailable")),
            )
        else:
            monkeypatch.setattr(storage_mod.TeamsFileStorage, "get", lambda *_a: b"doc")
            monkeypatch.setattr(
                parser_mod,
                "parse_document_bytes",
                lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("parser failed")),
            )
        monkeypatch.setattr(helpers, "parse_uploaded_doc", lambda _p: "")
        monkeypatch.setattr(metrics, "record_intake_source_fallback", lambda _r: None)

        with caplog.at_level("WARNING", logger="agentops.api.routes_intake"):
            source = resolve_session_source({
                "session_id": "ts_failure_boundary",
                "tenant_id": "tenant_a",
                "uploaded_file_name": "requirement.docx",
                "typed_description": "",
                "analysis": {"summary": "SAFE FALLBACK"},
            })

        assert source.text == "SAFE FALLBACK"
        assert source.provenance() == {
            "mode": "analysis_summary_fallback",
            "fallback_reason": "uploaded_document_unavailable",
        }
        assert len(caplog.records) == 1


# ── 7. Cross-tenant / unknown-session isolation (still enforced behind the flag) ─


class TestSessionGuards:
    def test_unknown_session_404(self, client, auth_headers, flag_on):
        resp = client.post(
            "/v1/teams/sess_does_not_exist/intake", json={"doc": _DOC}, headers=auth_headers
        )
        assert resp.status_code == 404, resp.text

    def test_no_auth_401(self, client, flag_on):
        # Unauthenticated request is rejected before the flag check.
        resp = client.post("/v1/teams/whatever/intake", json={"doc": _DOC})
        assert resp.status_code in (401, 403), resp.text


# ── 8. Column-sampling from uploads (R-05) ────────────────────────────────────


# Tab-separated — matches the BI portal export format ``preview._read_csv_sample``
# detects (it tries the tab separator first, then comma).
_CSV_BYTES = (
    b"So hoa don\tNgay lap\tTong tien thanh toan\n"
    b"INV-001\t2026-01-02\t1500000\n"
    b"INV-002\t2026-01-03\t2750000\n"
)


def _xlsx_bytes(columns: list[str], rows: list[list]) -> bytes:
    """Build a minimal in-memory XLSX (a real sample upload) for the sampler tests."""
    import pandas as pd

    buf = io.BytesIO()
    pd.DataFrame(rows, columns=columns).to_excel(buf, index=False)
    return buf.getvalue()


class TestSampleColumns:
    """R-05: ``POST /intake/sample-columns`` reads an uploaded CSV/XLSX's headers (+ a
    few sample rows) so Phase-6 join_key / group_by pickers can list REAL columns —
    behind the ``intake.structured`` flag; temp file SAFELY written + always cleaned."""

    def test_sample_columns_404_when_flag_off(self, client, auth_headers, flag_off):
        # Behind the flag: the endpoint does not exist for a flag-OFF tenant.
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": ("bcbh.csv", _CSV_BYTES, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 404, resp.text

    def test_sample_columns_csv_returns_columns(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": ("bcbh.csv", _CSV_BYTES, "text/csv")},
            data={"input_name": "bcbh"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["filename"] == "bcbh.csv"
        # The REAL header columns are surfaced for the pickers.
        assert data["columns"] == ["So hoa don", "Ngay lap", "Tong tien thanh toan"]
        # A few sample rows accompany the columns (R-05 "headers + a few sample rows").
        assert isinstance(data["row_sample"], list) and data["row_sample"]
        assert data["row_sample"][0]["So hoa don"] == "INV-001"
        # TD-0004: POST returns the merged slot inline so the FE skips a follow-up GET.
        slot = resp.json()["slot"]
        assert slot is not None
        # BE keys by the raw input_name fallback ("bcbh"); the `intake:` prefix is FE-side.
        assert slot["__slot__"] == "bcbh"
        assert [f["filename"] for f in slot["files"]] == ["bcbh.csv"]
        assert slot["columns"] == ["So hoa don", "Ngay lap", "Tong tien thanh toan"]

    def test_sample_columns_xlsx_returns_columns(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        xlsx = _xlsx_bytes(
            ["Ky hieu hoa don", "So hoa don", "Tong tien thanh toan"],
            [["AA/26E", "INV-001", 1500000], ["AA/26E", "INV-002", 2750000]],
        )
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": (
                "cqt.xlsx", xlsx,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )},
            data={"input_name": "cqt"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "So hoa don" in data["columns"]
        assert "Tong tien thanh toan" in data["columns"]

    def test_sample_columns_persists_on_session(self, client, auth_headers, flag_on):
        # R-05: detected columns persist under intake_spec.sample_columns keyed by name,
        # and round-trip through GET /intake so the pickers read them on re-open.
        session_id = _new_session(client, auth_headers)
        client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": ("bcbh.csv", _CSV_BYTES, "text/csv")},
            data={"input_name": "bcbh"},
            headers=auth_headers,
        )
        from services.api._teams_session import get_store

        spec = get_store().get(session_id)["intake_spec"]
        assert "bcbh" in spec["sample_columns"]
        assert spec["sample_columns"]["bcbh"]["columns"][0] == "So hoa don"

        # GET /intake surfaces the persisted sample_columns for the pickers.
        got = client.get(f"/v1/teams/{session_id}/intake", headers=auth_headers)
        assert got.status_code == 200, got.text
        restored = got.json()["data"]["sample_columns"]
        assert "bcbh" in restored and restored["bcbh"]["columns"][0] == "So hoa don"

    def test_sample_columns_runs_before_intake_extract(self, client, auth_headers, flag_on):
        # Column-sampling does NOT require a prior POST /intake — it mints a fresh
        # IntakeSpec shell so the pickers can be populated before extract/map.
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": ("bcbh.csv", _CSV_BYTES, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        # Keyed by filename when no input_name is supplied.
        from services.api._teams_session import get_store

        spec = get_store().get(session_id)["intake_spec"]
        assert "bcbh.csv" in spec["sample_columns"]

    def test_sample_columns_rejects_traversal_filename(self, client, auth_headers, flag_on):
        # A path-traversal filename is rejected (Path(name).name strips the dirs → the
        # basename 'passwd.csv' would pass ext, but '../' style names that collapse to
        # '..' / hidden are rejected). Use a name that sanitizes to a hidden dotfile.
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": ("../../../.env", _CSV_BYTES, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["error"] in ("INVALID_FILENAME", "UNSUPPORTED_FORMAT")

    def test_sample_columns_traversal_basename_cannot_escape_tempdir(
        self, client, auth_headers, flag_on, monkeypatch
    ):
        # Defence-in-depth: even a traversal name whose BASENAME has a valid ext is
        # written to a process-controlled temp dir (Path(name).name strips '../'), so
        # the sampler can never touch a path outside the temp dir.
        import services.api._intake_sampling as smp

        captured: dict = {}
        real_mkstemp = smp.tempfile.mkstemp

        def _spy_mkstemp(*a, **k):
            fd, name = real_mkstemp(*a, **k)
            captured["path"] = name
            return fd, name

        monkeypatch.setattr(smp.tempfile, "mkstemp", _spy_mkstemp)
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            # basename 'bcbh.csv' is valid → sanitized name has no dir component.
            files={"file": ("../../../etc/bcbh.csv", _CSV_BYTES, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        import os

        # The temp path lived in the system temp dir, NOT under '/etc'.
        assert captured["path"]
        assert captured["path"].startswith(tempfile.gettempdir() + os.sep)
        assert "/etc/" not in captured["path"]

    def test_sample_columns_rejects_unsupported_ext(self, client, auth_headers, flag_on):
        # docx/pdf are requirement docs, not tabular sources → rejected for sampling.
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": ("req.docx", b"not a table", "application/octet-stream")},
            headers=auth_headers,
        )
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["error"] == "UNSUPPORTED_FORMAT"

    def test_sample_columns_cleans_up_temp_file(
        self, client, auth_headers, flag_on, monkeypatch
    ):
        # The temp file written for detection MUST be removed after the request (no leak).
        import services.api._intake_sampling as smp

        created: list = []
        real_mkstemp = smp.tempfile.mkstemp

        def _spy_mkstemp(*a, **k):
            fd, name = real_mkstemp(*a, **k)
            created.append(name)
            return fd, name

        monkeypatch.setattr(smp.tempfile, "mkstemp", _spy_mkstemp)
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": ("bcbh.csv", _CSV_BYTES, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        import os

        assert created, "expected a temp file to be created"
        for path in created:
            assert not os.path.exists(path), f"temp file leaked: {path}"

    def test_sample_columns_cleans_up_temp_file_on_read_error(
        self, client, auth_headers, flag_on, monkeypatch
    ):
        # Even when detection RAISES, the temp file is still removed (finally).
        import services.api._intake_sampling as smp

        created: list = []
        real_mkstemp = smp.tempfile.mkstemp

        def _spy_mkstemp(*a, **k):
            fd, name = real_mkstemp(*a, **k)
            created.append(name)
            return fd, name

        monkeypatch.setattr(smp.tempfile, "mkstemp", _spy_mkstemp)

        def _boom(_path, **_kw):  # **_kw: DAA-157 thêm sheet_name= — double thiếu nó raise TypeError ⇒ 500
            raise ValueError("unreadable sample")

        monkeypatch.setattr(
            "services.runtime.preview.detect_columns", _boom
        )
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/sample-columns",
            files={"file": ("bcbh.csv", _CSV_BYTES, "text/csv")},
            headers=auth_headers,
        )
        # A read error surfaces as a 400 (not a 500) and still cleans up.
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["error"] == "SAMPLE_UNREADABLE"
        import os

        assert created, "expected a temp file to be created"
        for path in created:
            assert not os.path.exists(path), f"temp file leaked on error: {path}"

    def test_sample_columns_unknown_session_404(self, client, auth_headers, flag_on):
        resp = client.post(
            "/v1/teams/sess_nope/intake/sample-columns",
            files={"file": ("bcbh.csv", _CSV_BYTES, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 404, resp.text


# ── 9. The flag bit rides the team detail (FE mount gate) ─────────────────────


class TestDetailCarriesIntakeFlag:
    """The FE mounts the IntakePanel off ``intake_structured_enabled`` in GET
    /v1/teams/{id} (api.teamGet). The bit MUST ride the detail payload and mirror the
    SAME resolver the intake endpoints' 404 gate uses — otherwise the panel is
    dead-wired for flagged tenants (or worse, mounts where the endpoints 404)."""

    def test_detail_flag_on_by_default(self, client, auth_headers):
        session_id = _new_session(client, auth_headers)
        resp = client.get(f"/v1/teams/{session_id}", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        # Structured intake now defaults ON → the FE mounts the IntakePanel.
        assert resp.json()["data"]["intake_structured_enabled"] is True

    def test_detail_flag_off_when_tenant_opted_out(self, client, auth_headers, flag_off):
        session_id = _new_session(client, auth_headers)
        resp = client.get(f"/v1/teams/{session_id}", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["intake_structured_enabled"] is False

    def test_detail_flag_on_when_tenant_flagged(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        resp = client.get(f"/v1/teams/{session_id}", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["intake_structured_enabled"] is True


# ── 10. Per-op sample dry-run (R-06) ──────────────────────────────────────────


_BLANK_HASH = "sha256:" + ("0" * 64)


def _load_spec(agent_id: str, input_name: str, output_name: str) -> dict:
    """A schema-VALID load/clean agent_spec: one upload input → a single drop-nulls
    transform op → a table output. Mirrors the shape ``build_ingest_agent`` produces but
    schema-clean (only name/type/source on the input, a proper ``rules`` item)."""
    return {
        "agent_id": agent_id, "name": agent_id, "archetype": "transform",
        "mission": "Tải và làm sạch dữ liệu mẫu.",
        "inputs": [{"name": input_name, "type": "table", "source": "upload"}],
        "outputs": [{"name": output_name, "type": "table"}],
        "operations": [{
            "id": f"op_{agent_id}", "kind": "transform", "input_ref": input_name,
            "params": {"rules": [{"type": "drop_rows", "predicate": "expr: key == null"}]},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"generated_by": "test"}, "version": 1, "code_hash": _BLANK_HASH,
    }


def _join_definition(join_key: list[str]) -> dict:
    """A clean 2-source → join WorkflowDefinition (the shape the intake builder emits,
    schema-valid). ``join_key`` is the merge param the user fills — a wrong key surfaces
    the precise merge op error on the REAL chained sample (R-06 honesty)."""
    join_spec = {
        "agent_id": "joiner", "name": "joiner", "archetype": "transform",
        "mission": "Gộp hai nguồn theo khoá.",
        "inputs": [
            {"name": "a_out", "type": "table", "source": "agent"},
            {"name": "b_out", "type": "table", "source": "agent"},
        ],
        "outputs": [{"name": "joined", "type": "table"}],
        "operations": [{
            "id": "op_join", "kind": "merge", "input_ref": ["a_out", "b_out"],
            "params": {"mode": "join", "join_key": join_key},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"generated_by": "test"}, "version": 1, "code_hash": _BLANK_HASH,
    }
    return {
        "id": "clean_join", "name": "Clean join",
        "steps": [
            {"id": "load_a", "type": "ai_generated", "title": "Tải A",
             "inputs": {"file_a": "${file_a}"},
             "config": {"agent_spec": _load_spec("load_a", "file_a", "a_out")}},
            {"id": "load_b", "type": "ai_generated", "title": "Tải B",
             "inputs": {"file_b": "${file_b}"},
             "config": {"agent_spec": _load_spec("load_b", "file_b", "b_out")}},
            {"id": "joiner", "type": "ai_generated", "title": "Gộp",
             "inputs": {"a_out": "${a_out}", "b_out": "${b_out}"},
             "depends_on": ["load_a", "load_b"],
             "config": {"agent_spec": join_spec}},
        ],
        "inputs": [{"name": "file_a", "type": "table"}, {"name": "file_b", "type": "table"}],
    }


def _seed_definition(session_id: str, definition: dict) -> None:
    """Persist a built definition into the session's IntakeSpec so the dry-run resolves
    it directly (mirrors what a successful /confirm persists)."""
    from services.api._teams_session import get_store

    get_store().update(session_id, intake_spec={
        "intake": {"sources": []}, "mapped": {"mapped": []},
        "overrides": {"confirmed": True}, "definition": definition,
        "readiness": {"ok": True},
    })


_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _two_samples(a_cols: dict, b_cols: dict) -> dict:
    """Two in-memory XLSX uploads (file_a / file_b) for the join dry-run, in the
    multipart shape FastAPI's ``files: list[UploadFile]`` consumes (each part keyed by
    the param name ``files``)."""
    return {
        "files": [
            ("files", ("file_a.xlsx", _xlsx_from(a_cols), _XLSX_MIME)),
            ("files", ("file_b.xlsx", _xlsx_from(b_cols), _XLSX_MIME)),
        ]
    }


def _xlsx_from(cols: dict) -> bytes:
    import pandas as pd

    buf = io.BytesIO()
    pd.DataFrame(cols).to_excel(buf, index=False)
    return buf.getvalue()


def _csv_bytes(header: list[str], rows: list[list]) -> bytes:
    """A tiny comma-CSV (the join-inference reads CSV/XLSX). Values are plain (no commas),
    so no quoting is needed; a leading apostrophe is kept verbatim (Excel TEXT escape)."""
    lines = [",".join(header)] + [",".join(str(c) for c in r) for r in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


class TestDryRunFlag:
    def test_dry_run_404_when_flag_off(self, client, auth_headers, flag_off):
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples({"key": ["k1"]}, {"key": ["k1"]})["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 404, resp.text

    def test_dry_run_unknown_session_404(self, client, auth_headers, flag_on):
        resp = client.post(
            "/v1/teams/sess_nope/intake/dry-run",
            files=_two_samples({"key": ["k1"]}, {"key": ["k1"]})["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 404, resp.text


class TestDryRunNotReady:
    """R-06: when the build correctly REFUSES (missing op params / an unbuilt op), the
    dry-run is not yet possible → ``{ok: False, issues: [...]}`` (the readiness items the
    user must fill first), HTTP 200 (a refusal is a normal user-facing outcome)."""

    def test_dry_run_returns_issues_when_build_refuses(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        # Establish intake, then persist an intake carrying a STILL-UNBUILT capability
        # (an ``email`` source — no email-trigger connector) so the rebuild refuses
        # (the SAME map-or-refuse path TestConfirmRefuses exercises). A transform verb
        # can no longer drive this — ``derive``/``pivot`` are now built.
        client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC}, headers=auth_headers
        )
        intake, mapped = _example_intake_with_unbuilt_capability()
        # Persist the (refusing) SoT WITHOUT a built definition so the dry-run
        # rebuilds + refuses (no definition shortcut).
        from services.api._teams_session import get_store

        get_store().update(session_id, intake_spec={
            "intake": intake, "mapped": mapped, "overrides": {},
            "definition": None, "readiness": {},
        })
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples({"key": ["k1"]}, {"key": ["k1"]})["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is False
        assert isinstance(data["issues"], list) and data["issues"]
        assert any("email" in str(i).lower() for i in data["issues"])

    def test_dry_run_no_intake_returns_issues(self, client, auth_headers, flag_on):
        # No intake run yet → the resolve refuses with a clear issue, not a 500.
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples({"key": ["k1"]}, {"key": ["k1"]})["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is False and data["issues"]


class TestDryRunExecutes:
    """R-06: a valid sample → every agent EXECUTED (real interpreter) + a PER-OP
    intermediate preview (table after each op) + the final frame."""

    def test_valid_sample_runs_per_agent_and_per_op_preview(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples(
                {"key": ["k1", "k2"], "amt": [10, 20]},
                {"key": ["k1", "k2"], "qty": [1, 2]},
            )["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True
        assert data["overall_status"] == "pass"
        # Per-agent: all three agents EXECUTED (not simulated) and passed.
        per_agent = {a["agent_id"]: a for a in data["per_agent"]}
        assert set(per_agent) == {"load_a", "load_b", "joiner"}
        for a in per_agent.values():
            assert a["status"] == "pass", a
            assert a["mode"] == "executed"
            # R-5 (ADDITIVE): each per-agent row carries its org facet — Tổ = archetype,
            # Phòng = category — so the preview card can show persona · Tổ · Phòng.
            assert a["archetype"] == "transform", a
            assert a["category"] == "transform", a  # transform archetype → category transform
            # R-7: the EDITABLE labels ride along so the org line shows renameable wording.
            assert a["archetype_label"] == "Chuẩn hoá dữ liệu" and a["category_label"] == "Chuẩn hoá", a
        # Per-op preview: a row per op with rows + columns + sample_rows (the table
        # after EACH op — R-06 "table after join, after group, …").
        per_op = data["preview"]["per_op"]
        op_ids = [o["op_id"] for o in per_op]
        assert "op_join" in op_ids
        join_op = next(o for o in per_op if o["op_id"] == "op_join")
        assert join_op["status"] == "ok"
        assert join_op["rows"] == 2
        assert set(join_op["columns"]) == {"key", "amt", "qty"}
        assert isinstance(join_op["sample_rows"], list) and join_op["sample_rows"]
        # R-5 (ADDITIVE): the per-op row carries the same org facet as its agent.
        assert join_op["archetype"] == "transform"
        assert join_op["category"] == "transform"
        # The final frame preview is the terminal join output.
        final = data["preview"]["final"]
        assert final["rows"] == 2 and set(final["columns"]) == {"key", "amt", "qty"}

    def test_matched_inputs_reports_bound_run_inputs(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples(
                {"key": ["k1"], "amt": [10]}, {"key": ["k1"], "qty": [1]}
            )["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        matched = resp.json()["data"]["matched_inputs"]
        assert set(matched) == {"file_a", "file_b"}

    def test_dry_run_expands_zip_and_reports_processed_files(self, client, auth_headers, flag_on):
        # RZ-01 + OQ-1: ONE .zip holding both sources is auto-extracted; the dry-run runs as
        # if both were uploaded, and data.sample_files surfaces the EXTRACTED member names
        # (so the FE can show what the archive unpacked to, not just the .zip).
        import zipfile

        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("file_a.xlsx", _xlsx_from({"key": ["k1"], "amt": [10]}))
            zf.writestr("file_b.xlsx", _xlsx_from({"key": ["k1"], "qty": [1]}))
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=[("files", ("month.zip", buf.getvalue(), "application/zip"))],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True
        # The zip expanded to both sources → both matched + an honest executed pass.
        assert set(data["matched_inputs"]) == {"file_a", "file_b"}
        assert set(data["sample_files"]) == {"file_a.xlsx", "file_b.xlsx"}
        assert data["overall_status"] == "pass"


class TestInferJoin:
    """POST /intake/infer-join — deterministic value-overlap join-key discovery. The #1
    real-BRD gap: the join key's column NAMES differ across sources and values often need a
    normalize (Excel-TEXT apostrophe) the LLM cannot infer. Behind the intake.structured flag.
    (infer-join is an AUTHORING helper that pre-fills the `join` op's params — not a runtime op.)"""

    def test_infer_join_404_when_flag_off(self, client, auth_headers, flag_off):
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake/infer-join",
            files={
                "left": ("a.csv", _csv_bytes(["k"], [["x"]]), "text/csv"),
                "right": ("b.csv", _csv_bytes(["k"], [["x"]]), "text/csv"),
            },
            headers=auth_headers,
        )
        assert resp.status_code == 404, resp.text

    def test_infer_join_discovers_key_across_differing_names_and_normalize(self, client, auth_headers, flag_on):
        # Left key is Excel-TEXT (leading apostrophe) under one name; right is clean under a
        # DIFFERENT name. Raw ('none') overlap is 0 — only a normalize makes them match.
        session_id = _new_session(client, auth_headers)
        left = _csv_bytes(["So RSA", "Amt"], [[f"'INV{i:04d}", "1"] for i in range(1, 31)])
        right = _csv_bytes(["OrderCode", "Lbl"], [[f"INV{i:04d}", "x"] for i in range(1, 31)])
        resp = client.post(
            f"/v1/teams/{session_id}/intake/infer-join",
            files={"left": ("bi.csv", left, "text/csv"), "right": ("cqt.csv", right, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        cands = resp.json()["data"]["candidates"]
        assert cands, "expected at least one join-key candidate"
        top = cands[0]
        assert top["left_col"] == "So RSA" and top["right_col"] == "OrderCode"
        # A normalize that removes the apostrophe is required (raw overlap is 0).
        assert top["normalize"] in {"strip_apostrophe", "alnum"}
        assert top["overlap"] >= 20

    def test_infer_join_suggests_pre_join_aggregate_when_key_repeats(self, client, auth_headers, flag_on):
        # Left is LINE-level (key repeats) with a numeric amount → a group-by-sum is MANDATORY
        # before the join (else a one-to-many join inflates amounts). Right is 1-per-order.
        session_id = _new_session(client, auth_headers)
        left_rows = []
        for i in range(1, 31):
            left_rows.append([f"ORD{i:04d}", "100"])
            left_rows.append([f"ORD{i:04d}", "200"])
        left = _csv_bytes(["MaDon", "SoTien"], left_rows)
        right = _csv_bytes(["OrderCode", "TrangThai"], [[f"ORD{i:04d}", "OK"] for i in range(1, 31)])
        resp = client.post(
            f"/v1/teams/{session_id}/intake/infer-join",
            files={"left": ("don.csv", left, "text/csv"), "right": ("ds.csv", right, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        top = data["candidates"][0]
        assert top["left_col"] == "MaDon" and top["right_col"] == "OrderCode"
        # The repeating side needs an aggregate; the unique side does not.
        assert top["left_unique"] is False and top["right_unique"] is True
        agg = data["pre_join_aggregate"]
        assert agg["left"] == {"group_by": "MaDon", "sum_columns": ["SoTien"]}
        assert agg["right"] is None

    def test_infer_join_no_obvious_key_returns_empty(self, client, auth_headers, flag_on):
        # Two files with NO overlapping values → honest empty (ask the user), never a guess.
        session_id = _new_session(client, auth_headers)
        left = _csv_bytes(["k"], [[f"A{i:04d}"] for i in range(1, 31)])
        right = _csv_bytes(["k"], [[f"B{i:04d}"] for i in range(1, 31)])
        resp = client.post(
            f"/v1/teams/{session_id}/intake/infer-join",
            files={"left": ("a.csv", left, "text/csv"), "right": ("b.csv", right, "text/csv")},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["candidates"] == []

    def test_infer_join_accepts_zip_of_one_per_side(self, client, auth_headers, flag_on):
        # RZ-05: each side may be a .zip wrapping exactly one tabular file (auto-extracted).
        import zipfile

        def _zip_one(name: str, data: bytes) -> bytes:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(name, data)
            return buf.getvalue()

        session_id = _new_session(client, auth_headers)
        left = _csv_bytes(["MaDon"], [[f"ORD{i:04d}"] for i in range(1, 31)])
        right = _csv_bytes(["OrderCode"], [[f"ORD{i:04d}"] for i in range(1, 31)])
        resp = client.post(
            f"/v1/teams/{session_id}/intake/infer-join",
            files={
                "left": ("l.zip", _zip_one("bi.csv", left), "application/zip"),
                "right": ("r.zip", _zip_one("cqt.csv", right), "application/zip"),
            },
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        cands = resp.json()["data"]["candidates"]
        assert cands and cands[0]["left_col"] == "MaDon" and cands[0]["right_col"] == "OrderCode"


class TestDryRunHonestErrors:
    """R-06 honesty: an op that errors returns its PRECISE message (the offending op
    localized), NEVER a silent pass."""

    def test_wrong_join_key_returns_precise_op_error(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        # The user filled a WRONG join_key — a column absent from the real sample.
        _seed_definition(session_id, _join_definition(["RSA"]))
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples(
                {"key": ["k1", "k2"], "amt": [10, 20]},
                {"key": ["k1", "k2"], "qty": [1, 2]},
            )["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # NOT a silent green: the chained dry-run catches the absent key.
        assert data["overall_status"] == "fail"
        joiner = next(a for a in data["per_agent"] if a["agent_id"] == "joiner")
        assert joiner["status"] == "error"
        assert "RSA" in joiner["error"]
        # The PRECISE op error is localized to op_join in the per-op preview.
        join_op = next(o for o in data["preview"]["per_op"] if o["op_id"] == "op_join")
        assert join_op["status"] == "error"
        assert "RSA" in join_op["error"] and "missing" in join_op["error"].lower()
        # The upstream loaders still ran cleanly (the error is localized, not global).
        assert all(
            o["status"] == "ok" for o in data["preview"]["per_op"]
            if o["op_id"] in ("op_load_a", "op_load_b")
        )


def _fetch_then_clean_definition() -> dict:
    """A fetch source (no recording → simulated) → a downstream clean transform. The
    user can STAND IN for the fetched table by uploading a sample named ``bi_data``
    (logic ⟂ fetch): the transform logic runs on the sample with no fetch taught."""
    fetch_spec = {
        "agent_id": "cong_bi", "name": "cong_bi", "archetype": "fetch", "mission": "fetch",
        "inputs": [], "outputs": [{"name": "bi_data", "type": "table"}],
        "operations": [{
            "id": "op_fetch", "kind": "fetch",
            "params": {"source": "recording", "recording_id": "rec_pending_cong_bi"},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"generated_by": "test"}, "version": 1, "code_hash": _BLANK_HASH,
    }
    clean_spec = {
        "agent_id": "cleaner", "name": "cleaner", "archetype": "transform", "mission": "clean",
        "inputs": [{"name": "bi_data", "type": "table", "source": "agent"}],
        "outputs": [{"name": "clean", "type": "table"}],
        "operations": [{
            "id": "op_clean", "kind": "transform", "input_ref": "bi_data",
            "params": {"rules": [{"type": "drop_rows", "predicate": "expr: key == null"}]},
        }],
        "acceptance_criteria": [],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"generated_by": "test"}, "version": 1, "code_hash": _BLANK_HASH,
    }
    return {
        "id": "fetch_clean", "name": "Fetch + clean",
        "steps": [
            {"id": "cong_bi", "type": "ai_generated", "title": "Cổng BI", "inputs": {},
             "config": {"agent_spec": fetch_spec}},
            {"id": "cleaner", "type": "ai_generated", "title": "Làm sạch",
             "inputs": {"bi_data": "${bi_data}"}, "depends_on": ["cong_bi"],
             "config": {"agent_spec": clean_spec}},
        ],
        "inputs": [],
    }


class TestDryRunLogicOrthogonalFetch:
    """R-06 logic ⟂ fetch: the user verifies the transform logic on a cheap sample for
    the FETCHED source BEFORE teaching the expensive browser-download. The fetch op
    honestly shows ``simulated`` (no recording); a sample uploaded under the producer
    output name stands in so the downstream transform runs for real."""

    def test_fetch_simulated_but_downstream_logic_runs_on_standin(
        self, client, auth_headers, flag_on
    ):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _fetch_then_clean_definition())
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            # An upload named after the producer output (bi_data) stands in for the fetch.
            files=[("files", ("bi_data.csv", b"key,v\nk1,1\nk2,2\n", "text/csv"))],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        per_agent = {a["agent_id"]: a for a in data["per_agent"]}
        # The fetch is HONESTLY simulated (no recording), never a false green.
        assert per_agent["cong_bi"]["status"] == "simulated"
        assert per_agent["cong_bi"]["mode"] == "simulated"
        # R-5 (ADDITIVE): a simulated fetch step still carries its org facet — the fetch
        # archetype's category is ``ingest`` (Phòng) — even though it did not execute.
        assert per_agent["cong_bi"]["archetype"] == "fetch"
        assert per_agent["cong_bi"]["category"] == "ingest"
        # But the downstream transform RAN for real on the uploaded stand-in.
        assert per_agent["cleaner"]["status"] == "pass"
        assert per_agent["cleaner"]["mode"] == "executed"
        assert per_agent["cleaner"]["archetype"] == "transform"
        clean_op = next(o for o in data["preview"]["per_op"] if o["op_id"] == "op_clean")
        assert clean_op["status"] == "ok" and clean_op["rows"] == 2
        # Overall is simulated (a real fetch is still required) — not a publish-ready green.
        assert data["overall_status"] == "simulated"

    def test_fetch_op_reports_simulated_in_per_op(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _fetch_then_clean_definition())
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=[("files", ("bi_data.csv", b"key,v\nk1,1\n", "text/csv"))],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        fetch_op = next(
            o for o in resp.json()["data"]["preview"]["per_op"] if o["op_id"] == "op_fetch"
        )
        assert fetch_op["status"] == "simulated"
        assert "Mô phỏng" in (fetch_op.get("detail") or "")


class TestDryRunArchetypeFacet:
    """R-5 (ADDITIVE): the dry-run per-agent/per-op rows surface each step's org facet —
    Tổ = ``archetype``, Phòng = ``category`` — so the preview cards show persona · Tổ ·
    Phòng BEFORE /confirm. The field is purely additive + backward-compatible: a spec
    that carries no archetype simply contributes no chips (keys absent, never null)."""

    def test_facet_helper_returns_archetype_and_category(self):
        from services.api import _intake_dry_run as ddr

        facet = ddr.archetype_and_category({"archetype": "transform"})
        assert facet["archetype"] == "transform"
        assert facet["category"] == "transform"
        # R-7: the EDITABLE display LABELS ride alongside the ids (the renameable wording
        # the org line shows — "Chuẩn hoá dữ liệu" / "Chuẩn hoá", NOT the raw id).
        assert facet["archetype_label"] == "Chuẩn hoá dữ liệu"
        assert facet["category_label"] == "Chuẩn hoá"
        # fetch archetype → ingest category (Phòng); reconcile → assess.
        fetch = ddr.archetype_and_category({"archetype": "fetch"})
        assert fetch["category"] == "ingest" and fetch["category_label"] == "Thu thập"
        assert ddr.archetype_and_category({"archetype": "reconcile"})["category"] == "assess"

    def test_facet_helper_is_backward_compatible(self):
        from services.api import _intake_dry_run as ddr

        # No archetype / non-dict / unknown archetype → never raises, never injects null.
        assert ddr.archetype_and_category({}) == {}
        assert ddr.archetype_and_category(None) == {}
        # An unknown archetype degrades to id-only (no category/labels), never a 500.
        unknown = ddr.archetype_and_category({"archetype": "no_such_archetype"})
        assert unknown == {"archetype": "no_such_archetype"}
        assert "category" not in unknown and "archetype_label" not in unknown

    def test_archetypeless_spec_omits_facet_keys_in_per_agent(self):
        """A definition whose step carries an agent_spec WITHOUT an archetype yields a
        per-agent row with NO archetype/category keys (additive: absent, not null)."""
        from services.api import _intake_dry_run as ddr

        load = _load_spec("load_a", "file_a", "a_out")
        load.pop("archetype", None)  # legacy/archetype-less spec
        definition = {
            "id": "no_arch", "name": "No archetype",
            "steps": [
                {"id": "load_a", "type": "ai_generated", "title": "Tải A",
                 "inputs": {"file_a": "${file_a}"},
                 "config": {"agent_spec": load}},
            ],
            "inputs": [{"name": "file_a", "type": "table"}],
        }
        result = ddr.run_dry_run(
            definition,
            [("file_a.xlsx", _xlsx_from({"key": ["k1"], "amt": [10]}))],
        )
        row = next(a for a in result["per_agent"] if a["agent_id"] == "load_a")
        assert "archetype" not in row and "category" not in row
        # The base verdict is still present + honest (additive change broke nothing).
        assert row["status"] in ("pass", "simulated", "error", "fail")


class TestDryRunBounds:
    """OQ-3: the sample dry-run is BOUNDED (row cap + file count) to protect the API pod."""

    def test_row_cap_truncates_oversized_sample(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        from services.api import _intake_dry_run as ddr

        # An over-cap sample (cap + 50 rows) is truncated to the cap on read, so the
        # per-op preview never reports more than the cap (the pod is protected).
        n = ddr.DRY_RUN_ROW_CAP + 50
        keys = [f"k{i}" for i in range(n)]
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples(
                {"key": keys, "amt": list(range(n))},
                {"key": keys, "qty": list(range(n))},
            )["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True
        join_op = next(o for o in data["preview"]["per_op"] if o["op_id"] == "op_join")
        # The join ran on AT MOST the row cap (truncated), never the full oversized file.
        assert join_op["rows"] <= ddr.DRY_RUN_ROW_CAP

    def test_too_many_files_rejected(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        from services.api import _intake_dry_run as ddr

        one = _xlsx_from({"key": ["k1"]})
        files = [
            (f"f{i}.xlsx", one,
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            for i in range(ddr.DRY_RUN_MAX_TOTAL_FILES + 1)
        ]
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=[("files", f) for f in files],
            headers=auth_headers,
        )
        assert resp.status_code == 413, resp.text
        assert resp.json()["detail"]["error"] == "TOO_MANY_FILES"

    def test_no_sample_rejected(self, client, auth_headers, flag_on):
        # An empty multipart (no files) is a 400 the FE renders.
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=[("files", ("empty.csv", b"", "text/csv"))],
            headers=auth_headers,
        )
        # An empty-bytes file is unreadable → a 400 (SAMPLE_UNREADABLE), never a 500.
        assert resp.status_code == 400, resp.text

    def test_wall_clock_deadline_truncates_preview(
        self, client, auth_headers, flag_on, monkeypatch
    ):
        # OQ-3: a per-op preview that exceeds the wall-clock deadline is truncated +
        # noted (the pod is protected). Force the deadline to 0 so the FIRST agent's
        # check trips the truncation guard before any agent runs.
        from services.api import _intake_dry_run as ddr

        monkeypatch.setattr(ddr, "DRY_RUN_WALL_CLOCK_S", 0.0)
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples(
                {"key": ["k1"], "amt": [10]}, {"key": ["k1"], "qty": [1]}
            )["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        preview = resp.json()["data"]["preview"]
        assert preview["truncated"] is True
        assert preview.get("note")

    def test_zero_budget_truncates_before_first_agent_deterministic(self):
        # TD-0038: the deadline guard is DETERMINISTIC — a 0.0 budget truncates before
        # ANY agent runs regardless of clock granularity. Exercises the injectable
        # ``wall_clock_s`` seam directly (no HTTP, no clock race): with budget 0.0 the
        # ``now >= deadline`` guard trips on the first agent, so no op runs. This pins the
        # ``>`` → ``>=`` fix: on a coarse-clock host two back-to-back ``monotonic()`` reads
        # can be equal, which the old strict ``>`` never tripped (stable false-negative).
        from services.api._intake_dry_run_exec import run_chained_preview

        out = run_chained_preview(
            _join_definition(["key"]), fixtures={}, frames={}, wall_clock_s=0.0,
        )
        assert out["truncated"] is True
        assert out["per_op"] == []
        assert out.get("note")


# ── 11. Golden-fixture keyed-tolerant diff (R-10) ─────────────────────────────


def _golden_part(cols: dict) -> tuple:
    """The optional R-10 ``expected`` multipart part (a single XLSX known-good output),
    in the shape FastAPI's ``expected: UploadFile`` consumes (keyed by the param name)."""
    return ("expected", ("expected.xlsx", _xlsx_from(cols), _XLSX_MIME))


class TestGoldenDiffUnit:
    """R-10 keyed-tolerant diff semantics, tested directly on ``compute_golden_diff`` so
    the buckets + tolerance + key-honesty are deterministic and isolated from HTTP."""

    @staticmethod
    def _df(cols: dict):
        import pandas as pd

        return pd.DataFrame(cols)

    def test_actual_equals_expected_is_100(self):
        from services.api._intake_golden import compute_golden_diff

        actual = self._df({"key": ["k1", "k2"], "amt": [10.0, 20.0]})
        # Row order DIFFERS (k2 first) — the keyed diff must ignore order → still 100%.
        expected = self._df({"key": ["k2", "k1"], "amt": [20.0, 10.0]})
        out = compute_golden_diff(actual, expected, keys=["key"])
        assert out["match_pct"] == 100.0
        assert out["missing"] == [] and out["extra"] == [] and out["value_differs"] == []
        assert out["matched"] == 2 and out["total_expected"] == 2

    def test_off_by_tolerance_amount_still_matches(self):
        from services.api._intake_golden import compute_golden_diff

        # An amount off by 0.005 (< the 0.01 default tolerance) is NOT a discrepancy.
        actual = self._df({"key": ["k1"], "amt": [100.005]})
        expected = self._df({"key": ["k1"], "amt": [100.0]})
        out = compute_golden_diff(actual, expected, keys=["key"])
        assert out["match_pct"] == 100.0
        assert out["value_differs"] == []

    def test_off_beyond_tolerance_is_value_differ(self):
        from services.api._intake_golden import compute_golden_diff

        # An amount off by 5 (>> tolerance) IS a value-differ, surfaced precisely.
        actual = self._df({"key": ["k1"], "amt": [105.0]})
        expected = self._df({"key": ["k1"], "amt": [100.0]})
        out = compute_golden_diff(actual, expected, keys=["key"])
        assert out["match_pct"] == 0.0
        assert len(out["value_differs"]) == 1
        diff = out["value_differs"][0]
        assert diff["key"] == {"key": "k1"} and diff["col"] == "amt"
        assert diff["actual"] == 105.0 and diff["expected"] == 100.0

    def test_missing_extra_and_value_differ_each_surfaced(self):
        from services.api._intake_golden import compute_golden_diff

        # k1 matches; k2 value-differs; k3 is MISSING (expected, not actual); k9 is EXTRA
        # (actual, not expected) — one of each bucket from a single diff.
        actual = self._df({"key": ["k1", "k2", "k9"], "amt": [10.0, 99.0, 7.0]})
        expected = self._df({"key": ["k1", "k2", "k3"], "amt": [10.0, 20.0, 30.0]})
        out = compute_golden_diff(actual, expected, keys=["key"])
        # 1 matched of (3 expected + 1 extra) = 4 → 25%.
        assert out["match_pct"] == 25.0
        # Each bucket row presents the RAW key columns ({key: value}) the FE renders.
        assert out["missing"] == [{"key": "k3"}]
        assert out["extra"] == [{"key": "k9"}]
        assert len(out["value_differs"]) == 1
        assert out["value_differs"][0]["key"] == {"key": "k2"}
        assert out["value_differs"][0]["actual"] == 99.0

    def test_text_and_date_normalized_no_false_mismatch(self):
        from services.api._intake_golden import compute_golden_diff

        # Accent + case + separator differences must NOT surface as discrepancies
        # (alnum_key_vi normalization): "Hà Nội" vs "ha noi", "2026-01-02" vs "2026/01/02".
        actual = self._df({"key": ["k1"], "city": ["Hà Nội"], "d": ["2026-01-02"]})
        expected = self._df({"key": ["k1"], "city": ["ha noi"], "d": ["2026/01/02"]})
        out = compute_golden_diff(actual, expected, keys=["key"])
        assert out["match_pct"] == 100.0
        assert out["value_differs"] == []

    def test_key_value_normalized_no_false_missing(self):
        from services.api._intake_golden import compute_golden_diff

        # The SAME invoice with a cosmetic leading zero / accent in the KEY must match
        # (not a false missing+extra): "1C26MSA05614175" folds to match "1c26msa05614175".
        actual = self._df({"key": ["1C26MSA05614175"], "amt": [1.0]})
        expected = self._df({"key": ["1c26msa05614175"], "amt": [1.0]})
        out = compute_golden_diff(actual, expected, keys=["key"])
        assert out["match_pct"] == 100.0
        assert out["missing"] == [] and out["extra"] == []

    def test_wrong_key_column_reports_key_error_not_silent_100(self):
        from services.api._intake_golden import compute_golden_diff

        # A key column ABSENT from a frame must be an HONEST key_error — never a silent
        # false 100% (the failure mode R-10 exists to kill).
        actual = self._df({"key": ["k1"], "amt": [10.0]})
        expected = self._df({"key": ["k1"], "amt": [10.0]})
        out = compute_golden_diff(actual, expected, keys=["NoSuchKey"])
        assert out["match_pct"] is None
        assert "key_error" in out and "NoSuchKey".lower() in out["key_error"].lower()
        # The buckets are empty (no diff was computed — the oracle is invalid).
        assert out["missing"] == [] and out["value_differs"] == []

    def test_default_key_is_join_key_from_definition(self):
        from services.api._intake_golden import compute_golden_diff

        # With no explicit keys, the default comes from the def's join_key (the merge op).
        actual = self._df({"key": ["k2", "k1"], "amt": [20.0, 10.0]})
        expected = self._df({"key": ["k1", "k2"], "amt": [10.0, 20.0]})
        out = compute_golden_diff(actual, expected, definition=_join_definition(["key"]))
        assert out["keys"] == ["key"]
        assert out["match_pct"] == 100.0

    def test_non_unique_key_surfaces_warning_not_silent_collapse(self):
        from services.api._intake_golden import compute_golden_diff

        # A key that does NOT identify rows uniquely is a WEAK oracle — surfaced as a
        # key_warning (never a silent collapse that fakes a match).
        actual = self._df({"key": ["k1", "k1"], "amt": [10.0, 11.0]})
        expected = self._df({"key": ["k1", "k1"], "amt": [10.0, 11.0]})
        out = compute_golden_diff(actual, expected, keys=["key"])
        assert "key_warning" in out and "khoá" in out["key_warning"].lower()

    def test_extras_beyond_bucket_cap_do_not_inflate_match_pct(self):
        from services.api._intake_golden import GOLDEN_BUCKET_CAP, compute_golden_diff

        # HONEST denom: the match% MUST use the TRUE extra count, not the bucket-capped
        # surfaced list. With 1 matched expected + (CAP*3) extras, the % is 1/(1+CAP*3) —
        # the capped surfaced list (== CAP) must NOT shrink the denominator (a false high %).
        n_extra = GOLDEN_BUCKET_CAP * 3
        actual = self._df({
            "key": ["k0"] + [f"x{i}" for i in range(n_extra)],
            "amt": [1.0] * (n_extra + 1),
        })
        expected = self._df({"key": ["k0"], "amt": [1.0]})
        out = compute_golden_diff(actual, expected, keys=["key"])
        assert len(out["extra"]) == GOLDEN_BUCKET_CAP and out["truncated"] is True
        # The honest %: 1 matched of (1 expected + n_extra true extras) — NOT 1/(1+CAP).
        assert out["match_pct"] == round(100.0 * 1 / (1 + n_extra), 2)


class TestGoldenDiffOverHttp:
    """R-10 end-to-end over the dry-run endpoint: the optional ``expected`` part turns the
    dry-run into an objective golden test (``preview.golden``). The join definition's
    terminal frame has columns ``key, amt, qty`` (2 rows for the 2-sample fixtures)."""

    def test_golden_part_only_with_flag(self, client, auth_headers, flag_off):
        # Flag explicitly OFF (opt-out) → the endpoint (golden part included) 404s.
        session_id = _new_session(client, auth_headers)
        files = _two_samples(
            {"key": ["k1"], "amt": [10]}, {"key": ["k1"], "qty": [1]}
        )["files"] + [_golden_part({"key": ["k1"], "amt": [10], "qty": [1]})]
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run", files=files, headers=auth_headers
        )
        assert resp.status_code == 404, resp.text

    def test_no_golden_part_omits_golden_key(self, client, auth_headers, flag_on):
        # Without an expected upload, the dry-run runs as before (no ``golden`` key) — R-10
        # is an OPTIONAL overlay, never a precondition.
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=_two_samples(
                {"key": ["k1"], "amt": [10]}, {"key": ["k1"], "qty": [1]}
            )["files"],
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        preview = resp.json()["data"]["preview"]
        assert "golden" not in preview
        # The internal raw-frame handle never leaks to the FE/store payload.
        assert "final_frame" not in preview

    def test_matching_expected_reports_100(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        # The expected output EQUALS the join's terminal frame (key/amt/qty), order-shuffled.
        files = _two_samples(
            {"key": ["k1", "k2"], "amt": [10, 20]},
            {"key": ["k1", "k2"], "qty": [1, 2]},
        )["files"] + [_golden_part({"key": ["k2", "k1"], "amt": [20, 10], "qty": [2, 1]})]
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run", files=files, headers=auth_headers
        )
        assert resp.status_code == 200, resp.text
        golden = resp.json()["data"]["preview"]["golden"]
        assert golden["match_pct"] == 100.0
        assert golden["missing"] == [] and golden["extra"] == []
        assert golden["value_differs"] == [] and golden["keys"] == ["key"]

    def test_off_by_tolerance_expected_still_matches(self, client, auth_headers, flag_on):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        # The expected amt is off by 0.005 (< 0.01 default tolerance) → still a match.
        files = _two_samples(
            {"key": ["k1"], "amt": [100.0]}, {"key": ["k1"], "qty": [1]}
        )["files"] + [_golden_part({"key": ["k1"], "amt": [100.005], "qty": [1]})]
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run", files=files, headers=auth_headers
        )
        assert resp.status_code == 200, resp.text
        golden = resp.json()["data"]["preview"]["golden"]
        assert golden["match_pct"] == 100.0
        assert golden["value_differs"] == []

    def test_missing_extra_value_differ_each_surfaced_over_http(
        self, client, auth_headers, flag_on
    ):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        # Actual (join output) has k1, k2 with amt 10, 20. Expected has k1 (match), k2 with
        # a different amt (value-differ), and k3 (MISSING in actual). k2 in actual that is
        # not the expected-k2-amt → value-differ; no extra here, so craft an extra too:
        # add k9 only to actual via the sample.
        files = _two_samples(
            {"key": ["k1", "k2", "k9"], "amt": [10, 20, 7]},
            {"key": ["k1", "k2", "k9"], "qty": [1, 2, 3]},
        )["files"] + [
            _golden_part({"key": ["k1", "k2", "k3"], "amt": [10, 999, 30], "qty": [1, 2, 3]})
        ]
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run", files=files, headers=auth_headers
        )
        assert resp.status_code == 200, resp.text
        golden = resp.json()["data"]["preview"]["golden"]
        # k3 missing, k9 extra, k2 value-differs — one of each bucket.
        assert golden["missing"] == [{"key": "k3"}]
        assert golden["extra"] == [{"key": "k9"}]
        assert any(v["key"] == {"key": "k2"} for v in golden["value_differs"])
        assert golden["match_pct"] < 100.0

    def test_wrong_key_column_reports_honestly_not_silent_100(
        self, client, auth_headers, flag_on
    ):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        # The user picks a key column that is NOT in the frames → an honest key_error,
        # NEVER a silent false 100% (even though the data otherwise matches).
        files = _two_samples(
            {"key": ["k1"], "amt": [10]}, {"key": ["k1"], "qty": [1]}
        )["files"] + [_golden_part({"key": ["k1"], "amt": [10], "qty": [1]})]
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run?",
            files=files, data={"golden_keys": "NoSuchKey"}, headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        golden = resp.json()["data"]["preview"]["golden"]
        assert golden["match_pct"] is None
        assert golden.get("key_error")

    def test_golden_keys_and_tolerance_form_fields_honored(
        self, client, auth_headers, flag_on
    ):
        session_id = _new_session(client, auth_headers)
        _seed_definition(session_id, _join_definition(["key"]))
        # An amt off by 4 normally fails, but a widened tolerance (5) + explicit key make
        # it a match — proving both form fields thread through to the diff.
        files = _two_samples(
            {"key": ["k1"], "amt": [100]}, {"key": ["k1"], "qty": [1]}
        )["files"] + [_golden_part({"key": ["k1"], "amt": [104], "qty": [1]})]
        resp = client.post(
            f"/v1/teams/{session_id}/intake/dry-run",
            files=files, data={"golden_keys": "key", "golden_tolerance": "5"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        golden = resp.json()["data"]["preview"]["golden"]
        assert golden["tolerance"] == 5.0
        assert golden["match_pct"] == 100.0


# ── 12. R-07 map-or-refuse → notify dev (capability request) ───────────────────


# A doc that the deterministic mock extracts to an ``email`` source → the mapper routes
# it to ``unmapped[]`` (``needs_capability=email-trigger``: no email-trigger connector is
# built), which is exactly the map-or-refuse case that must escalate to the dev team.
_DOC_UNMAPPED = (
    "Nhan bang ke qua email (hop thu ke toan). Doi soat voi file CQT. "
    "Xuat file Excel chenh lech."
)


@pytest.fixture
def proposals_reset():
    """Reset the agent-type proposal review queue (in-memory backend) so each test
    starts with an empty queue + restores it after — the capability request files into
    THIS queue via ``propose_type``."""
    from services.runtime.agent_types.proposals import reset_store

    reset_store()
    yield
    reset_store()


@pytest.fixture
def capture_fptchat(monkeypatch):
    """Force the FPT Chat integration ON for the tenant + a configured escalation group,
    and capture every ``FPTChatClient.send_message`` call. The real HTTP client is never
    constructed: ``FPTChatClient`` is replaced with a fake whose ``send_message`` records
    its args + returns a success response. Returns the capture list (one dict per send)."""
    import services.api._intake_capability_request as cr

    sends: list[dict] = []

    monkeypatch.setattr(
        "services.api.config.fptchat_enabled", lambda **_k: True, raising=False
    )
    # A configured dev/escalation group so the notifier has a recipient.
    from services.api.config import settings as _settings

    monkeypatch.setattr(_settings, "fptchat_escalation_group", "grp_dev", raising=False)

    class _FakeResp:
        success = True

    class _FakeClient:
        def __init__(self, *a, **k):
            pass

        def send_message(self, **kwargs):
            sends.append(kwargs)
            return _FakeResp()

    # Patch the symbol the helper imports (``from services.integrations.fptchat import
    # FPTChatClient``) — patch at the package so the lazy import inside _notify_dev binds it.
    monkeypatch.setattr(
        "services.integrations.fptchat.FPTChatClient", _FakeClient, raising=False
    )
    assert cr  # keep the import referenced (module under test)
    return sends


class TestCapabilityRequestOnUnmapped:
    """R-07: when ``mapped.unmapped[]`` is non-empty (a verb/source the engine cannot build
    today), ``POST /intake`` files a capability request into the review queue + notifies the
    dev team over FPT Chat + surfaces a user-facing tracking ``#REF`` — idempotent per
    session, and FAIL-SAFE (a notify error never breaks the intake response)."""

    def test_unmapped_files_proposal_notifies_and_surfaces_ref(
        self, client, auth_headers, flag_on, proposals_reset, capture_fptchat
    ):
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_UNMAPPED},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # The unmapped seed surfaced an escalation block with a user-facing #REF.
        cap = data["capability_request"]
        assert cap["ref"].startswith("CAP-")
        assert "email-trigger" in cap["capabilities"]
        assert "email-trigger" in cap["filed"]
        # The user-facing copy carries the #REF the FE renders next to the unmapped seed.
        assert "đã gửi yêu cầu cho đội phát triển" in cap["message_vi"]
        assert cap["ref"] in cap["message_vi"]

        # The request was FILED into the existing review queue (propose_type), pending.
        from services.runtime.agent_types.proposals import list_proposals

        pending = list_proposals("pending")
        assert any(p["proposed_id"] == "email-trigger" for p in pending)

        # The dev team was notified over FPT Chat (send_message attempted, to the group).
        assert capture_fptchat, "expected an fptchat send_message attempt"
        assert capture_fptchat[0].get("group_id") == "grp_dev"
        assert "email-trigger" in capture_fptchat[0].get("text", "")
        assert cap["notified"] is True

    def test_notify_failure_does_not_break_intake_response(
        self, client, auth_headers, flag_on, proposals_reset, monkeypatch
    ):
        # FPT Chat is ON + configured, but the client raises on send — the intake response
        # MUST still succeed (fail-safe), with the proposal still filed and the #REF present.
        monkeypatch.setattr(
            "services.api.config.fptchat_enabled", lambda **_k: True, raising=False
        )
        from services.api.config import settings as _settings

        monkeypatch.setattr(_settings, "fptchat_escalation_group", "grp_dev", raising=False)

        class _BoomClient:
            def __init__(self, *a, **k):
                pass

            def send_message(self, **kwargs):
                raise RuntimeError("fptchat down")

        monkeypatch.setattr(
            "services.integrations.fptchat.FPTChatClient", _BoomClient, raising=False
        )
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_UNMAPPED},
            headers=auth_headers,
        )
        # The response is NOT broken by the notify failure.
        assert resp.status_code == 200, resp.text
        cap = resp.json()["data"]["capability_request"]
        assert cap["ref"].startswith("CAP-")
        assert "email-trigger" in cap["filed"]
        # The notify failed → notified is False, but the proposal was still filed.
        assert cap["notified"] is False
        from services.runtime.agent_types.proposals import list_proposals

        assert any(p["proposed_id"] == "email-trigger" for p in list_proposals("pending"))

    def test_idempotent_per_session_no_refile_same_ref(
        self, client, auth_headers, flag_on, proposals_reset, capture_fptchat
    ):
        session_id = _new_session(client, auth_headers)
        r1 = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_UNMAPPED},
            headers=auth_headers,
        )
        assert r1.status_code == 200, r1.text
        cap1 = r1.json()["data"]["capability_request"]
        ref1 = cap1["ref"]
        assert cap1["filed"] == ["email-trigger"]
        sends_after_first = len(capture_fptchat)

        # Re-run the SAME intake on the SAME session: the capability is already filed.
        r2 = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_UNMAPPED},
            headers=auth_headers,
        )
        assert r2.status_code == 200, r2.text
        cap2 = r2.json()["data"]["capability_request"]
        # SAME tracking ref (stable for the FE), and NOTHING re-filed (idempotent).
        assert cap2["ref"] == ref1
        assert cap2["filed"] == []
        # No second notify for an already-filed capability.
        assert len(capture_fptchat) == sends_after_first
        # The review queue still has exactly ONE pending email-trigger (not a duplicate).
        from services.runtime.agent_types.proposals import list_proposals

        email_pending = [
            p for p in list_proposals("pending") if p["proposed_id"] == "email-trigger"
        ]
        assert len(email_pending) == 1

    def test_no_unmapped_no_capability_request(
        self, client, auth_headers, flag_on, proposals_reset, capture_fptchat
    ):
        # The clean đối-soát doc maps fully (no unmapped seed) → NO capability_request block
        # and NO notify attempt.
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC}, headers=auth_headers
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert "capability_request" not in data
        assert capture_fptchat == []

    def test_fptchat_disabled_files_proposal_but_no_notify(
        self, client, auth_headers, flag_on, proposals_reset, monkeypatch
    ):
        # Integration OFF for the tenant: the request is still FILED (the dev queue is the
        # in-repo source of truth), but no FPT Chat send is attempted (gated by the flag).
        monkeypatch.setattr(
            "services.api.config.fptchat_enabled", lambda **_k: False, raising=False
        )

        sends: list = []

        class _Client:
            def __init__(self, *a, **k):
                pass

            def send_message(self, **kwargs):
                sends.append(kwargs)
                return type("R", (), {"success": True})()

        monkeypatch.setattr(
            "services.integrations.fptchat.FPTChatClient", _Client, raising=False
        )
        session_id = _new_session(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{session_id}/intake", json={"doc": _DOC_UNMAPPED},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        cap = resp.json()["data"]["capability_request"]
        assert "email-trigger" in cap["filed"]
        assert cap["notified"] is False
        assert sends == [], "no notify attempt when fptchat is disabled"
        from services.runtime.agent_types.proposals import list_proposals

        assert any(p["proposed_id"] == "email-trigger" for p in list_proposals("pending"))
