"""Pack v2 shape — pure structural reads shared by the loader (and, in Stage 0B, lint).

Factory spec R-2: ONE pack format. v2 only ADDS keys to v1, so every helper here
accepts both: a v1 pack (single ``workflow``) is read as a one-item ``workflows``
list, which is how the loader keeps a single code path for both.

Two pack kinds, same file shape, same loader (Design §Pack v2):

* **worker pack** — ``worker`` + ``workflows[]`` (or v1 ``workflow``);
* **library pack** — ``skills[]`` (shared skill DEFINITIONS, no worker), loaded
  identically into every tenant it lists (``deployment``).

No DB, no I/O. Knows no use case (rules §3.2): it reads keys, never values.
"""
from __future__ import annotations

from typing import Any

from ..intent.labels import is_valid_label

#: ``schema`` value of a v2 pack (absent ⇒ v1).
SCHEMA_V2 = 2

KIND_WORKER = "worker"
KIND_LIBRARY = "library"

#: ``deployment.kind`` values (factory R-14). ``tenant`` = the pack's own tenant.
DEPLOY_TENANT = "tenant"
DEPLOY_HO_SHARED = "ho_shared"

#: ``workflows[].triggers[].kind`` (factory R-6/R-12). ``schedule`` / ``ticket`` are
#: stored in the definition and armed on publish (``triggers.arming``).
TRIGGER_KINDS = ("chat", "schedule", "ticket", "handoff")

#: Statuses a pack may DECLARE for a workflow. ``published`` means "promote through
#: ``workflow_versions.set_published`` after install" — the gate decides.
DECLARED_STATUSES = ("tested", "published")


class PackShapeError(ValueError):
    """Structural problem; the loader re-raises it as ``PackValidationError``."""


def pack_kind(pack: dict) -> str:
    """``library`` when the pack carries ``skills[]`` and no worker, else ``worker``."""
    if "skills" in pack and "worker" not in pack:
        return KIND_LIBRARY
    return KIND_WORKER


def required_keys(pack: dict) -> tuple[str, ...]:
    if pack_kind(pack) == KIND_LIBRARY:
        return ("pack_id", "pack_version", "skills")
    return ("pack_id", "pack_version", "worker")


def pack_workflows(pack: dict) -> list[dict]:
    """The pack's workflows: v2 ``workflows[]`` or v1 ``workflow`` (never both)."""
    has_v1, has_v2 = "workflow" in pack, "workflows" in pack
    if has_v1 and has_v2:
        raise PackShapeError("a pack declares either 'workflow' (v1) or 'workflows' (v2), "
                             "not both")
    if not (has_v1 or has_v2):
        raise PackShapeError("a worker pack needs 'workflows' (or v1 'workflow')")
    items = [pack["workflow"]] if has_v1 else pack["workflows"]
    if not isinstance(items, list) or not items:
        raise PackShapeError("'workflows' must be a non-empty array")
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or not str(item.get("id") or "").strip():
            raise PackShapeError("every workflow needs a non-empty 'id'")
        wf_id = str(item["id"])
        if wf_id in seen:
            raise PackShapeError(f"workflow id {wf_id!r} appears twice in the pack")
        seen.add(wf_id)
        status = item.get("status") or "published"
        if status not in DECLARED_STATUSES:
            raise PackShapeError(f"workflow {wf_id!r}: status {status!r} is not one of "
                                 f"{DECLARED_STATUSES}")
        _check_intent(wf_id, item.get("intent"))
        _check_triggers(wf_id, item.get("triggers"))
    return items


def _texts(wf_id: str, key: str, value: Any) -> None:
    if value is None:
        return
    if not isinstance(value, list) or not all(isinstance(t, str) and t.strip()
                                              for t in value):
        raise PackShapeError(f"workflow {wf_id!r}: intent.{key} must be an array of "
                             "non-empty strings")


def _check_intent(wf_id: str, intent: Any) -> None:
    """Shape only. The ≥8 positive / ≥3 negative minimum (R-7) is lint's (Stage 0B)."""
    if intent is None:
        return
    if not isinstance(intent, dict):
        raise PackShapeError(f"workflow {wf_id!r}: intent must be an object")
    unknown = sorted(set(intent) - {"examples", "negative_examples"})
    if unknown:
        raise PackShapeError(f"workflow {wf_id!r}: unknown intent key(s) {unknown}")
    _texts(wf_id, "examples", intent.get("examples"))
    _texts(wf_id, "negative_examples", intent.get("negative_examples"))
    overlap = set(intent.get("examples") or []) & set(intent.get("negative_examples") or [])
    if overlap:
        raise PackShapeError(f"workflow {wf_id!r}: {sorted(overlap)[:3]} is both a "
                             "positive and a negative example")


def _check_triggers(wf_id: str, triggers: Any) -> None:
    if triggers is None:
        return
    if not isinstance(triggers, list):
        raise PackShapeError(f"workflow {wf_id!r}: triggers must be an array")
    for trigger in triggers:
        kind = trigger.get("kind") if isinstance(trigger, dict) else None
        if kind not in TRIGGER_KINDS:
            raise PackShapeError(f"workflow {wf_id!r}: trigger kind {kind!r} is not one of "
                                 f"{TRIGGER_KINDS}")
        if kind == "handoff" and not str(trigger.get("from") or "").strip():
            raise PackShapeError(f"workflow {wf_id!r}: a handoff trigger names 'from'")
        if kind == "ticket":
            _check_ticket(wf_id, trigger)
        if kind == "schedule" and len(str(trigger.get("cron") or "").split()) != 5:
            raise PackShapeError(f"workflow {wf_id!r}: a schedule trigger needs a 5-field "
                                 "'cron'")


def _check_ticket(wf_id: str, trigger: dict) -> None:
    """Same bounds the cursor table enforces (``chk_trigger_cursor_interval``) — fail at
    load, not at the first publish."""
    missing = [k for k in ("server", "tool", "query") if not str(trigger.get(k) or "").strip()]
    if missing:
        raise PackShapeError(f"workflow {wf_id!r}: ticket trigger misses {missing}")
    interval = trigger.get("interval_s")
    if interval is not None and (not isinstance(interval, int) or isinstance(interval, bool)
                                 or not 120 <= interval <= 300):
        raise PackShapeError(f"workflow {wf_id!r}: ticket trigger interval_s must be an "
                             "integer 120–300")


def intent_examples(workflow: dict) -> tuple[str, ...]:
    """Positive examples authored in the pack (negatives never become examples)."""
    intent = workflow.get("intent") or {}
    return tuple(dict.fromkeys(" ".join(t.split()) for t in intent.get("examples") or []))


def check_intent_labels(pack: dict, workflow_ids: list[str]) -> tuple[str, ...]:
    """``intent_labels`` are read now (they used to be ignored): each must be a valid
    gateway label naming a workflow OF THIS PACK (``workflow:<id>`` / ``status:<id>``).
    A label pointing elsewhere would route chat to a process this pack does not own."""
    labels = pack.get("intent_labels") or []
    if not isinstance(labels, list):
        raise PackShapeError("intent_labels must be an array")
    for label in labels:
        if not isinstance(label, str) or not is_valid_label(label):
            raise PackShapeError(f"intent label {label!r} is not a valid gateway label")
        kind, ref = label.split(":", 1)
        if kind not in ("workflow", "status") or ref not in workflow_ids:
            raise PackShapeError(f"intent label {label!r} does not name a workflow of "
                                 "this pack")
    return tuple(labels)


def deployment_tenants(pack: dict, override: str | None) -> list[str]:
    """Tenants to install into. ``override`` (CLI/test) wins; else ``deployment``;
    else the pack's ``tenant_id``. Empty ⇒ :class:`PackShapeError` (fail loud)."""
    if override:
        if is_shared(pack) and override not in deployment_tenants(pack, None):
            raise PackShapeError(f"tenant {override!r} is not in this ho_shared pack's "
                                 "deployment.tenants")
        return [override]
    deployment = pack.get("deployment")
    if deployment is None:
        tenant = str(pack.get("tenant_id") or "").strip()
        if not tenant:
            raise PackShapeError(f"pack {pack.get('pack_id')!r} has no tenant_id and none "
                                 "was given")
        return [tenant]
    if not isinstance(deployment, dict):
        raise PackShapeError("deployment must be an object")
    kind = deployment.get("kind") or DEPLOY_TENANT
    if kind == DEPLOY_TENANT:
        return deployment_tenants({k: v for k, v in pack.items() if k != "deployment"}, None)
    if kind != DEPLOY_HO_SHARED:
        raise PackShapeError(f"deployment.kind {kind!r} is not one of "
                             f"{(DEPLOY_TENANT, DEPLOY_HO_SHARED)}")
    tenants = deployment.get("tenants")
    if not isinstance(tenants, list) or not tenants or not all(
            isinstance(t, str) and t.strip() for t in tenants):
        raise PackShapeError("deployment ho_shared needs a non-empty 'tenants' array")
    if len(set(tenants)) != len(tenants):
        raise PackShapeError("deployment.tenants lists a tenant twice")
    return [t.strip() for t in tenants]


def is_shared(pack: dict) -> bool:
    """``deployment.kind == ho_shared`` — one definition, N tenant instances (R-14).
    Decided by the KIND, not the tenant count, so narrowing a run to one tenant never
    writes a second, unqualified copy of the same instance."""
    deployment = pack.get("deployment")
    return isinstance(deployment, dict) and deployment.get("kind") == DEPLOY_HO_SHARED


def instance_id(pack_id: str, tenant_id: str, shared: bool) -> str:
    """Row id of one tenant instance: ``<pack-defined id>.<tenant>`` for a shared pack
    (``workers.worker_id`` / ``workflows.id`` / ``skills.id`` are GLOBAL primary keys),
    the pack-defined id unchanged otherwise (nothing already seeded moves)."""
    return f"{pack_id}.{tenant_id}" if shared else pack_id


#: Keys whose value NAMES a workflow (handoff target / source) — re-pointed at the
#: tenant instance when the name is a workflow of the same shared pack.
_WORKFLOW_REF_KEYS = ("target_workflow", "from")
#: Keys whose value is a LIST of workflow names (a handoff's ``allowed_targets``).
_WORKFLOW_LIST_KEYS = ("allowed_targets",)


def _relabel(value: Any, labels: dict[str, str], ids: dict[str, str] | None = None) -> Any:
    if isinstance(value, dict):
        return {k: (ids.get(v, v) if ids and k in _WORKFLOW_REF_KEYS and isinstance(v, str)
                    else [ids.get(x, x) if isinstance(x, str) else x for x in v]
                    if ids and k in _WORKFLOW_LIST_KEYS and isinstance(v, list)
                    else _relabel(v, labels, ids)) for k, v in value.items()}
    if isinstance(value, list):
        return [_relabel(v, labels, ids) for v in value]
    return labels.get(value, value) if isinstance(value, str) else value


def instance_view(pack: dict, tenant_id: str) -> dict:
    """The pack as ONE tenant instance sees it (pure; the input is not mutated).

    Shared pack: worker / workflow ids become :func:`instance_id`, the persona name is
    KEPT (persona names are unique per tenant — ``uq_workers_tenant_display_name_ci``,
    OQ-1b — so every tenant's instance is the same "An X"), every ``workflow:<id>`` /
    ``status:<id>`` label — and every handoff ``target_workflow`` / trigger ``from`` —
    naming a workflow of this pack is re-pointed at the instance, and the canonical identity is kept as metadata: ``_pack_ref`` in each
    definition (no tenant inside, so every instance carries the same one) and
    ``pack_ref`` in ``workers.config_json``. A non-shared pack is returned as is.
    """
    import copy

    if not is_shared(pack):
        return pack
    view = copy.deepcopy(pack)
    worker = view["worker"]
    canonical_worker = str(worker["worker_id"])
    worker["worker_id"] = instance_id(canonical_worker, tenant_id, True)
    worker["_pack_ref"] = {"pack_id": pack["pack_id"], "worker_id": canonical_worker,
                           "tenant_id": tenant_id}
    workflows = pack_workflows(view)
    labels: dict[str, str] = {}
    ids = {str(wf["id"]): instance_id(str(wf["id"]), tenant_id, True) for wf in workflows}
    for wf in workflows:
        new_id = ids[str(wf["id"])]
        labels.update({f"workflow:{wf['id']}": f"workflow:{new_id}",
                       f"status:{wf['id']}": f"status:{new_id}"})
    for wf in workflows:
        canonical = str(wf["id"])
        wf["id"] = instance_id(canonical, tenant_id, True)
        definition = _relabel(wf.get("definition") or {}, labels, ids)
        if wf.get("triggers"):  # a handoff trigger's ``from`` names a pack workflow too
            wf["triggers"] = _relabel(wf["triggers"], labels, ids)
        if definition.get("workflow_id") == canonical:
            definition["workflow_id"] = wf["id"]
        definition["_pack_ref"] = {"pack_id": pack["pack_id"], "workflow_id": canonical}
        wf["definition"] = definition
    view["intent_labels"] = [labels.get(lb, lb) for lb in view.get("intent_labels") or []]
    return view


__all__ = [
    "DECLARED_STATUSES", "DEPLOY_HO_SHARED", "DEPLOY_TENANT", "KIND_LIBRARY",
    "KIND_WORKER", "PackShapeError", "SCHEMA_V2", "TRIGGER_KINDS",
    "check_intent_labels", "deployment_tenants", "instance_id", "instance_view",
    "intent_examples", "is_shared", "pack_kind",
    "pack_workflows", "required_keys",
]
