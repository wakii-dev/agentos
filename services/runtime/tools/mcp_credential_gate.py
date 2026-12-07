"""Credential readiness gate for ``skill_owner_secret`` usages (mcp-enabler R-7 / T-6).

Harness component (rules.md §0): **Governance** (fail-closed gate at every door that can
make a workflow routable or start a run). ONE rule — ``mcp_credentials_resolve.
missing_credentials`` — answers "is every owner-credential usage of this definition
bound, live and owned by the current owner?"; this module only puts it in front of the
doors:

==================  ===============================================================
door                how it refuses
==================  ===============================================================
publish / activate  pre-publish hook ``mcp_credential`` on ``workflow_versions.
                    set_published`` (the ONE writer of ``status='published'``) ⇒
                    ``PublishRefused('mcp_credential', missing=…)`` — the row stays
                    ``tested`` (teach activation keeps the row it just created,
                    #1585), routes map it to 409 with ``workflow_id`` + ``missing``.
chat run            ``intent.dispatch.start_run`` → :func:`assert_run_ready`
manual run          ``POST /runs`` (``_run_start_service.assert_credentials_ready``) → 409
schedule firing     ``schedule_identity.apply_schedule_identity`` → non-retryable
                    ``CredentialNotReady`` activity error
handoff             ``start_handoff_run`` (C-run) → :func:`assert_run_ready`
==================  ===============================================================

Every refusal names the skill and the system (the resolver's sentence) and carries the
machine list ``missing = [{usage_id, server_key, skill_id, reason, message}]``. Nothing
here reads a secret; the vault is touched only by the ``mcp_call`` activity.

Registration happens at import (see the bottom of this file); ``set_published`` loads
this module itself before running its hooks, so no process — api, worker, seed CLI — can
publish without the gate.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any, Iterator

from .mcp_credentials_resolve import SCOPE_WORKFLOW, definition_usages, missing_credentials

#: The hook name on ``set_published`` and the ``PublishRefused.reason`` it raises.
HOOK_NAME = "mcp_credential"
#: Refusal reason for a definition whose MCP steps cannot even be compiled.
REASON_STEP_INVALID = "mcp_step_invalid"


class CredentialNotReady(Exception):
    """A run/publish door refused: owner-credential usages are not ready.

    ``missing`` is the resolver's list (no secret in it); ``str(exc)`` joins the
    user-facing sentences, each naming skill + system."""

    reason = HOOK_NAME

    def __init__(self, missing: list[dict[str, Any]], *, workflow_id: str = "") -> None:
        self.missing = list(missing)
        self.workflow_id = workflow_id
        super().__init__(" ".join(str(m.get("message") or "") for m in self.missing).strip()
                         or f"Quy trình {workflow_id} chưa sẵn sàng kết nối hệ thống.")


class _DictConn:
    """A ``conn`` whose ``cursor()`` yields dict rows (what the resolver indexes)."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def cursor(self):
        from psycopg.rows import dict_row

        current = getattr(self._conn, "row_factory", dict_row)
        return (self._conn.cursor() if current is dict_row
                else self._conn.cursor(row_factory=dict_row))


@contextmanager
def _conn_of(target: Any) -> Iterator[Any]:
    """A dict-row connection from a ``Store`` (``_conn()``) or a raw connection."""
    if hasattr(target, "_conn") and callable(target._conn):  # noqa: SLF001
        with target._conn() as conn:  # noqa: SLF001
            yield _DictConn(conn)
        return
    yield _DictConn(target)


def _as_definition(raw: Any) -> dict | None:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _first(row: Any) -> Any:
    if row is None:
        return None
    return row[next(iter(row))] if isinstance(row, dict) else row[0]


def _usages_or_refuse(definition: dict, *, workflow_id: str) -> list[dict[str, Any]]:
    from ..ai.mcp_step import McpStepError

    try:
        return definition_usages(definition)
    except McpStepError as exc:
        raise CredentialNotReady([{
            "usage_id": "", "server_key": "", "skill_id": None, "reason": REASON_STEP_INVALID,
            "message": f"Quy trình {workflow_id}: bước gọi hệ thống không hợp lệ ({exc})."}],
            workflow_id=workflow_id) from exc


def missing_for(conn: Any, *, tenant_id: str, workflow_id: str,
                definition: dict, scope: str = SCOPE_WORKFLOW) -> list[dict[str, Any]]:
    """The not-ready usages of ``definition`` (``[]`` ⇒ ready). ``conn`` yields dict rows.

    ``scope`` (``missing_credentials``): the doors default to the STEP usages; a trigger
    passes ``"trigger:<id>"`` (stage-0c-wire: a trigger usage never blocks a chat run).
    Short-circuits WITHOUT a query when the definition calls no MCP tool."""
    if not _usages_or_refuse(definition, workflow_id=workflow_id):
        return []
    return missing_credentials(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                               definition=definition, scope=scope)


def assert_bindings_ready(conn: Any, *, tenant_id: str, workflow_id: str,
                          definition: dict, scope: str = SCOPE_WORKFLOW,
                          inputs: dict | None = None) -> None:
    """Raise :class:`CredentialNotReady` unless every in-scope usage is ready. With the
    run's ``inputs`` (a run door), also refuse what THOSE inputs need and this
    environment cannot give (``mcp_run_readiness``: R-6 system not connected, R-15
    ``required_with``)."""
    missing = missing_for(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                          definition=definition, scope=scope)
    if inputs is not None:
        from .mcp_run_readiness import input_problems, not_connected

        missing = [*input_problems(definition, inputs), *missing]
        usages = _usages_or_refuse(definition, workflow_id=workflow_id)
        if usages:
            missing += not_connected(conn, tenant_id=tenant_id, definition=definition,
                                     inputs=inputs, usages=usages)
    if missing:
        raise CredentialNotReady(missing, workflow_id=workflow_id)


def assert_run_ready(target: Any, *, tenant_id: str, workflow_id: str,
                     definition: Any = None, scope: str = SCOPE_WORKFLOW,
                     inputs: dict | None = None) -> None:
    """Run-door form (chat, schedule, ticket, handoff). ``target`` = Store or connection.
    ``inputs`` = this run's inputs when the door knows them (``assert_bindings_ready``).

    ``definition`` is the live definition the run will execute (``workflows.
    definition_json``); ``None`` ⇒ read it. A tenant-less (legacy) workflow that calls an
    MCP tool is refused — its owner credential cannot be resolved (fail-closed); one that
    calls none is not this gate's business."""
    with _conn_of(target) as conn:
        parsed = _as_definition(definition)
        if parsed is None:
            with conn.cursor() as cur:
                cur.execute("SELECT definition_json FROM workflows WHERE id = %s "
                            "AND tenant_id IS NOT DISTINCT FROM %s",
                            (workflow_id, tenant_id or None))
                parsed = _as_definition(_first(cur.fetchone())) or {}
        if not tenant_id:
            if _usages_or_refuse(parsed, workflow_id=workflow_id):
                raise CredentialNotReady([{
                    "usage_id": "", "server_key": "", "skill_id": None, "reason": "missing",
                    "message": f"Quy trình {workflow_id} không thuộc đơn vị nào — không "
                               "chọn được kết nối của chủ sở hữu."}], workflow_id=workflow_id)
            return
        assert_bindings_ready(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                              definition=parsed, scope=scope, inputs=inputs)


def _publish_hook(cur: Any, ctx: Any) -> None:
    """``set_published`` pre-publish hook: refuse a workflow whose owner-credential
    usages are not ready. Uses the CALLER's cursor/transaction (sees the row the caller
    just wrote). A NULL-tenant row has no tenant registry to call, so nothing to check."""
    from ..workflow_versions.publish import PublishRefused

    if not ctx.tenant_id:
        return
    definition = _as_definition(ctx.definition) if ctx.definition is not None else None
    if definition is None:
        if ctx.version_id:
            cur.execute("SELECT definition_json FROM workflow_versions WHERE id = %s",
                        (ctx.version_id,))
        else:
            cur.execute("SELECT definition_json FROM workflows WHERE id = %s "
                        "AND tenant_id IS NOT DISTINCT FROM %s", (ctx.workflow_id, ctx.tenant_id))
        definition = _as_definition(_first(cur.fetchone()))
    if not definition:
        return  # missing row ⇒ the door itself refuses ``workflow_missing``
    try:
        if not _usages_or_refuse(definition, workflow_id=ctx.workflow_id):
            return  # no MCP step ⇒ nothing to bind (and no query)
        assert_bindings_ready(_DictConn(cur.connection), tenant_id=ctx.tenant_id,
                              workflow_id=ctx.workflow_id, definition=definition)
    except CredentialNotReady as exc:
        raise PublishRefused(HOOK_NAME, str(exc), missing=exc.missing) from exc


def acting_identity(conn: Any, *, tenant_id: str, server_key: str, run_id: str | None,
                    requester: str | None, step_id: str | None = None) -> dict[str, Any]:
    """WHO a call to ``server_key`` acts as — for the refusal audit, where no identity
    was resolved. ``skill_owner_secret`` ⇒ the workflow's current owner (runs act as the
    owner); ``user`` / ``runner_pat`` ⇒ the requester; ``approver_pat`` ⇒ the approver of
    the approval gating ``step_id`` (``mcp_person_pat.approver_of``, review P2);
    ``client_credentials`` ⇒ the service (``None``).
    Never reads a secret; an unreadable row degrades to ``acting_as=None``."""
    from .mcp_credentials_resolve import usage_strategy

    out: dict[str, Any] = {"token_strategy": None, "acting_as": None}
    strategy = usage_strategy(conn, tenant_id=tenant_id, server_key=server_key,
                              run_id=run_id)  # AD-S5-1: the usage's, not the server's
    out["token_strategy"] = strategy
    with conn.cursor() as cur:
        if strategy in ("user", "runner_pat"):  # runner_pat: the runner's own PAT (R-11)
            out["acting_as"] = requester
        elif strategy in ("approver_pat", "approver_sso"):  # who approved THIS step (R-11)
            from .mcp_person_pat import approver_of
            gate = approver_of(conn, run_id=run_id, step_id=step_id) or {}
            # approver_sso with no gating approval reads as the requester (ADR-0111)
            out["acting_as"] = gate.get("decided_by") or (
                requester if strategy == "approver_sso" else None)
        elif strategy == "skill_owner_secret" and run_id:
            bound = _bound_owner(conn, tenant_id=tenant_id, server_key=server_key,
                                 run_id=run_id, step_id=step_id)
            if bound:  # the bound credential's owner acts (an admin's own one, R-11)
                out["acting_as"] = bound
                return out
            cur.execute("SELECT COALESCE(NULLIF(wk.owner_sub, ''), NULLIF(w.owner_sub, '')) "
                        "FROM runs r JOIN workflows w ON w.id = r.workflow_id "
                        "LEFT JOIN workers wk ON wk.worker_id = w.worker_id "
                        "WHERE r.run_id = %s AND r.tenant_id = %s", (run_id, tenant_id))
            out["acting_as"] = _first(cur.fetchone())
    return out


def _bound_owner(conn: Any, *, tenant_id: str, server_key: str, run_id: str,
                 step_id: str | None) -> str | None:
    """Owner of the credential bound to this usage (THE resolver the call uses), else
    ``None`` — the refusal then names the workflow's current owner, as before."""
    from .mcp_credentials_resolve import CredentialUnavailable, resolve_owner_credential

    if not step_id:
        return None
    try:
        return resolve_owner_credential(conn, tenant_id=tenant_id, server_key=server_key,
                                        usage_id=str(step_id).split("[", 1)[0],
                                        run_id=run_id).owner_sub
    except CredentialUnavailable:
        return None


def _register() -> None:
    from ..workflow_versions.published import register_pre_publish_hook

    # resolved_on_row: the owner binds a connection to THIS workflow's usages (keyed by
    # workflow_id) — so a creating door keeps the row ``tested`` (GitLab #1585).
    register_pre_publish_hook(HOOK_NAME, _publish_hook, resolved_on_row=True)


_register()


__all__ = [
    "HOOK_NAME", "REASON_STEP_INVALID", "CredentialNotReady", "acting_identity",
    "assert_bindings_ready", "assert_run_ready", "missing_for",
]
