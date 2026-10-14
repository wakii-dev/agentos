"""Normalize-rule composition for the deterministic intake builder.

Turns an intake ``normalize`` transform's params — the FE NormalizePicker's guided
``{field, ops, date_format}`` shape (or an explicit ``rules`` list / a single ``op``
the extractor emits) — into the run-time ``transform`` op's ``normalize`` rule(s).

Sibling of :mod:`_intake_filter_rules`: a no-expression builder for the messy-Excel
cleanups the real đối-soát exports need (strip the Excel TEXT-guard apostrophe, reformat
a date to ``dd/MM/yyyy``, trim, case, strip leading zeros, keep alnum). Map-or-refuse:
a fieldless / op-less normalize returns an honest ISSUE so the caller REFUSES instead of
shipping a no-op op. Pure + deterministic, no pandas / registry / LLM.
"""
from __future__ import annotations

from typing import Any

#: Accepted normalize op → its canonical token (mirrors the runtime ``_normalize_series``
#: + the join-key normalize vocabulary), plus the VI/EN spellings the FE radios and the
#: đối-soát extractor emit, so "chuẩn hóa ngày" / "bỏ dấu nháy" map without typing.
_NORMALIZE_OP_ALIASES: dict[str, str] = {
    "strip_apostrophe": "strip_apostrophe", "apostrophe": "strip_apostrophe",
    "bỏ dấu nháy": "strip_apostrophe", "bo dau nhay": "strip_apostrophe",
    "trim": "trim", "strip": "trim", "whitespace": "trim",
    "cắt khoảng trắng": "trim", "cat khoang trang": "trim",
    "upper": "upper", "uppercase": "upper", "hoa": "upper", "chữ hoa": "upper",
    "lower": "lower", "lowercase": "lower", "thường": "lower", "thuong": "lower",
    "lstrip_zeros": "lstrip_zeros", "strip_zeros": "lstrip_zeros",
    "bỏ số 0": "lstrip_zeros", "bo so 0": "lstrip_zeros",
    "alnum": "alnum", "alphanumeric": "alnum",
    "date": "date", "datetime": "date", "ngày": "date", "ngay": "date",
    "chuẩn hóa ngày": "date", "chuan hoa ngay": "date", "normalize_date": "date",
    # ``number`` is NOT a ``_normalize_series`` op — normalize ALWAYS returns a string
    # series. It lowers to a sibling ``cast`` rule (``to_numeric_locale``, which reads the
    # locale thousands separator) so an amount a bank exports as TEXT ("55,200") becomes a
    # real number. Without it a "chuyển về dạng số" instruction had no token to map to, the
    # extractor fell back to ``strip_apostrophe``, and the first arithmetic derive died on
    # ``unsupported operand type(s) for -: 'int' and 'str'``.
    "number": "number", "numeric": "number", "to_number": "number", "float": "number",
    "số": "number", "so": "number", "dạng số": "number", "dang so": "number",
    "về dạng số": "number", "ve dang so": "number", "chuyển về dạng số": "number",
    "chuyen ve dang so": "number", "sang số": "number", "sang so": "number",
}

#: The one canonical op that is NOT a ``normalize`` op — it lowers to a ``cast`` rule.
_CAST_OP = "number"


def _canonical_ops(raw: Any) -> list[str]:
    """Map a picker/extractor op list (or a single string) to de-duplicated canonical
    tokens, dropping anything unrecognized (the caller then refuses if nothing remains)."""
    if isinstance(raw, str):
        raw = [raw]
    out: list[str] = []
    for o in raw or []:
        canon = _NORMALIZE_OP_ALIASES.get(str(o).strip().lower())
        if canon and canon not in out:
            out.append(canon)
    return out


def normalize_rules_or_issue(
    params: dict[str, Any],
) -> tuple[list[dict[str, Any]], str | None]:
    """An intake ``normalize`` → ``([normalize rule], None)`` or ``([], issue)``.

    Accepted shapes (most→least explicit):
      * an explicit ``rules`` list → pass through unchanged (advanced authoring);
      * the guided shape ``{field, ops:[...], date_format?}`` (the FE NormalizePicker) →
        composed into one ``{type:'normalize', field, ops, date_format?}`` rule;
      * ``{column, op}`` single-op spellings the extractor emits → same rule.

    Returns ``([], issue)`` when no column or no recognized op is present, so the caller
    REFUSES honestly (map-or-refuse) instead of emitting a no-op normalize. ``date_format``
    rides only when a ``date`` op is present; an explicit ``as`` writes to a new column.

    May return TWO rules: the ``number`` op is a numeric CONVERSION, which ``normalize``
    cannot do (``_normalize_series`` always returns a string series), so it lowers to a
    sibling ``cast`` rule appended AFTER the normalize one — cleanups first, then parse."""
    if isinstance(params.get("rules"), list) and params["rules"]:
        return list(params["rules"]), None

    field = str(params.get("field") or params.get("column") or "").strip()
    ops = _canonical_ops(params.get("ops") if params.get("ops") is not None else params.get("op"))

    if not field:
        return [], "Bước chuẩn hóa chưa chọn cột — hãy chọn cột cần làm sạch."
    if not ops:
        return [], (
            "Bước chuẩn hóa chưa chọn cách xử lý — vd: chuẩn hóa ngày (dd/MM/yyyy), "
            "bỏ dấu nháy đầu ('), cắt khoảng trắng."
        )

    as_col = str(params.get("as") or "").strip()
    if as_col == field:
        as_col = ""
    # ``number`` is a CAST, not a normalize op — split it out so ``_normalize_series``
    # never sees a token it would reject, and so the cast runs AFTER the string cleanups
    # (strip the Excel apostrophe / trim BEFORE parsing the number, never the reverse).
    text_ops = [o for o in ops if o != _CAST_OP]
    wants_cast = _CAST_OP in ops

    rules: list[dict[str, Any]] = []
    if text_ops:
        rule: dict[str, Any] = {"type": "normalize", "field": field, "ops": text_ops}
        date_format = params.get("date_format")
        if "date" in text_ops and isinstance(date_format, str) and date_format.strip():
            rule["date_format"] = date_format.strip()
        if as_col:
            rule["as"] = as_col
        rules.append(rule)
    if wants_cast:
        # ``cast`` writes IN PLACE (no ``as``), so it targets the column the cleanups just
        # wrote. Converting into a NEW column with no cleanup to carry it there would
        # silently drop the user's ``as`` — refuse honestly instead (map-or-refuse).
        if as_col and not text_ops:
            return [], (
                f"Không thể vừa chuyển '{field}' về dạng số vừa ghi sang cột mới "
                f"'{as_col}' — hãy bỏ cột mới, hoặc thêm một bước làm sạch trước đó."
            )
        rules.append({"type": "cast", "field": as_col or field, "to_type": "number"})
    return rules, None


__all__ = ["normalize_rules_or_issue"]
