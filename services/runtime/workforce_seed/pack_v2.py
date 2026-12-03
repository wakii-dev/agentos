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

import re
from datetime import date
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
        if kind == "schedule":
            _check_schedule_inputs(wf_id, trigger.get("inputs"))


def _check_schedule_inputs(wf_id: str, inputs: Any) -> None:
    """A relative-date input of a schedule (``relative_date``, resolved at each firing)
    parses and names a format the resolver renders — an unknown one would silently
    fall back to an ISO day at fire time (S2c: ``yyyy-MM`` periods). ``skip_if_manual_success``
    (R-18, ``schedule_skip``) takes only its known values — a typo must not silently run."""
    from ..relative_date import is_known_format, is_relative_descriptor, resolve_relative
    from ..schedule_skip import SKIP_KEY, SKIP_VALUES

    if isinstance(inputs, dict) and SKIP_KEY in inputs and inputs[SKIP_KEY] not in SKIP_VALUES:
        raise PackShapeError(f"workflow {wf_id!r}: schedule input {SKIP_KEY!r} must be one "
                             f"of {SKIP_VALUES}, got {inputs[SKIP_KEY]!r}")
    for name, value in (inputs or {}).items() if isinstance(inputs, dict) else ():
        if not is_relative_descriptor(value):
            continue
        try:
            resolve_relative(value["relative"], date(2000, 1, 1))
        except ValueError as exc:
            raise PackShapeError(f"workflow {wf_id!r}: schedule input {name!r}: {exc}") from exc
        if value.get("format") is not None and not is_known_format(value.get("format")):
            raise PackShapeError(f"workflow {wf_id!r}: schedule input {name!r}: format "
                                 f"{value.get('format')!r} is not a relative-date format")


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


#: ``${tenant.<name>}`` — an INSTALL-time reference to ``deployment.tenant_params.<tenant>
#: .<name>``, bound per instance by :func:`instance_view` (never reaches the run DSL).
TENANT_REF = re.compile(r"\$\{tenant\.([^}]*)\}")
_PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def tenant_params(pack: dict) -> dict[str, dict[str, str]]:
    """``deployment.tenant_params`` validated: ``{tenant: {name: non-empty string}}``,
    only on an ``ho_shared`` pack, only for tenants of its deployment."""
    deployment = pack.get("deployment")
    raw = deployment.get("tenant_params") if isinstance(deployment, dict) else None
    if raw is None:
        return {}
    if not is_shared(pack):
        raise PackShapeError("deployment.tenant_params needs deployment.kind ho_shared")
    if not isinstance(raw, dict):
        raise PackShapeError("deployment.tenant_params must be an object {tenant: {name: "
                             "value}}")
    unknown = sorted(set(raw) - set(deployment_tenants(pack, None)))
    if unknown:
        raise PackShapeError(f"deployment.tenant_params names tenant(s) {unknown} that are "
                             "not in deployment.tenants")
    out: dict[str, dict[str, str]] = {}
    for tenant, params in raw.items():
        if not isinstance(params, dict):
            raise PackShapeError(f"deployment.tenant_params.{tenant} must be an object")
        for name, value in params.items():
            if not _PARAM_NAME.match(str(name)):
                raise PackShapeError(f"deployment.tenant_params.{tenant}: {name!r} is not a "
                                     "parameter name ([a-z][a-z0-9_]*)")
            if not isinstance(value, str) or not value.strip():
                raise PackShapeError(f"deployment.tenant_params.{tenant}.{name} must be a "
                                     "non-empty string")
        out[str(tenant)] = {str(k): str(v) for k, v in params.items()}
    return out


def workflow_tenants(pack: dict) -> dict[str, list[str]]:
    """``deployment.workflow_tenants`` validated (R-14 per-workflow scope, factory S1d):
    ``{workflow id: [tenant, …]}`` — only on an ``ho_shared`` pack, each list a non-empty
    subset of ``deployment.tenants``, each key a workflow of this pack. An unlisted
    workflow is in scope for every tenant."""
    deployment = pack.get("deployment")
    raw = deployment.get("workflow_tenants") if isinstance(deployment, dict) else None
    if raw is None:
        return {}
    if not is_shared(pack):
        raise PackShapeError("deployment.workflow_tenants needs deployment.kind ho_shared")
    if not isinstance(raw, dict):
        raise PackShapeError("deployment.workflow_tenants must be an object {workflow id: "
                             "[tenant, …]}")
    tenants = set(deployment_tenants(pack, None))
    known = {str(wf.get("id")) for wf in pack_workflows(pack)}
    out: dict[str, list[str]] = {}
    for wf_id, scope in raw.items():
        if wf_id not in known:
            raise PackShapeError(f"deployment.workflow_tenants names {wf_id!r}, not a "
                                 "workflow of this pack")
        if not isinstance(scope, list) or not scope or len(set(scope)) != len(scope):
            raise PackShapeError(f"deployment.workflow_tenants.{wf_id} must be a non-empty "
                                 "array of distinct tenants")
        unknown = sorted(set(scope) - tenants)
        if unknown:
            raise PackShapeError(f"deployment.workflow_tenants.{wf_id} names tenant(s) "
                                 f"{unknown} that are not in deployment.tenants")
        out[str(wf_id)] = [str(t) for t in scope]
    return out


def workflow_scope(pack: dict, wf_id: str) -> list[str]:
    """Tenants workflow ``wf_id`` installs into (its ``workflow_tenants`` entry, else
    every tenant of the deployment)."""
    return workflow_tenants(pack).get(str(wf_id)) or deployment_tenants(pack, None)


def _tenant_refs(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(_tenant_refs(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(_tenant_refs(v) for v in value)) if value else set()
    return set(TENANT_REF.findall(value)) if isinstance(value, str) else set()


def bind_tenant_params(value: Any, params: dict[str, str], where: str) -> Any:
    """``value`` with every ``${tenant.<name>}`` replaced by ``params[name]`` (pure). An
    unknown name fails loud — an unbound reference must never reach a query."""
    if isinstance(value, dict):
        return {k: bind_tenant_params(v, params, where) for k, v in value.items()}
    if isinstance(value, list):
        return [bind_tenant_params(v, params, where) for v in value]
    if not isinstance(value, str):
        return value

    def _sub(match: re.Match) -> str:
        name = match.group(1)
        if name not in params:
            raise PackShapeError(f"{where}: ${{tenant.{name}}} has no value in "
                                 "deployment.tenant_params")
        return params[name]

    return TENANT_REF.sub(_sub, value)


def _workflow_scope(wf: dict) -> dict:
    """The parts of a workflow an install-time tenant parameter may appear in."""
    return {"triggers": wf.get("triggers"), "definition": wf.get("definition")}


def tenant_bound_workflows(pack: dict, workflows: list[dict]) -> list[tuple[str | None, dict]]:
    """``(tenant, workflow)`` per definition an install will publish, for the validation
    gates (hr-12-fptshop-tenant R-2): on an ``ho_shared`` pack one copy per tenant in the
    workflow's scope, with ``${tenant.<name>}`` bound in ``triggers`` + ``definition``
    (the id stays canonical, so id-keyed checks still apply); otherwise the workflow as is
    with tenant ``None``. A step may then name its server per tenant (``server_key:
    ${tenant.<name>}``) and the MCP gate checks the server each instance really calls."""
    if not is_shared(pack):
        return [(None, wf) for wf in workflows]
    params = tenant_params(pack)
    out: list[tuple[str | None, dict]] = []
    for wf in workflows:
        wf_id = str(wf.get("id"))
        for tenant in workflow_scope(pack, wf_id):
            where = f"workflow {wf_id!r} (tenant {tenant!r})"
            scope = {k: v for k, v in _workflow_scope(wf).items() if k in wf}
            out.append((tenant, {**wf, **bind_tenant_params(scope, params.get(tenant, {}),
                                                            where)}))
    return out


def check_tenant_scoping(pack: dict, workflows: list[dict]) -> None:
    """R-14 trigger tenancy (fail loud at load):

    * ``${tenant.<name>}`` only in an ``ho_shared`` pack, and bound for EVERY tenant;
    * an ``ho_shared`` pack's ticket trigger query references ``${tenant.<name>}`` — one
      unscoped query would poll every tenant's tickets into each instance — and the bound
      queries differ per tenant (two instances must never poll the same set)."""
    params = tenant_params(pack)
    shared = is_shared(pack)
    scoped = workflow_tenants(pack) if shared else {}
    for wf in workflows:
        wf_id = str(wf.get("id"))
        tenants = (scoped.get(wf_id) or deployment_tenants(pack, None)) if shared else []
        refs = _tenant_refs(_workflow_scope(wf))
        if refs and not shared:
            raise PackShapeError(f"workflow {wf_id!r}: ${{tenant.*}} is bound per instance "
                                 "of an ho_shared pack only")
        for tenant in tenants:
            bind_tenant_params(_workflow_scope(wf), params.get(tenant, {}),
                               f"workflow {wf_id!r} (tenant {tenant!r})")
        if not shared:
            continue
        for i, trigger in enumerate(wf.get("triggers") or []):
            if not (isinstance(trigger, dict) and trigger.get("kind") == "ticket"):
                continue
            query = str(trigger.get("query") or "")
            if not TENANT_REF.search(query):
                raise PackShapeError(
                    f"workflow {wf_id!r}: ticket trigger {i} of an ho_shared pack has a "
                    "query with no ${tenant.<name>} — every instance would poll every "
                    "tenant's tickets; scope it with deployment.tenant_params")
            bound = {bind_tenant_params(query, params.get(t, {}), wf_id) for t in tenants}
            if len(bound) != len(tenants):
                raise PackShapeError(
                    f"workflow {wf_id!r}: ticket trigger {i} binds to the same query for "
                    "two tenants — each instance must poll its own tickets")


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
    naming a workflow of this pack is re-pointed at the instance, every ``${tenant.<name>}``
    is bound from ``deployment.tenant_params.<tenant>`` (R-14 trigger tenancy), and the
    canonical identity is kept as metadata: ``_pack_ref`` in each
    definition (no tenant inside, so every instance carries the same one) and
    ``pack_ref`` in ``workers.config_json``. A workflow scoped away from this tenant
    (``deployment.workflow_tenants``) is left out of the instance (with its intent labels).
    A non-shared pack is returned as is.
    """
    import copy

    if not is_shared(pack):
        return pack
    view = copy.deepcopy(pack)
    scoped = workflow_tenants(pack)
    if scoped:  # R-14 per-workflow scope: this tenant's instance has only its workflows
        view["workflows"] = [wf for wf in pack_workflows(view)
                             if tenant_id in scoped.get(str(wf["id"]), [tenant_id])]
        if not view["workflows"]:
            raise PackShapeError(f"tenant {tenant_id!r} has no workflow in scope "
                                 "(deployment.workflow_tenants)")
        kept = {str(wf["id"]) for wf in view["workflows"]}
        view["intent_labels"] = [lb for lb in view.get("intent_labels") or []
                                 if lb.split(":", 1)[-1] in kept]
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
    params = tenant_params(pack).get(tenant_id, {})
    for wf in workflows:
        canonical = str(wf["id"])
        wf["id"] = instance_id(canonical, tenant_id, True)
        where = f"workflow {canonical!r} (tenant {tenant_id!r})"
        definition = _relabel(bind_tenant_params(wf.get("definition") or {}, params, where),
                              labels, ids)
        if wf.get("triggers"):  # a handoff trigger's ``from`` names a pack workflow too
            wf["triggers"] = _relabel(bind_tenant_params(wf["triggers"], params, where),
                                      labels, ids)
        if definition.get("workflow_id") == canonical:
            definition["workflow_id"] = wf["id"]
        definition["_pack_ref"] = {"pack_id": pack["pack_id"], "workflow_id": canonical}
        wf["definition"] = definition
    view["intent_labels"] = [labels.get(lb, lb) for lb in view.get("intent_labels") or []]
    return view


__all__ = [
    "DECLARED_STATUSES", "DEPLOY_HO_SHARED", "DEPLOY_TENANT", "KIND_LIBRARY",
    "KIND_WORKER", "PackShapeError", "SCHEMA_V2", "TENANT_REF", "TRIGGER_KINDS",
    "bind_tenant_params", "check_intent_labels", "check_tenant_scoping",
    "tenant_bound_workflows",
    "deployment_tenants", "instance_id", "instance_view",
    "intent_examples", "is_shared", "pack_kind",
    "pack_workflows", "required_keys", "tenant_params", "workflow_scope",
    "workflow_tenants",
]
