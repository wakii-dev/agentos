"""Re-ground the composer's OWN op params when the structured rules change (T-14).

Spec: ``docs/specs/v3-stage3-unblock.html`` §Open Questions câu 10 = **A** (B chọn
2026-10-19) · ledger ``TD-0554``. Harness component: **Context** (rules §0 — ground the
step in the rules + the real header) + **Validation** (the activate gate keeps refusing
whatever cannot be grounded).

The gap this closes. ``business_rules[].check`` (O-1a / T-1) is read at COMPOSE time:
``reconcile.tolerance``, the ``transform rename`` bridge and the ``detect`` predicate are
all pure functions of the rules + the files' real headers. In 2 of 5 real teach runs
(``ts_a4689bd5a0a6``, ``ts_b3a66f48bba2``) the model recorded the check AFTER the team was
already built, so those three params kept their rule-less scaffold (``tolerance=0``,
``compare_fields=[]``, ``expr: True``) and the activation gate blocked NEEDS_REFINEMENT —
with nothing in the system that would ever recompute them. Asking the model to remember to
call ``build_team`` again is the wrong layer (rules §0 invariant 2); this module is the
deterministic harness answer: when the analysis is written, every op the COMPOSER generated
and NOBODY has touched is re-derived from the new analysis, and every op a human or the
model edited by hand is left exactly as it is.

How "untouched" is decided — two readings, never a guess:

1. **The stamp (new sessions).** Each op the composer emits carries
   ``provenance.synth = {by: 'composer', params_hash: <sha256 of its params>}``
   (:func:`synth_provenance`, stamped in ``team_compose._build_op_chain``). The op is still
   the composer's own iff the hash of its CURRENT params still matches. A hand edit changes
   the params, so the hash stops matching — positive evidence, not an assumption.
   ``provenance`` is the op-level lineage object the op schema ALREADY declares open
   (``operation_kinds.schema.json`` ``$defs/operation.provenance``), so this adds no op-level
   key: the strict ``additionalProperties: false`` at op level stays satisfied and no
   contract/validator/FE round-trip changes.
2. **The baseline (sessions built before the stamp existed).** The composer is pure and
   deterministic, so re-composing the OLD analysis with the SAME uploaded samples
   reproduces, byte for byte, the ops that session was built from. An un-stamped op whose
   params equal that baseline IS the composer's output; anything else was edited and is left
   alone. This is the generic form of "equals the composer's rule-less output" — no
   hardcoded scaffold shapes to drift (rules §3.2).

What it then does, in ONE shared place, calling the canonical composer (never a copy of its
logic — rules §13.1.3):

* **params only** — same steps, new numbers: each untouched op takes the freshly composed
  params for the SAME ``skill_id`` + op ``id``, provided the WIRING is identical. An op whose
  wiring moved is skipped: writing ``compare_fields=['so_tien']`` onto a reconcile whose
  right side still spells it ``so_tien_ghi`` would be silently wrong at run time, so the
  honest outcome is to leave it and let the gate report (rules §0 invariant 4).
* **structural** — when the new rules add or remove a step (the ``rename`` bridge appears or
  disappears) AND the whole team is still exactly as the composer built it, the team is
  rebuilt THROUGH the composer. ``skill_id``s are deterministic (``op_{idx}_{kind}``), so a
  step that still exists keeps its id; the user's canvas positions and node config are
  carried over. Membership is re-asserted with the write door's own invariant, so an
  incoherent rebuild is declined rather than shipped.
* **nothing** — any other mix (a step was added/removed by hand, the composer refuses, the
  graph is not the one the composer built): no change. The gate keeps refusing, which is a
  resolvable state the user is told about.

Pure compute + deterministic (no LLM, no I/O), so :func:`reground_analysis_change` runs
INSIDE the write door's row lock — same transaction, same CAS, same trial invalidation as
any other draft change.
"""
from __future__ import annotations

import hashlib
import json
import logging
from copy import deepcopy
from typing import Any, Iterator

from .sample_source_binding import read_uploaded_samples

logger = logging.getLogger("agentos.runtime.ai.reground")

#: Sub-key of an op's ``provenance`` carrying the composer's synth stamp. Lives INSIDE
#: ``provenance`` (the op schema's open lineage object) so no new op-level key is minted.
SYNTH_KEY = "synth"
#: ``provenance.synth.by`` — who generated the params. Only the composer's own output is
#: ever re-grounded; a stamp from anywhere else is treated as hand-written.
SYNTH_BY_COMPOSER = "composer"

#: Params that are WIRING, not rules: which output this op reads. They are the composer's
#: too, but a change in them means the CHAIN moved, which params-only may not follow.
_WIRING_PARAM_KEYS = ("left_ref", "right_ref")

#: The draft fields a re-ground may write — all canonical ``mutate_draft`` fields.
REGROUND_FIELDS: tuple[str, ...] = ("skill_specs", "current_graph", "team_proposal")

_OpKey = tuple[str, str]


# ── The stamp ────────────────────────────────────────────────────────────────


def params_fingerprint(params: Any) -> str:
    """Stable sha256 of an op's ``params`` (canonical JSON: sorted keys, no whitespace).

    Deterministic across processes for every JSON-able param shape the op schema allows;
    an unexpected non-JSON value falls back to its ``repr`` rather than raising, because a
    fingerprint failure must never block a draft write (it only costs a re-ground)."""
    blob = json.dumps(
        params if isinstance(params, dict) else {},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=repr,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def synth_provenance(base: dict[str, Any] | None, params: Any) -> dict[str, Any]:
    """``base`` provenance plus the synth stamp for ``params`` — what the composer passes
    to ``op_to_skill``. Call it with the op's FINAL params (after the wiring refs are
    merged in), otherwise the stamp describes params that were never persisted."""
    prov = dict(base or {})
    prov[SYNTH_KEY] = {"by": SYNTH_BY_COMPOSER, "params_hash": params_fingerprint(params)}
    return prov


def _stamp_of(op: dict[str, Any]) -> dict[str, Any] | None:
    """The op's synth stamp, or ``None`` when it carries none (pre-stamp session / an op
    the composer never produced)."""
    prov = op.get("provenance")
    stamp = prov.get(SYNTH_KEY) if isinstance(prov, dict) else None
    if not isinstance(stamp, dict) or stamp.get("by") != SYNTH_BY_COMPOSER:
        return None
    return stamp


def op_is_pristine(op: dict[str, Any], baseline_op: dict[str, Any] | None = None) -> bool:
    """Is ``op`` still exactly what the composer generated?

    A stamped op is judged ONLY by its stamp: the hash either still describes its params
    (untouched) or it does not (edited) — a baseline coincidence may not override that.
    An un-stamped op falls back to ``baseline_op``, the op the composer produces for the
    PREVIOUS analysis; equal params mean the composer wrote them, anything else (including
    "no baseline to compare with") means hands off."""
    if not isinstance(op, dict):
        return False
    stamp = _stamp_of(op)
    if stamp is not None:
        return str(stamp.get("params_hash") or "") == params_fingerprint(op.get("params"))
    if not isinstance(baseline_op, dict):
        return False
    return op.get("params") == baseline_op.get("params")


def _restamp(op: dict[str, Any]) -> None:
    """Re-stamp ``op`` for its CURRENT params, in place — so the op it just became stays
    recognisable as the composer's on the NEXT rule change (idempotence)."""
    prov = op.get("provenance")
    op["provenance"] = synth_provenance(prov if isinstance(prov, dict) else {}, op.get("params"))


# ── Spec/op indexing ─────────────────────────────────────────────────────────


def _iter_ops(specs: list[dict[str, Any]]) -> Iterator[tuple[_OpKey, dict[str, Any]]]:
    """``((skill_id, op_id), op)`` for every op of every spec — the op dicts themselves,
    so a caller holding a deep copy can mutate them in place."""
    for spec in specs:
        if not isinstance(spec, dict):
            continue
        skill_id = str(spec.get("skill_id") or "")
        for op in spec.get("operations") or []:
            if isinstance(op, dict):
                yield (skill_id, str(op.get("id") or op.get("kind") or "")), op


def _ops_by_key(specs: list[dict[str, Any]] | None) -> dict[_OpKey, dict[str, Any]]:
    return {key: op for key, op in _iter_ops(list(specs or []))}


def _skill_ids(specs: list[dict[str, Any]] | None) -> set[str]:
    return {str(s.get("skill_id") or "") for s in (specs or []) if isinstance(s, dict)}


def _node_ids(graph: dict[str, Any] | None) -> set[str]:
    return {str(n.get("id") or "") for n in ((graph or {}).get("nodes") or [])
            if isinstance(n, dict) and n.get("id")}


def _wiring(op: dict[str, Any]) -> tuple[Any, ...]:
    """The op's data-flow binding: which output(s) it reads. Compared BEFORE params are
    copied, because new params that assume a step the chain does not have are silently
    wrong at run time."""
    params = op.get("params") if isinstance(op.get("params"), dict) else {}
    refs = op.get("input_ref")
    refs = tuple(refs) if isinstance(refs, list) else refs
    return (refs, *(params.get(key) for key in _WIRING_PARAM_KEYS))


# ── Composition (the ONE canonical path, run twice: baseline + target) ───────


def _compose(analysis: Any, tenant_id: str, samples: list[Any]) -> dict[str, Any] | None:
    """The composer's deterministic team for ``analysis``, or ``None`` when it refuses.

    Calls ``team_compose.compose_team_from_analysis`` with the SAME arguments the build
    door uses (``propose_team`` → composer, no ``name``: the composed specs/graph/cards are
    name-independent), so the baseline run reproduces the built team byte for byte. Lazy
    import — ``team_compose`` imports this module for the stamp."""
    if not isinstance(analysis, dict) or not analysis:
        return None
    from .team_compose import compose_team_from_analysis

    try:
        result = compose_team_from_analysis(analysis, tenant_id=tenant_id, samples=samples)
    except Exception as exc:  # noqa: BLE001 - see below
        # EVERY exception, not a type list: the analysis is MODEL-written and only
        # shape-checked (``chat_requirement_change.prepare_analysis`` asserts "is a dict"
        # plus the required KEYS, never the value shapes), so an analysis the composer
        # chokes on reaches this call — e.g. ``data_sources`` as prose instead of a list
        # raises AttributeError in ``spec_inputs._is_generated_source``. Here that is a
        # REFUSAL ("cannot state the composer's answer"), and refusing degrades to
        # "no re-ground" — the activate gate keeps blocking, which the user can resolve.
        # Letting it escape would make a BEST-EFFORT enhancement fail the user's analysis
        # write inside the row lock (rules §0 invariant 4: degrade-to-resolvable).
        logger.warning("reground: composer raised: %r", exc, exc_info=True)
        return None
    if not result.get("ok"):
        logger.info("reground: composer refused (%s)", result.get("issues"))
        return None
    return result["data"]


# ── Structural rebuild (a step appears / disappears) ─────────────────────────


def _is_rebuildable(
    specs: list[dict[str, Any]], graph: dict[str, Any],
    target: dict[str, Any], baseline: dict[str, Any] | None,
) -> bool:
    """May the whole team be re-composed? Only when the new rules really do change the
    STEPS, and the team is still, in every respect we can check, the one the composer
    built: same skills as the baseline composition, same graph nodes as the baseline
    graph, and every single op untouched. Anything else keeps the user's team."""
    if baseline is None:
        return False
    current_ids = _skill_ids(specs)
    if current_ids != _skill_ids(baseline.get("skill_specs")):
        return False  # a skill was added/removed by hand — never replace it
    if current_ids == _skill_ids(target.get("skill_specs")):
        return False  # same steps → params-only is the whole job
    if _node_ids(graph) != _node_ids(baseline.get("current_graph")):
        return False  # the canvas is not the composer's — rewiring it is the user's call
    base_ops = _ops_by_key(baseline.get("skill_specs"))
    return all(op_is_pristine(op, base_ops.get(key)) for key, op in _iter_ops(specs))


def _carry_node_state(fresh: dict[str, Any], persisted: dict[str, Any]) -> dict[str, Any]:
    """The freshly composed graph with the user's own canvas state carried over: each
    surviving node keeps its dragged ``position`` and its ``data.config``. Parallel groups
    are recomputed with the SAME helper the graph-ops write door uses, so the composer's
    empty placeholder does not erase them."""
    from .orchestration_designer import _find_parallel_groups

    out = deepcopy(fresh)
    prior = {str(n.get("id") or ""): n for n in (persisted.get("nodes") or [])
             if isinstance(n, dict)}
    for node in out.get("nodes") or []:
        old = prior.get(str(node.get("id") or ""))
        if not isinstance(old, dict):
            continue
        if isinstance(old.get("position"), dict):
            node["position"] = deepcopy(old["position"])
        config = (old.get("data") or {}).get("config")
        if isinstance(config, dict) and config:
            node.setdefault("data", {})["config"] = deepcopy(config)
    edges = [{"source": e["source"], "target": e["target"]}
             for e in (out.get("edges") or [])
             if isinstance(e, dict) and e.get("source") and e.get("target")]
    # Node ids in GRAPH order, exactly as ``build_graph_operations_patch`` passes them:
    # ``_find_parallel_groups`` preserves its input order inside each group, so feeding a
    # sorted set here would make the SAME graph serialize different ``parallel_groups``
    # depending on which write door last touched it.
    out["parallel_groups"] = _find_parallel_groups(
        [str(n["id"]) for n in (out.get("nodes") or [])
         if isinstance(n, dict) and n.get("id")],
        edges,
    )
    return out


def _structural_patch(
    draft: dict[str, Any], target: dict[str, Any], graph: dict[str, Any],
) -> dict[str, Any]:
    """Replace specs + graph + proposal with the freshly composed team (``{}`` if the
    rebuild would not be coherent). The proposal keeps the shape the build door persists
    (``skills`` / ``new_types_needed`` / ``orchestration``) so every reader is unchanged."""
    from services.api.teams_draft_mutations import DraftInvariantError, assert_membership_coherent

    specs = deepcopy(target.get("skill_specs") or [])
    fresh_graph = _carry_node_state(target.get("current_graph") or {}, graph)
    proposal = {
        **(draft.get("team_proposal") or {}),
        "skills": deepcopy(target.get("skills") or []),
        "new_types_needed": deepcopy(target.get("new_types_needed") or []),
        "orchestration": {"edges": deepcopy(fresh_graph.get("edges") or []),
                          "parallel_groups": deepcopy(fresh_graph.get("parallel_groups") or [])},
    }
    try:
        assert_membership_coherent(fresh_graph, specs, proposal)
    except DraftInvariantError as exc:
        logger.warning("reground: declined structural rebuild (%s)", exc)
        return {}
    return {"skill_specs": specs, "current_graph": fresh_graph, "team_proposal": proposal}


# ── Params-only re-ground (same steps, new numbers) ─────────────────────────


def _params_patch(
    draft: dict[str, Any], specs: list[dict[str, Any]], target: dict[str, Any],
    baseline: dict[str, Any] | None, graph: dict[str, Any],
) -> dict[str, Any]:
    """Copy the freshly composed params onto every untouched op whose wiring is unchanged.
    ``{}`` when nothing moved — which is also what makes a second pass a no-op."""
    target_ops = _ops_by_key(target.get("skill_specs"))
    base_ops = _ops_by_key((baseline or {}).get("skill_specs"))
    out = deepcopy(specs)
    changed = False
    for key, op in _iter_ops(out):
        fresh = target_ops.get(key)
        if fresh is None or not op_is_pristine(op, base_ops.get(key)):
            continue
        if _wiring(op) != _wiring(fresh) or op.get("params") == fresh.get("params"):
            continue
        op["params"] = deepcopy(fresh.get("params") or {})
        _restamp(op)
        changed = True
    if not changed:
        return {}
    from services.api.teams_draft_mutations import project_specs_to_proposal

    return {"skill_specs": out,
            "team_proposal": project_specs_to_proposal(
                draft.get("team_proposal") or {}, out, graph or None)}


# ── Public doors ────────────────────────────────────────────────────────────


def _reground(
    draft: dict[str, Any], specs: list[dict[str, Any]], old_analysis: Any, new_analysis: Any,
) -> dict[str, Any]:
    """The re-ground itself. :func:`reground_draft` owns the error boundary around it."""
    samples = read_uploaded_samples(draft)
    tenant_id = str(draft.get("tenant_id") or "")
    target = _compose(new_analysis, tenant_id, samples)
    if target is None:
        return {}
    baseline = _compose(old_analysis, tenant_id, samples)
    graph = draft.get("current_graph") if isinstance(draft.get("current_graph"), dict) else {}
    if _is_rebuildable(specs, graph, target, baseline):
        return _structural_patch(draft, target, graph)
    return _params_patch(draft, specs, target, baseline, graph)


def reground_draft(
    draft: dict[str, Any], *, old_analysis: Any, new_analysis: Any,
) -> dict[str, Any]:
    """The patch that re-grounds ``draft``'s composer-generated ops onto ``new_analysis``.

    ``draft`` is the draft state the new analysis lands in (specs / graph / proposal /
    uploaded samples); ``old_analysis`` is the analysis the team was built from and is used
    ONLY to re-derive the baseline for un-stamped (pre-T-14) ops. Returns a subset of
    :data:`REGROUND_FIELDS`, or ``{}`` for "nothing to re-ground".

    NEVER raises, and that is load-bearing rather than defensive: this runs INSIDE
    ``mutate_draft``'s row lock as a BEST-EFFORT enhancement of someone else's write, so any
    failure in here must cost the re-ground, never the user's analysis edit. The boundary is
    ONE guard at this door (not a type list at each internal call) because every path below
    — composing, the structural rebuild, the node carry-over, the proposal projection — is
    judging MODEL-written content, and "the harness could not re-derive the params" always
    degrades to the same resolvable state: the ops keep their scaffold and the activate gate
    keeps refusing with a cause the user is shown. Same shape as
    ``_chat_contract_feedback.contract_feedback`` and ``_intake_helpers.readiness_checklist``.
    Pinned by ``test_a_malformed_analysis_is_still_written_and_does_not_reground``."""
    from .process_ir.version import is_v1

    if not is_v1(draft):
        return {}  # teach-compose-v2 R-14: a v2 draft's ops come from its IR, never from v1
    specs = [s for s in (draft.get("skill_specs") or []) if isinstance(s, dict)]
    if not specs:
        return {}  # nothing built yet — the build itself will read the new rules
    try:
        return _reground(draft, specs, old_analysis, new_analysis)
    except Exception:  # noqa: BLE001 - see the docstring: degrade, never block the write
        logger.warning(
            "reground: declined after an unexpected error; the draft is written unchanged",
            exc_info=True,
        )
        return {}


def reground_analysis_change(
    before: dict[str, Any], patch: dict[str, Any], fields: list[str],
) -> tuple[dict[str, Any], list[str]]:
    """``mutate_draft`` hook: widen an analysis-bearing patch with its re-ground.

    The ONE place this is wired (the transactional write door) is what makes a NEW analysis
    door impossible to forget — the chat refine tool, the atomic requirement-change tool and
    anything added later all pass through here, inside the row lock, on the freshly-read
    ``before`` blob, under the same version CAS and trial invalidation.

    The re-ground is computed against ``before`` ALREADY overlaid with ``patch``, so a
    writer that edits specs and the analysis in one commit (``apply_requirement_change``) has
    its hand edits seen as hand edits — they lose their stamp match and are left alone —
    while the untouched ops still follow the new rules. Re-ground wins over ``patch`` for the
    fields it returns, since it is derived from that very patch state."""
    new_analysis = patch.get("analysis")
    if not isinstance(new_analysis, dict):
        return patch, fields
    extra = reground_draft(
        {**before, **patch}, old_analysis=before.get("analysis"), new_analysis=new_analysis,
    )
    if not extra:
        return patch, fields
    return {**patch, **extra}, list(fields) + [k for k in extra if k not in fields]


__all__ = [
    "REGROUND_FIELDS", "SYNTH_BY_COMPOSER", "SYNTH_KEY", "op_is_pristine",
    "params_fingerprint", "reground_analysis_change", "reground_draft", "synth_provenance",
]
