"""Definition-shaping + publish-gate-bridge helpers for the intake dry-run (R-06).

Split out of ``_intake_dry_run.py`` to hold that orchestration module under the
500-LOC file guardrail. This is the cohesive "definition → (proposal / graph /
gate-status)" group:

  * ``resolve_definition`` — resolve the runnable ``WorkflowDefinition`` to dry-run
    from the persisted IntakeSpec (last built, else a fresh deterministic rebuild);
  * ``definition_has_recording_fetch`` — whether a built definition contains a
    recording-fetch agent (the canonical detector the publish gate trusts);
  * ``gate_trial_status_from_dry_run`` — distil a GREEN dry-run of a FETCH-LESS team
    into a publish-gate-satisfying Mode-B trial summary;
  * ``definition_to_proposal_and_graph`` — shape a built definition into the
    ``(team_proposal, current_graph)`` pair ``trial_runner.run_real_trial`` consumes.

``_intake_dry_run.py`` re-exports every name here (``from ._intake_definition import …``)
so its existing importers (``_intake_dry_run_exec``, ``_intake_activate_bridge``, the
gate tests) keep working UNCHANGED. Pure compute (no request/store) — safe under
``asyncio.to_thread``.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

logger = logging.getLogger("agentops.api.routes_intake")


def dry_run_gate_signature(definition: dict | None) -> str | None:
    """A stable signature of a definition's RUNNABLE op-chain — every spec-backed step's
    ``agent_spec.operations`` (keyed by step id). This is EXACTLY what a green dry-run
    verified; cosmetic fields (workflow_id / name / domain) are excluded, so two
    definitions with the SAME chain share a signature.

    Used to make the fetch-less dry-run publish-gate verdict DURABLE: the dry-run persists
    this signature; the activate publish-gate honors a reset ``trial_status`` only when the
    activate-candidate definition's signature MATCHES (a wizard re-propose / graph-touch
    that does NOT change the chain keeps the verdict; a REAL chain edit changes the
    signature → the gate correctly demands re-verification, no stale-green). Returns
    ``None`` for a non-dict / chain-less definition (→ never satisfies the gate). Pure."""
    if not isinstance(definition, dict):
        return None
    ops: list[dict[str, Any]] = []
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("agent_spec")
        if isinstance(spec, dict):
            ops.append({"id": step.get("id"), "operations": spec.get("operations")})
    if not ops:
        return None
    blob = json.dumps(ops, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def dry_run_verification_fingerprint(
    definition: dict | None, spec: dict | None,
    golden: dict[str, Any] | None = None,
) -> str | None:
    """Bind a green verdict to the runnable chain, source samples and golden input."""
    signature = dry_run_gate_signature(definition)
    if signature is None:
        return None
    from ._source_sample_manifest import source_sample_fingerprint

    payload = {
        "definition_signature": signature,
        "source_samples": source_sample_fingerprint(spec),
        "golden": golden,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


# ── -1. Resolve the built definition from the persisted IntakeSpec ────────────


def resolve_definition(
    spec: dict | None,
    tenant_id: str,
    name: str,
    sample_header: list[str] | None = None,
) -> dict[str, Any]:
    """Resolve the runnable ``WorkflowDefinition`` to dry-run from the persisted IntakeSpec.

    RC-1: when the dry-run supplies the REAL uploaded ``sample_header``, ALWAYS rebuild from
    the intake GROUNDED against THAT header (Excel-letters + fuzzy names resolved by the
    SAME ``ground_columns`` helper the confirm/build path uses) — so the dry-run and the
    build can never disagree on the column set, and the per-op exec + column gate see the
    resolved columns. An AMBIGUOUS column ref fails LOUD here (``{ok: False, issues:[…]}``),
    never a silently-picked wrong column (RC-2).

    Without a ``sample_header`` (the publish-gate-bridge path) it prefers the LAST built
    definition, else a fresh deterministic rebuild from ``(intake, mapped)`` grounded against
    the columns the user already SAMPLED. Returns ``{ok: True, definition}`` when buildable,
    or ``{ok: False, issues}`` when the build correctly REFUSES (missing params / ambiguous
    column) — the readiness the user must resolve BEFORE a dry-run can run. Mirrors the
    confirm endpoint's build path so the dry-run never diverges from what activate would run.
    """
    if not isinstance(spec, dict) or not isinstance(spec.get("intake"), dict):
        return {"ok": False, "issues": ["Chưa có intake để chạy thử — hãy chạy POST /intake trước."]}

    from services.api._intake_column_gate import (
        ground_columns, known_sample_columns, sample_columns_by_source, sample_sheets_by_source,
    )
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = spec["intake"]
    mapped = spec.get("mapped") or {}
    # R-3: per-source sampled headers so the builder can INFER a branch step's source from
    # its referenced columns (unique-match), reducing manual source_choice picks. Portal/
    # unsampled sources simply have no entry → inference stays None (safe degrade).
    src_cols = sample_columns_by_source(spec)
    # spec excel-multi-sheet-selection: sampled sheet inventory per source → sheet binding.
    src_sheets = sample_sheets_by_source(spec)
    has_op_chain = isinstance(intake.get("transforms"), list) and bool(intake["transforms"])

    # RC-1: when the dry-run supplies the REAL uploaded header AND the intake carries the
    # op-chain (the POST /intake → confirm flow), rebuild from the intake GROUNDED against
    # THAT header (Excel-letters + fuzzy names resolved by the SAME ``ground_columns`` the
    # confirm/build path uses) — so the dry-run and the build can never disagree on the
    # column set, and the per-op exec + column gate see the resolved columns. An AMBIGUOUS
    # column ref fails LOUD here (never a silently-picked wrong column, RC-2).
    if sample_header and has_op_chain:
        grounded, ground_issues = ground_columns(intake, sample_header)
        if ground_issues:
            return {"ok": False, "issues": ground_issues}
        result = build_from_mapped(
            grounded, mapped, tenant_id=tenant_id, name=name, source_columns=src_cols,
            source_sheets=src_sheets,
        )
        if not result.get("ok"):
            return {"ok": False, "issues": list(result.get("issues") or [])}
        return {"ok": True, "definition": result["definition"],
                "unresolved": list(result.get("unresolved") or [])}

    # A directly-persisted built definition (confirm-built, or a test-seeded def with no
    # intake op-chain to rebuild from) → use it as-is (its columns are already concrete).
    definition = spec.get("definition")
    if isinstance(definition, dict) and definition.get("steps"):
        return {"ok": True, "definition": definition,
                "unresolved": list(spec.get("unresolved") or [])}

    # Not built yet → rebuild from the intake grounded against the header we have (the real
    # dry-run header if given, else the columns already sampled at confirm). Fail-loud on an
    # ambiguous ref / a build refusal (the readiness the user must resolve first).
    grounded, ground_issues = ground_columns(intake, sample_header or known_sample_columns(spec))
    if ground_issues:
        return {"ok": False, "issues": ground_issues}
    result = build_from_mapped(
        grounded, mapped, tenant_id=tenant_id, name=name, source_columns=src_cols,
        source_sheets=src_sheets,
    )
    if not result.get("ok"):
        return {"ok": False, "issues": list(result.get("issues") or [])}
    return {"ok": True, "definition": result["definition"],
            "unresolved": list(result.get("unresolved") or [])}


def definition_has_recording_fetch(definition: dict[str, Any] | None) -> bool:
    """Whether a built ``WorkflowDefinition`` contains a recording-fetch agent.

    Reuses the CANONICAL deterministic detector ``derive_required_sessions`` (the same
    predicate the trial Mode-B gate + run-form session check use) rather than re-scanning
    ops by hand — a team is "fetch-less" iff that yields no browser-replay session. A
    malformed definition fails CLOSED (treated AS HAVING a fetch) so the dry-run can never
    short-circuit the recording verification on an input it could not understand."""
    if not isinstance(definition, dict):
        return True
    try:
        from services.runtime.ai.spec_workflow import derive_required_sessions

        return bool(derive_required_sessions(definition))
    except Exception:  # noqa: BLE001 - detection failure → fail closed (assume a fetch)
        logger.warning("recording-fetch detection failed — treating as fetch-backed", exc_info=True)
        return True


def _golden_diff_passes(golden: dict[str, Any] | None) -> bool:
    """True iff an R-10 golden diff is a FULL keyed-tolerant match (the acceptance bar).

    A golden ``expected`` output is an OBJECTIVE oracle: the composed chain's terminal
    frame must equal it (within the keyed-tolerant diff's numeric tolerance + accent/
    format folding) to count as verified. PASS requires ``match_pct == 100`` AND no
    missing/extra/value-differ rows AND no ``key_error`` (a wrong key column is a non-
    answer, never a pass). Anything else is a fail-LOUD mismatch. Defensive: a non-dict
    or absent ``match_pct`` is treated as NOT passing (never a false green)."""
    if not isinstance(golden, dict):
        return False
    if golden.get("key_error"):
        return False
    mp = golden.get("match_pct")
    if mp is None:
        return False
    try:
        if float(mp) < 100.0:
            return False
    except (TypeError, ValueError):
        return False
    # match_pct == 100 already implies these are empty, but assert it explicitly so a
    # future change to the % formula can never let a surfaced discrepancy slip through.
    return not (golden.get("missing") or golden.get("extra") or golden.get("value_differs"))


def gate_trial_status_from_dry_run(
    spec: dict | None, tenant_id: str, name: str, data: dict[str, Any]
) -> dict[str, Any] | None:
    """For a FETCH-LESS team, distil a GREEN dry-run into a publish-gate-satisfying
    Mode-B trial summary — else ``None`` (the gate is left untouched).

    A file-based intake team (all uploads + transforms + report, NO recording-fetch) has
    NO browser fetch to make "real", so a Mode-B replay trial can never go green for it
    (its synthetic-fixture roots lack the real columns). The intake DRY-RUN, however, runs
    the SAME chained interpreter on the user's UPLOADED REAL sample, per-op — for such a
    team a green dry-run IS the strongest possible pre-publish verification. So when the
    dry-run is green (``ok`` AND ``overall_status == 'pass'``) AND the built definition has
    NO recording-fetch agent, we emit the EXACT shape ``_summarize_trial`` produces for a
    real Mode-B pass (``real_pass=True / any_simulated=False / overall_status='pass'``).

    Returns ``None`` (so the gate is NOT satisfied) when:
      * the dry-run is not green (``ok`` false or ``overall_status != 'pass'``) — a failed
        or simulated/partial dry-run NEVER satisfies the gate; or
      * an EXPECTED golden output was supplied (R-10) and the keyed-tolerant golden diff
        did NOT fully match (``match_pct`` < 100, a ``key_error``, or any missing/extra/
        value-differ row). A green op-run that produces the WRONG output (e.g. a wrong
        extracted column_map / tolerance) MUST NOT satisfy the publish gate just because
        every op executed without raising — that would be silent-WRONG. The golden is the
        objective acceptance oracle; a mismatch is fail-LOUD (gate untouched, no false
        green). Absent golden (no ``expected`` uploaded) leaves this branch a no-op; or
      * the team HAS a recording-fetch agent — that team STILL requires the real Mode-B
        recording verification (the dry-run cannot fetch). Fail-closed on any detect error.
    """
    if not data.get("ok") or data.get("overall_status") != "pass":
        return None
    # R-10 fail-loud acceptance gate: when an expected golden output was supplied, the
    # composed chain's terminal frame MUST match it (100% keyed-tolerant) to satisfy the
    # publish gate — never silent-wrong on a green-but-wrong op-run.
    golden = (data.get("preview") or {}).get("golden")
    if golden is not None and not _golden_diff_passes(golden):
        return None
    resolved = resolve_definition(spec, tenant_id, name)
    if not resolved.get("ok"):
        return None
    if definition_has_recording_fetch(resolved["definition"]):
        return None
    per_agent = data.get("per_agent") or []
    # Mirror EXACTLY the gate-relevant fields `_summarize_trial` persists + the FE flag.
    return {
        "overall_status": "pass",
        "mode": "B",
        "real_pass": True,
        "any_simulated": False,
        "agents": [
            {"agent_id": a.get("agent_id"), "status": a.get("status"), "mode": a.get("mode")}
            for a in per_agent
        ],
        "had_sample": True,
        # Provenance marker (informational only; the gate reads the fields above): this
        # Mode-B verdict was satisfied by a green real-data dry-run, not a recording replay.
        "via": "intake_dry_run",
    }


def build_gate_persist_updates(
    spec: dict | None, tenant_id: str, name: str, gate_status: dict, prior_trial_status: dict | None,
    golden: dict[str, Any] | None = None,
    verified_definition: dict | None = None,
) -> dict[str, Any]:
    """The ``store.update`` kwargs that persist a GREEN fetch-less dry-run's publish-gate
    verdict: the Mode-B ``trial_status`` (merged over any prior mode_a) PLUS a DURABLE
    ``intake_dry_run_gate`` op-chain signature. The signature lets the verdict SURVIVE a
    later wizard propose/graph-op that resets ``trial_status`` — the activate publish-gate
    honors it when the activate-candidate chain is byte-identical (a real edit changes the
    signature → re-verify; no stale-green). Pure (the resolve is a deterministic rebuild)."""
    trial_status = dict(prior_trial_status or {})
    trial_status["mode_b"] = gate_status
    trial_status["latest"] = gate_status
    updates: dict[str, Any] = {"trial_status": trial_status}
    definition = verified_definition or resolve_definition(spec, tenant_id, name).get("definition")
    sig = dry_run_gate_signature(definition)
    if sig:
        updates["intake_dry_run_gate"] = {
            "signature": sig,
            "fingerprint": dry_run_verification_fingerprint(definition, spec, golden),
            "golden": golden,
        }
    return updates


# ── WorkflowDefinition → (proposal, graph) for the trial runner ───────────────


def definition_to_proposal_and_graph(
    definition: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Shape a built ``WorkflowDefinition`` into the ``(team_proposal, current_graph)``
    pair ``trial_runner.run_real_trial`` consumes:

      * ``team_proposal = {"agents": [{"id", "name", "agent_spec"}, …]}`` — one
        entry per spec-backed step (the ``config.agent_spec``);
      * ``current_graph = {"nodes": [{"id"}…], "edges": [{source,target}…]}`` —
        rebuilt from each step's ``depends_on`` so the runner topo-sorts correctly.

    Pure; only spec-backed steps (``type == "ai_generated"`` carrying an
    ``agent_spec``) become trial agents — a ``noop``/``approval`` step has no
    op-chain to run on the sample.
    """
    steps = definition.get("steps") or []
    agents: list[dict[str, Any]] = []
    node_ids: set[str] = set()
    edges: list[dict[str, str]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("agent_spec")
        sid = step.get("id")
        if not isinstance(spec, dict) or not sid:
            continue
        agents.append({"id": sid, "name": step.get("title") or sid, "agent_spec": spec})
        node_ids.add(sid)
        for dep in step.get("depends_on") or []:
            edges.append({"source": dep, "target": sid})
    nodes = [{"id": nid} for nid in node_ids]
    # Drop any edge whose endpoints are not both spec-backed nodes (a dep on a
    # noop step) so the runner's topo-sort never indegree-locks on a phantom node.
    edges = [e for e in edges if e["source"] in node_ids and e["target"] in node_ids]
    return {"agents": agents}, {"nodes": nodes, "edges": edges}


# ── Reconciliation detection → the dry-run row cap ────────────────────────────
# Moved here from ``_intake_dry_run`` (LOC guardrail); nothing outside that module
# used them. A reconciliation must read FULL inputs, because a 5k slice of each side
# makes almost every row look present-on-one-side-only — a truncation artefact the
# publish gate would otherwise read as a real verdict.


def _op_is_outer_join(op: Any) -> bool:
    """Whether ONE op is an OUTER join — the shape a reconciliation takes when it is
    expressed as ``join → derive(difference) → filter(≠0)`` instead of a ``reconcile`` op.

    An outer join exists PRECISELY to keep the rows present on only one side, so it is as
    strong a reconciliation signal as ``reconcile`` itself. Matches both the intake verb
    (``{op:'join', params:{how:'outer'}}``) and its lowered form
    (``{kind:'merge', params:{mode:'join', join_how:'outer'}}``), while REJECTING the
    upload fan-in ``merge{mode:'concat'}`` — that is not a join at all. Pure; never raises.
    """
    if not isinstance(op, dict):
        return False
    kind = str(op.get("kind") or op.get("op") or "").strip().lower()
    if kind not in ("merge", "join"):
        return False
    params = op.get("params") if isinstance(op.get("params"), dict) else {}
    mode = str(params.get("mode") or "").strip().lower()
    if kind == "merge" and mode and mode != "join":
        return False  # merge{mode:'concat'} — the upload fan-in, not a join
    how = str(params.get("join_how") or params.get("how") or "").strip().lower()
    return how == "outer"


def definition_is_reconciliation(definition: Any) -> bool:
    """True iff a built ``WorkflowDefinition`` reconciles — a ``reconcile`` op OR an
    OUTER join (see :func:`_op_is_outer_join`). Pure; a malformed shape → False."""
    if not isinstance(definition, dict):
        return False
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("agent_spec") or {}
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            if str(op.get("kind", "")).lower() == "reconcile" or _op_is_outer_join(op):
                return True
    return False


def spec_is_reconciliation(spec: dict | None) -> bool:
    """Whether the persisted IntakeSpec reconciles — via its CONFIRMED ``definition`` or,
    pre-confirm, the editable ``intake.transforms`` (the FE preset). Either means the
    dry-run must read FULL inputs so the verdict is honest."""
    if not isinstance(spec, dict):
        return False
    if definition_is_reconciliation(spec.get("definition")):
        return True
    intake = spec.get("intake")
    if isinstance(intake, dict):
        for t in intake.get("transforms") or []:
            if not isinstance(t, dict):
                continue
            if str(t.get("op", "")).lower() == "reconcile" or _op_is_outer_join(t):
                return True
    return False


def dry_run_row_cap(spec: dict | None) -> int:
    """The per-file row cap for THIS dry-run: the full-input ``RECONCILE_DRY_RUN_ROW_CAP``
    for a reconciliation (its match needs all rows; the 64MB size cap still bounds heap),
    else the default 5k slice cap for an ordinary logic-check dry-run."""
    from ._intake_dry_run_read import DRY_RUN_ROW_CAP, RECONCILE_DRY_RUN_ROW_CAP

    return RECONCILE_DRY_RUN_ROW_CAP if spec_is_reconciliation(spec) else DRY_RUN_ROW_CAP
