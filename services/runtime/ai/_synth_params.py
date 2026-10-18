"""Shared op-param generation — the ONE param-generator for a canonical op-chain op.

teams-wizard-coherence P2b: extracted from ``operation_synthesizer`` (the 500-LOC code
guardrail) so the per-kind BUILDABLE op params live in ONE module reused by BOTH the
per-skill deterministic mock (``operation_synthesizer._mock_synthesize``) AND the classic
``analysis``-lane composer (``team_compose.compose_team_from_analysis``). No duplicated
param shapes, no drift. Pure + deterministic, no I/O.
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

# ── Generic reconciliation column hints ──────────────────────────────────────
# A multi-source reconciliation names the column it joins on ("đối soát … theo <khóa>" /
# "match by <key>") and the value it compares ("so sánh <số tiền>" / "compare <amount>").
# These vocab buckets are generic to the reconciliation use-case CLASS (tax / bank / cash /
# e-wallet) — NOT any one case — so the synthesized scaffold names a PLAUSIBLE column the
# user merely confirms in the Đặc tả form, instead of the misleading "id"/"amount". The
# label returned is the human (often Vietnamese) header the sample most likely carries; an
# empty or no-match input falls back to the generic defaults (still schema-valid +
# editable). A heuristic STARTING POINT, never the final answer — the golden-gate + the
# per-skill edit form remain the correctness chokepoints.
_KEY_HINT_VOCAB: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("số hóa đơn", ("số hóa đơn", "so hoa don", "số hđ", "invoice no", "invoice number", "invoice")),
    ("mã giao dịch", ("mã giao dịch", "ma giao dich", "transaction id", "transaction", "giao dịch", "giao dich")),
    ("mã đơn hàng", ("mã đơn", "ma don", "đơn hàng", "don hang", "order id", "order")),
    ("mã chứng từ", ("chứng từ", "chung tu", "voucher", "document no")),
    ("mã khách hàng", ("mã khách", "ma khach", "customer id", "khách hàng")),
)
_COMPARE_HINT_VOCAB: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("số tiền", ("số tiền", "so tien", "thành tiền", "thanh tien", "amount", "giá trị", "gia tri", "value", "tiền")),
    ("ngày", ("ngày chứng từ", "ngày hóa đơn", "ngày giao dịch", "transaction date", "invoice date")),
)


def _first_label(text: str, vocab: tuple[tuple[str, tuple[str, ...]], ...]) -> str | None:
    """The first canonical label (``vocab`` priority order) any of whose triggers appears in
    ``text``. Vocab order — not position in text — breaks ties."""
    t = (text or "").lower()
    for label, triggers in vocab:
        if any(trig in t for trig in triggers):
            return label
    return None


def _reconcile_key_compare(business_rules: list, mission: str) -> tuple[list[str], list[str]]:
    """Generic (case-agnostic) reconcile key/compare-column scaffold derived from the
    mission + business-rule text. Falls back to the generic ["id"]/["amount"] defaults
    when no hint is present — so a hint-less reconcile keeps the original placeholder."""
    blob = " ".join([mission or ""] + [
        str(br.get("condition") or br.get("action") or "") if isinstance(br, dict) else str(br)
        for br in (business_rules or [])])
    key = _first_label(blob, _KEY_HINT_VOCAB)
    compare = _first_label(blob, _COMPARE_HINT_VOCAB)
    return ([key] if key else ["id"]), ([compare] if compare else ["amount"])


#: key-normalisations a reconcile applies so cosmetic key differences (zero-padded invoice
#: numbers, whitespace, case) do not produce false "missing" rows. SoT for both the
#: per-skill mock and the classic analysis-lane composer.
_RECONCILE_KEY_NORMALIZE = ["trim", "upper", "strip_leading_zeros"]

# ── Grounded reconcile columns (AD-5) ───────────────────────────────────────
# When the sources' REAL headers are known, the join key and the compared value are PICKED
# OUT OF THEM instead of guessed from prose. The vocabularies below only RANK real headers —
# they never contribute a name, so an op can no longer reference a column the file does not
# have (the ``left missing key columns ['mã giao dịch']`` failure this replaces).
# ``reconcile`` requires the same name on BOTH sides, so only shared headers qualify.
_KEY_TOKENS: tuple[str, ...] = (
    "ref", "ma", "id", "code", "so", "sohoadon", "invoice", "txn", "transaction",
    "chungtu", "voucher", "order", "donhang",
)
_AMOUNT_TOKENS: tuple[str, ...] = (
    "sotien", "tien", "amount", "value", "giatri", "thanhtien", "debit", "credit",
    "balance", "sodu", "total", "tongtien",
)


def _norm_header(name: str) -> str:
    """Accent-folded alphanumeric form of a header, for TOKEN RANKING only."""
    text = unicodedata.normalize("NFD", str(name or ""))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _shared_headers(headers: list[list[str]]) -> list[str]:
    """Columns present in EVERY source, in the first source's order (deterministic)."""
    if len(headers) < 2 or not all(headers[:2]):
        return []
    shared = set(headers[0])
    for other in headers[1:]:
        shared &= set(other)
    return [c for c in headers[0] if c in shared]


def _rank_by_tokens(columns: list[str], tokens: tuple[str, ...]) -> list[str]:
    """``columns`` ordered by which token they carry (token priority, then position).
    Columns matching no token keep their relative order at the end."""
    def rank(col: str) -> tuple[int, int]:
        norm = _norm_header(col)
        for i, token in enumerate(tokens):
            if token in norm:
                return (i, columns.index(col))
        return (len(tokens), columns.index(col))
    return sorted(columns, key=rank)


def grounded_reconcile_columns(
    headers: list[list[str]] | None,
) -> tuple[list[str], list[str]] | None:
    """``(key, compare_fields)`` taken from the sources' real headers, or ``None`` when
    no header is known at all (nothing sampled yet → the caller keeps the prose hints).

    * ``key`` — ONE shared column, preferring an identifier-looking name.
    * ``compare_fields`` — the shared amount-looking columns (key excluded). **Empty is a
      valid, honest answer**: when the two files spell the amount differently there is
      nothing comparable BY NAME and the op contract rejects a one-sided compare field, so
      the reconcile reports present/missing per key while the user pairs the amounts in the
      step's form (visible + resolvable, not a run-time crash). A rule carrying an
      ``amount_diff`` threshold bridges the spellings first — :func:`reconcile_rename_map`.
    * **No shared column** (or only one side sampled) — the key still comes from the FIRST
      source's header, deliberately a column that EXISTS somewhere: the activate column gate
      then names the side that lacks it, so the user is told the two files share no key.
      Guessing a prose name would flag a column NEITHER file has, which says nothing.
    """
    known = [h for h in (headers or []) if h]
    if not known:
        return None
    shared = _shared_headers(known)
    candidates = shared or list(known[0])
    key = _rank_by_tokens(candidates, _KEY_TOKENS)[0]
    compare = [
        col for col in shared
        if col != key and any(token in _norm_header(col) for token in _AMOUNT_TOKENS)
    ]
    return [key], compare


# ── Structured rule-check → deterministic op params (O-1a) ──────────────────
# The user states a rule in words ("chỉ báo chênh lệch trên 1.000 đồng"); the analyzer records
# the NUMBER in a structured ``business_rules[].check`` (schema:
# ``_job_analyzer_schema_parts.BUSINESS_RULE_CHECK_SCHEMA``). Everything below is a PURE
# FUNCTION of that structure plus the REAL header — no prose parsed, no vocabulary deciding what
# a rule means — so one rule always yields the same op params instead of depending on the model
# rewriting an op by hand. A rule WITHOUT a check is left alone: the scaffold + the gate's
# NEEDS_REFINEMENT refusal stay exactly as they were.

#: ``check.op`` → the comparison the expr engine evaluates (word-spelled on the schema side
#: so a model can never smuggle an expression fragment into the params).
_CHECK_OPERATORS: dict[str, str] = {
    "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "eq": "==", "ne": "!=",
}

#: ``check.op`` values reading "a difference ABOVE this number is a discrepancy" — the ones
#: that map onto ``reconcile.tolerance`` (the largest difference still counted as a match).
_DIFF_TOLERANCE_OPS: frozenset[str] = frozenset({"gt", "gte"})

#: The status column ``reconcile`` emits per joined row (``operations/reconcile.py``): match /
#: mismatch / missing_left / missing_right. The ONE column a check step downstream of a
#: reconcile can rely on — hence the amount_diff role grounds onto it.
RECONCILE_STATUS_COLUMN = "_match"

#: column_role → header tokens that RANK a real column for that role (ranking only, never a
#: source of names). ``amount_diff`` is absent on purpose (it grounds onto the status column);
#: so is ``date`` (a date vs a plain number has no honest reading ⇒ stays unrefined).
_ROLE_TOKENS: dict[str, tuple[str, ...]] = {
    "amount": _AMOUNT_TOKENS,
    "count": ("soluong", "soluongban", "quantity", "qty", "count", "solan", "sodong", "sl"),
}


def _column_ref(name: str) -> str:
    """A header reference the expr engine accepts, for ANY header — always the ``col['…']``
    dict form (``_predicate.row_mask`` binds ``col`` to the row). Uniform rather than
    sometimes-bare because bare names break for real headers: a leading underscore
    (``_match`` → ``ExprSecurityError: private/dunder name not allowed``), spaces/diacritics
    (``'Số tiền'``), a collision with the engine's function whitelist. ``intake_column_check``
    reads this exact form back out, so the column gate still sees the reference."""
    return f"col[{name!r}]"


def rule_check(rule: Any) -> dict[str, Any] | None:
    """The VALID structured ``check`` of one business rule, else ``None``. Validated against
    the shared schema's own enums (imported, so schema and synthesizer cannot drift) plus a
    numeric (non-bool) ``value``. ``None`` = "no deterministic reading" — the caller keeps
    the scaffold rather than guessing."""
    if not isinstance(rule, dict):
        return None
    check = rule.get("check")
    if not isinstance(check, dict):
        return None
    from ._job_analyzer_schema_parts import CHECK_COLUMN_ROLES

    role = str(check.get("column_role") or "").strip().lower()
    op = str(check.get("op") or "").strip().lower()
    value = check.get("value")
    if role not in CHECK_COLUMN_ROLES or op not in _CHECK_OPERATORS:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return {"column_role": role, "op": op, "value": float(value)}


def amount_diff_check(business_rules: list | None) -> dict[str, Any] | None:
    """The ONE unambiguous ``amount_diff`` check across ``business_rules``, else ``None``.
    BOTH the reconcile ``tolerance`` and the check step's predicate derive from this one
    function, so the threshold the reconcile applies and the condition the check step reads
    can never disagree. Two rules naming DIFFERENT differences is ambiguous (one reconcile
    has one tolerance) ⇒ ``None``, leaving the scaffold + the activate gate for the user to
    resolve instead of silently picking one."""
    found = [c for c in (rule_check(r) for r in (business_rules or []))
             if c is not None and c["column_role"] == "amount_diff"]
    if not found:
        return None
    if len({(c["op"], c["value"]) for c in found}) != 1:
        return None
    return found[0]


def reconcile_tolerance(business_rules: list | None) -> float | int:
    """``reconcile.tolerance`` from the structured threshold (``0`` when there is none).
    ``reconcile`` flags a row when ``abs(left - right) > tolerance``, so tolerance IS "the
    largest difference still counted as a match": ``gt 1000`` → ``1000`` exactly. ``gte
    1000`` means a difference OF 1000 must already be reported, so the tolerance is the
    largest float strictly below it — exact instead of off-by-one-boundary. Any other
    comparison has no tolerance reading and keeps 0 (and yields no predicate, so the gate
    still blocks)."""
    check = amount_diff_check(business_rules)
    if check is None or check["op"] not in _DIFF_TOLERANCE_OPS:
        return 0
    value = check["value"]
    if check["op"] == "gt":
        return int(value) if value.is_integer() else value
    return math.nextafter(value, float("-inf"))


def detect_predicate_from_rule(rule: Any, columns: list[str] | None) -> str | None:
    """The ``expr:`` predicate ONE business rule becomes, grounded in ``columns`` (the
    columns that really exist at the check step's input — the caller threads them through
    the chain). A predicate is produced ONLY when the column it names is in there, so the
    step can never reference something the data does not have.

    * ``amount_diff`` — the number went into ``reconcile.tolerance``, so what is left here is
      "everything the reconcile did not call a match"; needs the reconcile status column, i.e.
      the step really IS downstream of a reconcile.
    * ``amount`` / ``count`` — the top-ranked REAL column for that role vs the number.
    * ``date`` / nothing matched — ``None`` (no honest deterministic reading)."""
    check = rule_check(rule)
    if check is None:
        return None
    cols = [c for c in (columns or []) if isinstance(c, str) and c.strip()]
    role, op = check["column_role"], check["op"]
    if role == "amount_diff":
        if RECONCILE_STATUS_COLUMN not in cols or op not in _DIFF_TOLERANCE_OPS:
            return None
        return f"expr: {_column_ref(RECONCILE_STATUS_COLUMN)} != 'match'"
    tokens = _ROLE_TOKENS.get(role)
    if not tokens:
        return None
    ranked = [c for c in _rank_by_tokens(cols, tokens)
              if any(token in _norm_header(c) for token in tokens)]
    if not ranked:
        return None
    value = check["value"]  # rendered whole (``1000``, not ``1000.0``) for the step's form
    literal = str(int(value)) if value.is_integer() else repr(value)
    return f"expr: {_column_ref(ranked[0])} {_CHECK_OPERATORS[op]} {literal}"


def detect_checks_from_rules(
    business_rules: list | None, columns: list[str] | None,
) -> list[dict[str, Any]]:
    """The grounded ``detect.checks[]`` — one check per rule with a usable structured
    threshold, in rule order, deduped by predicate (two rules naming the same discrepancy are
    one check, not two findings per row). An ``amount_diff`` rule is actionable ONLY through
    the single tolerance the reconcile carries, so a rival threshold is skipped here too —
    otherwise the step would report a rule nobody stated. ``[]`` keeps the scaffold +
    NEEDS_REFINEMENT."""
    checks: list[dict[str, Any]] = []
    seen: set[str] = set()
    actionable_diff = amount_diff_check(business_rules)
    for rule in business_rules or []:
        check = rule_check(rule)
        if check and check["column_role"] == "amount_diff" and check != actionable_diff:
            continue
        predicate = detect_predicate_from_rule(rule, columns)
        if not predicate or predicate in seen:
            continue
        seen.add(predicate)
        checks.append({"id": f"chk_{len(checks) + 1}", "predicate": predicate,
                       "severity": "warn"})
    return checks


def _is_amount_column(column: str) -> bool:
    norm = _norm_header(column)
    return any(token in norm for token in _AMOUNT_TOKENS)


def reconcile_rename_map(
    headers: list[list[str]] | None, business_rules: list | None = None,
) -> dict[str, str]:
    """``{right-side column: left-side name}`` making two differently-SPELLED amount columns
    comparable — the map for a ``transform`` ``rename`` step on the right source.

    ``reconcile`` compares columns carrying the SAME name on both sides, the honest contract
    (:func:`grounded_reconcile_columns`); when the files spell money differently (``so_tien``
    vs ``so_tien_ghi``) there is nothing to compare and the reconcile degrades to
    present/missing. Rather than teach ``reconcile`` a SECOND way to say "compare these two",
    the composer inserts the rename step the transform op ALREADY supports — a VISIBLE step
    the user can correct when the pairing is wrong, instead of an invisible comparison that
    could be silently wrong.

    Bridges ONLY when the rules carry an ``amount_diff`` threshold, since that is the only
    thing the bridge is for (a tolerance with nothing to compare does nothing). Without one
    the deliberate honest degrade stands (``compare_fields=[]``, the user pairs the columns
    in the step's form), so no existing composition changes shape. Otherwise deterministic
    and conservative — ``{}`` whenever anything is unclear: needs exactly two known headers
    and no already-shared amount column, then pairs each side's amount-looking columns BY
    RANK. A pair is skipped when the target already exists on the right or was taken: a
    rename collapsing two columns into one name is fail-closed in the op, never emitted."""
    if amount_diff_check(business_rules) is None:
        return {}
    known = [[c for c in (h or []) if isinstance(c, str) and c.strip()] for h in (headers or [])]
    known = [h for h in known if h]
    if len(known) != 2:
        return {}
    left, right = known[0], known[1]
    grounded = grounded_reconcile_columns(known)
    if grounded is None:
        return {}
    key, compare = grounded
    if compare:
        return {}  # already comparable BY NAME — no bridge needed
    skip = set(key) | (set(left) & set(right))
    left_amounts = [c for c in _rank_by_tokens(left, _AMOUNT_TOKENS)
                    if c not in skip and _is_amount_column(c)]
    right_amounts = [c for c in _rank_by_tokens(right, _AMOUNT_TOKENS)
                     if c not in skip and _is_amount_column(c)]
    out: dict[str, str] = {}
    taken: set[str] = set()
    for source, target in zip(right_amounts, left_amounts):
        if source == target or target in right or target in taken:
            continue
        out[source] = target
        taken.add(target)
    return out


def ordered_union(column_lists: list[list[str]]) -> list[str]:
    """Every column across ``column_lists``, first-appearance order, deduped."""
    return list(dict.fromkeys(c for columns in column_lists for c in columns))


def _reconcile_output_columns(left: list[str], right: list[str], key: list[str]) -> list[str]:
    """The columns a ``reconcile`` really emits: ``left.merge(right, on=key, how='outer',
    suffixes=('_left','_right'))`` plus the status column — a join key appears ONCE under its
    own name, a column shared by both sides becomes the suffixed pair, a one-sided column
    keeps its bare name (mirrors ``operations/reconcile.py``)."""
    keys = [k for k in key if k in left and k in right]
    shared = set(left) & set(right)
    out = [c if c in keys or c not in shared else f"{c}_left" for c in left]
    out += [f"{c}_right" if c in shared else c for c in right if c not in keys]
    out.append(RECONCILE_STATUS_COLUMN)
    return ordered_union([out])


def _transform_output_columns(columns: list[str], rules: list) -> list[str] | None:
    """Columns after a ``transform``, or ``None`` when a rule's effect is unmodelled. Row
    filters / dedupe / cast / fill keep the header; ``rename`` remaps it; ``derive`` and an
    explicit ``normalize as`` append one column."""
    out = list(columns)
    for rule in rules or []:
        if not isinstance(rule, dict):
            return None
        rtype = str(rule.get("type") or "").strip().lower()
        if rtype in ("drop_rows", "keep_rows", "filter", "dedupe", "cast", "fill"):
            continue
        if rtype == "rename":
            mapping = rule.get("map")
            if not isinstance(mapping, dict):
                return None
            out = [str(mapping.get(c, c)) for c in out]
        elif rtype in ("derive", "normalize"):
            produced = rule.get("field") if rtype == "derive" else rule.get("as")
            if isinstance(produced, str) and produced.strip() and produced not in out:
                out.append(produced.strip())
        else:
            return None
    return out


def columns_after_op(
    op: dict[str, Any] | None, input_columns: list[list[str]] | None,
) -> list[str] | None:
    """The EXACT columns ``op`` emits given its inputs' real headers — or ``None`` when they
    cannot be stated exactly.

    Used to GROUND a generated predicate in a column that really exists at the next step's
    input. Deliberately a DIFFERENT contract from ``intake_column_check.produced_columns``
    (PERMISSIVE: lists only ADDED names, over-credits on purpose so a gate cannot
    false-positive): generation needs exactness, and ``None`` — not a guess — is the answer for
    an unmodelled reshape, so the next step falls back to the scaffold + the gate."""
    kind = str((op or {}).get("kind") or "").strip().lower()
    params = (op or {}).get("params")
    params = params if isinstance(params, dict) else {}
    inputs = [[c for c in (cols or []) if isinstance(c, str) and c.strip()]
              for cols in (input_columns or [])]
    inputs = [cols for cols in inputs if cols]
    if not inputs:
        return None
    if kind == "reconcile":
        if len(inputs) < 2:
            return None
        return _reconcile_output_columns(
            inputs[0], inputs[1], [k for k in (params.get("key") or []) if isinstance(k, str)])
    if kind == "merge":
        return ordered_union(inputs)  # concat/union of the parts
    if kind == "transform":
        return _transform_output_columns(inputs[0], params.get("rules") or [])
    # ``detect`` emits a findings table (row_index/check_id/severity), not the input frame;
    # ``aggregate`` and every other kind are unmodelled. Both are an honest "cannot say".
    return None


def synthesize_op_params(
    kind: str, *, mission: str = "", business_rules: list | None = None,
    source_headers: list[list[str]] | None = None,
    available_columns: list[str] | None = None,
) -> dict[str, Any]:
    """Per-kind BUILDABLE run-time op PARAMS (no wiring refs) — the SHARED param-generator.

    teams-wizard-coherence P2b: ONE place derives the params for a canonical op-chain op,
    reused by BOTH the per-skill deterministic mock (``_mock_synthesize``) AND the classic
    ``analysis``-lane composer (``team_compose.compose_team_from_analysis``), so the classic
    lane fills BUILDABLE params (NOT the analysis sketch) through the same logic the existing
    synthesizer uses — no duplicated param shapes, no drift.

    Returns the op's ``params`` only; the WIRING refs (``input_ref`` for single-input ops,
    ``left_ref``/``right_ref`` for reconcile) are the composer's concern and merged around
    these. ``merge`` returns ``{mode, on_missing_part}`` (the caller adds ``expected_parts``
    from the real source count). ``reconcile`` takes its join key + compared value from
    the sources' REAL headers when ``source_headers`` is given (AD-5 — a key that is not
    in the file is a run-time crash: ``left missing key columns [...]``), and only falls
    back to the CLASS-GENERIC prose hints (CQT → số hóa đơn, e-wallet → mã giao dịch;
    hint-less → the id/amount defaults, :func:`_reconcile_key_compare`) when nothing has
    been sampled yet. The user refines these in the Đặc tả form; the golden-gate verifies.

    ``tolerance`` + the ``detect`` checks come from the STRUCTURED ``business_rules[].check``
    (O-1a, via :func:`amount_diff_check` / :func:`detect_checks_from_rules`), so a threshold
    stated in words is applied deterministically instead of needing the model to rewrite the
    op. ``available_columns`` = the columns that really exist at THIS op's input (the composer
    threads them with :func:`columns_after_op`); omitted ⇒ the sources' headers. A rule that
    cannot be grounded leaves the ``expr: True`` scaffold, i.e. the activate gate keeps
    refusing — unchanged."""
    k = (kind or "").strip().lower()
    if k == "reconcile":
        grounded = grounded_reconcile_columns(source_headers)
        key, compare_fields = (
            grounded if grounded is not None
            else _reconcile_key_compare(business_rules or [], mission)
        )
        return {"key": key, "compare_fields": compare_fields,
                "tolerance": reconcile_tolerance(business_rules),
                "key_normalize": list(_RECONCILE_KEY_NORMALIZE)}
    if k == "detect":
        columns = (available_columns if available_columns is not None
                   else ordered_union([list(h or []) for h in (source_headers or [])]))
        return {"checks": detect_checks_from_rules(business_rules, columns)
                or [{"id": "chk_1", "predicate": "expr: True", "severity": "warn"}]}
    if k == "aggregate":
        return {"group_by": ["id"],
                "aggregations": [{"field": "amount", "func": "sum", "as": "total"}]}
    if k == "merge":
        return {"mode": "concat", "on_missing_part": "warn"}
    if k == "unpivot":
        # unpivot needs at least ``id_vars`` — an empty list is a fail-closed refusal at
        # build time (the classic lane's op fails to run + surfaces a param-issue to the
        # user). The default here is a SCAFFOLD the user refines in the Đặc tả form:
        # id_vars must be filled from sampled columns; value_vars omitted defaults to
        # every non-id column (the natural "unfold weekly schedule" semantic).
        return {
            "id_vars": [],
            "var_name": "variable",
            "value_name": "value",
            "dropna": True,
        }
    # transform / clean (the default): drop empty/junk rows + de-duplicate.
    return {"rules": [{"type": "drop_rows", "predicate": "expr: False"}, {"type": "dedupe"}]}


__all__ = ["grounded_reconcile_columns", "synthesize_op_params", "ordered_union",
           "RECONCILE_STATUS_COLUMN", "rule_check", "amount_diff_check",
           "reconcile_tolerance", "detect_predicate_from_rule", "detect_checks_from_rules",
           "reconcile_rename_map", "columns_after_op",
           "_reconcile_key_compare"]
