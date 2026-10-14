"""Shared op-param generation — the ONE param-generator for a canonical op-chain op.

teams-wizard-coherence P2b: extracted from ``operation_synthesizer`` (the 500-LOC code
guardrail) so the per-kind BUILDABLE op params live in ONE module reused by BOTH the
per-agent deterministic mock (``operation_synthesizer._mock_synthesize``) AND the classic
``analysis``-lane composer (``team_compose.compose_team_from_analysis``). No duplicated
param shapes, no drift. Pure + deterministic, no I/O.
"""
from __future__ import annotations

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
# per-agent edit form remain the correctness chokepoints.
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
#: the per-agent mock and the classic analysis-lane composer.
_RECONCILE_KEY_NORMALIZE = ["trim", "upper", "strip_leading_zeros"]


def synthesize_op_params(
    kind: str, *, mission: str = "", business_rules: list | None = None
) -> dict[str, Any]:
    """Per-kind BUILDABLE run-time op PARAMS (no wiring refs) — the SHARED param-generator.

    teams-wizard-coherence P2b: ONE place derives the params for a canonical op-chain op,
    reused by BOTH the per-agent deterministic mock (``_mock_synthesize``) AND the classic
    ``analysis``-lane composer (``team_compose.compose_team_from_analysis``), so the classic
    lane fills BUILDABLE params (NOT the analysis sketch) through the same logic the existing
    synthesizer uses — no duplicated param shapes, no drift.

    Returns the op's ``params`` only; the WIRING refs (``input_ref`` for single-input ops,
    ``left_ref``/``right_ref`` for reconcile) are the composer's concern and merged around
    these. ``merge`` returns ``{mode, on_missing_part}`` (the caller adds ``expected_parts``
    from the real source count). ``reconcile`` derives a CLASS-GENERIC join key + compare
    column from the mission/business-rule text (CQT → số hóa đơn, e-wallet → mã giao dịch;
    hint-less → the id/amount defaults), via :func:`_reconcile_key_compare` (one SoT). The
    user refines these in the Đặc tả form; the golden-gate verifies (a STARTING POINT).
    """
    k = (kind or "").strip().lower()
    if k == "reconcile":
        key, compare_fields = _reconcile_key_compare(business_rules or [], mission)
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


__all__ = ["synthesize_op_params", "_reconcile_key_compare"]
