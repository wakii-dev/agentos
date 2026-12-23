"""HR-specific redaction policies and HRRedactor (r7-r12).

Extracted from redactor.py to keep files under 500 LOC.
"""
from __future__ import annotations

import logging
import re

from .redactor import PolicyRegistry, RedactionPolicy, Redactor, TokenMap

logger = logging.getLogger(__name__)

# ── Additional regex patterns for HR PII ─────────────────────────────────────

_RE_SALARY = re.compile(r"\b(\d{1,3}(?:[.,]\d{3})*(?:\s*(?:VND|đ|triệu|tr)))\b", re.IGNORECASE)
_RE_SSN_NATIONAL_ID = re.compile(r"\b(\d{9}|\d{12})\b")
_RE_HEALTH_KEYWORDS = re.compile(
    r"(?i)\b(bệnh|disease|diagnosis|thuốc|medication|HIV|cancer|ung thư|"
    r"tiểu đường|diabetes|huyết áp|blood pressure|phẫu thuật|surgery|"
    r"thai sản|maternity|khám sức khỏe|health check)\b"
)
_RE_ADDRESS = re.compile(
    r"(?:số\s*\d+[A-Za-z]?\s*[,/]?\s*(?:đường|phố|ngõ|hẻm|ngách)"
    r"|(?:phường|xã|quận|huyện|thành phố|tỉnh)\s+[A-ZÀ-Ỹ])",
    re.IGNORECASE,
)
_RE_CONTRACT_CLAUSE = re.compile(
    r"(?i)(?:điều\s+\d+|article\s+\d+|khoản\s+\d+|clause\s+\d+)"
    r"[^.]*?(?:\.|$)"
)
_RE_FAMILY_INFO = re.compile(
    r"(?i)\b(vợ|chồng|con|spouse|wife|husband|child|dependent|"
    r"người phụ thuộc|bố|mẹ|father|mother|parent)\b"
)


def _mask_salary_numeric(text: str, token_map: TokenMap) -> str:
    """r7: Mask salary/compensation numeric values."""
    def _replace(m: re.Match) -> str:
        return token_map.get_or_create("SALARY", m.group(0))
    return _RE_SALARY.sub(_replace, text)


def _mask_health_medical(text: str, token_map: TokenMap) -> str:
    """r8: Mask health/medical information."""
    for m in _RE_HEALTH_KEYWORDS.finditer(text):
        start = text.rfind(".", 0, m.start()) + 1
        end = text.find(".", m.end())
        if end == -1:
            end = len(text)
        sentence = text[start:end].strip()
        if sentence:
            token = token_map.get_or_create("HEALTH", sentence)
            text = text[:start] + " " + token + " " + text[end:]
    return text


def _mask_contract_clauses(text: str, token_map: TokenMap) -> str:
    """r9: Mask specific contract clause content."""
    def _replace(m: re.Match) -> str:
        return token_map.get_or_create("CONTRACT", m.group(0))
    return _RE_CONTRACT_CLAUSE.sub(_replace, text)


def _mask_national_id(text: str, token_map: TokenMap) -> str:
    """r10: Mask SSN/national ID (CCCD/CMND)."""
    def _replace(m: re.Match) -> str:
        val = m.group(1)
        if len(val) in (9, 12):
            return token_map.get_or_create("NATID", val)
        return m.group(0)
    return _RE_SSN_NATIONAL_ID.sub(_replace, text)


def _mask_home_address(text: str, token_map: TokenMap) -> str:
    """r11: Mask home address information."""
    def _replace(m: re.Match) -> str:
        return token_map.get_or_create("ADDR", m.group(0))
    return _RE_ADDRESS.sub(_replace, text)


def _mask_family_info(text: str, token_map: TokenMap) -> str:
    """r12: Mask family/dependent information."""
    for m in _RE_FAMILY_INFO.finditer(text):
        start = text.rfind(".", 0, m.start()) + 1
        end = text.find(".", m.end())
        if end == -1:
            end = len(text)
        sentence = text[start:end].strip()
        if sentence:
            token = token_map.get_or_create("FAMILY", sentence)
            text = text[:start] + " " + token + " " + text[end:]
    return text


class HRRedactor(Redactor):
    """Extended redactor with HR-specific PII policies (r7-r12)."""

    def _redact_text(self, text: str, policy: RedactionPolicy, token_map: TokenMap) -> str:
        text = super()._redact_text(text, policy, token_map)

        feature = policy.feature
        if feature in ("r7_salary", "r7_salary_numeric"):
            text = _mask_salary_numeric(text, token_map)
        elif feature == "r8_health_medical":
            text = _mask_health_medical(text, token_map)
        elif feature == "r9_contract_clauses":
            text = _mask_contract_clauses(text, token_map)
        elif feature == "r10_national_id":
            text = _mask_national_id(text, token_map)
        elif feature == "r11_home_address":
            text = _mask_home_address(text, token_map)
        elif feature == "r12_family_info":
            text = _mask_family_info(text, token_map)
        elif feature == "hr_full":
            text = _mask_salary_numeric(text, token_map)
            text = _mask_national_id(text, token_map)
            text = _mask_home_address(text, token_map)
            text = _mask_family_info(text, token_map)
            text = _mask_health_medical(text, token_map)
            text = _mask_contract_clauses(text, token_map)

        return text


def register_hr_policies(registry: PolicyRegistry | None = None) -> None:
    """Register HR redaction policies r7-r12."""
    reg = registry or PolicyRegistry.get_instance()
    reg.register(RedactionPolicy(domain="hr", feature="r7_salary_numeric", mask_identity=True, mask_sample_values=False))
    reg.register(RedactionPolicy(domain="hr", feature="r8_health_medical", mask_identity=True, mask_sample_values=False))
    reg.register(RedactionPolicy(domain="hr", feature="r9_contract_clauses", mask_identity=True, mask_sample_values=False))
    reg.register(RedactionPolicy(domain="hr", feature="r10_national_id", mask_identity=True, mask_sample_values=False))
    reg.register(RedactionPolicy(domain="hr", feature="r11_home_address", mask_identity=True, mask_sample_values=False))
    reg.register(RedactionPolicy(domain="hr", feature="r12_family_info", mask_identity=True, mask_sample_values=False))
    reg.register(RedactionPolicy(domain="hr", feature="hr_full", mask_identity=True, mask_sample_values=False))
