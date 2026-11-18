"""The marketing servers of ``dwf_catalog.SERVERS``, split off so the catalog keeps its size
budget. Same tuple shape; the order is kept by ``*MKT_SERVERS``.

MKT-03 (template DigitalWorker-MKTWorkflow-QuanTriMKT, GitLab #2209): Hệ thống quản trị Marketing
does not exist yet (sheet "Hệ thống mới": Dev Long Châu builds it, API "Chưa rõ"). AgentOS designs
the tools MKT-03 needs; the workflow runs on the mock (``MKT_PLANNED`` → ``dwf_catalog.PLANNED``).
"""
from __future__ import annotations

R, W = "read", "write"
MKT_SERVERS: list[tuple[str, str, str, str, list[tuple]]] = [
    ("mkt-admin", "Hệ thống quản trị Marketing", "long_chau", "skill_owner_secret (hệ thống chưa có — mock)", [
        ("get_store_profile", R, "L0", "shop_code", "found, shop_code, shop_name, status (active|closed), address, profile_version, updated_at, positions[{position_code, position_type, width_cm, height_cm, photo_ref, updated_at}] (MH 18)"),
        ("get_profile_submission", R, "L0", "shop_code", "found, submission_id, shop_code, change_reason (new_store|relocated|closed|resize), submitted_at, address?, positions[{position_code, position_type, action (add|update|remove), width_cm, height_cm, photo_ref}] (lượt khu vực gửi, MH 18)"),
        ("update_store_profile", W, "L3", "shop_code, submission_id, status, address?, positions[] (bộ đầy đủ sau cập nhật), change_note", "shop_code, profile_version, change_log_id (MH 24)"),
        ("request_resubmission", W, "L2", "shop_code, submission_id, reason", "shop_code, request_id"),
    ]),
]
#: Merged into ``dwf_catalog.PLANNED``: the workflow stays ``tested`` until the real MCP exists.
MKT_PLANNED = {"mkt-admin": "chờ Dev Long Châu dựng Hệ thống quản trị Marketing và đăng ký lên aegis (ADR-0095)"}
