"""Structural session-requirement resolution for a workflow definition.

Harness component: **Context**. Pure, side-effect-free derivation of *which*
portal logins a workflow definition references, from the definition/inputs alone
— no database, no vault, no network. Two signals, unchanged from the original
single-module implementation:

* PRIMARY — a step's fetch **capability/activity** (the same binding the runtime
  itself resolves at run-start), and
* FALLBACK — a typed ``*_session_key(s)`` **field name**.

HR-07b R-5 adds a third, op-level signal: a ``fetch`` op with ``source == "live"``
whose registered live capability needs a session with role ``fetch.portal_api``
reads the portal named in its ``params.portal`` as the RUNNER
(:func:`portal_session_needs`); both derivations and
:func:`definition_fetch_capabilities` include it.

Extracted verbatim from ``session_preflight`` (MR !394 Stage 10, package 2A.1) so
each source file stays inside the 500-LOC budget. ``session_preflight`` re-exports
every public name here, so no caller import changed. Behaviour, signatures and
return shapes are identical; the liveness gate lives in ``session_gate`` and the
store-backed binding resolution in ``session_binding_resolver``.
"""

from __future__ import annotations

from typing import Any


# Step-input / config field names that hold a vault session key. (Intentionally
# excludes a bare ``session_id`` — that name is used elsewhere as a non-vault
# correlation id, and treating it as a vault key would spuriously 409 a run.)
_SESSION_FIELDS = {"session_ref", "auth_key"}

# Map a session-input field name → the fetch capability that consumes it. The
# tax-reconciliation activities (live_fetch.py) read these exact input names, so
# the binding map at run-start can be derived purely from the convention without
# parsing step templates. ``*`` keys cover the list form (``*_session_keys``).
_FETCH_CAPABILITY_BY_FIELD = {
    "cqt_session_key": "fetch.cqt",
    "cqt_session_keys": "fetch.cqt",
    "bi_session_key": "fetch.bi",
    "einvoice_session_key": "fetch.einvoice",
}

# Map a fetch CAPABILITY → the canonical ``source_system`` slug (cqt_portal /
# bi_report / einvoice). This is the AUTHORITATIVE signal: it's the same
# capability the runtime binds a session to at run-start (``_bind_run_sessions``
# resolves ``collect_session_capabilities`` → ``find_by_capability``). A step
# declaring one of these capabilities WILL call ``_read_session_state`` and so
# genuinely needs that portal login. Keyed on capability so ``derive_required_
# sessions`` can detect a need even when the step uses a generic/templated
# session-key field name that the field-name fallback wouldn't catch.
_SOURCE_SYSTEM_BY_CAPABILITY = {
    "fetch.cqt": "cqt_portal",
    "fetch.bi": "bi_report",
    "fetch.einvoice": "einvoice",
}

# Map a session-input FIELD NAME → the canonical ``source_system`` slug that the
# /sessions API and portal-catalog use (cqt_portal / bi_report / einvoice). Used
# as a FALLBACK to the capability signal above: keyed on the FIELD presence
# (template or concrete), so the workflow detail API can tell the run-new page
# which portal logins a flow requires WITHOUT the inputs being bound yet. Both
# the scalar (``*_session_key``) and list (``*_session_keys``) forms map to the
# same slug. Derived DRY from ``_FETCH_CAPABILITY_BY_FIELD`` ∘
# ``_SOURCE_SYSTEM_BY_CAPABILITY`` so the field→capability→slug chain stays in
# lockstep with the runtime binding.
_SOURCE_SYSTEM_BY_FIELD = {
    field: _SOURCE_SYSTEM_BY_CAPABILITY[cap] for field, cap in _FETCH_CAPABILITY_BY_FIELD.items()
} | {
    # The list form (``*_session_keys``) isn't in the capability map (the binding
    # map uses the scalar key) but must still gate; mirror the scalar's slug.
    "cqt_session_keys": "cqt_portal",
    "bi_session_keys": "bi_report",
    "einvoice_session_keys": "einvoice",
}

# NOTE on generic session fields (``session_key`` / ``session_ref`` /
# ``auth_key``): these are intentionally NOT a standalone trigger here. A step
# that genuinely reads a portal session via a generic/templated key (e.g.
# ``{"capability": "fetch.cqt", "inputs": {"session_key": "${session_key}"}}``)
# is detected by the CAPABILITY signal below, which is authoritative. A bare
# generic field with NO fetch capability belongs to recording replay (binds at
# capture, not a portal login), so it must NOT gate a run — that is what keeps a
# generic node-graph at ``[]`` (no over-gating).

# Step-keys whose value names the step's capability / bound activity. The
# capability signal is the AUTHORITATIVE one (it's what the runtime binds on), so
# ``derive_required_sessions`` scans these to find ``fetch.cqt/bi/einvoice`` (or
# their bound activity names) regardless of how the session key is spelled.
_CAPABILITY_KEYS = {"capability", "capability_id", "activity"}

# Bound activity name → fetch capability (the live_fetch activities the per-portal
# fetch workers run). Lets a step that declares only ``"activity": "fetch_cqt_
# sources"`` (no explicit capability field) still resolve to its portal.
_CAPABILITY_BY_ACTIVITY = {
    "fetch_cqt_sources": "fetch.cqt",
    "fetch_tax_sources": "fetch.cqt",  # composite — at minimum reads CQT
    "fetch_bi_source": "fetch.bi",
    "fetch_einvoice_sources": "fetch.einvoice",
}

#: The generic fetch capability a live op declares when it reads a portal with the
#: RUNNER's own login session (HR-07b R-5): the registered live capability's
#: ``session_role``. The portal is the op's ``params.params.portal`` (a ``source_system``
#: slug) — no per-portal field name, no access-method string here (the live capability
#: registry is the one source).
PORTAL_API_CAPABILITY = "fetch.portal_api"


def _portal_need(node: dict) -> dict | None:
    """``{"source_system", "capability", "op_id"}`` when ``node`` is a ``fetch`` op with
    ``source == "live"`` whose registered capability ``needs_session`` with
    ``session_role == fetch.portal_api`` and names a portal; otherwise ``None``."""
    params = node.get("params")
    if node.get("kind") != "fetch" or not isinstance(params, dict) \
            or params.get("source") != "live":
        return None
    from .session_vault_catalog import normalize_source_system
    from .specs.live_capabilities import live_capability

    cap = live_capability(params.get("access_method"))
    if cap is None or not cap.needs_session or cap.session_role != PORTAL_API_CAPABILITY:
        return None
    inner = params.get("params")
    portal = normalize_source_system(inner.get("portal")) if isinstance(inner, dict) else ""
    if not portal:
        return None  # an unconfigured op: the live-config validation fails it loud
    return {"source_system": portal, "capability": cap.session_role, "op_id": node.get("id")}


def _scan_portal_needs(definition: Any, inputs: dict | None) -> list[dict]:
    """Every portal-session need of ``definition``, deduped by ``source_system``
    (first-seen op wins). ``inputs`` given ⇒ guard-aware: a node whose ``guard`` is falsy
    for ``inputs`` (it auto-skips at runtime) contributes nothing, like
    :func:`required_sessions_for_inputs`; a malformed guard gates (fail-closed)."""
    if inputs is not None:
        from .workflow import _eval_guard  # module-level pure fn, import-safe
    found: dict[str, dict] = {}

    def scan(node: Any) -> None:
        if isinstance(node, dict):
            guard_expr = node.get("guard")
            if inputs is not None and isinstance(guard_expr, str) and guard_expr:
                try:
                    if not _eval_guard(guard_expr, inputs):
                        return
                except Exception:  # noqa: BLE001 - malformed guard ⇒ gate (fail-closed)
                    pass
            need = _portal_need(node)
            if need:
                found.setdefault(need["source_system"], need)
            for v in node.values():
                scan(v)
        elif isinstance(node, list):
            for x in node:
                scan(x)

    scan(definition)
    return list(found.values())


def portal_session_needs(definition: Any) -> list[dict]:
    """The portals whose login session a definition's live fetch ops read as the runner
    (structural, guard-blind): ``[{"source_system", "capability", "op_id"}]``."""
    return _scan_portal_needs(definition, None)


def portal_session_needs_for_inputs(definition: Any, inputs: dict) -> list[dict]:
    """:func:`portal_session_needs` for THIS submission — guard-aware like
    :func:`required_sessions_for_inputs`."""
    return _scan_portal_needs(definition, inputs or {})


def portal_for_capability(capability: str) -> str | None:
    """Map a fetch capability (``fetch.cqt/bi/einvoice``) → its canonical
    ``source_system`` slug (``cqt_portal``/``bi_report``/``einvoice``), or None for
    a non-fetch capability. Public accessor so callers (run-start fail-fast gate)
    don't reach into the module-private table directly."""
    return _SOURCE_SYSTEM_BY_CAPABILITY.get(capability)


def collect_session_capabilities(*sources: Any) -> dict[str, str]:
    """Map each referenced session key → the fetch capability that uses it.

    Drives run-start worker binding (R-03 live_fetch cutover): the resolved
    capability is looked up in the worker registry to find the per-portal fetch
    worker the session must be bound to. Only fields in
    ``_FETCH_CAPABILITY_BY_FIELD`` are considered — generic session_ref/auth_key
    refs are out (they belong to recording replay, which binds at capture)."""
    mapping: dict[str, str] = {}

    def scan(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                cap = _FETCH_CAPABILITY_BY_FIELD.get(k)
                if cap and isinstance(v, str) and v and not v.startswith("${"):
                    mapping[v] = cap
                elif cap and isinstance(v, list):
                    for x in v:
                        if isinstance(x, str) and x and not x.startswith("${"):
                            mapping[x] = cap
                else:
                    scan(v)
        elif isinstance(node, list):
            for x in node:
                scan(x)

    for src in sources:
        scan(src)
    return mapping


def collect_session_keys(*sources: Any) -> set[str]:
    """Recursively gather vault session keys referenced in run inputs / a
    workflow definition. Matches fields named session_ref/auth_key,
    any ``*_session_key`` (scalar) or ``*_session_keys`` (list).

    Template expressions like ``${cqt_session_key || session_key}`` that appear
    in workflow definition step-inputs are skipped — those are placeholders
    resolved at runtime, not actual vault keys.
    """
    keys: set[str] = set()

    def _is_template(v: str) -> bool:
        """Return True if value is a DSL template expression, not a real key."""
        return v.startswith("${")

    def scan(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if (
                    isinstance(v, str)
                    and v
                    and not _is_template(v)
                    and (k in _SESSION_FIELDS or k.endswith("session_key"))
                ):
                    keys.add(v)
                elif isinstance(v, list) and k.endswith("session_keys"):
                    keys.update(x for x in v if isinstance(x, str) and x and not _is_template(x))
                else:
                    scan(v)
        elif isinstance(node, list):
            for x in node:
                scan(x)

    for src in sources:
        scan(src)
    return keys


def _step_capability(node: dict) -> str | None:
    """Resolve the fetch capability a step declares, the AUTHORITATIVE signal the
    runtime binds on. Reads an explicit capability field (``capability`` /
    ``capability_id``) or maps a bound activity name (``activity``) via
    ``_CAPABILITY_BY_ACTIVITY``. Returns ``fetch.cqt/bi/einvoice`` or ``None``."""
    for key in _CAPABILITY_KEYS:
        v = node.get(key)
        if not isinstance(v, str) or not v:
            continue
        if v in _SOURCE_SYSTEM_BY_CAPABILITY:
            return v
        mapped = _CAPABILITY_BY_ACTIVITY.get(v)
        if mapped:
            return mapped
    return None


def derive_required_sessions(definition: Any) -> list[dict]:
    """Derive the portal logins a workflow needs from its DEFINITION.

    PRIMARY signal — STEP CAPABILITY / ACTIVITY (issue #8 Defect B fix): a step
    declaring ``capability``/``capability_id`` ``fetch.cqt/bi/einvoice`` (or the
    bound activity ``fetch_cqt_sources`` / ``fetch_bi_source`` /
    ``fetch_einvoice_sources``) WILL read that portal session at runtime — even
    when its session-key input is a generic/templated ref like ``${session_key}``
    that the field-name pass below can't see. This is the authoritative binding
    the runtime itself uses (``_bind_run_sessions`` → ``find_by_capability``), so
    matching on it closes the "said not needed but is needed" silent failure.

    FALLBACK signal — session-key FIELD NAMES: the original behaviour, matching a
    typed ``*_session_key(s)`` field's presence (template or concrete value) to a
    slug via ``_SOURCE_SYSTEM_BY_FIELD``. Covers a definition that names a typed
    field without an explicit capability.

    Returns a DEDUPED list of ``{"source_system": <slug>}`` (slugs:
    ``cqt_portal`` / ``bi_report`` / ``einvoice``) in a stable order. A definition
    with NO fetch capability AND no typed session-key field → ``[]`` (the generic
    team-built node-graph case → the run-new page does NOT gate on sessions). A
    bare generic ``session_ref``/``auth_key`` on a step WITHOUT a fetch capability
    likewise stays ``[]`` (no over-gating — those belong to recording replay).

    Entity granularity (HNI/HCM/per-DAG) is intentionally NOT inferred here —
    the answer is only "does this flow need cqt/bi/einvoice at all".
    """
    found: list[str] = []  # preserve first-seen order, dedupe below
    seen: set[str] = set()

    def add(slug: str | None) -> None:
        if slug and slug not in seen:
            seen.add(slug)
            found.append(slug)

    def scan(node: Any) -> None:
        if isinstance(node, dict):
            # PRIMARY: this step's fetch capability/activity (authoritative).
            cap = _step_capability(node)
            if cap:
                add(_SOURCE_SYSTEM_BY_CAPABILITY.get(cap))
            for k, v in node.items():
                # FALLBACK: a typed session-key field name → its slug.
                add(_SOURCE_SYSTEM_BY_FIELD.get(k))
                # Recurse into the value regardless — nested defs may hold more.
                scan(v)
        elif isinstance(node, list):
            for x in node:
                scan(x)

    scan(definition)
    for need in portal_session_needs(definition):
        add(need["source_system"])
    return [{"source_system": slug} for slug in found]


def required_sessions_for_inputs(definition: Any, inputs: dict) -> list[dict]:
    """Guard-aware variant of :func:`derive_required_sessions` for the run-start
    fail-fast gate (issue #8 Defect B / P0 over-gating fix).

    ``derive_required_sessions`` is STRUCTURAL / guard-blind by design — it
    reports every portal a flow *can* use so the workflow-detail page can render
    the full session picker. The run-start gate, however, must only require a
    portal session for fetch steps that will ACTUALLY run for THIS submission.
    Both shipped tax-reconciliation templates guard every fetch step with
    ``guard: live_mode == true``; in the DEFAULT upload (file) mode
    (``live_mode == false``) those steps auto-skip at runtime
    (``workflow.py`` guard check) and read NO portal session, so requiring a
    login there is a false 409.

    This function mirrors the detection of ``derive_required_sessions`` but, for
    any step node carrying a ``guard`` that evaluates falsy against ``inputs``,
    DOES NOT contribute that step's portal (it would auto-skip). Steps with no
    guard, or a guard that passes, gate exactly as before. The guard is evaluated
    with the SAME evaluator the runtime uses (``workflow._eval_guard`` against the
    top-level run inputs, which is how ``vars_`` is seeded), so the gate's view of
    "will this step run" matches the workflow body's.

    Returns the same deduped ``[{"source_system": <slug>}]`` shape (stable order).
    A generic node-graph with no fetch capability → ``[]`` (no over-gating). When
    a guarded fetch step's guard fails it is skipped; the typed session-key
    FIELD-NAME fallback on that same step node is likewise suppressed so an
    upload-mode submission that still names typed keys doesn't gate.
    """
    from .workflow import _eval_guard  # module-level pure fn, import-safe

    found: list[str] = []
    seen: set[str] = set()

    def add(slug: str | None) -> None:
        if slug and slug not in seen:
            seen.add(slug)
            found.append(slug)

    def scan(node: Any) -> None:
        if isinstance(node, dict):
            guard_expr = node.get("guard")
            # A step whose guard evaluates falsy against the run inputs auto-skips
            # at runtime → the whole step (its capability, its typed session-key
            # inputs, and any nested sub-steps) reads no portal session, so it must
            # NOT gate. Skip the entire node subtree in that case. (Default upload
            # mode: live_mode==false makes every tax-recon fetch step auto-skip.)
            if isinstance(guard_expr, str) and guard_expr:
                try:
                    if not _eval_guard(guard_expr, inputs):
                        return
                except Exception:  # noqa: BLE001 - a malformed guard must not
                    # crash the gate; fall through to gating (fail-closed: better
                    # an actionable 409 than a silent mid-run session failure).
                    pass
            cap = _step_capability(node)
            if cap:
                add(_SOURCE_SYSTEM_BY_CAPABILITY.get(cap))
            for k, v in node.items():
                add(_SOURCE_SYSTEM_BY_FIELD.get(k))
                scan(v)
        elif isinstance(node, list):
            for x in node:
                scan(x)

    scan(definition)
    for need in portal_session_needs_for_inputs(definition, inputs):
        add(need["source_system"])
    return [{"source_system": slug} for slug in found]


def browser_recording_worker_ids(definition: Any) -> set[str]:
    """Worker ids of the definition's ai_generated steps whose spec carries a
    browser-recording fetch op (``source=recording`` + ``access_method=browser_recording``).

    These workers authenticate by replaying a TAUGHT browser session; their login
    session is bound at CAPTURE (not run-start), so they are intentionally absent from
    ``collect_session_capabilities`` / ``derive_required_sessions`` (no run-wizard
    gate → the team stays one-click). The run still needs the capture-time binding
    threaded into ``_session_worker_map`` so the replay reads the right session — that
    is what ``browser_recording_bindings`` does."""
    out: set[str] = set()
    steps = definition.get("steps") if isinstance(definition, dict) else None
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        spec = (
            (step.get("config") or {}).get("skill_spec")
            if isinstance(step.get("config"), dict)
            else None
        )
        if not isinstance(spec, dict):
            continue
        for op in spec.get("operations") or []:
            p = op.get("params") or {} if isinstance(op, dict) else {}
            if (
                op.get("kind") == "fetch"
                and p.get("source") == "recording"
                and p.get("access_method") == "browser_recording"
            ):
                aid = spec.get("skill_id")
                if aid:
                    out.add(str(aid))
    return out


def definition_fetch_capabilities(definition: Any) -> set[str]:
    """The set of fetch CAPABILITIES (``fetch.cqt/bi/einvoice``) a definition's steps
    declare — the AUTHORITATIVE binding signal (``_step_capability``, the same one the
    runtime binds on). Used to map a scheduled run's fetch needs to the per-portal
    fetch WORKERS via the registry (``find_by_capability``). A definition with no fetch
    step → empty set."""
    caps: set[str] = set()

    def scan(node: Any) -> None:
        if isinstance(node, dict):
            cap = _step_capability(node)
            if cap:
                caps.add(cap)
            for v in node.values():
                scan(v)
        elif isinstance(node, list):
            for x in node:
                scan(x)

    scan(definition)
    if portal_session_needs(definition):
        caps.add(PORTAL_API_CAPABILITY)
    return caps
