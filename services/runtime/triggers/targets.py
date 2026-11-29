"""Checks on the TARGET workflow of a spawned run — shared by ticket and handoff.

One function per question, in the order a refusal must be decided (cheapest first,
side-effect free): tenant → status → assignment (``may_run_as_subject``, the rule
every door uses) → credential readiness (``assert_bindings_ready``, mcp-enabler T-6)
→ declared inputs. Every refusal is a :class:`SpawnRefused` with a bounded ``code``
that the activity turns into a NON-retryable ``ApplicationError`` of that type —
a config/permission problem does not heal by retrying.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any


class SpawnRefused(Exception):
    """The platform will not start this run. ``code`` is the ApplicationError type;
    ``retryable`` (default no) lets the activity retry a refusal that may heal by itself."""

    def __init__(self, message: str, *, code: str, retryable: bool = False) -> None:
        self.code, self.retryable = code, retryable
        super().__init__(message)


@dataclass(frozen=True)
class TargetWorkflow:
    """The columns of ``workflows`` (+ its worker's owner) a spawn decision reads."""

    id: str
    tenant_id: str
    status: str
    worker_id: str
    owner_sub: str
    created_by: str
    definition: dict[str, Any] = field(default_factory=dict)

    @property
    def row(self) -> dict[str, Any]:
        """The ``workflow_row`` shape ``may_run_as_subject`` accepts."""
        return {"id": self.id, "tenant_id": self.tenant_id, "worker_id": self.worker_id,
                "created_by": self.created_by}


def _definition(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


#: THE owner rule of a run the platform starts on its own (R-18: ticket, handoff, pack
#: schedule act with the WORKER OWNER's rights): the owning worker's ``owner_sub`` — for an
#: HO-shared instance that is the tenant instance's worker row (``<id>.<tenant>``) — else
#: ``workflows.owner_sub``. Needs aliases ``w`` (workflows) and ``k`` (LEFT JOIN workers).
OWNER_SQL = "COALESCE(NULLIF(k.owner_sub, ''), NULLIF(w.owner_sub, ''), '')"


def worker_owner(store: Any, workflow_id: str) -> str:
    """:data:`OWNER_SQL` for one workflow; ``""`` when none (callers refuse loud)."""
    with store._conn() as conn:
        row = store._fetchone(
            conn, f"SELECT {OWNER_SQL} AS owner_sub FROM workflows w LEFT JOIN workers k "
                  "ON k.worker_id = w.worker_id WHERE w.id = %s", (workflow_id,))
    return str(dict(row)["owner_sub"] or "") if row else ""


def find_target(store: Any, workflow_id: str) -> TargetWorkflow | None:
    """The target row (any tenant), or ``None`` — the ONE read of a target; ``owner_sub`` =
    the owning worker's owner (spec R-18: runs by ticket/handoff act with the worker owner's
    rights), falling back to ``workflows.owner_sub``."""
    with store._conn() as conn:
        row = store._fetchone(
            conn,
            "SELECT w.id, COALESCE(w.tenant_id, '') AS tenant_id, w.status, "
            "COALESCE(w.worker_id, '') AS worker_id, w.definition_json, "
            "COALESCE(w.created_by, '') AS created_by, "
            f"{OWNER_SQL} AS owner_sub "
            "FROM workflows w LEFT JOIN workers k ON k.worker_id = w.worker_id "
            "WHERE w.id = %s", (workflow_id,))
    if row is None:
        return None
    return TargetWorkflow(
        id=row["id"], tenant_id=row["tenant_id"], status=str(row["status"] or ""),
        worker_id=row["worker_id"], owner_sub=row["owner_sub"],
        created_by=row["created_by"], definition=_definition(row.get("definition_json")))


def load_target(store: Any, workflow_id: str) -> TargetWorkflow:
    """The target row, or ``SpawnRefused(code='TargetNotFound')``."""
    target = find_target(store, workflow_id)
    if target is None:
        raise SpawnRefused(f"quy trình đích {workflow_id!r} không tồn tại",
                           code="TargetNotFound")
    return target


def tenant_instance(store: Any, target_id: str, tenant_id: str) -> str:
    """A canonical workflow id → the CALLER tenant's instance ``<id>.<tenant>`` of an
    HO-shared pack (R-14), when that row exists in the tenant and IS that workflow
    (``definition._pack_ref.workflow_id`` — set by ``pack_v2.instance_view``); otherwise
    the id is unchanged (a tenant pack, or an id that already names an instance).

    This is how a cross-worker handoff reaches another pack's workflow: the caller's
    allowlist names it canonically (``instance_view`` re-points only its OWN pack's ids),
    and the run lands on the same tenant's instance — never another tenant's."""
    from ..workforce_seed.pack_v2 import instance_id

    if not tenant_id or target_id.endswith(f".{tenant_id}"):
        return target_id
    candidate = instance_id(target_id, tenant_id, True)
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT definition_json -> '_pack_ref' ->> 'workflow_id' AS canonical "
                  "FROM workflows WHERE id = %s AND tenant_id = %s", (candidate, tenant_id))
    return candidate if row and row["canonical"] == target_id else target_id


def unrunnable(target: TargetWorkflow | None, tenant_id: str, *,
               workflow_id: str = "") -> SpawnRefused | None:
    """THE runnable rule of a target — tenant, then status — as the refusal it earns, or
    ``None`` when the target may run in ``tenant_id``. ONE source: the hand-off gate
    (:func:`assert_target_runnable`) raises it, the readiness op (``target_readiness``) maps
    its ``code`` through :data:`CAUSE_OF_CODE`; neither re-inlines a check."""
    if target is None:
        return SpawnRefused(f"quy trình đích {workflow_id!r} không tồn tại",
                            code="TargetNotFound")
    if not str(tenant_id or "").strip() or target.tenant_id != tenant_id:  # '' == '' is no tenant
        return SpawnRefused(f"quy trình đích {target.id!r} thuộc đơn vị khác",
                            code="TargetForbidden")
    if target.status != "published":
        return SpawnRefused(
            f"quy trình đích {target.id!r} chưa phát hành (trạng thái {target.status!r})",
            code="TargetNotReady")
    return None


#: Refusal code of :func:`unrunnable` → the cause a skill can branch on (data, not an error).
#: A row of another tenant reads as ``not_found``: in THIS tenant there is no such workflow.
CAUSE_OF_CODE = {"TargetNotReady": "not_published", "TargetNotFound": "not_found",
                 "TargetForbidden": "not_found"}


def target_cause(store: Any, target_id: str, tenant_id: str) -> tuple[str, str, str]:
    """``(resolved_id, state, cause)`` of ``target_id`` in ``tenant_id``: the hand-off's own
    resolution (:func:`tenant_instance`) + row read (:func:`find_target`) + :func:`unrunnable`.
    ``cause`` is ``''`` when runnable, else a :data:`CAUSE_OF_CODE` value; ``state`` keeps the
    fine value for logs (``published`` | the row status | ``other_tenant`` | ``not_found``).
    A store error propagates — unreadable is not evidence."""
    resolved = tenant_instance(store, target_id, tenant_id)
    target = find_target(store, resolved)
    refusal = unrunnable(target, tenant_id, workflow_id=resolved)
    if refusal is None:
        return resolved, "published", ""
    if target is None:
        state = "not_found"
    elif refusal.code == "TargetForbidden":
        state = "other_tenant"
    else:
        state = target.status
    return resolved, state, CAUSE_OF_CODE[refusal.code]


def assert_ready(store: Any, target: TargetWorkflow, *, scope: str = "workflow",
                 inputs: dict | None = None) -> None:
    """The credential readiness gate (mcp-enabler T-6, run-door form) — fail-closed.

    ``mcp_credential_gate.assert_run_ready`` is the one gate every run door calls
    (chat, schedule, ticket, handoff); its refusal names skill + system.
    """
    from ..tools.mcp_credential_gate import CredentialNotReady, assert_run_ready

    try:
        assert_run_ready(store, tenant_id=target.tenant_id, workflow_id=target.id,
                         definition=target.definition, scope=scope, inputs=inputs)
    except CredentialNotReady as exc:
        raise SpawnRefused(str(exc), code="CredentialNotReady") from exc


def assert_target_runnable(store: Any, target: TargetWorkflow, *, tenant_id: str,
                           subject_sub: str, scope: str = "workflow",
                           inputs: dict | None = None) -> None:
    """Tenant, status, assignment and readiness — in that order. ``scope`` is the
    readiness scope (``"trigger:<id>"`` for a ticket poll: steps + that trigger)."""
    from ..workers.membership import may_run_as_subject

    refusal = unrunnable(target, tenant_id)
    if refusal is not None:
        raise refusal
    if not str(subject_sub or "").strip():
        raise SpawnRefused(f"không xác định được người đứng tên cho {target.id!r}",
                           code="TargetForbidden")
    decision = may_run_as_subject(store, subject_sub=subject_sub, workflow_row=target.row)
    if not decision.allowed:
        raise SpawnRefused(f"{target.id}: {decision.reason}", code="TargetForbidden")
    assert_ready(store, target, scope=scope, inputs=inputs)


_TYPE_CHECKS: dict[str, tuple[type, ...]] = {
    "string": (str,), "text": (str,), "date": (str,), "datetime": (str,), "enum": (str,),
    "number": (int, float), "integer": (int,), "int": (int,),
    "bool": (bool,), "boolean": (bool,),
    "object": (dict,), "json": (dict, list), "array": (list,), "list": (list,),
}


def _is_table_value(value: Any) -> bool:
    """A ``table`` input a step can hand over: the shapes a table takes on the activity
    wire — rows (``list[dict]``), an inline frame envelope, or a spilled TableRef
    (``perf.table_transport``). Anything else (a file key, a scalar) is refused."""
    from ..perf.table_transport import is_frame_envelope, is_table_ref

    if isinstance(value, list):
        return all(isinstance(row, dict) for row in value)
    return is_frame_envelope(value) or is_table_ref(value)


def _check_item_pattern(name: str, decl: dict[str, Any], value: Any) -> None:
    items = decl.get("items")
    pattern = items.get("pattern") if isinstance(items, dict) else None
    if not isinstance(value, list) or not isinstance(pattern, str) or not pattern:
        return
    try:
        bad = [v for v in value if not isinstance(v, str) or re.fullmatch(pattern, v) is None]
    except re.error as exc:
        raise SpawnRefused(f"đầu vào {name!r} khai mẫu phần tử sai: {exc}",
                           code="HandoffInputInvalid") from exc
    if bad:
        raise SpawnRefused(f"đầu vào {name!r} có phần tử sai mẫu: {bad[0]!r}",
                           code="HandoffInputInvalid")


def _table_values(store: Any, raw: Any, tenant_id: str, name: str) -> set[str]:
    """The ``value`` column of a pack-table choices source for ``tenant_id`` — refused
    (fail-closed) when it cannot be read: a value nobody can check is never handed on."""
    from ..tools.mcp_options import OptionsSourceError
    from ..tools.table_options import load_table_choices

    if store is None or not str(tenant_id or "").strip():
        raise SpawnRefused(f"đầu vào {name!r} lấy danh sách từ bảng nhưng không đọc được "
                           "bảng để kiểm (thiếu kho dữ liệu hoặc đơn vị)",
                           code="HandoffInputInvalid")
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            choices = load_table_choices(conn, raw, tenant_id=tenant_id, store=store)
    except OptionsSourceError as exc:
        raise SpawnRefused(f"đầu vào {name!r}: không kiểm được danh sách — {exc}",
                           code="HandoffInputInvalid") from exc
    return {c.value for c in choices}


def check_table_source(name: str, decl: dict[str, Any], value: Any, *, store: Any,
                       tenant_id: str) -> None:
    """R-24 (spec ams-inc-15-1-aegis): an input whose ``x-agentos-options-from`` is a pack
    table takes only a value of that table's ``value`` column (each element of a list) —
    the ONE rule of the hand-off check and of ``POST /runs`` (``api/_run_typed_inputs``)."""
    from ..tools.mcp_options import OPTIONS_FROM_KEY
    from ..tools.table_options import is_table_source

    raw = decl.get(OPTIONS_FROM_KEY)
    if not is_table_source(raw):
        return
    given = value if isinstance(value, list) else [value]
    texts = [str(v).strip() for v in given if v is not None and str(v).strip()]
    if not texts:
        return
    allowed = _table_values(store, raw, tenant_id, name)
    outside = [t for t in texts if t not in allowed]
    if outside:
        raise SpawnRefused(f"đầu vào {name!r} = {outside[0]!r} không có trong danh sách bảng "
                           f"{raw.get('table')!r} của đơn vị", code="HandoffInputInvalid")


def check_declared_inputs(definition: dict[str, Any], inputs: dict[str, Any], *,
                          store: Any = None, tenant_id: str = "") -> None:
    """``inputs`` against the target's declared ``definition.inputs`` — fail-loud.

    * every key must be declared (an undeclared key would be silently ignored);
    * every required input without a default must be present, non-null and (a string)
      non-blank — ``''`` / whitespace counts as missing;
    * a value's JSON type must match the declared ``type`` (types outside the table
      — ``file`` … — cannot be supplied by a machine and are refused); a ``table`` takes
      the rows an upstream step produced (:func:`_is_table_value`, ams-sr-02-1-aegis);
    * an ``enum`` (``values``) must contain the value;
    * an ``array`` whose ``items`` declare a ``pattern`` takes only text elements that
      ``re.fullmatch`` it (spec ams-inc-08-1-aegis AD-51);
    * an input whose ``x-agentos-options-from`` is a pack table (R-24) takes only a value
      of that table's ``value`` column for ``tenant_id`` (the TARGET's tenant), read
      through ``store``; the table unreadable — or no ``store`` given — refuses
      (fail-closed).

    Keys starting with ``_`` and ``chain`` are platform-stamped and not checked.
    """
    declared = {str(d.get("name")): d for d in (definition or {}).get("inputs") or []
                if isinstance(d, dict) and d.get("name")}
    supplied = {k: v for k, v in (inputs or {}).items()
                if not str(k).startswith("_") and k != "chain"}
    unknown = sorted(set(supplied) - set(declared))
    if unknown:
        raise SpawnRefused(f"đầu vào không khai báo ở quy trình đích: {unknown}",
                           code="HandoffInputInvalid")
    for name, decl in declared.items():
        value = supplied.get(name)
        if isinstance(value, str) and not value.strip() and decl.get("required"):
            value = None  # R-7: a blank required input is MISSING, never handed on as ''
        if value is None:
            if decl.get("required") and decl.get("default") is None:
                raise SpawnRefused(f"thiếu đầu vào bắt buộc {name!r}",
                                   code="HandoffInputInvalid")
            continue
        kind = str(decl.get("type") or "string")
        if kind == "table":
            if not _is_table_value(value):
                raise SpawnRefused(f"đầu vào {name!r} phải là bảng (danh sách dòng)",
                                   code="HandoffInputInvalid")
            continue
        allowed = _TYPE_CHECKS.get(kind)
        if allowed is None:
            raise SpawnRefused(f"đầu vào {name!r} kiểu {kind!r} không truyền tự động được",
                               code="HandoffInputInvalid")
        if isinstance(value, bool) and bool not in allowed:
            raise SpawnRefused(f"đầu vào {name!r} phải là {kind}", code="HandoffInputInvalid")
        if not isinstance(value, allowed):
            raise SpawnRefused(f"đầu vào {name!r} phải là {kind}", code="HandoffInputInvalid")
        _check_item_pattern(name, decl, value)
        values = decl.get("values")
        if isinstance(values, list) and values and value not in values:
            raise SpawnRefused(f"đầu vào {name!r} ngoài danh sách cho phép",
                               code="HandoffInputInvalid")
        check_table_source(name, decl, value, store=store, tenant_id=tenant_id)


def application_error(exc: SpawnRefused):
    """``exc`` as the ``ApplicationError`` an activity raises (non-retryable unless
    ``exc.retryable``)."""
    from temporalio.exceptions import ApplicationError

    return ApplicationError(str(exc), type=exc.code, non_retryable=not exc.retryable)


__all__ = ["CAUSE_OF_CODE", "OWNER_SQL", "SpawnRefused", "TargetWorkflow", "application_error",
           "assert_ready", "assert_target_runnable", "check_declared_inputs",
           "check_table_source", "find_target", "load_target", "target_cause", "tenant_instance",
           "unrunnable", "worker_owner"]
