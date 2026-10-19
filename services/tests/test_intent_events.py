"""S1 allowed labels + S7 audit/learning, on real PostgreSQL.

The learning tests pin the rule B set after the shared-label poisoning incident
(B-P1-30): a confirmed turn becomes an example for the person who confirmed it
and for nobody else. ``owner_sub IS NULL`` (tenant-wide) must never be written
by a request path.
"""
from __future__ import annotations

import pytest

from services.runtime.intent import context as intent_context
from services.runtime.intent import events
from services.runtime.intent.schema_ddl import apply_to

TENANT = "fptshop"
OWNER = "finance.lead"
OTHER = "someone.else"


@pytest.fixture
def intent_db(pg_conn):
    from services.api.config_flags import get_embedding_dim

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


class FakePrincipal:
    username = OWNER
    departments = ("finance", "hr")
    tenant_id = TENANT
    roles = ("finance.operator",)
    groups = ("fin-ops",)
    is_admin = False


def _dim():
    from services.api.config_flags import get_embedding_dim

    return get_embedding_dim()


def _vec(seed=1.0):
    return [seed] + [0.0] * (_dim() - 1)


# ── S1: the allowed label set ────────────────────────────────────────────────

def _add_workflow(conn, wid, *, visibility="tenant", owner=OWNER,
                  status="published", tenant=TENANT, ephemeral=False):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
            " visibility, status, ephemeral) VALUES (%s, %s, %s, '', %s, %s, %s,"
            " %s)",
            (wid, tenant, wid, owner, visibility, status, ephemeral))
    conn.commit()


def test_kb_default_always_exists_so_a_turn_is_never_unroutable(intent_db):
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert "kb:default" in allowed


def test_department_scopes_become_kb_labels(intent_db):
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert {"kb:finance", "kb:hr"} <= set(allowed.labels)


def test_a_published_shared_workflow_is_allowed(intent_db):
    _add_workflow(intent_db, "wf_shared")
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert "workflow:wf_shared" in allowed


def test_another_owners_personal_workflow_is_not_allowed(intent_db):
    """RED when the visibility/owner predicate leaves ``_WORKFLOW_SQL``."""
    _add_workflow(intent_db, "wf_secret", visibility="personal", owner=OTHER)
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert "workflow:wf_secret" not in allowed


def test_my_own_personal_workflow_is_allowed(intent_db):
    _add_workflow(intent_db, "wf_mine", visibility="personal", owner=OWNER)
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert "workflow:wf_mine" in allowed


def test_a_draft_workflow_cannot_be_started_from_chat(intent_db):
    _add_workflow(intent_db, "wf_draft", status="draft")
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert "workflow:wf_draft" not in allowed


def test_an_ephemeral_workflow_is_not_offered_as_a_label(intent_db):
    """A one-off compiled plan must not come back as a routable target."""
    _add_workflow(intent_db, "wf_eph_x", ephemeral=True)
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert "workflow:wf_eph_x" not in allowed


def test_another_tenants_workflow_is_not_allowed(intent_db):
    _add_workflow(intent_db, "wf_lc", tenant="long_chau")
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert "workflow:wf_lc" not in allowed


def test_tools_can_be_excluded_for_a_surface_that_has_none(intent_db):
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT,
                                            include_tools=False)
    assert not any(label.startswith("action:") for label in allowed.labels)


def test_every_label_carries_a_human_title(intent_db):
    _add_workflow(intent_db, "wf_titled")
    allowed = intent_context.allowed_labels(intent_db, FakePrincipal(),
                                            tenant_id=TENANT)
    assert allowed.title_of("workflow:wf_titled")
    assert allowed.title_of("teach") == "Dạy việc cho một nhân viên số"


# ── S7: the audit row ────────────────────────────────────────────────────────

def test_every_decision_writes_an_audit_row(intent_db):
    event_id = events.write_intent_event(
        intent_db, tenant_id=TENANT, principal_sub=OWNER, surface="cowork",
        turn_id="turn_1", text_redacted="đối soát [BANK_1]", decision="route",
        t0_top=[{"label": "workflow:wf_a", "score": 0.93}],
        kind="run_workflow", target="workflow:wf_a", plan_hash="sha256:abc")
    with intent_db.cursor() as cur:
        cur.execute("SELECT * FROM intent_event WHERE id = %s", (event_id,))
        row = cur.fetchone()
    assert row["decision"] == "route"
    assert row["text_redacted"] == "đối soát [BANK_1]"
    assert row["t0_top"][0]["label"] == "workflow:wf_a"
    assert row["confirmed"] is None  # tri-state: no verdict yet


def test_a_blocked_turn_is_audited_too(intent_db):
    """A gate with no record of what it refused is not auditable."""
    events.write_intent_event(
        intent_db, tenant_id=TENANT, principal_sub=OWNER, surface="kb_chat",
        turn_id="turn_b", text_redacted="...", decision="blocked")
    with intent_db.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM intent_event "
                    "WHERE decision = 'blocked'")
        assert cur.fetchone()["n"] == 1


def test_an_unknown_decision_is_rejected_by_the_check_constraint(intent_db):
    import psycopg

    with pytest.raises(psycopg.errors.CheckViolation):
        events.write_intent_event(
            intent_db, tenant_id=TENANT, principal_sub=OWNER, surface="cowork",
            turn_id="turn_x", text_redacted="x", decision="improvised")


# ── S7: learning, owner-scoped ───────────────────────────────────────────────

def test_a_confirmed_turn_is_learned_for_the_confirming_user_only(intent_db):
    """RED when a request path writes a tenant-wide example (B-P1-30)."""
    events.write_intent_event(
        intent_db, tenant_id=TENANT, principal_sub=OWNER, surface="cowork",
        turn_id="turn_c", text_redacted="đối soát mb hôm nay", decision="route",
        kind="run_workflow", target="workflow:wf_mbb")

    result = events.confirm(intent_db, tenant_id=TENANT, turn_id="turn_c",
                            confirmed_by=OWNER, embed=lambda text: _vec())
    assert result["updated"] == 1
    with intent_db.cursor() as cur:
        cur.execute("SELECT label, origin, owner_sub, confirmed_by, source_ref "
                    "FROM intent_example")
        row = cur.fetchone()
    assert row["label"] == "workflow:wf_mbb"
    assert row["origin"] == "confirmed"
    assert row["owner_sub"] == OWNER     # NOT NULL — never tenant-wide
    assert row["confirmed_by"] == OWNER
    assert row["source_ref"] == "turn:turn_c"


def test_a_correction_is_learned_for_the_label_the_user_picked(intent_db):
    events.write_intent_event(
        intent_db, tenant_id=TENANT, principal_sub=OWNER, surface="cowork",
        turn_id="turn_d", text_redacted="kiểm tra vnpay", decision="route",
        kind="run_workflow", target="workflow:wf_mbb")
    result = events.confirm(intent_db, tenant_id=TENANT, turn_id="turn_d",
                            confirmed_by=OWNER,
                            chosen_label="workflow:wf_vnpay",
                            embed=lambda text: _vec())
    assert result["label"] == "workflow:wf_vnpay"
    with intent_db.cursor() as cur:
        cur.execute("SELECT confirmed, confirmed_label FROM intent_event "
                    "WHERE turn_id = 'turn_d'")
        row = cur.fetchone()
        assert row["confirmed"] is False
        assert row["confirmed_label"] == "workflow:wf_vnpay"
        cur.execute("SELECT label FROM intent_example")
        assert cur.fetchone()["label"] == "workflow:wf_vnpay"


def test_learning_can_be_switched_off_without_losing_the_verdict(intent_db):
    events.write_intent_event(
        intent_db, tenant_id=TENANT, principal_sub=OWNER, surface="cowork",
        turn_id="turn_e", text_redacted="x", decision="route",
        kind="kb_answer", target="kb:hr")
    result = events.confirm(intent_db, tenant_id=TENANT, turn_id="turn_e",
                            confirmed_by=OWNER, learn=False,
                            embed=lambda text: _vec())
    assert result["updated"] == 1
    assert result["learned"] is None
    assert events.count_examples(intent_db, tenant_id=TENANT) == 0


def test_confirming_an_unknown_turn_changes_nothing(intent_db):
    result = events.confirm(intent_db, tenant_id=TENANT, turn_id="nope",
                            confirmed_by=OWNER, embed=lambda text: _vec())
    assert result == {"updated": 0, "learned": None}


def test_confirming_another_tenants_turn_changes_nothing(intent_db):
    events.write_intent_event(
        intent_db, tenant_id="long_chau", principal_sub=OWNER, surface="cowork",
        turn_id="turn_f", text_redacted="x", decision="route",
        kind="kb_answer", target="kb:hr")
    result = events.confirm(intent_db, tenant_id=TENANT, turn_id="turn_f",
                            confirmed_by=OWNER, embed=lambda text: _vec())
    assert result["updated"] == 0


def test_the_same_confirmation_twice_is_idempotent(intent_db):
    for turn in ("turn_g1", "turn_g2"):
        events.write_intent_event(
            intent_db, tenant_id=TENANT, principal_sub=OWNER, surface="cowork",
            turn_id=turn, text_redacted="cùng một câu", decision="route",
            kind="kb_answer", target="kb:hr")
        events.confirm(intent_db, tenant_id=TENANT, turn_id=turn,
                       confirmed_by=OWNER, embed=lambda text: _vec())
    assert events.count_examples(intent_db, tenant_id=TENANT) == 1


# ── the DDL itself ───────────────────────────────────────────────────────────

def test_the_ddl_is_idempotent(pg_conn):
    """Applied twice without error — rules.md §5.3 / the migration runs on boot."""
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent import schema_ddl

    schema_ddl.apply_to(pg_conn, get_embedding_dim())
    schema_ddl.apply_to(pg_conn, get_embedding_dim())


def test_a_nonsense_embedding_dimension_fails_loud():
    from services.runtime.intent import schema_ddl

    with pytest.raises(ValueError):
        schema_ddl.statements(0)
