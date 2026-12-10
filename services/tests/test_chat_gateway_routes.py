"""``POST /chat``: the HTTP surface — path, auth, bodies, errors, frames.

Boundary check (rules.md §8.5): the Cowork client posts the bodies asserted here
and parses the frames asserted here, so this file is the server side of plan
§2.1 + §2.2. The DB-level guarantees of the confirmation gate live in
``test_chat_confirm_toctou.py`` (real Postgres); here the gate is doubled so the
HTTP MAPPING (404 / 409 / 403 / 422) is what gets tested, including the rule that
nothing is ever started when the gate refuses.

Streams are collected with ``TestClient``, which drives the real
``StreamingResponse``, so a frame that cannot be serialised fails here.
"""
from __future__ import annotations

import json
from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_chat_gateway as routes
from services.api.auth import Principal
from services.api.error_handlers import register_error_handlers
from services.runtime.ai import chat_cards as cards
from services.runtime.ai import chat_confirm, surface_cowork
from services.runtime.intent.plan import JobPlan, plan_hash

TENANT = "fptshop"


def _principal() -> Principal:
    """The REAL ``Principal`` (not a partial double): ``authorize`` calls
    ``has_any``, so a stand-in would test a different authorisation path."""
    return Principal(
        username="finance.lead", email="", name="Lead",
        roles=["finance.operator", "finance.tax_lead"], groups=[],
        kind="human", tenant_id=TENANT)


class _Conn:
    """A connection that raises if anything tries to use it — the doubles in
    this file replace every DB-touching seam, so a query here is a test bug."""

    def cursor(self, *a, **kw):  # pragma: no cover - must never be reached
        raise AssertionError("no DB access expected in this test")


@contextmanager
def _conn_cm():
    yield _Conn()


@pytest.fixture
def client(monkeypatch) -> TestClient:
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(routes.router)
    for route in routes.router.routes:
        for dependency in route.dependant.dependencies:
            # Only the auth/quota dependencies (which yield a Principal) are
            # faked. The HTTPBearer dependency must stay REAL: overriding it with
            # a Principal is how a route that reads the caller's own token
            # silently got one in a test and crashed only at runtime.
            if dependency.call is routes.bearer:
                continue
            app.dependency_overrides[dependency.call] = lambda: _principal()
    monkeypatch.setattr(routes, "_connection", lambda: _conn_cm)
    monkeypatch.setattr(routes, "_today",
                        lambda tenant_id: __import__("datetime").date(2026, 10, 16))
    return TestClient(app)


def _plan(params=None, kind="run_workflow",
          target="workflow:wf_leave_request") -> JobPlan:
    params = {"start_date": "2026-10-20", "days": 1} if params is None else params
    return JobPlan(
        plan_id="plan_1", turn_id="turn_a91c3f", kind=kind, target=target,
        label_source="t0", confidence=0.9, params=params, effects="write",
        delegation_level=3, gate="ask",
        plan_hash=plan_hash(kind, target, params))


def _parts(response) -> list[dict]:
    out = []
    for line in response.text.splitlines():
        if line.startswith("data: "):
            body = line[len("data: "):]
            out.append({"type": "__done__"} if body == "[DONE]"
                       else json.loads(body))
    return out


def _cards(response, kind: str | None = None) -> list[dict]:
    found = [p["data"] for p in _parts(response) if p["type"] == "data-chat_card"]
    return [c for c in found if kind is None or c["card"] == kind]


def _post(client, message, **headers):
    return client.post("/chat", json={"surface": "cowork",
                                      "conversation_id": "conv_8f21ac9b",
                                      "message": message}, headers=headers)


# ── path + auth ──────────────────────────────────────────────────────────────

def test_the_one_documented_path_exists():
    paths = {route.path: sorted(route.methods) for route in routes.router.routes}
    assert paths == {"/chat": ["POST"]}


def test_the_route_does_not_carry_the_api_prefix():
    """The ingress rewrites ``/api(/|$)(.*)`` → ``/$2`` (rules.md §5.6): a
    prefixed decorator registers a path nothing can reach."""
    assert all(not r.path.startswith("/api/") for r in routes.router.routes)


def test_the_route_is_behind_a_permission_gate():
    rendered = [str(sub.call) for route in routes.router.routes
                for sub in route.dependant.dependencies]
    assert any("permission" in text.lower() for text in rendered)


def test_the_permission_keys_are_real_registered_permissions():
    from services.api.permissions import PERMISSIONS

    assert routes._PERMISSION == "intent.route" and routes._PERMISSION in PERMISSIONS
    # R-9 (kb-chat-intent-access Rev 2): the confirm door no longer checks a raw
    # permission; it asks dispatch.may_start_plan (runs.trigger ∧ assignment, or an
    # explicit roster member) and refuses with this reason.
    assert routes.RUN_DENIED_REASON == "runs_trigger_required"


# ── bodies ───────────────────────────────────────────────────────────────────

def test_an_unknown_body_field_is_rejected_not_silently_dropped():
    with pytest.raises(Exception):
        routes.ChatBody(surface="cowork", conversation_id="c", admin=True,
                        message={"kind": "text", "text": "x"})


def test_an_unknown_message_kind_is_rejected():
    with pytest.raises(Exception):
        routes.ChatBody(surface="cowork", conversation_id="c",
                        message={"kind": "voice", "text": "x"})


def test_each_kind_requires_its_own_fields():
    with pytest.raises(Exception):  # chip without of_turn
        routes.ChatBody(surface="cowork", conversation_id="c",
                        message={"kind": "chip", "chip_id": "x"})
    with pytest.raises(Exception):  # confirm with a bad decision
        routes.ChatBody(surface="cowork", conversation_id="c",
                        message={"kind": "confirm", "of_turn": "t",
                                 "plan_hash": "sha256:ab", "decision": "maybe"})


def test_an_unknown_surface_is_a_422_problem_and_touches_nothing(client):
    response = client.post("/chat", json={"surface": "telegram",
                                          "conversation_id": "c",
                                          "message": {"kind": "text", "text": "x"}})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["reason"] == "unknown_surface"


def test_a_chip_that_is_not_an_intent_label_is_refused_before_any_work(client):
    """Ids on this wire ARE labels, so a chip that is not one cannot be mapped
    to work — and the server must not guess which work was meant."""
    response = _post(client, {"kind": "chip", "of_turn": "turn_1",
                              "chip_id": "the leave thing"})
    assert response.status_code == 422
    assert response.json()["reason"] == "unknown_chip"


def test_a_confirm_without_an_idempotency_key_is_refused(client):
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": "sha256:7b9c", "decision": "approve"})
    assert response.status_code == 422
    assert response.json()["reason"] == "idempotency_key_required"


# ── the turn: text / chip / form ─────────────────────────────────────────────

def _stub_turn(monkeypatch, result):
    seen: dict = {}

    def _run_turn(conn, **kw):
        seen.update(kw)
        return result

    monkeypatch.setattr(surface_cowork, "run_turn", _run_turn)
    return seen


def test_an_answered_turn_streams_text_then_citation_then_chips(client, monkeypatch):
    _stub_turn(monkeypatch, surface_cowork.TurnResult(
        "turn_a91c3f", text="Theo Quy chế nghỉ phép 2026, anh chị có 12 ngày phép năm.",
        cards=(cards.citation(doc_id="kb_7f1", title="Quy chế nghỉ phép 2026",
                              section="Điều 4"),
               cards.next_steps([{"id": "workflow:wf_leave_request",
                                  "label": "Xin nghỉ phép", "kind": "chip"}]))))
    response = _post(client, {"kind": "text",
                              "text": "1 năm nghỉ phép bao nhiêu ngày?"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-vercel-ai-ui-message-stream"] == "v1"
    types = [p["type"] for p in _parts(response)]
    assert types[0] == "start" and types[-1] == "__done__"
    assert types[-2] == "finish"
    # thinking card, then the text block, then citation + chips.
    assert types.index("text-start") < types.index("finish")
    deltas = "".join(p["delta"] for p in _parts(response)
                     if p["type"] == "text-delta")
    assert "12 ngày" in deltas
    assert _cards(response, "citation")[0]["doc_id"] == "kb_7f1"
    assert _cards(response, "next_steps")[0]["options"][0]["id"] == \
        "workflow:wf_leave_request"


def test_a_held_turn_emits_no_text_delta_at_all(client, monkeypatch):
    """Plan §2.2 invariant 1 / rules.md §4.6: when the verifier rejects, the
    person gets the held card — never the unproven text. RED if any text part
    appears on a held turn."""
    _stub_turn(monkeypatch, surface_cowork.TurnResult(
        "turn_a91c3f",
        cards=(cards.held("verify_failed",
                          "Em giữ lại câu trả lời vì chưa chứng minh được "
                          "bằng tài liệu."),)))
    response = _post(client, {"kind": "text", "text": "mức phụ cấp là bao nhiêu?"})
    types = [p["type"] for p in _parts(response)]
    assert "text-delta" not in types and "text-start" not in types
    assert _cards(response, "held")[0]["reason"] == "verify_failed"


def test_a_chip_turn_pins_the_label_for_the_gateway(client, monkeypatch):
    seen = _stub_turn(monkeypatch, surface_cowork.TurnResult("turn_2"))
    _post(client, {"kind": "chip", "of_turn": "turn_1",
                   "chip_id": "workflow:wf_leave_request"})
    assert seen["label"] == "workflow:wf_leave_request"
    assert seen["kind"] == "chip"


def test_a_form_turn_passes_the_values_through(client, monkeypatch):
    seen = _stub_turn(monkeypatch, surface_cowork.TurnResult(
        "turn_3", cards=(cards.confirm_from_plan(_plan()),)))
    response = _post(client, {"kind": "form", "of_turn": "turn_2",
                              "form_id": "workflow:wf_leave_request",
                              "values": {"start_date": "2026-10-20", "days": 1}})
    assert seen["values"] == {"start_date": "2026-10-20", "days": 1}
    assert _cards(response, "confirm")[0]["plan_hash"] == _plan().plan_hash


def test_an_oversized_form_is_refused(client):
    response = _post(client, {"kind": "form", "of_turn": "t",
                              "form_id": "workflow:wf_leave_request",
                              "values": {f"f{i}": i for i in range(40)}})
    assert response.status_code == 422
    assert response.json()["reason"] == "too_many_values"


def test_a_mid_stream_failure_ends_with_an_error_part_not_a_torn_stream(
        client, monkeypatch):
    def _boom(conn, **kw):
        raise RuntimeError("retrieval exploded")

    monkeypatch.setattr(surface_cowork, "run_turn", _boom)
    response = _post(client, {"kind": "text", "text": "x"})
    assert response.status_code == 200  # the stream had already opened
    parts = _parts(response)
    assert [p["type"] for p in parts][-3:] == ["error", "finish", "__done__"]
    # User-safe copy only — never the internal exception text.
    assert "exploded" not in parts[-3]["errorText"]


# ── the confirm gate: HTTP mapping ───────────────────────────────────────────

@pytest.fixture(autouse=True)
def _no_replay(monkeypatch):
    """Default: no earlier attempt with this key, and linking a run is a no-op.
    Tests about the replay path (TD-0466) override these."""
    monkeypatch.setattr(chat_confirm, "find_replay", lambda conn, **kw: None)
    monkeypatch.setattr(routes, "remember_run", lambda prepared: None)


def test_a_retry_with_the_same_key_returns_the_first_run_not_a_new_one(
        client, monkeypatch):
    """TD-0466: the key used to be required but ignored — a retry got 409."""
    started: list[str] = []

    async def _start(principal, tenant_id, prepared, *, principal_token=None):
        started.append("x")  # pragma: no cover - must not be reached
        return {}

    class _Store:
        def get_run(self, run_id):
            return {"id": run_id, "status": "awaiting_approval", "error": None}

        def list_steps(self, run_id):
            return []

        def list_approvals(self, **kw):
            return []

    monkeypatch.setattr(chat_confirm, "find_replay",
                        lambda conn, **kw: {**_STORED, "status": "completed",
                                            "run_id": "run_first"}
                        if kw.get("idempotency_key") == "k1" else None)
    monkeypatch.setattr(routes, "start_confirmed_plan", _start)
    monkeypatch.setattr("services.api.routes_runs._get_store", lambda: _Store())
    monkeypatch.setattr("services.runtime.ai.surface_cowork.definition_of",
                        lambda conn, target, tenant_id: {"definition": {}, "worker_id": ""})
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash, "decision": "approve"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 200, response.text
    runs = [p["data"] for p in _parts(response)
            if p.get("type") == "data-chat_card" and p["data"].get("card") == "run_status"]
    assert runs and runs[0]["run_id"] == "run_first"
    assert started == []

def _stub_gate(monkeypatch, *, peek=None, consume=None, started=None):
    monkeypatch.setattr(chat_confirm, "peek_confirmation",
                        lambda conn, **kw: peek)
    if consume is not None:
        def _consume(conn, **kw):
            if isinstance(consume, Exception):
                raise consume
            return consume
        monkeypatch.setattr(chat_confirm, "consume_confirmation", _consume)
    if started is not None:
        async def _start(principal, tenant_id, prepared, *, principal_token=None):
            return dict(started)
        monkeypatch.setattr(routes, "start_confirmed_plan", _start)


_STORED = {"task_id": "htask_1", "kind": "run_workflow",
           "target": "workflow:wf_leave_request", "status": "pending",
           "plan_hash": _plan().plan_hash, "turn_id": "turn_a91c3f",
           "params": {"start_date": "2026-10-20", "days": 1},
           "principal_sub": "finance.lead", "worker_id": None,
           "workflow_id": "wf_leave_request"}


def test_a_confirmation_that_is_not_the_callers_is_a_404(client, monkeypatch):
    _stub_gate(monkeypatch, peek=None)
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash,
                              "decision": "approve"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["reason"] == "confirmation_not_found"


def test_a_mismatched_plan_hash_is_a_409_and_starts_no_run(client, monkeypatch):
    started: list[str] = []

    async def _start(principal, tenant_id, prepared, *, principal_token=None):  # pragma: no cover
        started.append("started")
        return {}

    monkeypatch.setattr(routes, "start_confirmed_plan", _start)
    _stub_gate(monkeypatch, peek=_STORED,
               consume=chat_confirm.ConfirmationError(
                   chat_confirm.REASON_MISMATCH, "Nội dung việc đã thay đổi."))
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": "sha256:deadbeef",
                              "decision": "approve"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 409
    assert response.json()["reason"] == "plan_hash_mismatch"
    assert started == []


@pytest.mark.parametrize("reason,expected_status,expected_reason", [
    (chat_confirm.REASON_CONSUMED, 409, "confirmation_consumed"),
    (chat_confirm.REASON_EXPIRED, 409, "confirmation_expired"),
    (chat_confirm.REASON_NOT_FOUND, 404, "confirmation_not_found"),
])
def test_every_gate_refusal_maps_to_its_documented_status(
        client, monkeypatch, reason, expected_status, expected_reason):
    _stub_gate(monkeypatch, peek=_STORED,
               consume=chat_confirm.ConfirmationError(reason, "Không được."))
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash,
                              "decision": "approve"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == expected_status
    assert response.json()["reason"] == expected_reason


def test_a_confirm_that_starts_a_run_also_needs_runs_trigger(client, monkeypatch):
    """Plan AD-9: without this, chat is a second door that starts runs with
    weaker RBAC than ``POST /runs``. The 403 must also leave the confirmation
    unconsumed — hence the gate is checked BEFORE consumption."""
    consumed: list[str] = []

    def _consume(conn, **kw):  # pragma: no cover - must not be reached
        consumed.append("consumed")
        return _STORED

    monkeypatch.setattr(chat_confirm, "consume_confirmation", _consume)
    monkeypatch.setattr(chat_confirm, "peek_confirmation",
                        lambda conn, **kw: _STORED)
    monkeypatch.setattr(routes, "may_start_plan", lambda *a, **kw: False)
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash,
                              "decision": "approve"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 403
    assert response.json()["reason"] == "runs_trigger_required"
    assert consumed == []


def test_a_plan_kind_chat_cannot_start_is_refused_not_half_started(
        client, monkeypatch):
    """A tool call belongs to T-16; offering to run one from chat would mean
    starting a workflow named after a tool."""
    _stub_gate(monkeypatch, peek={**_STORED, "kind": "action",
                                  "target": "action:fptchat.send"})
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash,
                              "decision": "approve"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 422
    assert response.json()["reason"] == "unsupported_kind"


def test_cancel_consumes_the_confirmation_and_starts_nothing(client, monkeypatch):
    started: list[str] = []
    taken: list[str] = []

    def _consume(conn, **kw):
        taken.append(kw["plan_hash"])
        return _STORED

    async def _start(principal, tenant_id, prepared, *, principal_token=None):  # pragma: no cover
        started.append("x")
        return {}

    monkeypatch.setattr(chat_confirm, "peek_confirmation",
                        lambda conn, **kw: _STORED)
    monkeypatch.setattr(chat_confirm, "consume_confirmation", _consume)
    monkeypatch.setattr(routes, "start_confirmed_plan", _start)
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash,
                              "decision": "cancel"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 200
    assert started == [] and taken == [_plan().plan_hash]
    deltas = "".join(p["delta"] for p in _parts(response)
                     if p["type"] == "text-delta")
    assert "bỏ qua" in deltas


def test_a_cancel_with_a_stale_plan_hash_is_a_409_not_a_500(client, monkeypatch):
    """A cancel refusal reports like an approve refusal — never an unmapped 500.

    ``cancel`` used to call ``consume_confirmation`` OUTSIDE the try block, so a
    stale, replayed or forged ``plan_hash`` on "Thôi" raised
    ``ConfirmationError`` with no handler registered for it: it reached
    ``unexpected_exception_handler`` and became a 500, where plan §2.1 says the
    whole confirm door answers 409/404. Red if the shared mapping is reverted.
    """
    started: list[str] = []

    async def _start(principal, tenant_id, prepared, *, principal_token=None):  # pragma: no cover
        started.append("started")
        return {}

    monkeypatch.setattr(routes, "start_confirmed_plan", _start)
    _stub_gate(monkeypatch, peek=_STORED,
               consume=chat_confirm.ConfirmationError(
                   chat_confirm.REASON_CONSUMED, "Việc này đã được xác nhận."))
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash,
                              "decision": "cancel"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["reason"] == "confirmation_consumed"
    assert started == []


def test_a_cancel_does_not_require_the_run_trigger_permission(client, monkeypatch):
    """Declining work is not starting work.

    The permission gate ran before the decision was read, so a caller who may
    not trigger runs was answered 403 for pressing "Thôi" — and the confirmation
    stayed pending until its TTL. Cancel now settles first.
    """
    taken: list[str] = []

    def _consume(conn, **kw):
        taken.append(kw["plan_hash"])
        return _STORED

    monkeypatch.setattr(chat_confirm, "peek_confirmation",
                        lambda conn, **kw: _STORED)
    monkeypatch.setattr(chat_confirm, "consume_confirmation", _consume)
    # The route imports ``authorize`` lazily from the evaluator module, so this is
    # the binding it will actually call.
    import services.api.authz_evaluator as authz

    monkeypatch.setattr(
        authz, "authorize",
        lambda principal, key: type("D", (), {"allow": key != "runs.trigger"})())
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash,
                              "decision": "cancel"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 200
    assert taken == [_plan().plan_hash]


def test_an_approved_confirm_relays_run_status_then_the_authored_chips(
        client, monkeypatch):
    class _Store:
        def get_run(self, run_id):
            return {"run_id": run_id, "status": "succeeded", "error": None}

        def list_steps(self, run_id):
            return [{"step_id": "create_ticket", "status": "succeeded"}]

        def list_approvals(self, status=None, tenant_id=None):
            return []

    monkeypatch.setattr(chat_confirm, "peek_confirmation",
                        lambda conn, **kw: _STORED)
    monkeypatch.setattr(chat_confirm, "consume_confirmation",
                        lambda conn, **kw: _STORED)
    monkeypatch.setattr(chat_confirm, "rebuild_plan",
                        lambda stored, turn_id: _plan())
    monkeypatch.setattr(
        "services.runtime.ai.surface_cowork.definition_of",
        lambda conn, label, tenant_id: {
            "workflow_id": "wf_leave_request", "name": "Xin nghỉ phép",
            "worker_id": "an_phep",
            "definition": {"steps": [{"id": "create_ticket"}],
                           "next_steps": [{"target": "workflow:wf_leave_request",
                                           "label": "Xin nghỉ phép"}]}})

    async def _start(principal, tenant_id, prepared, *, principal_token=None):
        return {"run_id": "run_7", "store": _Store(), "tenant_id": tenant_id}

    monkeypatch.setattr(routes, "start_confirmed_plan", _start)
    response = _post(client, {"kind": "confirm", "of_turn": "turn_a91c3f",
                              "plan_hash": _plan().plan_hash,
                              "decision": "approve"},
                     **{"Idempotency-Key": "k1"})
    assert response.status_code == 200
    status_cards = _cards(response, "run_status")
    assert status_cards and status_cards[-1]["phase"] == "succeeded"
    assert status_cards[-1]["run_id"] == "run_7"
    assert _cards(response, "next_steps")[0]["options"][0]["id"] == \
        "workflow:wf_leave_request"
