"""Contract of the requirements workbook sheet "Môi trường" (B decision 2026-10-25).

ONE definition imported by BOTH sides so they cannot drift:
  * the workbook builder (adds the sheet: header row = :data:`COLUMNS`, help row =
    :data:`HELP`, one row per ``(server_key, environment)``);
  * ``scripts/import_mcp_endpoints.py`` (reads it back into ``mcp_endpoints``).

The vocabularies (environments, auth methods) are NOT redefined here — they come from
the runtime registry DDL, so the sheet, the importer, the admin API and the database
CHECKs all share one list.

Cells are DATA, never secrets: the test account column holds a login NAME only; a cell
that looks like a password/token is refused by the importer
(``services.runtime.tools.secret_patterns``).
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:  # builder/importer run from anywhere in the repo
    sys.path.insert(0, str(_ROOT))

from services.runtime.tools.mcp_endpoints_ddl import AUTH_METHODS, ENVIRONMENTS  # noqa: E402

SHEET_NAME = "Môi trường"

#: Header row, in order. Key = column header text = registry field (except the two
#: identity columns ``server_key`` / ``environment``).
COLUMNS: tuple[str, ...] = (
    "server_key", "environment", "base_url", "auth_method", "credential_headers",
    "test_account", "rate_limit", "cross_env_of", "notes",
)

REQUIRED: tuple[str, ...] = ("server_key", "environment")

#: Help text the builder writes under the header (VN, for B filling the sheet).
HELP: dict[str, str] = {
    "server_key": "Mã hệ thống như trong danh sách server (vd jira-confluence).",
    "environment": "Một trong: " + " / ".join(ENVIRONMENTS) + ". Mỗi môi trường một dòng.",
    "base_url": "URL gốc của hệ thống ở môi trường này (https). Để trống nếu dùng chung "
                "URL của môi trường khác (điền cột cross_env_of).",
    "auth_method": "Một trong: " + " / ".join(AUTH_METHODS) + ".",
    "credential_headers": "Tên header nhận mã truy cập, cách nhau dấu phẩy "
                          "(vd X-Jira-Token). KHÔNG ghi giá trị mã.",
    "test_account": "CHỈ TÊN tài khoản thử (vd svc.agentos). KHÔNG ghi mật khẩu.",
    "rate_limit": "Giới hạn tốc độ, vd 60/phút.",
    "cross_env_of": "Hệ thống không có môi trường này ⇒ ghi môi trường được dùng thay "
                    "(vd uat). Để trống nếu có URL riêng.",
    "notes": "Ghi chú (không chứa thông tin bí mật).",
}

#: Registry fields a row may write (everything but the two identity columns).
FIELD_COLUMNS: tuple[str, ...] = tuple(c for c in COLUMNS if c not in REQUIRED)

__all__ = ["AUTH_METHODS", "COLUMNS", "ENVIRONMENTS", "FIELD_COLUMNS", "HELP", "REQUIRED",
           "SHEET_NAME"]
