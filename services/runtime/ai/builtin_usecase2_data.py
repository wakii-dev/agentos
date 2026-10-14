"""Embedded demo data (records) for usecase-2 — Dataset quality audit.

The SINGLE source of truth for BOTH the golden (which builds frames via
``records_to_frame``) and the live seed (which embeds these records so a one-click
run needs NO upload). Plain ``list[dict]`` records only — this module stays
pandas-free (imported at app boot, no test imports).

The raw extract is the kind a finance analyst pastes from a spreadsheet, and it is
deliberately DIRTY so the team's profile / detect / CLEAN / derive operations have
real, assertable work:

* a trailing all-blank row (the spreadsheet's empty footer) → ``drop_rows`` removes
  it on ingest. Encoded EXPLICITLY here as ``{col: None}`` for every column (the
  golden's old ``make_dirty_df(add_blank_row=True)`` appended exactly this row);
* blank cells in column ``a`` (quantity), column ``b`` (unit_price) and the text
  column ``c`` (note) → ``fill`` replaces them with a deterministic default;
* an UNNEEDED column ``d`` (a stray internal scratch column) → the literal
  "xoá cột D": the final cleaned report selects columns that EXCLUDE ``d``;
* a DUPLICATE row (``id`` ``Q002`` appears twice, byte-identical) → ``dedupe``
  collapses it AND a ``detect`` check flags the duplicate id;
* an OUTLIER: ``id`` ``Q005`` has ``a + b`` far above the rest (a fat-finger qty) →
  a ``detect`` predicate flags it.

There is NO real PII: ids are ``Q00x``, names are generic SKU labels, numbers are
round synthetic values, no wall-clock / RNG — so the team's output is byte-stable.
Floats are written explicitly (``1.0`` not ``1``, ``None`` for blanks) so
``records_to_frame`` yields stable dtypes and the golden assertions stay exact.
"""

from __future__ import annotations

# Column order of the raw extract: id, name, category, a (quantity), b (unit_price),
# c (note, text), d (scratch — the unneeded column). The blank footer row carries
# every key as ``None`` (matching the old ``make_dirty_df`` all-None append).
_RAW_COLS = ["id", "name", "category", "a", "b", "c", "d"]
_BLANK_RAW_ROW = {c: None for c in _RAW_COLS}

#: The slightly-dirty raw extract incl. the Q002 verbatim duplicate AND the trailing
#: all-blank footer row (encoded explicitly as the last record).
USECASE2_RAW_EXTRACT_RECORDS = [
    {"id": "Q001", "name": "Bolt M6", "category": "fastener", "a": 100.0, "b": 1_500.0, "c": "ok", "d": "scratch1"},
    # Q002 has a BLANK quantity (a=None) → filled to 0.0 by clean_fill.
    {"id": "Q002", "name": "Nut M6", "category": "fastener", "a": None, "b": 800.0, "c": "ok", "d": "scratch2"},
    # Q002 DUPLICATE (byte-identical to the row above) → deduped + flagged.
    {"id": "Q002", "name": "Nut M6", "category": "fastener", "a": None, "b": 800.0, "c": "ok", "d": "scratch2"},
    {"id": "Q003", "name": "Washer", "category": "fastener", "a": 50.0, "b": 200.0, "c": "ok", "d": "scratch3"},
    # Q004 has a BLANK unit_price (b=None) and a BLANK note (c=None).
    {"id": "Q004", "name": "Bracket", "category": "bracket", "a": 30.0, "b": None, "c": None, "d": "scratch4"},
    # Q005 is the OUTLIER: a=999000 (fat-finger qty) → col_ab = 999000 + 6000 = 1_005_000 > OUTLIER_AB.
    {"id": "Q005", "name": "Hinge", "category": "bracket", "a": 999_000.0, "b": 6_000.0, "c": "ok", "d": "scratch5"},
    {"id": "Q006", "name": "Cap", "category": "bracket", "a": 10.0, "b": 4_000.0, "c": "ok", "d": "scratch6"},
    dict(_BLANK_RAW_ROW),  # trailing all-blank footer — drop_rows removes it on ingest
]

#: Reference price table (last agreed price list per id). Brought in via a
#: deterministic fixture-snapshot ``fetch`` op and reconciled against the cleaned
#: data. Q004's reference price (5_000) differs from the blank-filled 0.0 → a real
#: reconcile MISMATCH the audit must surface; every other id matches the cleaned
#: value.
USECASE2_REFERENCE_RECORDS = [
    {"id": "Q001", "ref_price": 1_500.0},
    {"id": "Q002", "ref_price": 800.0},
    {"id": "Q003", "ref_price": 200.0},
    {"id": "Q004", "ref_price": 5_000.0},   # cleaned b filled to 0.0 → mismatch
    {"id": "Q005", "ref_price": 6_000.0},
    {"id": "Q006", "ref_price": 4_000.0},
]

__all__ = [
    "USECASE2_RAW_EXTRACT_RECORDS",
    "USECASE2_REFERENCE_RECORDS",
]
