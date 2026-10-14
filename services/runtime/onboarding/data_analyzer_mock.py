"""Deterministic heuristic detectors for the onboarding data analyzer.

Split out of ``data_analyzer.py`` (Item C / R-C1, architecture-honest-gaps-closeout
§4.4) so the parsing module stays under the <500 LOC guardrail and so the heuristic
path is a single, test-pinned source of truth.

These functions are the FALLBACK / mock path: when ``LLM_MOCK=1`` (or no Anthropic
key is configured, or the model is unavailable) the analyzer's semantic enrichment
is produced entirely from these regex/keyword heuristics — byte-identical to the
pre-LLM behaviour. The real LLM path (``data_analyzer.enrich_profile``) only
AUGMENTS what these heuristics already found; it never overrides a high-confidence
regex hit.
"""
from __future__ import annotations

import re

# PII detection patterns
_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RE_PHONE_VN = re.compile(r"(\+?84|0)[35789]\d{8}")
_RE_CCCD = re.compile(r"\b\d{12}\b")
_RE_MST = re.compile(r"\b\d{10}(-\d{3})?\b")
_RE_CREDIT_CARD = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")


def infer_dtype(values: list[str]) -> str:
    """Infer column data type from sample values."""
    non_null = [v for v in values if v and v.strip()]
    if not non_null:
        return "unknown"
    int_count = sum(1 for v in non_null if re.match(r"^-?\d+$", v.strip()))
    float_count = sum(1 for v in non_null if re.match(r"^-?\d+[.,]\d+$", v.strip()))
    date_count = sum(1 for v in non_null if re.match(r"^\d{4}[-/]\d{2}[-/]\d{2}", v.strip()))
    bool_count = sum(1 for v in non_null if v.strip().lower() in ("true", "false", "0", "1", "yes", "no"))
    n = len(non_null)
    if date_count > n * 0.7:
        return "date"
    if int_count > n * 0.7:
        return "integer"
    if float_count > n * 0.7:
        return "float"
    if bool_count > n * 0.7:
        return "boolean"
    return "string"


def detect_pii(col_name: str, values: list[str]) -> str | None:
    """Detect PII type from column name and sample values.

    HIGH-CONFIDENCE detector: a name-keyword or a value-regex match here is
    authoritative. The LLM enrichment in ``data_analyzer`` is forbidden from
    overriding a non-None result from this function.
    """
    name_lower = col_name.lower()
    # Name-based heuristics
    if any(k in name_lower for k in ("email", "e_mail", "e-mail")):
        return "email"
    if any(k in name_lower for k in ("phone", "điện_thoại", "dien_thoai", "sdt", "mobile")):
        return "phone"
    if any(k in name_lower for k in ("cccd", "cmnd", "id_number", "citizen", "national_id")):
        return "national_id"
    if any(k in name_lower for k in ("mst", "tax_id", "tax_code", "ma_so_thue")):
        return "tax_id"
    if any(k in name_lower for k in ("credit_card", "card_number", "the_tin_dung")):
        return "credit_card"
    if any(k in name_lower for k in ("ho_ten", "full_name", "ten_nv", "employee_name", "customer_name")):
        return "name"
    # Value-based detection
    sample = [v for v in values[:100] if v and v.strip()]
    if sample:
        email_hits = sum(1 for v in sample if _RE_EMAIL.search(v))
        if email_hits > len(sample) * 0.5:
            return "email"
        phone_hits = sum(1 for v in sample if _RE_PHONE_VN.search(v))
        if phone_hits > len(sample) * 0.5:
            return "phone"
        cccd_hits = sum(1 for v in sample if _RE_CCCD.match(v.strip()))
        if cccd_hits > len(sample) * 0.5:
            return "national_id"
    return None


def detect_fk(col_name: str, dtype: str, unique_ratio: float) -> bool:
    """Heuristic: column is FK candidate if name ends with _id and has moderate uniqueness."""
    name_lower = col_name.lower()
    if name_lower.endswith("_id") or name_lower.endswith("_code"):
        return True
    if dtype == "integer" and 0.01 < unique_ratio < 0.5:
        return True
    return False


def infer_entity_hints(headers: list[str]) -> list[str]:
    """Infer entity hints from column names (keyword heuristic)."""
    entity_hints: list[str] = []
    all_cols_lower = " ".join(h.lower() for h in headers)
    if any(k in all_cols_lower for k in ("employee", "nhan_vien", "staff")):
        entity_hints.append("employee")
    if any(k in all_cols_lower for k in ("customer", "khach_hang", "client")):
        entity_hints.append("customer")
    if any(k in all_cols_lower for k in ("invoice", "hoa_don", "bill")):
        entity_hints.append("invoice")
    if any(k in all_cols_lower for k in ("product", "san_pham", "item")):
        entity_hints.append("product")
    if any(k in all_cols_lower for k in ("order", "don_hang", "purchase")):
        entity_hints.append("order")
    if any(k in all_cols_lower for k in ("salary", "luong", "payroll")):
        entity_hints.append("payroll")
    if any(k in all_cols_lower for k in ("transaction", "giao_dich")):
        entity_hints.append("transaction")
    return entity_hints
