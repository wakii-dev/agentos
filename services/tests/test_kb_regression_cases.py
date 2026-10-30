"""T-3 (spec ``kb-learning-loop`` R-3) — real unanswered questions as tenant regression cases.

Each test is red when its piece is reverted:

* **migration** twice, 3 tables + CHECKs + RLS + the one-nightly-per-day index;
* **mark → case** from a backlog row the admin can see: REDACTED question only (OQ-2,
  re-redacted), group/category snapshot, one active case per row, retire = soft delete;
  ``kb.admin`` only (OQ-1), tenant-scoped;
* **replay** through the golden runner's transport (``httpx.MockTransport`` double, the
  repo's SSE double for ``/kb/chat``): deterministic pass/fail/error, pass rate by group,
  delta vs the previous run (red → green recorded), cap (OQ-3) and kill switch honoured;
* **identity**: ``/kb/chat`` admits the tenant's runtime service token ONLY with the
  replay scope, as the reserved ``kb-replay:<tenant>`` actor, and a replay turn is never
  filed in the unanswered backlog.
"""
from __future__ import annotations

import json
import time
from contextlib import asynccontextmanager
from datetime import date

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from services.runtime import kb_settings_store as kbs
from services.runtime.knowledge import kb_regression_replay as replay
from services.runtime.knowledge import kb_regression_store as store
from services.runtime.knowledge.kb_regression_identity import REPLAY_SCOPE, replay_actor
from services.tests import test_kb_answer_cascade as cascade
from services.tests.test_kb_answer_cascade import (  # noqa: F401 - autouse fixtures
    ForbiddenLLM, _conversation, _no_ambient_mock, _no_rewrite, _scope, _turn,
)

TENANT, ADMIN, READER, OTHER_ADMIN = "fptshop", "finance.lead", "finance.approver", \
    "builder.longchau"
PHONE = "0912345678"


@pytest.fixture
def client():
    from services.api.app import app

    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clean_settings():
    from services.runtime.sot_cache import invalidate

    invalidate("tenant_config")
    yield
    invalidate("tenant_config")


def _hdr(user: str) -> dict:
    from services.api.auth import make_dev_token

    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def _service_token(tenant: str = TENANT, *, scope: str | None = REPLAY_SCOPE) -> str:
    from services.api.config import JWT_DEV_SECRET, KEYCLOAK_AUDIENCE

    now = int(time.time())
    claims = {"iss": "agentos-dev", "aud": KEYCLOAK_AUDIENCE,
              "sub": f"sa-{tenant}", "azp": f"agentos-runtime-{tenant}",
              "preferred_username": f"service-account-agentos-runtime-{tenant}",
              "chain": tenant, "iat": now, "exp": now + 600}
    if scope:
        claims["scope"] = f"profile email {scope}"
    return jwt.encode(claims, JWT_DEV_SECRET, algorithm="HS256")


def _db():
    from services.api._kb_db import kb_connection

    return kb_connection()


def _seed_row(question: str = "câu hỏi nghỉ phép", *, group: str | None = "content_gap",
              tenant: str = TENANT) -> int:
    with _db() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO kb_unanswered (tenant_id, question_redacted, reason, "
                        "stopped_at_tier, diagnosis_group) VALUES (%s, %s, 'composer_no_answer', "
                        "'T2', %s) RETURNING id", (tenant, question, group))
            row_id = int(cur.fetchone()["id"])
        conn.commit()
    return row_id


def _document(tenant: str = TENANT) -> int:
    with _db() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, 'regr') "
                        "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                        "RETURNING id", (tenant,))
            cid = cur.fetchone()["id"]
            cur.execute("INSERT INTO kb_document (collection_id, content, status, version) "
                        "VALUES (%s, 'x', 'ready', 1) RETURNING id", (cid,))
            doc = int(cur.fetchone()["id"])
        conn.commit()
    return doc


def _switch(state: str, tenant: str = TENANT) -> None:
    from services.runtime.knowledge.kb_chat_switch import seed_tenant

    with _db() as conn:
        seed_tenant(conn, tenant)
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_chat_switch SET state = %s, reason = %s WHERE tenant_id = %s",
                        (state, "regression test" if state != "on" else None, tenant))
        conn.commit()


def _case(kind: str, *, doc: int | None = None, group: str = "content_gap",
          question: str = "câu hỏi") -> dict:
    row_id = _seed_row(question, group=group)
    with _db() as conn:
        case = store.mark_case(conn, TENANT, {"id": row_id, "question_redacted": question,
                                              "diagnosis_group": group, "category_id": None},
                               expected_kind=kind, expected_document_id=doc, actor=ADMIN)
        conn.commit()
    return case


# ── migration ────────────────────────────────────────────────────────────────


def test_migration_is_idempotent_and_complete(pg_conn):
    from services.runtime.migrations import kb_regression as mig

    mig.apply_postgres(pg_conn)
    mig.apply_postgres(pg_conn)
    for ddl in mig._ddl():  # the DDL itself re-runs, not only the probe
        with pg_conn.cursor() as cur:
            cur.execute(ddl)
    pg_conn.commit()
    assert mig.schema_complete(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(%s)",
                    (list(mig.TABLES),))
        assert {r["relname"]: r["relrowsecurity"] for r in cur.fetchall()} == {
            t: True for t in mig.TABLES}
        cur.execute("SELECT indexdef FROM pg_indexes WHERE indexname = "
                    "'uq_kb_regression_run_nightly'")
        assert "WHERE (trigger = 'nightly'" in cur.fetchone()["indexdef"]


# ── mark → case (API) ────────────────────────────────────────────────────────


def test_mark_stores_the_redacted_question_and_snapshots_the_row(client):
    row_id = _seed_row(f"Gọi {PHONE} để hỏi nghỉ phép năm", group="retrieval_ranking")
    res = client.post("/kb/regression/cases", headers=_hdr(ADMIN),
                      json={"unanswered_id": row_id, "expected_kind": "refuse_correctly"})
    assert res.status_code == 200, res.text
    case = res.json()["case"]
    assert PHONE not in case["question_redacted"] and "nghỉ phép" in case["question_redacted"]
    assert case["source_group"] == "retrieval_ranking" and case["status"] == "active"
    assert case["source_unanswered_id"] == row_id and case["created_by"] == ADMIN
    with _db() as conn, conn.cursor() as cur:
        cur.execute("SELECT question_redacted FROM kb_regression_case WHERE id = %s",
                    (case["id"],))
        assert PHONE not in cur.fetchone()["question_redacted"]  # never stored in clear
    dup = client.post("/kb/regression/cases", headers=_hdr(ADMIN),
                      json={"unanswered_id": row_id, "expected_kind": "ask_back"})
    assert dup.status_code == 409 and dup.json()["detail"]["case_id"] == case["id"]


def test_case_lifecycle_patch_retire_and_remark(client):
    row_id = _seed_row()
    doc = _document()
    case = client.post("/kb/regression/cases", headers=_hdr(ADMIN), json={
        "unanswered_id": row_id, "expected_kind": "answer_from_document",
        "expected_document_id": doc}).json()["case"]
    assert case["expected_document_id"] == doc
    patched = client.patch(f"/kb/regression/cases/{case['id']}", headers=_hdr(ADMIN),
                           json={"expected_kind": "ask_back"})
    assert patched.status_code == 200 and patched.json()["case"]["expected_kind"] == "ask_back"
    page = client.get("/kb/regression/cases", headers=_hdr(ADMIN)).json()
    assert [c["id"] for c in page["cases"]] == [case["id"]] and page["has_more"] is False
    gone = client.delete(f"/kb/regression/cases/{case['id']}", headers=_hdr(ADMIN))
    assert gone.status_code == 200 and gone.json()["case"]["status"] == "retired"
    assert client.get("/kb/regression/cases", headers=_hdr(ADMIN)).json()["cases"] == []
    everything = client.get("/kb/regression/cases?status=all", headers=_hdr(ADMIN)).json()
    assert [c["status"] for c in everything["cases"]] == ["retired"]  # soft delete
    assert client.patch(f"/kb/regression/cases/{case['id']}", headers=_hdr(ADMIN),
                        json={"expected_kind": "ask_back"}).status_code == 404
    again = client.post("/kb/regression/cases", headers=_hdr(ADMIN),
                        json={"unanswered_id": row_id, "expected_kind": "ask_back"})
    assert again.status_code == 200  # a retired case no longer blocks the row


@pytest.mark.parametrize("body", [
    {"expected_kind": "answer_from_document", "expected_document_id": "OTHER"},
    {"expected_kind": "ask_back", "expected_document_id": "OWN"},
    {"expected_kind": "guess"},
])
def test_expectation_is_validated(client, body):
    row_id = _seed_row()
    ids = {"OTHER": _document("long_chau"), "OWN": _document()}
    payload = {"unanswered_id": row_id, **body}
    if "expected_document_id" in payload:
        payload["expected_document_id"] = ids[payload["expected_document_id"]]
    assert client.post("/kb/regression/cases", headers=_hdr(ADMIN),
                       json=payload).status_code == 422


def test_routes_are_kb_admin_only_and_tenant_scoped(client):
    row_id = _seed_row()
    case = _case("ask_back")
    paths = [("get", "/kb/regression/cases"), ("get", f"/kb/regression/cases/{case['id']}"),
             ("get", "/kb/regression/runs"), ("post", "/kb/regression/runs")]
    for method, path in paths:
        assert getattr(client, method)(path).status_code == 401
        assert getattr(client, method)(path, headers=_hdr(READER)).status_code == 403
    assert client.post("/kb/regression/cases", headers=_hdr(READER), json={
        "unanswered_id": row_id, "expected_kind": "ask_back"}).status_code == 403
    assert client.post("/kb/regression/cases", headers=_hdr(OTHER_ADMIN), json={
        "unanswered_id": row_id, "expected_kind": "ask_back"}).status_code == 404
    assert client.get(f"/kb/regression/cases/{case['id']}",
                      headers=_hdr(OTHER_ADMIN)).status_code == 404
    assert client.get("/kb/regression/cases", headers=_hdr(OTHER_ADMIN)).json()["cases"] == []


# ── deterministic verdict ────────────────────────────────────────────────────


def _done(verdict: str, *docs: int) -> dict:
    return {"done": {"verdict": verdict, "tier": "T2",
                     "citations": [{"document_id": d, "chunk_id": 1} for d in docs]},
            "error": None}


@pytest.mark.parametrize("kind,doc,observed,outcome,reason", [
    ("answer_from_document", 7, _done("answered", 7), "pass", "answered"),
    ("answer_from_document", 7, _done("answered", 8), "fail",
     "answered_without_expected_document"),
    ("answer_from_document", None, _done("answered", 8), "pass", "answered"),
    ("answer_from_document", 7, _done("abstained"), "fail", "expected_answer_got_abstained"),
    ("ask_back", None, _done("needs_clarify"), "pass", "asked_back"),
    ("ask_back", None, _done("needs_scope"), "pass", "asked_back"),
    ("ask_back", None, _done("answered", 1), "fail", "expected_ask_back_got_answered"),
    ("refuse_correctly", None, _done("abstained"), "pass", "refused"),
    ("refuse_correctly", None, _done("verify_failed"), "fail",
     "expected_refusal_got_verify_failed"),
    ("refuse_correctly", None, _done("infra_error"), "error", "infra_error"),
    ("ask_back", None, {"done": None, "error": {"status": 500}}, "error", "transport_500"),
])
def test_evaluate_is_deterministic(kind, doc, observed, outcome, reason):
    result = replay.evaluate({"expected_kind": kind, "expected_document_id": doc}, observed)
    assert (result["outcome"], result["reason"]) == (outcome, reason)


# ── replay through the golden transport double ───────────────────────────────


def _sse(done: dict) -> httpx.Response:
    body = f"event: done\ndata: {json.dumps(done)}\n\n"
    return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})


def _session(answers: dict[str, httpx.Response], seen: list[httpx.Request]):
    """An :data:`AskSession` on the REAL ``ServiceChatClient`` over a MockTransport."""
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answers[json.loads(request.content)["message"]]

    @asynccontextmanager
    async def session():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            chat = replay.service_client(http, TENANT, base_url="http://api.test",
                                         min_interval_s=0)

            async def token(_username: str) -> str:
                return "svc-token"

            chat.token = token

            async def ask(question: str) -> dict:
                return await replay._ask_once(chat, TENANT, question)

            yield ask
    return session


def _manual_run(cap: int = 300) -> int:
    with _db() as conn:
        run_id = store.create_run(conn, TENANT, trigger="manual", day=None, cap=cap,
                                  actor=ADMIN)
        conn.commit()
    return run_id


def test_replay_scores_each_case_by_group_and_records_the_delta(client):
    _switch("on")
    doc = _document()
    good = _case("answer_from_document", doc=doc, group="retrieval_ranking", question="q-good")
    flaky = _case("answer_from_document", doc=doc, group="retrieval_ranking", question="q-red")
    broken = _case("ask_back", group="vague", question="q-err")
    seen: list[httpx.Request] = []
    answers = {"q-good": _sse({"verdict": "answered", "citations": [{"document_id": doc}]}),
               "q-red": _sse({"verdict": "abstained", "citations": []}),
               "q-err": httpx.Response(500, text="boom")}
    first = _manual_run()
    with _db() as conn:
        out = replay.execute_run(conn, TENANT, first, _session(answers, seen))
    assert (out["status"], out["passed"], out["failed"], out["errored"]) == (
        "completed", 1, 1, 1)
    request = seen[0]
    assert request.url.path == "/kb/chat"
    assert request.headers["authorization"] == "Bearer svc-token"
    assert "conversation_id" not in json.loads(request.content)  # every case stands alone
    with _db() as conn:
        report = store.run_report(conn, TENANT, first)
    assert report["groups"]["retrieval_ranking"] == {"total": 2, "passed": 1, "pass_rate": 0.5}
    assert report["groups"]["vague"]["pass_rate"] == 0.0 and report["delta"] is None
    by_case = {r["case_id"]: r for r in report["results"]}
    assert by_case[flaky["id"]]["reason"] == "expected_answer_got_abstained"
    assert by_case[broken["id"]]["outcome"] == "error"
    assert by_case[good["id"]]["cited_document_ids"] == [doc]

    answers["q-red"] = _sse({"verdict": "answered", "citations": [{"document_id": doc}]})
    second = _manual_run()
    with _db() as conn:
        replay.execute_run(conn, TENANT, second, _session(answers, seen))
        report = store.run_report(conn, TENANT, second)
        again = replay.execute_run(conn, TENANT, second, _session(answers, seen))
    assert report["previous_run_id"] == first
    assert report["delta"]["turned_green"] == [flaky["id"]]  # the fix is recorded
    assert report["delta"]["turned_red"] == []
    assert report["delta"]["groups"]["retrieval_ranking"]["pass_rate"] == 0.5
    assert again["skipped"] == "run_not_queued"  # a run executes once
    listed = client.get("/kb/regression/runs", headers=_hdr(ADMIN)).json()["runs"]
    assert [r["id"] for r in listed] == [second, first]
    api = client.get(f"/kb/regression/runs/{second}", headers=_hdr(ADMIN)).json()
    assert api["delta"]["turned_green"] == [flaky["id"]]


def test_nightly_cap_is_honoured_and_rotates(client):
    from services.api.app import get_store

    _switch("on")
    cases = [_case("refuse_correctly", question=f"q{i}") for i in range(3)]
    answers = {f"q{i}": _sse({"verdict": "abstained"}) for i in range(3)}
    kbs.set_setting(get_store(), replay.CAP_SETTING, 2)
    from services.runtime.sot_cache import invalidate
    invalidate("tenant_config")
    seen: list[httpx.Request] = []
    with _db() as conn:
        out = replay.replay(conn, TENANT, date(2026, 10, 29), session=_session(answers, seen))
        again = replay.replay(conn, TENANT, date(2026, 10, 29), session=_session(answers, seen))
        nxt = replay.replay(conn, TENANT, date(2026, 10, 30), session=_session(answers, seen))
    assert out["cases"] == 2 and nxt["cases"] == 2 and len(seen) == 4  # cap 2 per night
    assert again["skipped"] == "already_ran"  # one nightly run per tenant and day
    first_night = {json.loads(r.content)["message"] for r in seen[:2]}
    left_over = {f"q{i}" for i in range(len(cases))} - first_night
    assert json.loads(seen[2].content)["message"] in left_over  # rotation, not starvation


def test_cap_setting_is_the_portal_knob_with_the_oq3_ceiling():
    from services.runtime.admin_settings import SettingValueError, coerce_setting

    defn = kbs.get_setting_def(replay.CAP_SETTING)
    assert defn is not None and not defn.read_only and defn.group == "answer"
    assert defn.seed_resolver() == replay.CAP_DEFAULT == kbs.REGRESSION_MAX_CASES_DEFAULT
    assert defn.maximum == replay.CAP_MAX == 300
    with pytest.raises(SettingValueError):
        coerce_setting(defn, 301)


def test_zero_cap_pauses_the_nightly_replay(monkeypatch):
    from services.api.app import get_store
    from services.runtime.sot_cache import invalidate

    # Read through the SAME store the write uses: a store bound by an earlier test in this
    # xdist worker (``worker_activities`` binds one) would otherwise hide the write (TD-2304).
    monkeypatch.setattr(kbs, "_bound_store", None)
    _case("ask_back")
    kbs.set_setting(get_store(), replay.CAP_SETTING, 0)
    invalidate("tenant_config")
    with _db() as conn:
        out = replay.replay(conn, TENANT, date(2026, 10, 29),
                            session=_session({}, []))
    assert out["skipped"] == "disabled"


def test_kill_switch_stops_the_run():
    _case("ask_back", question="q1")
    _switch("off")
    seen: list[httpx.Request] = []
    run_id = _manual_run()
    with _db() as conn:
        out = replay.execute_run(conn, TENANT, run_id, _session({}, seen))
    assert (out["status"], out["stop_reason"], seen) == ("stopped", "kill_switch", [])

    _switch("on")
    run_id = _manual_run()
    with _db() as conn:
        out = replay.execute_run(conn, TENANT, run_id,
                                 _session({"q1": _sse({"verdict": "paused"})}, seen))
        report = store.run_report(conn, TENANT, run_id)
    assert (out["status"], out["stop_reason"]) == ("stopped", "kill_switch")
    assert report["results"] == []  # a paused chatbot is not a wall of failures


def test_a_replay_identity_that_cannot_mint_fails_the_run_loudly(monkeypatch):
    from services.runtime import keycloak_client

    class _NoSecret:
        def get_token(self):
            raise RuntimeError("no secret for runtime client agentos-runtime-fptshop")

    monkeypatch.setattr(keycloak_client, "get_runtime_keycloak_client",
                        lambda chain, scope=None: _NoSecret())
    _switch("on")
    _case("ask_back")
    run_id = _manual_run()
    with _db() as conn, pytest.raises(replay.ReplayIdentityUnavailable):
        replay.execute_run(conn, TENANT, run_id, replay.service_session(TENANT))
    with _db() as conn:
        run = store.get_run(conn, TENANT, run_id)
    assert (run["status"], run["stop_reason"]) == ("failed", "ReplayIdentityUnavailable")


def test_run_now_queues_one_step_for_one_tenant(client, monkeypatch):
    from services.api import routes_kb_regression as routes
    from services.runtime.kb_lifecycle_daily_workflow import (
        KB_LIFECYCLE_WORKFLOW, REGRESSION_REPLAY_ACTIVITY,
    )

    started: list[tuple] = []

    class _Client:
        async def start_workflow(self, name, payload, *, id, task_queue):  # noqa: A002
            started.append((name, payload, id))

    async def fake_client():
        return _Client()

    monkeypatch.setattr(routes, "_get_temporal_client", fake_client)
    res = client.post("/kb/regression/runs", headers=_hdr(ADMIN))
    assert res.status_code == 200, res.text
    run = res.json()["run"]
    assert run["status"] == "queued" and run["trigger"] == "manual"
    assert started == [(KB_LIFECYCLE_WORKFLOW, {
        "tenants": [TENANT], "steps": [REGRESSION_REPLAY_ACTIVITY],
        "regression_run_id": run["id"]}, f"kb-regression-replay-{TENANT}-{run['id']}")]
    assert client.post("/kb/regression/runs", headers=_hdr(ADMIN)).status_code == 409

    async def no_client():
        return None

    with _db() as conn:
        store.finish_run(conn, TENANT, run["id"], status="completed")
        conn.commit()
    monkeypatch.setattr(routes, "_get_temporal_client", no_client)
    down = client.post("/kb/regression/runs", headers=_hdr(ADMIN))
    assert down.status_code == 503
    with _db() as conn:
        failed = store.get_run(conn, TENANT, down.json()["run_id"])
    assert (failed["status"], failed["stop_reason"]) == ("failed", "dispatch_failed")


def test_replay_step_is_wired_into_the_daily_job():
    from services.runtime.activities import kb_lifecycle
    from services.runtime.kb_lifecycle_daily_workflow import (
        REGRESSION_REPLAY_ACTIVITY, STEP_ACTIVITIES, STEP_TIMEOUTS,
    )

    assert STEP_ACTIVITIES[-1] == REGRESSION_REPLAY_ACTIVITY
    names = {a.__temporal_activity_definition.name for a in kb_lifecycle.KB_LIFECYCLE_ACTIVITIES}
    assert REGRESSION_REPLAY_ACTIVITY in names
    assert STEP_TIMEOUTS[REGRESSION_REPLAY_ACTIVITY].total_seconds() > replay.TIME_BUDGET_S


# ── identity: the replay door on /kb/chat ────────────────────────────────────


def test_kb_chat_admits_only_the_scoped_service_identity(client, monkeypatch):
    from services.api import routes_kb_chat

    seen: list = []

    def fake_prepare(conn, p, tenant_id, body, turn_id, token=None):
        seen.append((p.username, tuple(p.roles), tenant_id))
        return iter([{"event": "done", "data": {"verdict": "abstained", "turn_id": turn_id}}])

    monkeypatch.setattr(routes_kb_chat, "_prepare_turn", fake_prepare)
    plain = {"Authorization": f"Bearer {_service_token(scope=None)}"}
    assert client.post("/kb/chat", headers=plain, json={"message": "x"}).status_code == 403
    scoped = {"Authorization": f"Bearer {_service_token()}"}
    res = client.post("/kb/chat", headers=scoped, json={"message": "nghỉ phép"})
    assert res.status_code == 200, res.text
    assert seen == [(replay_actor(TENANT), (), TENANT)]


def test_an_idp_identity_cannot_carry_the_replay_actor():
    from fastapi import HTTPException

    from services.api.auth import principal_from_claims

    with pytest.raises(HTTPException) as exc:
        principal_from_claims({"preferred_username": replay_actor(TENANT), "sub": "x"})
    assert exc.value.status_code == 401


def test_a_replay_turn_is_never_filed_as_unanswered(pg_conn, monkeypatch):
    ForbiddenLLM().install(monkeypatch)
    tenant = cascade.TENANT
    _scope(pg_conn, tenant)

    def count() -> int:
        with pg_conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kb_unanswered WHERE tenant_id = %s",
                        (tenant,))
            return int(cur.fetchone()["n"])

    before = count()
    events = list(cascade.run_kb_turn(
        pg_conn, tenant_id=tenant, user_sub=replay_actor(tenant),
        conversation_id=_conversation(pg_conn, tenant, replay_actor(tenant)),
        question="chính sách nghỉ phép năm"))
    assert any(e["event"] == "done" for e in events)
    assert count() == before  # the platform asking itself is not a documentation gap
    _turn(pg_conn, "chính sách nghỉ phép năm", conversation_id=_conversation(pg_conn))
    assert count() == before + 1  # control: an employee's identical refusal IS filed


# ── review Pass 1 (2026-10-29) ───────────────────────────────────────────────


def _category(slug: str, owner: str) -> int:
    with _db() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
                        "VALUES (%s, %s, %s, %s) RETURNING id", (TENANT, slug, slug, owner))
            cat = int(cur.fetchone()["id"])
        conn.commit()
    return cat


def test_a_run_report_is_department_scoped_like_the_case_list():
    """A department-scoped kb.admin holder (Cấp 1/2) sees only their department's cases
    in a run report too — the questions of another department are not in it."""
    _switch("on")
    hr, fin = _category("regr-hr", "hr"), _category("regr-fin", "fin")
    cases = {}
    for dept, cat in (("hr", hr), ("fin", fin)):
        row_id = _seed_row(f"q-{dept}")
        with _db() as conn:
            cases[dept] = store.mark_case(
                conn, TENANT, {"id": row_id, "question_redacted": f"q-{dept}",
                               "diagnosis_group": "vague", "category_id": cat},
                expected_kind="ask_back", expected_document_id=None, actor=ADMIN)
            conn.commit()
    answers = {f"q-{d}": _sse({"verdict": "needs_clarify", "citations": []})
               for d in ("hr", "fin")}
    run_id = _manual_run()
    with _db() as conn:
        replay.execute_run(conn, TENANT, run_id, _session(answers, []))
        everyone = store.run_report(conn, TENANT, run_id)
        mine = store.run_report(conn, TENANT, run_id, departments=frozenset({"hr"}))
    assert {r["question_redacted"] for r in everyone["results"]} == {"q-hr", "q-fin"}
    assert [r["case_id"] for r in mine["results"]] == [cases["hr"]["id"]]
    assert mine["groups"]["vague"]["total"] == 1


def test_the_replay_door_is_not_reachable_without_a_service_token(client, monkeypatch):
    """A human token that claims the scope is still a human (kb.read gate, own name);
    a scoped service token with no tenant is refused; the scope widens no other door."""
    from services.api import routes_kb_chat
    from services.api._kb_replay_principal import replay_principal
    from services.api.auth import principal_from_claims

    human = principal_from_claims({"preferred_username": ADMIN, "sub": ADMIN,
                                   "scope": f"openid {REPLAY_SCOPE}",
                                   "groups": [f"/chains/{TENANT}"]})
    assert replay_principal(human) is None
    chainless = principal_from_claims({"preferred_username": "svc", "sub": "svc",
                                       "azp": "agentos-runtime", "scope": REPLAY_SCOPE})
    assert chainless.is_service and replay_principal(chainless) is None
    other = principal_from_claims({"preferred_username": "svc", "sub": "svc",
                                   "azp": "agentos-runtime-x", "chain": "x",
                                   "scope": f"{REPLAY_SCOPE}-extra"})
    assert replay_principal(other) is None  # exact scope name, not a prefix

    monkeypatch.setattr(routes_kb_chat, "_prepare_turn", lambda *a, **k: iter([]))
    scoped = {"Authorization": f"Bearer {_service_token()}"}
    assert client.get("/kb/regression/cases", headers=scoped).status_code == 403
    assert client.get("/kb/unanswered", headers=scoped).status_code == 403
