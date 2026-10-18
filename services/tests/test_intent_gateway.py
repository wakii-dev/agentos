"""S0–S7 end to end, plus S6 dispatch: one executor, no second path.

These are the integration tests of the gate itself: a turn goes in, a typed plan
or a question comes out, the audit row exists, and nothing runs without going
through Temporal.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.intent import dispatch as intent_dispatch
from services.runtime.intent import gateway as intent_gateway
from services.runtime.intent import plan as intent_plan
from services.runtime.intent.schema_ddl import apply_to

TENANT = "fptshop"
OWNER = "finance.lead"


@pytest.fixture
def intent_db(pg_conn):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


class FakePrincipal:
    username = OWNER
    departments = ("finance",)
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ("fin-ops",)
    domain = "finance"
    is_admin = False


def _seed(conn, label, text):
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent import events, router

    events.upsert_example(conn, tenant_id=TENANT, label=label, text=text,
                          embedding=router.embed(text)
                          if get_embedding_dim() else None)


def _workflow(conn, wid="wf_mbb_recon", inputs="[]"):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, definition_json) VALUES (%s, %s, %s, '', %s,"
            " 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
            (wid, TENANT, "Đối soát MBBank", OWNER,
             '{"inputs": ' + inputs + "}"))
    conn.commit()


# ── surfaces are a closed set ────────────────────────────────────────────────

def test_an_unregistered_surface_cannot_route_a_turn(intent_db):
    """RED when a new surface can route without being registered (and therefore
    without the guard registry knowing about it)."""
    with pytest.raises(intent_gateway.SurfaceError):
        intent_gateway.gateway_turn(
            intent_db, principal=FakePrincipal(), surface="telegram",
            text="x", tenant_id=TENANT)


def test_the_known_surfaces_are_the_documented_ones():
    assert set(intent_gateway.INTENT_SURFACES) == {
        "kb_chat", "teams_chat", "cowork", "fptchat", "a2a"}


# ── a full turn ──────────────────────────────────────────────────────────────

def test_a_confident_turn_produces_a_typed_plan_and_an_audit_row(intent_db):
    _workflow(intent_db)
    _seed(intent_db, "workflow:wf_mbb_recon", "đối soát mbbank hôm nay")
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="cowork",
        text="đối soát mbbank hôm nay", tenant_id=TENANT)
    assert outcome.outcome == intent_gateway.OUTCOME_PLAN
    assert outcome.plan.kind == "run_workflow"
    assert outcome.plan.target == "workflow:wf_mbb_recon"
    assert outcome.plan.plan_hash.startswith("sha256:")
    assert outcome.gate.gate == "ask"          # a run is a write ⇒ needs a human
    assert outcome.event_id is not None
    with intent_db.cursor() as cur:
        cur.execute("SELECT decision, target FROM intent_event WHERE id = %s",
                    (outcome.event_id,))
        row = cur.fetchone()
    assert (row["decision"], row["target"]) == ("route", "workflow:wf_mbb_recon")


def test_an_empty_corpus_falls_back_to_the_kb_cascade(intent_db):
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="kb_chat",
        text="chế độ nghỉ phép thế nào", tenant_id=TENANT)
    assert outcome.outcome == intent_gateway.OUTCOME_PLAN
    assert outcome.plan.kind == "kb_answer"
    assert outcome.plan.target == "kb:default"
    assert outcome.decision == "fallback"


def test_a_missing_required_input_elicits_instead_of_guessing(intent_db):
    _workflow(intent_db, inputs='[{"name": "ct_file"}]')
    _seed(intent_db, "workflow:wf_mbb_recon", "đối soát mbbank hôm nay")
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="cowork",
        text="đối soát mbbank hôm nay", tenant_id=TENANT)
    assert outcome.outcome == intent_gateway.OUTCOME_CLARIFY
    assert outcome.reason == "missing_params"
    assert outcome.plan.missing == ("ct_file",)
    assert outcome.decision == "missing"


def test_a_supplied_input_completes_the_plan(intent_db):
    _workflow(intent_db, inputs='[{"name": "ct_file"}]')
    _seed(intent_db, "workflow:wf_mbb_recon", "đối soát mbbank hôm nay")
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="cowork",
        text="đối soát mbbank hôm nay", tenant_id=TENANT,
        inputs={"ct_file": "s3://bucket/x.xlsx"})
    assert outcome.outcome == intent_gateway.OUTCOME_PLAN
    assert outcome.plan.params == {"ct_file": "s3://bucket/x.xlsx"}


def test_answering_a_clarify_question_pins_the_label(intent_db):
    _workflow(intent_db)
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="cowork",
        text="cái kia", tenant_id=TENANT,
        chosen_label="workflow:wf_mbb_recon")
    assert outcome.label_source == "pinned"
    assert outcome.plan.target == "workflow:wf_mbb_recon"


def test_a_pinned_label_outside_rbac_is_refused(intent_db):
    """The clarify answer is user input; it gets the same RBAC check."""
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="cowork",
        text="cái kia", tenant_id=TENANT, chosen_label="workflow:wf_secret")
    assert outcome.outcome == intent_gateway.OUTCOME_BLOCKED
    assert outcome.reason == "target_not_allowed"


def test_the_audited_text_is_the_redacted_text(intent_db):
    """A gate's audit trail must not become a PII store."""
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="kb_chat",
        text="email của tôi là nhan.vien@gmail.com, cho hỏi quy định phép",
        tenant_id=TENANT)
    with intent_db.cursor() as cur:
        cur.execute("SELECT text_redacted FROM intent_event WHERE id = %s",
                    (outcome.event_id,))
        stored = cur.fetchone()["text_redacted"]
    assert "nhan.vien@gmail.com" not in stored


def test_audit_can_be_switched_off_for_a_measurement_run(intent_db):
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="cowork", text="xin chào",
        tenant_id=TENANT, audit=False)
    assert outcome.event_id is None
    with intent_db.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM intent_event")
        assert cur.fetchone()["n"] == 0


# ── S6 dispatch: one executor ────────────────────────────────────────────────

class _FakeCursor:
    """Serves the ONE read ``start_run``'s authorisation gate makes (spec
    v3-teach-byot O-3, ``workers/membership.may_run``).

    These tests pin EXECUTOR wiring — "exactly one run, started once, with the plan
    hash and the tenant inside the inputs" — not authorisation, so the row served is
    the LEGACY shape: a workflow with no owning digital worker, which ``may_run``
    allows on ``runs.trigger`` alone (``via='legacy_no_worker'``). The assignment
    rule itself is covered on real PostgreSQL in ``test_tb_perm_intent_door.py``.
    """

    def __init__(self, row: dict):
        self._row = row

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, params=None):
        self.last = (sql, params)

    def fetchall(self):
        return [self._row]

    def fetchone(self):
        return self._row


class FakeStore:
    def __init__(self, workflow_row: dict | None = None):
        self.created: list[dict] = []
        self.statuses: list[tuple] = []
        self.workflow_row = workflow_row or {
            "id": "wf_a", "tenant_id": "fptshop", "worker_id": None,
            "visibility": "personal"}

    def cursor(self):
        """Read access for the authorisation gate (see :class:`_FakeCursor`)."""
        return _FakeCursor(self.workflow_row)

    def create_run(self, **kwargs):
        self.created.append(kwargs)
        return f"run_{len(self.created)}"

    def set_run_status(self, run_id, status, error=None):
        self.statuses.append((run_id, status, error))


class FakeClient:
    def __init__(self, fail=False):
        self.started: list[dict] = []
        self.fail = fail

    async def start_workflow(self, entrypoint, *, args, id, task_queue):
        if self.fail:
            raise RuntimeError("temporal down")
        self.started.append({"entrypoint": entrypoint, "args": args, "id": id,
                             "task_queue": task_queue})


def _plan(label="workflow:wf_a", **kwargs):
    return intent_plan.compile_plan(
        label=label, turn_id="t", label_source="t0", confidence=0.9,
        schema=intent_plan.TargetSchema(), **kwargs)


def test_an_allowed_run_goes_through_temporal_exactly_once():
    store, client = FakeStore(), FakeClient()
    result = asyncio.run(intent_dispatch.dispatch(
        _plan(), principal=FakePrincipal(), gate="allow", store=store,
        client=client))
    assert result.event == "run_started"
    assert len(store.created) == 1
    assert len(client.started) == 1
    started = client.started[0]
    assert started["entrypoint"] == "RunWorkflow"
    assert started["id"] == started["args"][0]   # run id IS the workflow id
    assert started["task_queue"] == intent_dispatch.TASK_QUEUE


def test_the_plan_hash_travels_with_the_run_as_the_idempotency_key():
    store, client = FakeStore(), FakeClient()
    built = _plan()
    asyncio.run(intent_dispatch.dispatch(built, principal=FakePrincipal(),
                                         gate="allow", store=store,
                                         client=client))
    assert store.created[0]["inputs"]["plan_hash"] == built.plan_hash


def test_a_gated_plan_never_starts_anything():
    """RED when ``ask`` can reach the executor."""
    store, client = FakeStore(), FakeClient()
    result = asyncio.run(intent_dispatch.dispatch(
        _plan(), principal=FakePrincipal(), gate="ask", store=store,
        client=client))
    assert result.event == "approval_required"
    assert store.created == []
    assert client.started == []


def test_a_denied_plan_never_starts_anything():
    store, client = FakeStore(), FakeClient()
    result = asyncio.run(intent_dispatch.dispatch(
        _plan(), principal=FakePrincipal(), gate="deny", store=store,
        client=client))
    assert result.event == "refused"
    assert store.created == [] and client.started == []


def test_an_incomplete_plan_never_starts_anything():
    store, client = FakeStore(), FakeClient()
    built = intent_plan.JobPlan(**{**_plan().__dict__, "missing": ("ct_file",)})
    result = asyncio.run(intent_dispatch.dispatch(
        built, principal=FakePrincipal(), gate="allow", store=store,
        client=client))
    assert result.event == "clarify"
    assert client.started == []


def test_a_failed_start_marks_the_run_failed_instead_of_leaving_it_pending():
    store, client = FakeStore(), FakeClient(fail=True)
    with pytest.raises(intent_dispatch.DispatchError):
        asyncio.run(intent_dispatch.dispatch(
            _plan(), principal=FakePrincipal(), gate="allow", store=store,
            client=client))
    assert store.statuses[0][1] == "failed"


def test_dispatch_refuses_to_run_without_a_durable_executor():
    """No in-process fallback: a plan either runs on Temporal or not at all."""
    with pytest.raises(intent_dispatch.DispatchError):
        asyncio.run(intent_dispatch.dispatch(
            _plan(), principal=FakePrincipal(), gate="allow", store=None,
            client=None))


def test_an_unknown_kind_fails_loud():
    built = intent_plan.JobPlan(**{**_plan().__dict__, "kind": "agentic"})
    with pytest.raises(intent_dispatch.DispatchError):
        asyncio.run(intent_dispatch.dispatch(
            built, principal=FakePrincipal(), gate="allow", store=FakeStore(),
            client=FakeClient()))


def test_a_kb_turn_is_handed_to_the_cascade_not_re_implemented():
    result = asyncio.run(intent_dispatch.dispatch(
        _plan("kb:hr"), principal=FakePrincipal(), gate="allow"))
    assert result.event == "kb_answer"
    assert result.payload["target"] == "kb:hr"


def test_teach_and_brain_return_a_frame_and_run_nothing():
    for label in ("teach", "brain"):
        result = asyncio.run(intent_dispatch.dispatch(
            _plan(label), principal=FakePrincipal(), gate="allow"))
        assert result.event == label


def test_an_action_always_previews_even_when_allowed():
    """The tool call itself belongs to the MCP chapter (T-16); dispatching it
    here would be a second execution path."""
    store, client = FakeStore(), FakeClient()
    result = asyncio.run(intent_dispatch.dispatch(
        _plan("action:knowledge.search"), principal=FakePrincipal(),
        gate="allow", store=store, client=client))
    assert result.event == "approval_required"
    assert client.started == []


# ── ad-hoc skill plans compile through the canonical builders ───────────────

def test_an_ad_hoc_skill_plan_becomes_an_ephemeral_workflow(intent_db):
    store, client = FakeStore(), FakeClient()
    result = asyncio.run(intent_dispatch.dispatch(
        _plan("skill:report"), principal=FakePrincipal(), gate="allow",
        conn=intent_db, store=store, client=client))
    assert result.event == "run_started"
    assert result.payload["ephemeral"] is True
    workflow_id = result.payload["workflow_id"]
    with intent_db.cursor() as cur:
        cur.execute("SELECT ephemeral, expires_at, status, definition_json "
                    "FROM workflows WHERE id = %s", (workflow_id,))
        row = cur.fetchone()
    assert row["ephemeral"] is True
    assert row["expires_at"] is not None         # GC'd after the TTL
    assert row["definition_json"]["steps"]       # built by spec_workflow


def test_an_ambiguous_skill_type_refuses_to_pick_an_operation(intent_db):
    """``transform`` has six possible ops; picking one silently would run
    different work than the user asked for."""
    with pytest.raises(intent_dispatch.DispatchError) as exc:
        intent_dispatch.compile_ephemeral(_plan("skill:transform"),
                                          principal=FakePrincipal(),
                                          conn=intent_db)
    assert "op_kind" in str(exc.value)


def test_a_skill_type_that_runs_no_operation_cannot_be_ad_hoc(intent_db):
    with pytest.raises(intent_dispatch.DispatchError):
        intent_dispatch.compile_ephemeral(_plan("skill:approval"),
                                          principal=FakePrincipal(),
                                          conn=intent_db)


# ── S0: a refused turn is audited REDACTED (review Pass 5) ───────────────────

def test_a_guard_blocked_turn_audits_the_redacted_text_not_the_raw_turn(
        intent_db, monkeypatch):
    """RED when the blocked branch audits the raw turn.

    The blocked path used to write ``text[:2000]`` into ``intent_event
    .text_redacted``. A refused turn is precisely the one most likely to carry
    the sensitive string, so that was PII at rest under a column promising the
    opposite (rules §4.5 "guard_event đã REDACT" / §4.6).
    """
    from services.runtime.ai import guard as ai_guard

    class _Blocked:
        action = "block"
        category = "pii"

    monkeypatch.setattr(ai_guard, "check_input", lambda *a, **k: _Blocked())

    raw = "cho em số điện thoại của Nguyễn Văn An là 0912345678"
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="kb_chat", text=raw,
        tenant_id=TENANT)

    assert outcome.outcome == intent_gateway.OUTCOME_BLOCKED
    assert outcome.event_id is not None
    with intent_db.cursor() as cur:
        cur.execute("SELECT text_redacted FROM intent_event WHERE id = %s",
                    (outcome.event_id,))
        stored = cur.fetchone()["text_redacted"]
    assert stored != raw, "blocked turn was audited verbatim"
    assert "0912345678" not in stored
    assert "Nguyễn Văn An" not in stored


def test_an_empty_turn_is_not_mistaken_for_a_guard_block(intent_db):
    """RED when ``blocked`` is inferred from an empty redaction.

    The old sentinel was ``if not redacted``, so an empty turn (which redacts to
    ``""``) was audited as a guard block that never happened.
    """
    outcome = intent_gateway.gateway_turn(
        intent_db, principal=FakePrincipal(), surface="kb_chat", text="",
        tenant_id=TENANT)
    assert outcome.outcome != intent_gateway.OUTCOME_BLOCKED
    assert outcome.decision != "blocked"


def test_the_tenant_travels_inside_the_run_inputs():
    """Found by running Golden 2 on the cluster: the chat dispatch path omitted
    ``inputs["chain"]`` that the canonical ``POST /runs`` always sets, so
    ``store.create_run`` could not stamp ``runs.tenant_id`` and the engine
    threaded ``_tenant_id = None`` into every activity — the first tool call died
    with "no tenant". Remove the injection and this goes RED."""
    store, client = FakeStore(), FakeClient()
    asyncio.run(intent_dispatch.dispatch(
        _plan(), principal=FakePrincipal(), gate="allow", store=store,
        client=client))
    assert store.created[0]["inputs"]["chain"] == TENANT
    # …and the SAME value reaches the workflow args the worker will read.
    assert client.started[0]["args"][2]["chain"] == TENANT


def test_a_principal_without_a_tenant_cannot_start_a_run():
    """Unattributable work is refused, not run with an empty tenant."""
    class NoTenant(FakePrincipal):
        tenant_id = ""

    with pytest.raises(intent_dispatch.DispatchError):
        asyncio.run(intent_dispatch.dispatch(
            _plan(), principal=NoTenant(), gate="allow", store=FakeStore(),
            client=FakeClient()))
