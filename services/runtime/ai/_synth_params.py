"""Shared op-param generation — the ONE param-generator for a canonical op-chain op.

teams-wizard-coherence P2b: extracted from ``operation_synthesizer`` (the 500-LOC code
guardrail) so the per-kind BUILDABLE op params live in ONE module reused by BOTH the
per-skill deterministic mock (``operation_synthesizer._mock_synthesize``) AND the classic
``analysis``-lane composer (``team_compose.compose_team_from_analysis``). No duplicated
param shapes, no drift. Pure + deterministic, no I/O.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

# ── Generic reconciliation column hints ──────────────────────────────────────
# A multi-source reconciliation names the column it joins on ("đối soát … theo
# <khóa>" / "match by <key>") and the value it compares ("so sánh <số tiền>" /
# "compare <amount>"). These vocab buckets are generic to the reconciliation
# use-case CLASS (tax / bank / cash / e-wallet) — NOT any one case — so the
# synthesized scaffold names a PLAUSIBLE column the user merely confirms in the
# Đặc tả form, instead of the misleading "id"/"amount". The label returned is the
# human (often Vietnamese) header the uploaded sample most likely carries; an empty
# or no-match input falls back to the generic defaults (still schema-valid + editable).
# This is a heuristic STARTING POINT, never the final answer — the golden-gate + the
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
    """The first canonical label (in ``vocab`` priority order) any of whose trigger
    substrings appears anywhere in ``text``. Vocab order — not position in text — breaks ties."""
    t = (text or "").lower()
    for label, triggers in vocab:
        if any(trig in t for trig in triggers):
            return label
    return None


def _reconcile_key_compare(business_rules: list, mission: str) -> tuple[list[str], list[str]]:
    """Generic (case-agnostic) reconcile key/compare-column scaffold derived from the
    mission + business-rule text. Falls back to the generic ["id"]/["amount"] defaults
    when no hint is present — so a hint-less reconcile keeps the original placeholder."""
    blob = " ".join(
        [mission or ""]
        + [
            str(br.get("condition") or br.get("action") or "") if isinstance(br, dict) else str(br)
            for br in (business_rules or [])
        ]
    )
    key = _first_label(blob, _KEY_HINT_VOCAB)
    compare = _first_label(blob, _COMPARE_HINT_VOCAB)
    return ([key] if key else ["id"]), ([compare] if compare else ["amount"])


#: key-normalisations a reconcile applies so cosmetic key differences (zero-padded
#: invoice numbers, whitespace, case) do not produce false "missing" rows. SoT for both
#: the per-skill mock and the classic analysis-lane composer.
_RECONCILE_KEY_NORMALIZE = ["trim", "upper", "strip_leading_zeros"]

# ── Grounded reconcile columns (AD-5) ───────────────────────────────────────
# When the sources' REAL headers are known, the join key and the compared value are
# PICKED OUT OF THEM instead of being guessed from prose. The vocabularies below only
# RANK real headers — they never contribute a name, so an op can no longer reference a
# column the file does not have (the ``left missing key columns ['mã giao dịch']``
# failure this replaces). ``reconcile`` requires the same name on BOTH sides (see
# ``services/runtime/operations/reconcile.py``), so only shared headers qualify.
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
    * ``compare_fields`` — the shared amount-looking columns (key excluded). **Empty is
      a valid, honest answer**: when the two files spell the amount differently
      (``so_tien`` vs ``so_tien_ghi``) there is nothing comparable BY NAME, and the op
      contract rejects a one-sided compare field. The reconcile then reports
      present/missing per key — and the user maps the amounts in the step's form, which
      is a visible, resolvable state rather than a crash at run time.
    * **No shared column** (or only one side sampled) — the key is taken from the FIRST
      source's header anyway. It is deliberately a column that EXISTS somewhere: the
      activate column gate then names the side that lacks it, so the user is told the
      two files share no key. Guessing a prose name instead would flag a column neither
      file has, which tells the user nothing.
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


def synthesize_op_params(
    kind: str, *, mission: str = "", business_rules: list | None = None,
    source_headers: list[list[str]] | None = None,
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
    """
    k = (kind or "").strip().lower()
    if k == "reconcile":
        grounded = grounded_reconcile_columns(source_headers)
        key, compare_fields = (
            grounded if grounded is not None
            else _reconcile_key_compare(business_rules or [], mission)
        )
        return {"key": key, "compare_fields": compare_fields, "tolerance": 0,
                "key_normalize": list(_RECONCILE_KEY_NORMALIZE)}
    if k == "detect":
        return {"checks": [{"id": "chk_1", "predicate": "expr: True", "severity": "warn"}]}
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


__all__ = ["grounded_reconcile_columns", "synthesize_op_params",
           "_reconcile_key_compare"]
