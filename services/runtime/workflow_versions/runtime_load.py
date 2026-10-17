"""Nạp định nghĩa cho một ca làm ở phía ACTIVITY (worker) — R-21 gap #2, T-26.

Thành phần harness: **Context** (thành phần 1).

Vì sao worker phải nạp bản ĐÃ GHIM
----------------------------------
``workflow.py::load_workflow_def`` vốn đọc ``SELECT definition_json FROM
workflows`` = bản **sống**. Owner sửa quy trình giữa lúc ca làm đang chạy ⇒ các
bước còn lại của ca làm đó đổi hành vi, và một replay Temporal sau đó nạp lại một
định nghĩa khác định nghĩa đã chạy. Ca làm "thành công" theo một quy trình mà
không ai chọn — silent-wrong (§0 bất biến 4).

Vì sao KHÔNG đổi tham số activity (determinism)
-----------------------------------------------
``RunWorkflow`` thân workflow gọi ``execute_activity("load_workflow_def",
workflow_def_id, …)``. Đổi tham số (thêm ``run_id``) là đổi lệnh được ghi trong
history ⇒ cần ``workflow.patched`` và vẫn là rủi ro replay cho 100% ca làm đang
chạy. Không cần: **workflow id của ``RunWorkflow`` LÀ ``run_id``** ở CẢ HAI đường
khởi động (đã đọc code xác nhận):

* ``services/api/routes_runs.py::start_run`` → ``client.start_workflow(…, id=run_id)``
* ``services/runtime/workflow.py::ScheduledRunWorkflow`` →
  ``workflow.start_child_workflow(RunWorkflow.run, …, id=run_id)``

Nên activity tự đọc ``activity.info().workflow_id`` (phía activity, I/O được
phép — cùng khuôn mà ``worker_activities.py`` đã dùng cho ``attempt``) và thân
workflow KHÔNG đổi một ký tự ⇒ ca làm đang chạy replay y nguyên lịch sử.
Context7 (temporalio/sdk-python, bản cài 1.30.0): ``activity.info()`` trả
``Info`` có ``workflow_id: str | None`` và chỉ gọi được trong activity context;
``activity.in_activity()`` là cách kiểm context an toàn.
"""
from __future__ import annotations

import logging
from typing import Any

from ._common import coerce_definition, rowval
from .store import pinned_definition_for_run

logger = logging.getLogger("agentos.runtime.workflow_versions.runtime_load")


def current_run_id() -> str | None:
    """``run_id`` của ca làm đang chạy, đọc từ activity context.

    ``None`` khi KHÔNG ở trong activity (đường gọi trực tiếp trong unit test,
    executor dev in-process) ⇒ caller rơi về định nghĩa sống như trước.
    """
    try:
        from temporalio import activity

        if not activity.in_activity():
            return None
        return activity.info().workflow_id or None
    except Exception as exc:  # noqa: BLE001 — không có context/SDK ⇒ không có run_id
        logger.debug("không đọc được activity info: %s", exc)
        return None


def live_definition(cur, workflow_def_id: str) -> dict | None:
    """Định nghĩa SỐNG trong ``workflows`` (đường rơi về khi chưa ghim)."""
    cur.execute("SELECT definition_json FROM workflows WHERE id=%s", (workflow_def_id,))
    row = cur.fetchone()
    if row is None:
        return None
    return coerce_definition(rowval(row, "definition_json")) or None


def definition_for_activity(
    store: Any, workflow_def_id: str, *, run_id: str | None = None
) -> tuple[dict | None, str]:
    """``(definition, source)`` cho activity nạp định nghĩa; ``source`` =
    ``pinned`` | ``live`` | ``none``.

    Thứ tự: bản ĐÃ GHIM của ca làm (``runs.workflow_version_id``) → định nghĩa
    sống → ``None`` (caller rơi tiếp về bản mẫu trên đĩa rồi fail-loud).

    Giữ đường rơi về "live" để một ca làm CŨ (tạo trước T-26, chưa ghim) không
    chết giữa đường — degrade-to-resolvable, không silent-wrong: mỗi lần rơi về
    đều ghi log kèm ``run_id``.
    """
    rid = run_id or current_run_id()
    with store._conn() as c:
        cur = c.cursor()
        if rid:
            pinned = pinned_definition_for_run(cur, rid)
            if pinned:
                return (pinned, "pinned")
            logger.warning(
                "ca làm %s chưa ghim phiên bản (hoặc bản ghim rỗng) → nạp định nghĩa "
                "sống của %s; kiểm lại store.create_run",
                rid, workflow_def_id,
            )
        live = live_definition(cur, workflow_def_id)
    return (live, "live") if live else (None, "none")
