"""SQL + validation for the KB lifecycle CONFIG surface (spec kb-doc-faq-lifecycle D-7,
D-15, R-4): cancel reasons, quality thresholds, lifecycle settings.
``routes_kb_lifecycle_admin`` is the only HTTP caller. Department membership is NOT
business configuration and is not stored by AgentOS (ADR-0097): levels come from the
identity token (``knowledge.kb_claims``).

Tenant rules are the ones every KB catalogue already uses (``kb_category``,
``kb_approval_stage``): **read** = the shared default rows (``tenant_id IS NULL``) + the
caller's own; **write** = own rows only. Changing a shared default for one tenant is a
tenant OVERRIDE (``POST`` / ``PUT`` the same key), which every reader prefers
(``faq_delete.cancel_reason``, ``kb_warnings`` settings, ``faq_quality_sql`` thresholds).
Soft delete = ``status = 'archived'`` (rules §5.3); settings have no status — an
override is edited, never removed. Values are validated HERE, before the DB CHECKs, so
the API answers 422 in Vietnamese instead of 500. All SQL is parameterised.
"""
from __future__ import annotations

import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from services.runtime.migrations.kb_doc_faq_lifecycle import (
    ROW_STATUSES, THRESHOLD_PERIODS,
)
from services.runtime.migrations.kb_doc_faq_lifecycle_data import (
    SEED_CANCEL_REASONS, SEED_LIFECYCLE_SETTINGS,
)
from services.runtime.knowledge.kb_notify import SETTING_AI_RECIPIENTS
from services.runtime.migrations.kb_governance_wave3 import DEPARTMENT_SLUG_PATTERN
from services.runtime.migrations.kb_lifecycle_v2 import (
    SETTING_FAQ_REVIEW_SLA, SETTING_ROLE_LABEL_AUTHOR, SETTING_ROLE_LABEL_LEAD,
)

#: The cancel code that must ALWAYS stay usable, with its note (R-7: "Lý do khác").
OTHER_REASON = "KHAC"
#: The 9 codes of requirement doc §6.3 — never deleted; disabled per tenant at most.
SEEDED_REASON_CODES = tuple(row[0] for row in SEED_CANCEL_REASONS)
#: The seeded keys + ``ai_quality_recipients`` (TD-2160): who receives the AI-quality
#: breach notice (``kb_notify``). NOT seeded — empty means Portal only, and the notice row
#: records ``failed: ai_quality_recipients_not_configured`` (fail-loud, as before).
#: v2 (R-27 / R-32): FAQ review SLA + the per-department role labels Cấp 1 / Cấp 2.
SETTING_KEYS = (*(key for key, _ in SEED_LIFECYCLE_SETTINGS), SETTING_AI_RECIPIENTS,
                SETTING_FAQ_REVIEW_SLA, SETTING_ROLE_LABEL_AUTHOR, SETTING_ROLE_LABEL_LEAD)
#: The daily job's schedule: ONE Temporal Schedule per deployment, so ONE value — the
#: shared row (``tenant_id IS NULL``) the worker arms at boot. A write updates the
#: schedule in the same operation (R-32, ``routes_kb_lifecycle_admin``).
SCHEDULE_SETTINGS = ("daily_job_cron", "daily_job_timezone")
#: Integer settings and their inclusive range.
_INT_LIMITS = {"ocr_sla_business_days": (1, 30), "expiry_notice_days": (0, 90),
               SETTING_FAQ_REVIEW_SLA: (1, 30)}
#: Display labels of the two levels (R-27): short, never empty.
ROLE_LABEL_SETTINGS = (SETTING_ROLE_LABEL_AUTHOR, SETTING_ROLE_LABEL_LEAD)
ROLE_LABEL_MAX = 60
#: Settings with ONE tenant-wide value — no per-department row: the daily job's schedule,
#: and the AI-quality recipients (``kb_notify.resolve_recipients`` reads no department).
TENANT_WIDE_SETTINGS = ("daily_job_cron", "daily_job_timezone", SETTING_AI_RECIPIENTS)
#: Business routing list (ADR-0097: who is TOLD, not who may act): identity-directory
#: usernames, delivered via the directory's address of each (``kb_notify``).
MAX_RECIPIENTS = 50
_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._@-]{0,99}$")
METRIC_PATTERN = r"^(M[1-9]a?|REASON_SHARE)$"
_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_SLUG_RE = re.compile(DEPARTMENT_SLUG_PATTERN)
_CRON_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))

_REASON_COLS = ("id, tenant_id, code, label, counts_for_ai, ocr_only, requires_note, ord, "
                "status, created_at, updated_at, updated_by")
_THRESHOLD_COLS = ("id, tenant_id, department_slug, metric, period, max_ratio::float8 AS "
                   "max_ratio, min_count, status, created_at, updated_at, updated_by")
_SETTING_COLS = ("id, tenant_id, department_slug, key, value, created_at, updated_at, "
                 "updated_by")


class ConfigConflict(ValueError):
    """409: the request is valid but collides with a row that exists (``code``)."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


# ── shared validation ────────────────────────────────────────────────────────


def clean_department(value: Any, *, required: bool = True) -> str | None:
    slug = str(value or "").strip()
    if not slug and not required:
        return None
    if not _SLUG_RE.match(slug) or len(slug) > 80:
        raise ValueError("Mã phòng ban phải là tiếng Anh, chữ thường, nối bằng gạch ngang "
                         "(ví dụ: hr, finance-accounting).")
    return slug


def _status(value: Any) -> str:
    status = str(value or "").strip()
    if status not in ROW_STATUSES:
        raise ValueError(f"Trạng thái chỉ nhận {list(ROW_STATUSES)}.")
    return status


def _label(value: Any) -> str:
    label = " ".join(str(value or "").split())
    if not label or len(label) > 200:
        raise ValueError("Nhãn không được để trống và tối đa 200 ký tự.")
    return label


def _rows(conn: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _one(conn: Any, sql: str, params: Any) -> dict[str, Any] | None:
    found = _rows(conn, sql, params)
    return found[0] if found else None


def _with_scope(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is not None:
        row["shared"] = row.get("tenant_id") is None
    return row


# ── cancel reasons (R-7, D-7) ────────────────────────────────────────────────


def list_reasons(conn: Any, tenant_id: str, *,
                 include_archived: bool = False) -> list[dict[str, Any]]:
    rows = _rows(conn, f"SELECT {_REASON_COLS} FROM kb_cancel_reason WHERE (tenant_id IS "
                       "NULL OR tenant_id = %s) AND (%s OR status = 'active') "
                       "ORDER BY ord, code, tenant_id NULLS FIRST, id",
                 (tenant_id, include_archived))
    for row in rows:
        _with_scope(row)
        row["seeded"] = row["code"] in SEEDED_REASON_CODES
    return rows


def get_reason(conn: Any, tenant_id: str, reason_id: int) -> dict[str, Any] | None:
    return _with_scope(_one(conn, f"SELECT {_REASON_COLS} FROM kb_cancel_reason WHERE id = "
                                  "%s AND (tenant_id IS NULL OR tenant_id = %s)",
                            (int(reason_id), tenant_id)))


def _check_reason(code: str, *, status: str, requires_note: bool) -> None:
    if code == OTHER_REASON and (status != "active" or not requires_note):
        raise ValueError("Mã KHAC (lý do khác) phải luôn dùng được và luôn bắt buộc ghi chú "
                         "— không tắt được (R-7).")


def upsert_reason(conn: Any, tenant_id: str, *, code: str, label: str, actor: str,
                  counts_for_ai: bool = True, ocr_only: bool = False,
                  requires_note: bool = False, ord_: int = 0,
                  status: str = "active") -> dict[str, Any]:
    """Create this tenant's code, or its override of a shared one (same ``code``)."""
    clean = str(code or "").strip().upper()
    if not _CODE_RE.match(clean):
        raise ValueError("Mã lý do phải là chữ in hoa không dấu, số hoặc gạch dưới "
                         "(ví dụ: SAI_NOI_DUNG).")
    values = (_label(label), bool(counts_for_ai), bool(ocr_only), bool(requires_note),
              int(ord_), _status(status))
    _check_reason(clean, status=values[5], requires_note=values[3])
    return _with_scope(_one(
        conn, "INSERT INTO kb_cancel_reason (tenant_id, code, label, counts_for_ai, "
              "ocr_only, requires_note, ord, status, updated_by) VALUES (%s, %s, %s, %s, %s,"
              " %s, %s, %s, %s) ON CONFLICT (coalesce(tenant_id, ''), code) DO UPDATE SET "
              "label = EXCLUDED.label, counts_for_ai = EXCLUDED.counts_for_ai, ocr_only = "
              "EXCLUDED.ocr_only, requires_note = EXCLUDED.requires_note, ord = EXCLUDED.ord,"
              " status = EXCLUDED.status, updated_at = NOW(), updated_by = "
              f"EXCLUDED.updated_by RETURNING {_REASON_COLS}",
        (tenant_id, clean, *values, actor)))  # type: ignore[return-value]


def update_reason(conn: Any, tenant_id: str, reason_id: int, *, actor: str,
                  **fields: Any) -> dict[str, Any] | None:
    """Patch an OWN row (the ``code`` is immutable: FAQ already carry it)."""
    row = _one(conn, f"SELECT {_REASON_COLS} FROM kb_cancel_reason WHERE id = %s AND "
                     "tenant_id = %s", (int(reason_id), tenant_id))
    if row is None:
        return None
    merged = {**row, **{k: v for k, v in fields.items() if v is not None}}
    return upsert_reason(conn, tenant_id, code=row["code"], label=merged["label"],
                         actor=actor, counts_for_ai=merged["counts_for_ai"],
                         ocr_only=merged["ocr_only"], requires_note=merged["requires_note"],
                         ord_=merged["ord"], status=merged["status"])


# ── quality thresholds (R-19, §11.3) ─────────────────────────────────────────


def list_thresholds(conn: Any, tenant_id: str, *,
                    include_archived: bool = False) -> list[dict[str, Any]]:
    return [_with_scope(r) for r in _rows(  # type: ignore[misc]
        conn, f"SELECT {_THRESHOLD_COLS} FROM kb_quality_threshold WHERE (tenant_id IS NULL "
              "OR tenant_id = %s) AND (%s OR status = 'active') ORDER BY metric, period, "
              "coalesce(department_slug, ''), tenant_id NULLS FIRST, id",
        (tenant_id, include_archived))]


def get_threshold(conn: Any, tenant_id: str, threshold_id: int) -> dict[str, Any] | None:
    return _with_scope(_one(conn, f"SELECT {_THRESHOLD_COLS} FROM kb_quality_threshold "
                                  "WHERE id = %s AND (tenant_id IS NULL OR tenant_id = %s)",
                            (int(threshold_id), tenant_id)))


def upsert_threshold(conn: Any, tenant_id: str, *, metric: str, period: str,
                     max_ratio: float, min_count: int, actor: str,
                     department_slug_value: str | None = None,
                     status: str = "active") -> dict[str, Any]:
    """This tenant's threshold for (department or all, metric, period)."""
    if not re.match(METRIC_PATTERN, str(metric or "")):
        raise ValueError("Chỉ số chỉ nhận M1…M9 (có thể kèm a) hoặc REASON_SHARE.")
    if period not in THRESHOLD_PERIODS:
        raise ValueError(f"Chu kỳ chỉ nhận {list(THRESHOLD_PERIODS)}.")
    ratio = float(max_ratio)
    if not 0 <= ratio <= 1:
        raise ValueError("Ngưỡng tỉ lệ phải từ 0 đến 1 (ví dụ 0.25 = 25%).")
    if int(min_count) < 0:
        raise ValueError("Cỡ mẫu tối thiểu không được âm.")
    dept = clean_department(department_slug_value, required=False)
    return _with_scope(_one(
        conn, "INSERT INTO kb_quality_threshold (tenant_id, department_slug, metric, period, "
              "max_ratio, min_count, status, updated_by) VALUES (%s, %s, %s, %s, %s, %s, %s, "
              "%s) ON CONFLICT (coalesce(tenant_id, ''), coalesce(department_slug, ''), "
              "metric, period) DO UPDATE SET max_ratio = EXCLUDED.max_ratio, min_count = "
              "EXCLUDED.min_count, status = EXCLUDED.status, updated_at = NOW(), updated_by "
              f"= EXCLUDED.updated_by RETURNING {_THRESHOLD_COLS}",
        (tenant_id, dept, metric, period, ratio, int(min_count), _status(status),
         actor)))  # type: ignore[return-value]


def update_threshold(conn: Any, tenant_id: str, threshold_id: int, *, actor: str,
                     **fields: Any) -> dict[str, Any] | None:
    row = _one(conn, f"SELECT {_THRESHOLD_COLS} FROM kb_quality_threshold WHERE id = %s "
                     "AND tenant_id = %s", (int(threshold_id), tenant_id))
    if row is None:
        return None
    merged = {**row, **{k: v for k, v in fields.items() if v is not None}}
    return upsert_threshold(conn, tenant_id, metric=row["metric"], period=row["period"],
                            max_ratio=merged["max_ratio"], min_count=merged["min_count"],
                            actor=actor, department_slug_value=row["department_slug"],
                            status=merged["status"])


# ── lifecycle settings (R-14, D-8) ───────────────────────────────────────────


def _cron(value: Any) -> str:
    fields = str(value or "").split()
    if len(fields) != 5:
        raise ValueError("Lịch chạy phải là biểu thức cron 5 trường (phút giờ ngày tháng "
                         "thứ), ví dụ “5 0 * * *”.")
    for text, (low, high) in zip(fields, _CRON_BOUNDS):
        for item in text.split(","):
            base, _, step = item.partition("/")
            if step and (not step.isdigit() or int(step) < 1):
                raise ValueError(f"Bước “/{step}” trong lịch chạy không hợp lệ.")
            if base == "*":
                continue
            ends = base.split("-")
            if len(ends) > 2 or not all(e.isdigit() and low <= int(e) <= high for e in ends):
                raise ValueError(f"Trường “{text}” của lịch chạy ngoài khoảng {low}–{high}.")
    return " ".join(fields)


def _recipients(value: Any) -> list[str]:
    """A list of identity usernames, lower-cased (the directory matches usernames
    exactly and stores them lower-case), de-duplicated in order; ``[]`` clears it."""
    if not isinstance(value, list):
        raise ValueError("Người nhận cảnh báo chất lượng AI phải là danh sách tên đăng nhập.")
    names: list[str] = []
    for item in value:
        name = str(item).strip().lower() if isinstance(item, str) else ""
        if not _USERNAME_RE.match(name):
            raise ValueError(f"“{item}” không phải tên đăng nhập hợp lệ (chữ thường, số, "
                             "dấu . _ - @; tối đa 100 ký tự).")
        if name not in names:
            names.append(name)
    if len(names) > MAX_RECIPIENTS:
        raise ValueError(f"Tối đa {MAX_RECIPIENTS} người nhận cảnh báo chất lượng AI.")
    return names


def setting_value(key: str, value: Any) -> Any:
    """Validate one setting value by its key; unknown keys are refused."""
    if key not in SETTING_KEYS:
        raise ValueError(f"Khoá cấu hình chỉ nhận {list(SETTING_KEYS)}.")
    if key == "daily_job_cron":
        return _cron(value)
    if key == "daily_job_timezone":
        try:
            ZoneInfo(str(value))
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"Múi giờ “{value}” không tồn tại (ví dụ Asia/Ho_Chi_Minh).")
        return str(value)
    if key == SETTING_AI_RECIPIENTS:
        return _recipients(value)
    if key in ROLE_LABEL_SETTINGS:
        label = " ".join(str(value or "").split()) if isinstance(value, str) else ""
        if not label or len(label) > ROLE_LABEL_MAX:
            raise ValueError(f"Nhãn vai không được để trống và tối đa {ROLE_LABEL_MAX} ký tự.")
        return label
    limits = _INT_LIMITS[key]
    if isinstance(value, bool) or not isinstance(value, int) \
            or not limits[0] <= value <= limits[1]:
        raise ValueError(f"“{key}” phải là số nguyên từ {limits[0]} đến {limits[1]}.")
    return value


def list_settings(conn: Any, tenant_id: str) -> list[dict[str, Any]]:
    return [_with_scope(r) for r in _rows(  # type: ignore[misc]
        conn, f"SELECT {_SETTING_COLS} FROM kb_lifecycle_setting WHERE tenant_id IS NULL OR "
              "tenant_id = %s ORDER BY key, coalesce(department_slug, ''), tenant_id NULLS "
              "FIRST, id", (tenant_id,))]


def put_setting(conn: Any, tenant_id: str, *, key: str, value: Any, actor: str,
                department_slug_value: str | None = None) -> dict[str, Any]:
    """This tenant's value of ``key`` (for one department, or all of them) — or, for a
    :data:`SCHEDULE_SETTINGS` key, the deployment's one value (shared row). The returned
    row carries ``previous_value`` (the value it replaced, ``None`` = none) for the audit
    (old / new, R-27)."""
    from psycopg.types.json import Jsonb

    clean = setting_value(key, value)
    dept = clean_department(department_slug_value, required=False)
    if dept is not None and key in TENANT_WIDE_SETTINGS:
        raise ValueError(f"“{key}” áp dụng cho cả đơn vị — không đặt riêng theo phòng ban.")
    owner = None if key in SCHEDULE_SETTINGS else tenant_id
    old = _one(conn, "SELECT value FROM kb_lifecycle_setting WHERE tenant_id IS NOT DISTINCT "
                     "FROM %s AND department_slug IS NOT DISTINCT FROM %s AND key = %s",
               (owner, dept, key))
    row = _with_scope(_one(
        conn, "INSERT INTO kb_lifecycle_setting (tenant_id, department_slug, key, value, "
              "updated_by) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (coalesce(tenant_id, ''),"
              " coalesce(department_slug, ''), key) DO UPDATE SET value = EXCLUDED.value, "
              f"updated_at = NOW(), updated_by = EXCLUDED.updated_by RETURNING {_SETTING_COLS}",
        (owner, dept, key, Jsonb(clean), actor)))
    return {**row, "previous_value": None if old is None else old["value"]}  # type: ignore


__all__ = [
    "ConfigConflict", "MAX_RECIPIENTS", "OTHER_REASON", "ROLE_LABEL_SETTINGS",
    "SCHEDULE_SETTINGS", "SEEDED_REASON_CODES", "SETTING_KEYS",
    "TENANT_WIDE_SETTINGS", "clean_department", "get_reason", "get_threshold",
    "list_reasons", "list_settings", "list_thresholds", "put_setting", "setting_value",
    "update_reason", "update_threshold", "upsert_reason", "upsert_threshold",
]
