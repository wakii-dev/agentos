"""Chat-shorthand normalisation for KB RETRIEVAL (Harness · Context, deterministic).

Employees type the way they chat: "nghỉ phép dc bn ngày", "ko có mã pin thì sao",
"tạo ticket ntn". Full-text search and e5 both see those as unknown tokens, so an
answerable question falls to the evidence gate and is refused. This expands a
closed dictionary of common Vietnamese chat abbreviations **as whole words only**
before retrieval / intent routing.

It never changes what the user sees (the transcript keeps their words) and adds
no facts — every expansion is the conventional meaning of the abbreviation.
Ambiguous short forms are deliberately NOT in the table: "k" (also "nghìn" in
amounts), "kh" (also "khách hàng"), "hong" (also "Hồng" — "Báo Hồng" policy),
"ns" (also "nhân sự").
"""
from __future__ import annotations

import re

#: abbreviation → expansion (lower-case keys; matched case-insensitively).
SHORTHAND: dict[str, str] = {
    "ko": "không", "khong": "không", "hok": "không",
    "dc": "được", "đc": "được", "duoc": "được",
    "ntn": "như thế nào", "nthe nao": "như thế nào",
    "bn": "bao nhiêu", "bnhieu": "bao nhiêu",
    "j": "gì", "gi": "gì",
    "mk": "mình", "mik": "mình",
    "vs": "với", "nv": "nhân viên", "cbnv": "cán bộ nhân viên",
    "trc": "trước", "r": "rồi", "z": "vậy", "zậy": "vậy", "dzậy": "vậy",
    "ak": "à", "ah": "à", "uk": "ừ", "oke": "ok",
    "lm": "làm", "đk": "đăng ký", "dk": "đăng ký",
    "sdt": "số điện thoại", "sđt": "số điện thoại",
    "bhxh": "bảo hiểm xã hội", "bhyt": "bảo hiểm y tế", "hđlđ": "hợp đồng lao động",
    "hdld": "hợp đồng lao động", "tncn": "thu nhập cá nhân",
}

_PATTERN = re.compile(
    r"(?<![\w])(" + "|".join(sorted((re.escape(k) for k in SHORTHAND), key=len, reverse=True))
    + r")(?![\w])",
    re.IGNORECASE,
)


def normalize_query(text: str) -> str:
    """``text`` with known chat shorthand expanded (whole words only)."""
    if not text:
        return text
    return _PATTERN.sub(lambda m: SHORTHAND[m.group(1).lower()], text)


__all__ = ["SHORTHAND", "normalize_query"]
