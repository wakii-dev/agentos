"""Source-name resolution + input-ref wiring helpers for the deterministic intake builder.

Split out of ``intake_builder.py`` to keep that module under the 500-LOC code guardrail.
These are the pure functions ``build_from_mapped`` uses to decide HOW each transform wires
to its producer(s): the first-transform source-capacity table (R-07 honesty guard), the
display-name → produced-output aliasing a ReconcilePicker fill needs, and the explicit
input-ref resolution that turns a linear chain into a multi-branch DAG. Pure data, no I/O.
"""
from __future__ import annotations

from typing import Any

from ._intake_build_parts import slugify
from .intake_schema import is_buildable_transform

#: Max INPUT sources a FIRST transform's op can read (the linear default hands the first
#: transform ALL confirmed sources). ``None`` = unlimited (merge takes an ``input_ref``
#: list). A first transform handed MORE confirmed sources than its op reads would SILENTLY
#: ignore the extras at run (the op only reads its ``input_ref``/params refs) — that silent
#: data drop violates the map-or-refuse honesty invariant (R-07), so the build REFUSES.
_FIRST_TRANSFORM_SOURCE_CAPACITY: dict[str, int | None] = {
    "merge": None,      # join/concat — consumes ALL inputs (input_ref list)
    "reconcile": 2,     # left_ref + right_ref exactly
    "aggregate": 1,     # single input table
    "transform": 1,     # single input table (filter)
}


def _norm_name(value: str) -> str:
    """Case/whitespace-fold a name for tolerant source-name matching (NOT a slug — keeps
    diacritics so "Cổng BI" and "cổng  bi" both match, mirroring a human typing it)."""
    return " ".join(str(value).split()).casefold()


def infer_source_ref(
    referenced: set[str], columns_by_source: dict[str, list[str]] | None
) -> str | None:
    """R-3 (spec intake-branch-wiring-trial-gate) — deterministic from_ref inference.

    Return the UNIQUE source whose KNOWN sampled header contains ALL of a branch step's
    ``referenced`` columns → its display-name; else ``None`` (0 or ≥2 matching sources, or
    no referenced columns / no known headers). STRICT (all referenced cols ⊆ exactly one
    source's header) so it NEVER mis-infers — an ambiguous or header-unknown case (e.g. a
    portal source whose columns are not sampled at build) stays ``None`` → the caller keeps
    the source_choice draft for the user to pick. Pure + deterministic (``columns_by_source``
    is insertion-ordered → a stable single match). Never raises."""
    if not referenced or not columns_by_source:
        return None
    matches = [
        name for name, cols in columns_by_source.items()
        if cols and referenced <= {str(c) for c in cols}
    ]
    return matches[0] if len(matches) == 1 else None


def _register_source_name(
    name_to_output: dict[str, str], display_name: Any, node_id: str, out_name: str
) -> None:
    """Register the aliases by which a reconcile's left/right may NAME a source so they
    resolve to the source's produced output ref. A user-facing ReconcilePicker shows the
    source DISPLAY name ("BI FPTShop"); the build wires the produced ``<slug>_data`` ref.
    We index the output under: the raw display-name, its case/space-normalized form, the
    node id (== source slug), and the slug itself — all → the same ``out_name`` — so any
    of those spellings the user/FE supplies resolves. The produced ``out_name`` maps to
    itself too (a left/right already naming the ref is a no-op pass-through)."""
    keys = {out_name, node_id}
    if isinstance(display_name, str) and display_name.strip():
        raw = display_name.strip()
        keys.add(raw)
        keys.add(_norm_name(raw))
        keys.add(slugify(raw, fallback=node_id))
    for key in keys:
        if key:
            name_to_output[key] = out_name


def _resolve_source_name_refs(
    verb: str, params: dict[str, Any], source_name_to_output: dict[str, str]
) -> dict[str, Any]:
    """Rewrite a reconcile's ``left``/``right`` (and ``left_ref``/``right_ref``) that NAME
    a source by its display-name into the source's produced output ref (Issue-1 root fix).

    Returns a SHALLOW-copied params dict (never mutates the caller's intake — determinism +
    no-mutate invariant) with each source-display-name ref swapped to its ``<slug>_data``
    output; a ref that is already a produced output / unknown token passes through
    unchanged (the downstream gate then reports an honest, friendly issue). A non-reconcile
    verb (no left/right) returns the params as-is (shallow-copied for consistency)."""
    if verb != "reconcile" or not isinstance(params, dict):
        return dict(params) if isinstance(params, dict) else {}
    out = dict(params)
    for key in ("left_ref", "right_ref", "left", "right"):
        val = out.get(key)
        if not isinstance(val, str) or not val.strip():
            continue
        resolved = source_name_to_output.get(val.strip()) or source_name_to_output.get(
            _norm_name(val)
        )
        if resolved:
            out[key] = resolved
    return out


def _multi_input_refs(
    verb: str, params: dict[str, Any], output_to_node: dict[str, str]
) -> list[str] | None:
    """Explicit input references for a transform → the producer outputs to wire from +
    declare as inputs; else None (the linear single-prev default applies).

    Two cases:
      * a 2-input ``reconcile`` whose ``left_ref``/``right_ref`` name KNOWN prior outputs
        (e.g. join-out vs group-out) → wire from both (without this the gate rejects the
        unresolved second ref);
      * the MULTI-BRANCH DAG case (R-real-BRD): ANY transform that NAMES its single input
        via ``input_ref``/``from`` pointing at a known producer output — a RAW SOURCE or an
        earlier transform — RE-READS that producer instead of the prior transform's output.
        This is what lets independent branches build (e.g. a GOM-filter and a Thu-filter
        both reading the same raw source, then a reconcile combining them), which the linear
        single-prev default cannot express.
    """
    if verb in ("reconcile", "join", "merge"):
        # 2-input fan-in named explicitly (intake-dag-wiring R-1): reconcile has always
        # used left_ref/right_ref; join/merge gain the SAME handling so a mid-chain join of
        # two branch tails wires both producers (additive — a join WITHOUT left/right still
        # falls through to the single-input / linear path below, unchanged).
        left = params.get("left_ref") or params.get("left")
        right = params.get("right_ref") or params.get("right")
        if (
            isinstance(left, str) and isinstance(right, str) and left != right
            and left in output_to_node and right in output_to_node
        ):
            return [left, right]
        # merge/join may instead carry an explicit input_ref LIST of ≥2 producers.
        lst = params.get("input_ref")
        if (
            verb in ("join", "merge") and isinstance(lst, list) and len(lst) >= 2
            and all(isinstance(x, str) and x in output_to_node for x in lst)
        ):
            return list(lst)
        if verb == "reconcile":
            return None
    explicit = params.get("input_ref") or params.get("from")
    if isinstance(explicit, str) and explicit in output_to_node:
        return [explicit]
    return None


def resolve_output_ref(
    output: dict[str, Any],
    step_output: dict[str, str],
    source_name_to_output: dict[str, str],
    output_to_node: dict[str, str],
) -> tuple[str | None, str | None, str | None]:
    """Resolve a DELIVERABLE's optional ``from_ref`` → ``(input_ref, producer_node, issue)``.

    The output-branch analogue of ``normalize_transform_refs`` (intake-dag-wiring): a report
    may NAME the producer it reads — a source display-name or a prior step id ``"Tn"`` (the
    SAME vocabulary transforms use) — so a BRANCHED process routes each report to its OWN
    producer instead of every report collapsing onto the terminal (last) transform. That
    collapse is the empty-main-report defect: a main "summary BY X" report and a side-branch
    QC report both wired to the last (QC, near-empty) step.

    Returns:
      * ``(None, None, None)``  — ``from_ref`` ABSENT → caller uses the terminal default
        (back-compat: a linear single-output process is byte-identical to before).
      * ``(ref, node, None)``   — resolved to a known producer output + its node.
      * ``(None, None, issue)`` — present but UNRESOLVABLE → a friendly refusal (R-4: never
        silently fall back to the terminal, which would wire the wrong/empty data).

    Pure + deterministic (string lookups only); never mutates its inputs.
    """
    fr = output.get("from_ref") if isinstance(output, dict) else None
    if not isinstance(fr, str) or not fr.strip():
        return None, None, None
    token = fr.strip()
    ref = (
        step_output.get(token)
        or source_name_to_output.get(token)
        or source_name_to_output.get(_norm_name(token))
    )
    if ref and ref in output_to_node:
        return ref, output_to_node[ref], None
    name = (output.get("name") if isinstance(output, dict) else None) or "Báo cáo"
    return None, None, (
        f"Kết quả '{name}' tham chiếu nguồn/bước '{fr}' không tồn tại — "
        f"hãy nối lại đầu vào (from_ref)."
    )


def output_branch_tap_steps(
    outputs: Any, transforms: Any, confirmed: set[str]
) -> set[str]:
    """The intake step-ids (``"Tn"``, 1-based) that are SIDE-BRANCH TAPS (intake-dag-wiring,
    output branch). A tap is a transform an OUTPUT reads DIRECTLY via ``from_ref`` that is NOT
    the main-backbone TERMINAL (the LAST confirmed-buildable transform — the step the primary
    output resolves to). The builder must wire a tap WITHOUT advancing the linear backbone, so a
    QC/validation filter (referenced only by a side output, with no ref of its own) no longer
    chains INTO — and empties — the main compute chain (the reported revenue-pipeline defect).

    The output ``from_ref`` set is read the SAME way Pass 3 / :func:`resolve_output_ref` read it
    (a source display-name or a prior step id ``"Tn"``); only the ``"Tn"`` step-ids can match a
    transform here. The terminal is the LAST transform that is both CONFIRMED (``transforms[i]``
    in ``confirmed``) and buildable (mirrors the Pass-2 wire test exactly), so a referenced step
    at a LOWER index is a tap and the terminal itself never is. GENERIC: keyed purely on the
    ``from_ref`` ↔ step-id structure — no column names, shop codes, or use-case markers.

    Returns the set of tap step-ids. The caller ANDs each loop step with ``explicit_refs is
    None`` — a transform carrying its OWN explicit ref keeps the explicit-wiring path and is
    never a tap. Pure + deterministic (string/index lookups only); never mutates its inputs."""
    out_list = outputs if isinstance(outputs, list) else []
    tr_list = transforms if isinstance(transforms, list) else []
    referenced = {
        o["from_ref"].strip()
        for o in out_list
        if isinstance(o, dict)
        and isinstance(o.get("from_ref"), str)
        and o["from_ref"].strip()
    }
    if not referenced:
        return set()
    # The terminal = the LAST confirmed-buildable transform (Pass-2 wire test parity:
    # confirmed ref + a registered op kind). In-order scan → the highest qualifying index.
    terminal_idx = -1
    for idx, tr in enumerate(tr_list):
        if not isinstance(tr, dict):
            continue
        if f"transforms[{idx}]" not in confirmed:
            continue
        if not is_buildable_transform(str(tr.get("op") or "").strip()):
            continue
        terminal_idx = idx
    return {
        f"T{idx + 1}"
        for idx in range(len(tr_list))
        if f"T{idx + 1}" in referenced and idx < terminal_idx
    }


def normalize_transform_refs(
    tr: dict[str, Any],
    params: dict[str, Any],
    step_output: dict[str, str],
    source_name_to_output: dict[str, str],
    source_head: dict[str, str] | None = None,
    forked_sources: set[str] | None = None,
    output_lineage: dict[str, str | None] | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Translate a transform's TOP-LEVEL intake refs into the PARAMS keys the wiring reads.

    The extractor emits ``from_ref`` (single-input ops) and ``left_ref``/``right_ref``
    (join/reconcile) at the transform top level; each value is a SOURCE display-name or a
    prior step id ``"Tn"`` (1-based intake order). This resolves each token to the produced
    output ref and writes it into ``params`` (``input_ref`` / ``left_ref`` / ``right_ref``)
    so the existing ``_multi_input_refs`` wiring picks it up. Returns ``(new_params, issue)``:
    ``issue`` is ``None`` on success or when the transform carries no refs; a token that
    resolves to NOTHING (unknown source / future-or-skipped step) → a friendly refusal
    string (R-4 — never silently fall back to linear-prior, which would wire wrong data).
    Pure + deterministic (string lookups only), shallow-copies params (no-mutate invariant).

    LINEAGE-AWARE source resolution (spec intake-source-ref-lineage): when ``source_head`` is
    supplied, a reference to a SOURCE resolves to that source's current branch HEAD — the
    latest transform that LINEARLY extended it — instead of the raw bytes. This carries the
    prior custom steps on a source (e.g. an added ``KEY_ID`` column) into a later join/
    reconcile, so correctness no longer depends on how the LLM happened to wire it (raw vs
    step). A FORKED source (``raw`` ∈ ``forked_sources`` — read by >1 branch, so its "current
    state" is ambiguous) is a FAIL-LOUD: refuse and tell the user to wire the exact step
    (``Tn``) they mean, rather than silently pick one branch (deferred: explicit source
    binding UI). A source with no prior transform resolves to raw (unchanged).
    """
    out = dict(params) if isinstance(params, dict) else {}
    if not isinstance(tr, dict):
        return out, None

    def _resolve(token: Any, follow_head: bool = False) -> tuple[str | None, bool]:
        """``(resolved_output | None, is_forked)``. ``is_forked`` ⇒ a source whose branch
        forked (ambiguous head) → caller fails loud with a wire-the-step message.

        ``follow_head`` (spec intake-source-ref-lineage — the fan-in branch-follow): when a
        FAN-IN input (``left_ref``/``right_ref``) names a prior STEP ``Tn``, resolve to the
        CURRENT HEAD of the branch that step belongs to — so a later LINEAR step inserted on
        that branch (e.g. a dedup/group added before the join) is CONSUMED, not silently
        bypassed. Only a single-source, UN-forked branch follows its head (an ambiguous/forked
        head keeps the explicit step — no guessing); a merged output (lineage ``None``) stays
        literal. A step already AT its branch head resolves to itself → no behaviour change for
        a clean chain. ``from_ref`` (single-input) keeps literal step resolution."""
        if not isinstance(token, str) or not token.strip():
            return None, False
        t = token.strip()
        if t in step_output:  # "T3" → the output of intake step #3
            out = step_output[t]
            if (
                follow_head and source_head is not None and output_lineage is not None
            ):
                src = output_lineage.get(out)
                if src is not None and not (forked_sources and src in forked_sources):
                    return source_head.get(src, out), False  # branch head (= out if unchanged)
            return out, False
        raw = source_name_to_output.get(t) or source_name_to_output.get(_norm_name(t))
        if raw is None:
            return None, False
        if source_head is not None:
            if forked_sources and raw in forked_sources:
                return None, True  # ambiguous branch head → fail loud (wire the step)
            return source_head.get(raw, raw), False  # the source's current branch head
        return raw, False

    def _unknown(ref: str, slots: str) -> str:
        return (f"Bước '{op}' tham chiếu nguồn/bước '{ref}' không tồn tại — "
                f"hãy nối lại đầu vào ({slots}).")

    def _forked(ref: str) -> str:
        return (f"Bước '{op}' đọc nguồn '{ref}' đã bị tách thành nhiều nhánh — không rõ "
                f"lấy bản nào. Hãy nối đầu vào tới đúng bước (ví dụ 'T3') bạn muốn dùng.")

    op = tr.get("op")
    left_ref, right_ref, from_ref = tr.get("left_ref"), tr.get("right_ref"), tr.get("from_ref")
    has_left = isinstance(left_ref, str) and left_ref.strip()
    has_right = isinstance(right_ref, str) and right_ref.strip()
    if has_left and has_right:
        left_out, left_fork = _resolve(left_ref, follow_head=True)
        right_out, right_fork = _resolve(right_ref, follow_head=True)
        if left_fork or right_fork:
            return out, _forked(left_ref if left_fork else right_ref)
        if left_out is None or right_out is None:
            return out, _unknown(left_ref if left_out is None else right_ref, "left_ref/right_ref")
        out["left_ref"], out["right_ref"] = left_out, right_out
        return out, None
    if isinstance(from_ref, str) and from_ref.strip():
        resolved, is_fork = _resolve(from_ref)
        if is_fork:
            return out, _forked(from_ref)
        if resolved is None:
            return out, _unknown(from_ref, "from_ref")
        out["input_ref"] = resolved
        return out, None
    return out, None


__all__ = [
    "_FIRST_TRANSFORM_SOURCE_CAPACITY", "_norm_name", "_register_source_name",
    "_resolve_source_name_refs", "_multi_input_refs", "normalize_transform_refs",
    "resolve_output_ref", "output_branch_tap_steps", "infer_source_ref",
]


def init_source_lineage(
    source_producers: list[tuple[str, str]],
) -> tuple[dict[str, str], dict[str, str | None], set[str]]:
    """Initial per-source lineage state (spec intake-source-ref-lineage).

    ``source_head`` maps a source's raw output → its current branch head (init: itself);
    ``output_lineage`` maps every produced output → the raw source it descends from (None
    once it merges ≥2 sources); ``forked_sources`` collects raw outputs read by >1 branch
    (ambiguous head → a source-name ref to them fails loud). Lets a reference to a SOURCE
    resolve to that source's CURRENT head (the latest transform that linearly extended it),
    so prior custom steps on a source flow into a later join/reconcile."""
    head: dict[str, str] = {out: out for out, _ in source_producers}
    lineage: dict[str, str | None] = {out: out for out, _ in source_producers}
    return head, lineage, set()


def advance_source_lineage(
    inrefs: list[Any],
    out_name: str,
    source_head: dict[str, str],
    output_lineage: dict[str, str | None],
    forked_sources: set[str],
) -> None:
    """Advance per-source lineage after wiring one transform (mutates in place).

    A SINGLE-input transform reading a source's CURRENT head extends it linearly → its
    output becomes the new head. Reading a NON-head output of a source (a 2nd branch, or the
    raw source after its head advanced) FORKS it → a later source-name ref fails loud. A
    multi-input (join/reconcile) output descends from ≥2 sources → lineage None."""
    if len(inrefs) == 1:
        only_ref = inrefs[0]
        src = output_lineage.get(only_ref) if isinstance(only_ref, str) else None
        if src is not None:
            output_lineage[out_name] = src
            if source_head.get(src) == only_ref:
                source_head[src] = out_name          # linear extension → advance head
            else:
                forked_sources.add(src)              # branch/fork → head now ambiguous
        else:
            output_lineage[out_name] = None
    else:
        output_lineage[out_name] = None
