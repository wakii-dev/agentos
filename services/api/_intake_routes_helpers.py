"""Non-route helpers + request bodies for ``routes_intake`` (the structured-intake door).

Split out of ``routes_intake.py`` to hold that endpoint file under the 400-LOC
guardrail (the route stays the thin lane). This module carries only the pieces that
are NOT FastAPI ``@router`` handlers:

  * ``_INTAKE_FLAG`` — the per-tenant feature-flag key;
  * ``_intake_structured_enabled`` — flag resolution (default ON, opt-out; fail-safe ON);
  * ``_require_intake_session`` — flag-gate + tenant/owner session resolution;
  * ``IntakeBody`` / ``IntakeConfirmBody`` — the request bodies.

``routes_intake`` imports every name back (``from ._intake_routes_helpers import …``)
so its handlers are unchanged. No behaviour change — pure mechanical move.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .auth import Principal
from ._teams_helpers import _get_store, _get_tenant_id, _require_session

# Per-tenant feature flag (tenant_config key). Default ON (opt-out): structured intake
# is the standard teams/new front door; a per-tenant override can flip a tenant back to
# the legacy analyze→propose→activate wizard. Read through the config_flags door — NO
# os.environ in this routes module (config guardrail).
_INTAKE_FLAG = "intake.structured"

# Session blob key for the persisted IntakeSpec (R-09 editable SoT). Re-entering
# intake restores intake + mapped + overrides + the last built definition. Shared by
# the main router + the read/columns sub-router so both reference the SAME blob key.
_INTAKE_SPEC_KEY = "intake_spec"


def persist_intake_if_sample_unchanged(
    store: Any, session_id: str, tenant_id: str, expected_revision: int,
    spec: dict, extra: dict[str, Any] | None = None,
) -> None:
    """Prevent intake rebuild/confirm from overwriting a concurrent sample upload."""
    with store.locked_session(session_id, tenant_id) as locked:
        current = locked.data.get(_INTAKE_SPEC_KEY)
        revision = current.get("source_sample_revision", 0) if isinstance(current, dict) else 0
        if revision != expected_revision:
            raise HTTPException(409, {"error": "SOURCE_SAMPLE_STALE"})
        locked.merge({_INTAKE_SPEC_KEY: spec, **(extra or {})})


def _intake_structured_enabled(tenant_id: str) -> bool:
    """Whether the structured-intake endpoints are enabled for this tenant.

    Structured intake ("Cổng vào") is now the DEFAULT front door: a tenant with no
    explicit override resolves ON. A per-tenant ``tenant_config`` override still wins,
    so a tenant can be opted OUT (override ``false``). Fail-safe: a flag-read error
    falls back to the ON default — the layer is additive + low-risk, so a transient
    store blip must not silently drop the front door (mirrors ``routes_teams``)."""
    try:
        from .config_flags import _tenant_flag_override

        override = _tenant_flag_override(_INTAKE_FLAG, tenant_id)
    except Exception:  # noqa: BLE001 - opt-out flag: never crash on a flag read
        return True
    if override is not None:
        return override
    return True


def _require_intake_session(session_id: str, p: Principal) -> tuple[str, Any, dict]:
    """Resolve (tenant_id, store, session) for a flagged-ON tenant or refuse.

    The flag gate is checked FIRST: when ``intake.structured`` is OFF for the tenant
    these endpoints behave as if they do not exist (404) — additive, behind-the-flag.
    Then the team session is resolved with the SAME tenant + owner enforcement the
    rest of teams/new uses (404 unknown session, 403 cross-tenant / wrong owner).

    The flag check is resolved through the ``routes_intake`` module namespace at CALL
    time (``routes_intake._intake_structured_enabled``) so that the canonical patch
    point used by callers/tests stays exactly where it was BEFORE this helper was split
    out of ``routes_intake.py`` — a single source of truth all intake routers share
    (lazy import → no circular dependency at module load)."""
    from . import routes_intake as _routes_intake

    tenant_id = _get_tenant_id(p)
    if not _routes_intake._intake_structured_enabled(tenant_id):
        # Behind the flag: the route does not exist for this tenant.
        raise HTTPException(404, "not found")
    store = _get_store()
    sess = _require_session(session_id, tenant_id, store, actor=p.username)
    return tenant_id, store, sess


def dry_run_persist_updates(
    spec: dict | None, tenant_id: str, name: str, data: dict[str, Any], session: dict | None,
    golden: dict[str, Any] | None = None,
) -> "tuple[dict[str, Any], bool]":
    """Everything a finished dry-run must PERSIST → ``(store.update kwargs, gate_satisfied)``.

    Two independent side-effects, composed here so the route stays the thin lane and both
    land in ONE ``store.update``:

      * spec trial-sample-grounding T-2b (OQ-4 = 4-C) — the rows this dry-run read off the
        user's REAL upload heal a slot whose file entry has ``columns`` but no ``row_sample``
        (without it that slot's Mode-A trial keeps running on a fabricated frame, because the
        upload bytes are kept nowhere). The rows arrive on ``data["healed_row_samples"]``
        keyed by frame stem; that key is an INTERNAL channel and is POPPED here so it never
        reaches the API response.
      * the publish-gate bridge — a GREEN dry-run of a FETCH-LESS team satisfies the Mode-B
        gate (``gate_trial_status_from_dry_run`` decides, ``build_gate_persist_updates``
        shapes it + its durable op-chain signature). ``gate_satisfied`` tells the route to
        mark the response + the audit row.

    ``session`` is read-only (only ``trial_status``). Pure — no store/request touched; the
    caller owns the single write. ``({}, False)`` ⇒ nothing to persist."""
    from ._intake_definition import build_gate_persist_updates, gate_trial_status_from_dry_run
    from ._intake_sampling import heal_missing_row_samples

    healed_rows = data.pop("healed_row_samples", None) if isinstance(data, dict) else None
    verified_definition = data.pop("_verified_definition", None) if isinstance(data, dict) else None
    updates: dict[str, Any] = {}
    healed_spec = heal_missing_row_samples(spec, healed_rows)
    if healed_spec is not None:
        updates[_INTAKE_SPEC_KEY] = healed_spec
    _apply_join_group_proposal(spec, data, updates)
    gate_status = gate_trial_status_from_dry_run(spec, tenant_id, name, data)
    if gate_status is not None:
        prior = session.get("trial_status") if isinstance(session, dict) else None
        updates.update(build_gate_persist_updates(
            spec, tenant_id, name, gate_status, prior, golden, verified_definition,
        ))
    return updates, gate_status is not None


def _apply_join_group_proposal(
    spec: dict | None, data: dict[str, Any], updates: dict[str, Any],
) -> None:
    """hướng 2 — when the dry-run reported a REPEATED join key, propose the repair into the
    editable intake: a ``group`` by that key (amounts summed) inserted before the join.

    The dry-run already refused and NAMED the remedy; proposing it here means the op-chain
    editor SHOWS the step and the user confirms/adjusts it, rather than having their numbers
    silently rewritten (the contract ``intake_schema.ensure_fan_in`` established). Inserting
    renumbers the positional refs — see ``_intake_join_group_proposal``. The built definition
    is dropped because the chain changed, so the next confirm rebuilds instead of resurrecting
    the cartesian one. Idempotent, so re-running a dry-run never stacks duplicates. Mutates
    ``updates`` (and records the count on ``data``); no store/request touched."""
    import copy

    findings = data.get("join_key_duplicates") if isinstance(data, dict) else None
    if not findings or not isinstance(spec, dict):
        return
    from ._intake_join_group_proposal import propose_pre_join_groups

    base = updates.get(_INTAKE_SPEC_KEY)
    repaired = copy.deepcopy(base if isinstance(base, dict) else spec)
    inserted = propose_pre_join_groups(
        repaired.get("intake") or {}, findings, repaired.get("mapped"),
    )
    if not inserted:
        return
    repaired["definition"] = None
    updates[_INTAKE_SPEC_KEY] = repaired
    data["join_group_proposed"] = inserted


# ── Request bodies ────────────────────────────────────────────────────────────


class IntakeBody(BaseModel):
    """Source text for extraction. ``doc`` is the requirement doc / description.

    When omitted, the endpoint falls back to the text already on the session
    (the parsed uploaded file + typed description from ``from-requirement``), so a
    user who uploaded a doc can run intake without re-sending it."""

    doc: str = ""
    locale: str = "vi"


class IntakeConfirmBody(BaseModel):
    """User-confirmed overrides for the persisted MappedProposal (R-03 / R-03a).
    ``mapped`` is the FULL edited MappedProposal (FE round-trips the one from ``POST
    /intake`` with locked skill_type/tool/join_key/op + op-chain edits); omitted →
    the persisted proposal is used as-is. ``intake`` likewise overrides the persisted
    intake when the user edited a schema-level transform param. ``name`` falls back to
    the session name."""

    mapped: dict[str, Any] | None = None
    intake: dict[str, Any] | None = None
    name: str = ""
    # Reserved for a future partial-override merge; the FE sends the full ``mapped`` SoT.
    overrides: dict[str, Any] = Field(default_factory=dict)
    # Explicit build INTENT (default False). ``/intake/confirm`` is called for BOTH the
    # terminal "Dựng đội" build AND non-terminal staging (op-param edits, dry-run prep,
    # source-kind change) — the endpoint deterministically builds+persists in every case,
    # but only a genuine build should emit the ``intake_confirm`` phase_complete that the
    # FE treats as "team built → advance to Propose". Non-build confirms leave it False so
    # a config/dry-run on an already-buildable intake no longer spuriously advances the
    # wizard (the SSE listener would otherwise auto-jump the current AND any cross-tab
    # session). Set True ONLY by the user's explicit build actions.
    build_intent: bool = False
