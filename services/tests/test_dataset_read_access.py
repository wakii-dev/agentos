import asyncio
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from services.api._dataset_read_access import (
    assert_raw_dataset_access,
    authorize_stored_workflow_schedule,
    raw_dataset_grant,
    stamp_raw_dataset_grant,
)
from services.runtime.dataset_read_access import (
    RAW_DATASET_GRANT_ISSUER,
    RAW_DATASET_GRANT_VERSION,
    requires_raw_dataset_read, scheduled_actor_has_raw_dataset_access,
)
from services.api.auth import Principal
from services.api.errors import AppException


def _principal(role: str, *, username: str = "user") -> Principal:
    return Principal(username, "", username, [role], [], tenant_id="fptshop")


def _stub_authorize(monkeypatch) -> None:
    def decide(principal, _permission):
        role = next((item for item in principal.roles if item.startswith("finance.")), None)
        return SimpleNamespace(allow=role is not None, matched_role=role)
    monkeypatch.setattr("services.api._dataset_read_access.authorize", decide)


def _grant(*, actor: str = "auditor", role: str = "finance.auditor", tenant: str = "fptshop"):
    return {
        "version": RAW_DATASET_GRANT_VERSION,
        "issuer": RAW_DATASET_GRANT_ISSUER,
        "permission": "datasets.raw_read",
        "actor": actor,
        "role": role,
        "tenant_id": tenant,
    }


@pytest.mark.parametrize("definition", [
    {"steps": [{"activity": "dataset_read"}]},
    {"nodes": [{"type": "activity", "data": {"_activity": "dataset_read"}}]},
    {"nodes": [{"step_type": "dataset_source"}]},
    {"team": {"workers": [{"skill_type": "dataset_source"}]}},
])
def test_detector_handles_supported_workflow_dialects(definition):
    assert requires_raw_dataset_read(definition)


def test_detector_ignores_arbitrary_text_and_unrelated_type_fields():
    assert not requires_raw_dataset_read({
        "mission": "please discuss dataset_read", "schema": {"type": "dataset_source"},
    })


def test_platform_admin_is_denied_but_finance_operator_is_allowed(monkeypatch):
    _stub_authorize(monkeypatch)
    definition = {"steps": [{"activity": "dataset_read"}]}
    with pytest.raises(AppException) as exc:
        assert_raw_dataset_access(_principal("platform.admin"), definition)
    assert exc.value.definition.code == "PERMISSION_DENIED"
    assert exc.value.definition.status == 403
    assert exc.value.location.scope == "dataset"
    assert exc.value.resolution is not None
    assert_raw_dataset_access(_principal("finance.operator"), definition)


def test_persisted_grant_rechecks_current_permission_matrix(monkeypatch):
    _stub_authorize(monkeypatch)
    definition = {"steps": [{"activity": "dataset_read"}]}
    grant = raw_dataset_grant(_principal("finance.auditor", username="auditor"), definition)
    assert grant == _grant()
    monkeypatch.setattr("services.runtime.dataset_read_access._current_identity",
                        lambda _actor: ({"finance.auditor"}, "fptshop"))
    monkeypatch.setattr("services.runtime.rbac_permissions_store.get_roles",
                        lambda _permission: ("finance.auditor",))
    assert scheduled_actor_has_raw_dataset_access(
        grant=grant, tenant_id="fptshop",
    )


def test_scheduled_gate_blocks_when_actor_role_was_revoked(monkeypatch):
    monkeypatch.setattr("services.runtime.dataset_read_access._current_identity",
                        lambda _actor: ({"platform.admin"}, "fptshop"))
    assert not scheduled_actor_has_raw_dataset_access(grant=_grant(), tenant_id="fptshop")


@pytest.mark.parametrize("grant,tenant", [
    (None, "fptshop"),
    ({"actor": "auditor", "role": "finance.auditor", "permission": "other"}, "fptshop"),
    ({"actor": "auditor", "role": "finance.auditor", "permission": "datasets.raw_read"}, None),
    ({"actor": "finance.lead", "role": "finance.operator",
      "permission": "datasets.raw_read"}, "fptshop"),
    ({**_grant(), "tenant_id": "other"}, "fptshop"),
    ({**_grant(), "client_forged": True}, "fptshop"),
])
def test_scheduled_gate_fails_closed_without_matching_provenance(grant, tenant):
    assert not scheduled_actor_has_raw_dataset_access(
        grant=grant, tenant_id=tenant,
    )


def test_scheduled_gate_uses_publisher_grant_not_original_creator(monkeypatch):
    monkeypatch.setattr("services.runtime.dataset_read_access._current_identity",
                        lambda actor: ({"finance.operator"}, "fptshop") if actor == "publisher" else None)
    monkeypatch.setattr("services.runtime.rbac_permissions_store.get_roles",
                        lambda _permission: ("finance.operator",))
    assert scheduled_actor_has_raw_dataset_access(
        grant=_grant(actor="publisher", role="finance.operator"), tenant_id="fptshop")


def test_server_stamp_replaces_forged_actor_and_nested_grants(monkeypatch):
    _stub_authorize(monkeypatch)
    forged = {
        "steps": [{"activity": "dataset_read", "_authorization_grants": {"forged": True}}],
        "_authorization_grants": {"datasets.raw_read": _grant(actor="finance.lead")},
    }
    stamped = stamp_raw_dataset_grant(
        _principal("finance.operator", username="actual-editor"), forged)
    assert stamped["_authorization_grants"] == {
        "datasets.raw_read": _grant(actor="actual-editor", role="finance.operator")}
    assert "_authorization_grants" not in stamped["steps"][0]


def test_definition_mutation_reauthorizes_and_removing_capability_invalidates_grant(monkeypatch):
    _stub_authorize(monkeypatch)
    original = stamp_raw_dataset_grant(
        _principal("finance.auditor", username="publisher"),
        {"steps": [{"activity": "dataset_read"}]},
    )
    mutated = stamp_raw_dataset_grant(
        _principal("finance.operator", username="editor"), original)
    assert mutated["_authorization_grants"]["datasets.raw_read"]["actor"] == "editor"
    cleaned = stamp_raw_dataset_grant(
        _principal("platform.admin"), {**mutated, "steps": [{"activity": "noop"}]})
    assert "_authorization_grants" not in cleaned


class _WorkflowStore:
    def __init__(self, *, status="draft", has_enabled_schedule=False, definition=None,
                 owner_sub="user"):
        self.writes = []
        self.workflow = {
            "id": "wf", "status": status,
            "has_enabled_schedule": has_enabled_schedule,
            "definition_json": definition or {"steps": []},
            # IR-L7: PUT now runs the same ownership check as the other lifecycle
            # verbs (``_workflows_lifecycle_state.load_for_write`` → ``owner_of``,
            # which reads owner_sub and falls back to the legacy created_by), so the
            # stub row has to carry an owner. The default matches ``_principal``'s
            # default username: the subject of these cases is the AUTHORIZATION
            # GRANT stamping, so each one authenticates as the row's owner and a
            # test that uses a different username passes it explicitly.
            "owner_sub": owner_sub,
            "created_by": owner_sub,
        }

    @contextmanager
    def _conn(self):
        yield self

    def _exec(self, _connection, sql, params):
        self.writes.append((sql, params))

    def _fetchone(self, _connection, _sql, _params):
        return self.workflow

    def audit(self, **_event):
        """Schedule edits are audited (review MAP-5); not the subject here."""

    @staticmethod
    def _row(value, json_cols=None):
        result = dict(value)
        if json_cols and "definition_json" in json_cols:
            result["definition"] = result.get("definition_json")
        return result

    @staticmethod
    def _json(value):
        return value


def test_create_and_draft_update_routes_never_persist_client_grants(monkeypatch):
    from services.api import routes_workflows
    _stub_authorize(monkeypatch)
    store = _WorkflowStore(owner_sub="authenticated-user")
    monkeypatch.setattr(routes_workflows, "_get_store", lambda: store)
    forged = {
        "steps": [{"activity": "dataset_read"}],
        "_authorization_grants": {"datasets.raw_read": _grant(actor="forged-admin")},
    }
    principal = _principal("finance.operator", username="authenticated-user")
    asyncio.run(routes_workflows.create_workflow(
        routes_workflows.WorkflowCreateBody(name="Read", definition=forged), principal))
    created_definition = store.writes[-1][1][6]
    assert created_definition["_authorization_grants"]["datasets.raw_read"]["actor"] == "authenticated-user"

    store.writes.clear()
    asyncio.run(routes_workflows.update_workflow(
        "wf", routes_workflows.WorkflowUpdateBody(definition=forged), principal))
    updated_definition = store.writes[-1][1][0]
    assert updated_definition["_authorization_grants"]["datasets.raw_read"]["actor"] == "authenticated-user"


@pytest.mark.parametrize("status,has_schedule", [
    ("published", False),  # enum_values.workflows.status: v2 'active'
    ("draft", True),
])
def test_definition_mutation_is_rejected_for_active_or_scheduled_workflow(
        monkeypatch, status, has_schedule):
    from services.api import routes_workflows
    _stub_authorize(monkeypatch)
    store = _WorkflowStore(status=status, has_enabled_schedule=has_schedule)
    monkeypatch.setattr(routes_workflows, "_get_store", lambda: store)
    with pytest.raises(AppException) as exc:
        asyncio.run(routes_workflows.update_workflow(
            "wf", routes_workflows.WorkflowUpdateBody(
                definition={"steps": [{"activity": "dataset_read"}]}),
            _principal("finance.operator"),
        ))
    assert exc.value.definition.code == "RESOURCE_CONFLICT"
    assert store.writes == []


def test_create_route_rejects_forged_raw_grant_when_principal_is_unauthorized(monkeypatch):
    from services.api import routes_workflows
    _stub_authorize(monkeypatch)
    store = _WorkflowStore()
    monkeypatch.setattr(routes_workflows, "_get_store", lambda: store)
    forged = {
        "steps": [{"activity": "dataset_read"}],
        "_authorization_grants": {"datasets.raw_read": _grant(actor="finance.lead")},
    }
    with pytest.raises(AppException) as exc:
        asyncio.run(routes_workflows.create_workflow(
            routes_workflows.WorkflowCreateBody(name="Read", definition=forged),
            _principal("platform.admin", username="unauthorized"),
        ))
    assert exc.value.definition.code == "PERMISSION_DENIED"
    assert store.writes == []


def test_enabling_schedule_reauthorizes_definition_but_disabled_schedule_does_not(monkeypatch):
    from services.api import routes_workflows_schedule
    store = _WorkflowStore()
    store._fetchone = lambda *_args: None
    monkeypatch.setattr(routes_workflows_schedule, "_get_store", lambda: store)
    monkeypatch.setattr(routes_workflows_schedule, "_assert_owned", lambda *_args: None)
    monkeypatch.setattr(routes_workflows_schedule, "get_require_temporal", lambda: False)
    calls = []
    monkeypatch.setattr(
        routes_workflows_schedule, "authorize_stored_workflow_schedule",
        lambda _store, wf_id, principal: calls.append((wf_id, principal.username)),
    )

    async def no_temporal():
        return None

    monkeypatch.setattr(routes_workflows_schedule, "_get_temporal_client", no_temporal)
    principal = _principal("finance.operator", username="scheduler-editor")
    asyncio.run(routes_workflows_schedule.create_schedule(
        "wf-active", routes_workflows_schedule.ScheduleCreateBody(
            cron_expression="0 8 * * *", enabled=True), principal))
    asyncio.run(routes_workflows_schedule.create_schedule(
        "wf-paused", routes_workflows_schedule.ScheduleCreateBody(
            cron_expression="0 9 * * *", enabled=False), principal))
    assert calls == [("wf-active", "scheduler-editor")]


def test_schedule_authorization_requires_active_status_and_replaces_forged_grant(monkeypatch):
    _stub_authorize(monkeypatch)
    forged = {
        "steps": [{"activity": "dataset_read"}],
        "_authorization_grants": {"datasets.raw_read": _grant(actor="forged-admin")},
    }
    principal = _principal("finance.operator", username="schedule-owner")
    draft = _WorkflowStore(status="draft", definition=forged)
    with pytest.raises(AppException) as exc:
        authorize_stored_workflow_schedule(draft, "wf", principal)
    assert exc.value.definition.code == "SCHEDULE_CONFLICT"
    assert draft.writes == []

    active = _WorkflowStore(status="published", definition=forged)
    stamped = authorize_stored_workflow_schedule(active, "wf", principal)
    assert stamped["_authorization_grants"]["datasets.raw_read"]["actor"] == "schedule-owner"
    assert active.writes[-1][1][0] == stamped
