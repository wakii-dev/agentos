"""D1-P2 (tk_37e0947a30) thành phần 6 — Policy Gate Draft-Only cho dự án NDA.

org bật nda_draft_only (org_settings) → PR tạo ở chế độ DRAFT, 0 auto-merge.
Harness mặc định 0 auto-merge nên draft-only chỉ ảnh hưởng cờ gh + output."""
from __future__ import annotations

import json

from services.api.harness_watch import _rows


def nda_draft_only(org_id: str) -> bool:
    """Đọc cờ NDA draft-only của org — cột `nda` riêng (P0 pre-review: không
    trộn vào night_mode). Mặc định False."""
    rows = _rows("SELECT nda FROM org_settings WHERE org_id=%s", (org_id,))
    if not rows:
        return False
    raw = rows[0].get("nda")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return False
    return bool(isinstance(raw, dict) and raw.get("nda_draft_only"))


def pr_extra_flags(org_id: str) -> list[str]:
    """Flag gh extra khi tạo PR cho org NDA — ['--draft'] hoặc []."""
    return ["--draft"] if nda_draft_only(org_id) else []
