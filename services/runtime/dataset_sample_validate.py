"""Config-time 2-way verify for a dataset_sink step (spec D-16 / DT-7).

Pure + deterministic (no I/O, no LLM). Given a SAMPLE frame + the persist config the
user is authoring, it verifies the config actually works against the shape of the data
BEFORE the team is activated — so a bad natural_key / date format / column mismatch is
caught at build time (friendly, fixable in the form) instead of at run time.

Mirrors the runtime contract of ``dataset_persist`` exactly (same natural_key join,
same business_date resolution, same column-signature normalization) so a green
validation guarantees the real run will not fail on these grounds.
"""
from __future__ import annotations

from typing import Any

from services.runtime.activities.dataset_persist import (
    _natural_key_value,
    _parse_business_date,
)
from services.runtime.activities.dataset_register import _column_signature


def _issue(code: str, message: str, **extra: Any) -> dict:
    return {"code": code, "message": message, **extra}


def validate_dataset_sample(
    rows: list[dict],
    *,
    natural_key: list[str],
    business_date_field: str | None = None,
    business_date_param: str | None = None,
    date_format: str | None = None,
    timezone: str = "Asia/Ho_Chi_Minh",
) -> dict:
    """Validate a sample frame against a dataset_sink config.

    Returns ``{ok, issues, column_signature, columns}``:
      * ``ok`` — True when there are no blocking issues.
      * ``issues`` — list of ``{code, message, ...}`` (empty when ok).
      * ``column_signature`` / ``columns`` — computed from the sample so the UI can
        show the dataset identity + drift against an existing catalog row.

    Checks (D-16): natural_key present + unique + non-null; exactly one business_date
    source configured; the date column exists + parses with ``date_format``.
    """
    issues: list[dict] = []

    if not rows:
        return {"ok": False, "issues": [_issue("empty_sample", "Mẫu rỗng — cần ít nhất 1 dòng để verify.")],
                "column_signature": None, "columns": []}
    if not isinstance(rows[0], dict):
        return {"ok": False, "issues": [_issue("bad_shape", "Mỗi dòng phải là bản ghi (dict).")],
                "column_signature": None, "columns": []}

    columns = list(rows[0].keys())
    col_set = set(columns)

    # ── natural_key ──
    if not natural_key:
        issues.append(_issue("natural_key_empty", "Chưa khai natural_key."))
    missing_key = [k for k in natural_key if k not in col_set]
    if missing_key:
        issues.append(_issue("natural_key_missing_column",
                             f"Cột khóa không có trong mẫu: {missing_key}", columns=missing_key))

    # ── business_date: exactly one source ──
    if business_date_field and business_date_param:
        issues.append(_issue("business_date_ambiguous",
                             "Khai cả business_date_field và business_date_param — chỉ được 1."))
    elif not business_date_field and not business_date_param:
        issues.append(_issue("business_date_missing",
                             "Chưa khai nguồn business_date (cột per-row hoặc as-of param)."))

    timezone_valid = True
    try:
        # Validate the catalog timezone even for the as-of-param mode, where the
        # sample has no concrete date value to parse. A green config check must not
        # defer an invalid timezone until the first production run.
        _parse_business_date("2000-01-01", None, timezone)
    except ValueError:
        timezone_valid = False
        issues.append(_issue(
            "business_date_timezone_invalid",
            f"Timezone business_date không hợp lệ: {timezone!r}.",
            timezone=timezone,
        ))

    parsed_dates: list[Any | None] = [None] * len(rows)
    if business_date_field:
        if business_date_field not in col_set:
            issues.append(_issue("business_date_column_missing",
                                 f"Cột ngày {business_date_field!r} không có trong mẫu."))
        elif timezone_valid:
            bad = 0
            for index, r in enumerate(rows):
                try:
                    parsed_dates[index] = _parse_business_date(
                        r.get(business_date_field), date_format, timezone,
                    )
                except ValueError:
                    bad += 1
            if bad:
                issues.append(_issue("business_date_unparseable",
                                     f"{bad} dòng có ngày không parse được với format {date_format!r}.",
                                     count=bad))

    # Runtime deduplication is scoped by (business_date, natural_key), not by the
    # natural key alone. Reuse the runtime key normalizer so NaN/non-finite and
    # composite-key handling cannot green-light a sample that production rejects.
    if natural_key and not missing_key:
        seen: set[tuple[Any | None, str]] = set()
        null_rows = 0
        dup_keys: set[tuple[Any | None, str]] = set()
        for index, row in enumerate(rows):
            try:
                key = _natural_key_value(row, natural_key)
            except ValueError:
                null_rows += 1
                continue
            business_date = parsed_dates[index] if business_date_field else None
            if business_date_field and business_date is None:
                continue
            identity = (business_date, key)
            if identity in seen:
                dup_keys.add(identity)
            seen.add(identity)
        if null_rows:
            issues.append(_issue("natural_key_null", f"{null_rows} dòng có natural_key null/rỗng.",
                                 count=null_rows))
        if dup_keys:
            issues.append(_issue("natural_key_duplicate",
                                 f"{len(dup_keys)} natural_key trùng trong mẫu và cùng ngày nghiệp vụ.",
                                 count=len(dup_keys)))

    signature, _ = _column_signature(rows)
    return {"ok": not issues, "issues": issues, "column_signature": signature, "columns": columns}
