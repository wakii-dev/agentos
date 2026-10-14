"""Header-aware column-ref resolution (RC-1 letters + RC-2 fuzzy names), fail-loud.

THE HOLE this closes: the doc→intake extractor (live LLM) binds columns by APPROXIMATE
names the user later confirms — an ABBREVIATION (``'Số HĐ Đỏ'`` for the real
``'Số Hóa Đơn Đỏ'``), a CASE/ACCENT variant (``'Doanh số thực'`` for ``'Doanh Số Thực'``),
or an Excel LETTER (``A``/``C``/``AC``). Nothing bound those to the REAL sampled header, so
the build + dry-run referenced phantom columns that crash at run time (RC-1/RC-2).

This module is the SINGLE shared resolver both the confirm/build path and the dry-run/
readiness path call (so they can NEVER disagree on the column set — the RC-1 root cause):

  * :func:`resolve_column_name` — bind ONE extracted column name to the actual sampled
    header by HIGH-CONFIDENCE normalized/fuzzy match (accent/case/space fold + token
    abbreviation/initialism). It is CONSERVATIVE + FAIL-LOUD: a unique high-confidence
    match is rewritten; an AMBIGUOUS match (≥2 plausible headers) is REFUSED with a clear
    issue (never a silent wrong column, RC-2); no confident match leaves the ref UNCHANGED
    (the existing ``intake_column_check.unresolved_columns`` gate then names it as
    absent — also fail-loud, just via the column-fidelity gate).

  * :func:`resolve_column_refs_in_transforms` — walk an intake transform chain, resolving
    EVERY column ref: Excel-LETTER by POSITION (reusing ``intake_letter_refs``), else
    fuzzy-by-NAME. Reuses the SAME ``resolve_transform_columns`` site-walker the letter
    resolver uses, so the two passes can never drift on which params carry column refs.
    Returns ``(new_transforms, issues)`` — a non-empty ``issues`` is a BLOCKING refusal.

Pure + deterministic, no I/O, no LLM. Token alignment is a hand-written greedy matcher
(stdlib ``re`` only). Safe to import from the mapper lane, the gate, the readiness
checklist, the dry-run, and tests alike.
"""
from __future__ import annotations

import re
from typing import Any

from services.runtime.text_utils import alnum_key_vi

# Import via the ``intake_column_check`` entry module (NOT ``intake_letter_refs`` directly):
# that module owns the established import order for the letter_refs↔column_check cycle and
# re-exports these names at its end, so importing them from HERE can never trip the cycle
# regardless of which module a caller imports first.
from .intake_column_check import (
    produced_columns,
    resolve_letter_ref,
    resolve_transform_columns,
    _remap_expr_letters,
)

# ── Fuzzy-match thresholds (deterministic constants — no env, no tuning at runtime) ──
#: Minimum token-alignment score for a fuzzy NAME match to be accepted at all. Below
#: this the ref is left UNCHANGED (the column-fidelity gate then names it absent).
_FUZZY_MIN_SCORE = 0.74
#: A second candidate within this margin of the best makes the match AMBIGUOUS → REFUSE
#: (fail-loud, never silently pick one of two plausible columns — the RC-2 invariant).
_FUZZY_AMBIGUOUS_MARGIN = 0.07
#: A prefix token-match requires BOTH tokens be at least this long (so a 3-char ref like
#: ``MAP`` never spuriously "prefix-matches" ``Mã …`` → ``ma`` — the silent-wrong class).
_MIN_PREFIX_LEN = 4

_TOKEN_SPLIT_RE = re.compile(r"[\s/_.\-,;:]+")


def _tokens(name: str) -> list[str]:
    """Fold a column name to its non-empty alnum tokens (accent/case-folded). ``'Số HĐ Đỏ'``
    → ``['so', 'hd', 'do']``; ``'Tỉnh/Thành Phố'`` → ``['tinh', 'thanh', 'pho']``."""
    return [t for t in (alnum_key_vi(p) for p in _TOKEN_SPLIT_RE.split(str(name))) if t]


def _initialism_span(rt: str, htoks: list[str], j: int) -> int:
    """If ``rt`` (a folded ref token) is the INITIALS of ``k`` consecutive header tokens
    starting at ``j`` (``'hd'`` == ``H``[óa] + ``Đ``[ơn]), return ``k``; else 0. Tries the
    shortest span whose leading characters spell ``rt`` exactly."""
    max_k = min(len(rt), len(htoks) - j)
    for k in range(2, max_k + 1):  # span ≥2 (a 1-token initial is just a prefix, handled below)
        if "".join(htoks[j + x][0] for x in range(k)) == rt:
            return k
    return 0


#: A fuzzy candidate must COVER at least this fraction of the header's tokens to qualify
#: (a 2-token ref aligning to only 2 of a 5-token header is too vague to bind confidently).
_MIN_COVERAGE = 0.5


def _token_align(ref: str, header_name: str) -> tuple[float, float] | None:
    """Greedy in-ORDER token alignment of ``ref`` onto ``header_name`` → ``(base, coverage)``
    or ``None`` when not every ref token aligns.

    ``base`` (0..1) is the alignment-quality mean: each ref token aligns to header tokens
    (in order) by fold-EQUAL (1.0), INITIALISM of ≥2 consecutive header tokens (0.8 — the
    ``HĐ`` = ``Hóa Đơn`` abbreviation) or a strong PREFIX (0.82, both ≥ :data:`_MIN_PREFIX_LEN`).
    ``coverage`` is the fraction of HEADER tokens the ref accounts for (1.0 = the ref fully
    explains the header — ``Số HĐ Đỏ`` ⇒ all of ``Số Hóa Đơn Đỏ``; <1.0 = the ref is a
    partial subset, e.g. ``Tổng tiền`` of ``Tổng tiền thuế``). Returns ``None`` if any ref
    token cannot align (no match) — so a spurious partial overlap is NOT a match."""
    rtoks, htoks = _tokens(ref), _tokens(header_name)
    if not rtoks or not htoks:
        return None
    i = j = 0
    strengths: list[float] = []
    consumed = 0
    while i < len(rtoks) and j < len(htoks):
        rt, ht = rtoks[i], htoks[j]
        if rt == ht:
            strengths.append(1.0)
            consumed += 1
            i += 1
            j += 1
            continue
        span = _initialism_span(rt, htoks, j)
        if span:
            strengths.append(0.8)
            consumed += span
            i += 1
            j += span
            continue
        if (
            len(rt) >= _MIN_PREFIX_LEN and len(ht) >= _MIN_PREFIX_LEN
            and (ht.startswith(rt) or rt.startswith(ht))
        ):
            strengths.append(0.82)
            consumed += 1
            i += 1
            j += 1
            continue
        j += 1  # this header token is an extra word — skip it
    if i < len(rtoks):
        return None  # a ref token never aligned → not a match
    base = sum(strengths) / len(strengths)
    coverage = consumed / len(htoks)
    return round(base, 4), round(coverage, 4)


def _dated_header_matches(ref: str, header: list[str]) -> list[str]:
    """Return headers equal to ``ref`` plus one ``dd/MM/yyyy`` suffix.

    This deliberately accepts only a three-token numeric date suffix. It therefore
    handles flattened weekly headers without turning ordinary partial names such as
    ``Tổng tiền`` into unsafe generic prefix matches.
    """
    rtoks = _tokens(ref)
    if not rtoks:
        return []
    matches: list[str] = []
    for name in header:
        htoks = _tokens(name)
        if htoks[:len(rtoks)] != rtoks or len(htoks) != len(rtoks) + 3:
            continue
        day, month, year = htoks[-3:]
        if len(day) == 2 and len(month) == 2 and len(year) == 4 and all(
            part.isdigit() for part in (day, month, year)
        ):
            matches.append(name)
    return matches


def resolve_column_name(ref: str, header: list[str]) -> tuple[str | None, str | None]:
    """Bind an extracted column ``ref`` to the REAL ``header`` (RC-2). Returns
    ``(resolved_name | None, issue | None)``:

      * ``(None, None)`` — ``ref`` is already an exact header column, OR no confident match
        (leave it UNCHANGED; the column-fidelity gate names it if truly absent);
      * ``(name, None)`` — a UNIQUE high-confidence match → rewrite ``ref`` → ``name``;
      * ``(None, issue)`` — AMBIGUOUS (≥2 plausible headers) → REFUSE with a clear VI issue
        (fail-loud, never silently pick one — the RC-2 invariant).

    Tiers: exact → accent/case/space FOLD-exact (unique) → token ABBREVIATION/initialism.
    A token match PREFERS a FULL-COVERAGE header (the ref explains ALL of the header's
    tokens); when no header is fully covered, partial matches that pass
    :data:`_MIN_COVERAGE` are candidates. Within the chosen tier, ≥2 candidates whose
    alignment quality is within :data:`_FUZZY_AMBIGUOUS_MARGIN` → AMBIGUOUS (fail-loud).
    Pure."""
    if not isinstance(ref, str) or not ref.strip() or not header:
        return None, None
    if ref in header:
        return None, None  # already the real column — nothing to do
    nref = alnum_key_vi(ref)
    if not nref:
        return None, None

    # Tier 1 — accent/case/space fold-exact ('Doanh số thực' → 'Doanh Số Thực').
    fold_exact = [h for h in header if alnum_key_vi(h) == nref]
    if len(fold_exact) == 1:
        return fold_exact[0], None
    if len(fold_exact) > 1:
        return None, _ambiguous_issue(ref, fold_exact)

    # A legacy/base weekday name against a flattened two-row dated header
    # ("Thứ 2" -> "Thứ 2 06/07/2026"). A workbook carrying multiple weeks is
    # ambiguous and must be selected explicitly.
    dated = _dated_header_matches(ref, header)
    if len(dated) == 1:
        return dated[0], None
    if len(dated) > 1:
        return None, _ambiguous_issue(ref, dated)

    # Tier 2 — token abbreviation/initialism ('Số HĐ Đỏ' → 'Số Hóa Đơn Đỏ'). Prefer a
    # FULL-coverage header; an ambiguous prefix-of-many ('Tổng tiền') fails loud.
    cands: list[tuple[bool, float, str]] = []  # (full_cover, base, name)
    for h in header:
        res = _token_align(ref, h)
        if res is None:
            continue
        base, coverage = res
        if base < _FUZZY_MIN_SCORE or coverage < _MIN_COVERAGE:
            continue
        cands.append((coverage >= 0.999, base, h))
    if not cands:
        return None, None  # no confident match — leave unchanged (gate flags if absent)
    full = [(b, h) for fc, b, h in cands if fc]
    pool = full or [(b, h) for _fc, b, h in cands]
    pool.sort(key=lambda x: (-x[0], x[1]))
    best_base, best_name = pool[0]
    near = [h for b, h in pool if b >= best_base - _FUZZY_AMBIGUOUS_MARGIN]
    if len(near) > 1:
        return None, _ambiguous_issue(ref, near)
    return best_name, None


def _ambiguous_issue(ref: str, candidates: list[str]) -> str:
    """The fail-loud VI issue naming an AMBIGUOUS column ref + its plausible headers, so the
    user picks the right one rather than the system silently guessing (RC-2)."""
    named = ", ".join(f"'{c}'" for c in candidates[:5])
    return (
        f"❌ Cột '{ref}' khớp với nhiều cột trong file mẫu ({named}) — không tự chọn được "
        f"để tránh chọn nhầm. Hãy mở bước xử lý và chọn đúng cột cần dùng."
    )


# A ``col["name"]`` / ``col['name']`` reference INSIDE a derive/predicate EXPRESSION. The
# no-expression ``{concat,left,right}`` derive is COMPILED to ``expr: cell_text(col["left"]) +
# …`` at build time, so by RUN-time the column NAME lives inside the expr — not a structured
# param the scalar resolver can see. The run-time interpreter grounding resolves it here.
_EXPR_COL_REF = re.compile(r"""col\[\s*(['"])(.+?)\1\s*\]""")


def _resolve_expr_col_names(
    body: str,
    header: list[str],
    *,
    skip: frozenset[str],
    issues: list[str],
    seen_issues: set[str],
) -> str:
    """Fuzzy-resolve every ``col["name"]`` in an expression against the REAL ``header``.

    A name already a header column OR an upstream-produced column (``skip``) is left as-is; an
    abbreviated/mis-cased name → its UNIQUE high-confidence header match (:func:`resolve_column_name`);
    an AMBIGUOUS name accumulates a fail-loud issue (never silently picked). Excel-LETTER refs
    are handled separately by :func:`_remap_expr_letters`; this complements it for NAME refs.
    """
    def _sub(m: "re.Match[str]") -> str:
        quote, name = m.group(1), m.group(2)
        if name in skip or name in header:
            return m.group(0)
        resolved, issue = resolve_column_name(name, header)
        if issue is not None and issue not in seen_issues:
            seen_issues.add(issue)
            issues.append(issue)
        target = resolved if resolved is not None else name
        return f"col[{quote}{target}{quote}]"

    return _EXPR_COL_REF.sub(_sub, body)


def resolve_column_refs_in_transforms(
    transforms: Any, header: list[str], *, resolve_expr_names: bool = False
) -> tuple[list[dict], list[str]]:
    """Resolve EVERY column ref across an intake transform chain against the REAL sampled
    ``header`` (RC-1 + RC-2), returning ``(new_transforms, issues)``.

    Per scalar/list column token: resolve an Excel-LETTER by POSITION
    (``intake_letter_refs.resolve_letter_ref`` — ``A`` → ``header[0]``), else fuzzy-by-NAME
    (:func:`resolve_column_name`). Expression strings (derive/predicate) get LETTER rewriting
    always, plus ``col["name"]`` fuzzy rewriting when ``resolve_expr_names``.
    Ambiguous fuzzy matches accumulate in ``issues`` (a BLOCKING refusal the caller surfaces).
    Reuses the shared ``resolve_transform_columns`` site-walker so it can NEVER disagree with
    the letter pass on which params carry columns. Never mutates the input; deterministic.

    PRODUCED-COLUMN GUARD (RC-2 silent-wrong class): a column a PRIOR transform PRODUCES
    (``derive`` ``as``, an aggregate's group/value keys, a rename target) is THREADED forward
    and NEVER remapped downstream — neither as a positional Excel-letter nor by fuzzy name.
    Without this a SHORT produced name collides with the letter space and is SILENTLY mis-bound
    to a positional SOURCE column on a wide header: the đối-soát discrepancy column ``CL``
    (Excel index 89) → ``header[89]`` on a ≥90-column export, so ``filter CL != 0`` / ``group by
    CL`` would silently operate on the WRONG column. A produced name is AUTHORITATIVE; only a
    ref that is NEITHER an exact header column NOR an upstream output is a resolution candidate."""
    if not header or not isinstance(transforms, list):
        return (transforms if isinstance(transforms, list) else []), []
    issues: list[str] = []
    seen_issues: set[str] = set()
    # Columns an UPSTREAM transform produced — authoritative, never remapped (see docstring).
    produced: set[str] = set()

    def _make_scalar(upstream: frozenset[str]):
        # ``extra_skip`` carries the INTRA-op produced columns the shared walker threads through
        # a lowered ``transform`` op's rules (an earlier rule's output a later rule references);
        # merged with the cross-op ``upstream`` set, both are left verbatim (RC-2).
        def _scalar(token: Any, *, extra_skip: frozenset[str] = frozenset()) -> Any:
            if not isinstance(token, str):
                return token
            if token in upstream or token in extra_skip:
                return token  # a produced column — never a positional letter / fuzzy source ref
            letter = resolve_letter_ref(token, header)
            if letter is not None:
                return letter
            resolved, issue = resolve_column_name(token, header)
            if issue is not None and issue not in seen_issues:
                seen_issues.add(issue)
                issues.append(issue)
            return resolved if resolved is not None else token
        return _scalar

    def _make_expr(upstream: frozenset[str]):
        # Excel-LETTERS inside expressions always (an upstream/intra-op-produced letter-name is
        # SKIPPED so a downstream ``expr: CL != 0`` never positionally rebinds the produced ``CL``
        # — RC-2). When ``resolve_expr_names``, ALSO fuzzy-resolve ``col["name"]`` refs. Both the
        # run-time interpreter grounding AND the intake/confirm + dry-run grounding
        # (``_intake_column_gate.ground_columns``) pass it: the build compiles a no-expression
        # ``{concat,left,right}`` derive into ``expr: cell_text(col["…"]) + …``, and the live
        # extractor ALSO emits a derive expr naming the column as the requirement's prose spells
        # it. Either way the NAME lives inside the expr, and ``referenced_columns`` reads it — so
        # skipping it here makes the resolver and the column-fidelity gate disagree (a phantom
        # COLUMN_NOT_IN_SAMPLE blocker on a chain whose columns all exist).
        def _expr(body: str, *, extra_skip: frozenset[str] = frozenset()) -> str:
            skip = upstream | frozenset(extra_skip)
            body = _remap_expr_letters(body, header, skip=skip)
            if resolve_expr_names:
                body = _resolve_expr_col_names(
                    body, header, skip=skip, issues=issues, seen_issues=seen_issues,
                )
            return body
        return _expr

    out: list[dict] = []
    for tr in transforms:
        if not isinstance(tr, dict):
            out.append(tr)
            continue
        upstream = frozenset(produced)
        grounded_tr = resolve_transform_columns(
            tr, scalar_fn=_make_scalar(upstream), expr_fn=_make_expr(upstream)
        )
        out.append(grounded_tr)
        # This transform's OWN outputs (read off the GROUNDED tr, so produced names reflect
        # the RESOLVED keys) become authoritative for every DOWNSTREAM step.
        produced |= produced_columns(grounded_tr)
    return out, issues


__all__ = [
    "resolve_column_name",
    "resolve_column_refs_in_transforms",
]
