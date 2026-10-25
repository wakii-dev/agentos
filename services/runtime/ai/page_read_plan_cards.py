"""The ``sheet_preview`` + ``work_plan`` cards of a page-read plan (spec
cowork-sheet-row-enrich H10, R-1/R-2, §Design "Thẻ Bản kế hoạch việc").

Harness mapping (rules §0): **Governance** — every badge and permission level is derived
from the plan's facts, never said by a model: the file read, the verification and the copy
are the platform's own work (``self`` · Q0); opening each link reads a site in the
person's browser — a known reader profile means nothing has to be taught, so it is Q1 and
``permission`` until the person has granted reads on that origin (``device_site_grants``),
then ``self``. ``readiness.missing`` names exactly the grant still needed. Copy is
platform-authored Vietnamese (persona ``em`` / ``anh chị``). Pure; the shapes are the
contract's (``chat_card_schema``), validated by the tests.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

#: ``work_plan.steps[].step_key`` of the platform steps (the device step uses its own key).
READ_FILE, VERIFY, WRITE_COPY = "read_file", "verify", "write_copy"
#: ``readiness.missing[].step_key`` of "the machine has no folder to save the page in".
#: Deliberately NOT a step key: a client ticks a missing item off when the site of ITS
#: step is granted, and a site grant does not give the machine a folder.
DOWNLOAD_FOLDER = "download_folder"
#: ``replay_payload.MACHINE_STATE_REASONS`` → what the person does about it (Devices page).
FOLDER_MISSING_TEXT = {
    "download_grant_missing": "Chọn thư mục tải về trên máy để Cowork lưu trang",
    "download_write_capability_missing":
        "Cho phép Cowork ghi tệp vào thư mục tải về trên máy (trang Thiết bị)",
}
SAMPLE_ROWS = 5


def _host(origin: str) -> str:
    return origin.split("://", 1)[-1]


def sheet_preview(*, attachment: Mapping[str, Any], profile: Mapping[str, Any],
                  link_column: str | None, sample_rows: Sequence[Sequence[Any]]
                  ) -> dict[str, Any]:
    """The file as Em read it: sheet, columns with their kind, the link column, ≤5 rows."""
    def cell(value: Any) -> str:
        return "" if value is None or value != value else str(value)  # NaN → ""

    return {"card": "sheet_preview", "attachment_id": str(attachment["attachment_id"]),
            "filename": str(attachment.get("filename") or ""),
            "sheet": profile.get("sheet"), "sheets": list(profile.get("sheets") or []),
            "row_count": int(profile.get("row_count") or 0),
            "columns": [{"name": str(c["name"]), "kind": str(c["kind"]),
                         "filled": int(c.get("filled") or 0)}
                        for c in profile.get("columns") or []],
            "link_column": link_column,
            "sample_rows": [[cell(v) for v in row] for row in list(sample_rows)[:SAMPLE_ROWS]]}


def work_plan(*, plan_id: str, plan_hash: str, attachment: Mapping[str, Any],
              profile: Mapping[str, Any], match: Any, device_step: str,
              granted: bool, folder_missing: str | None = None) -> dict[str, Any]:
    """The four-step plan: read file · open each link and read the fields · verify · write
    the copy; ``readiness`` waits for the read grant on the reader's origin and for a
    machine folder to save the pages in (``folder_missing`` = the refusal code)."""
    host = _host(match.origin)
    labels = ", ".join(t["label"] for t in match.targets)
    rows = int(profile.get("row_count") or 0)
    steps = [
        {"step_key": READ_FILE, "badge": "self", "permission_level": "Q0",
         "text": f"Em đọc file {attachment.get('filename') or ''}: {rows} dòng, "
                 f"cột {match.link_column}"},
        {"step_key": device_step, "badge": "self" if granted else "permission",
         "permission_level": "Q1", "origin": match.origin, "reader": match.profile_id,
         "text": f"Mở từng link trên Chrome và đọc {labels} — em đã biết cách đọc trang "
                 f"{host}" + ("" if granted else f" · cần anh chị cho phép đọc {host}")},
        {"step_key": VERIFY, "badge": "self", "permission_level": "Q0",
         "text": "Em kiểm tra số (đúng bài, số làm tròn, giảm bất thường)"},
        {"step_key": WRITE_COPY, "badge": "self", "permission_level": "Q0",
         "text": "Em ghi số mới vào bản sao file, kèm ghi chú từng dòng"},
    ]
    missing = [] if granted else [
        {"step_key": device_step, "text": f"Cho phép em đọc trang {host}"}]
    if folder_missing:
        missing.append({"step_key": DOWNLOAD_FOLDER, "text": FOLDER_MISSING_TEXT.get(
            folder_missing, FOLDER_MISSING_TEXT["download_grant_missing"])})
    return {"card": "work_plan", "plan_id": plan_id, "plan_hash": plan_hash,
            "file": {"attachment_id": str(attachment["attachment_id"]),
                     "filename": str(attachment.get("filename") or ""),
                     "sheet": profile.get("sheet"), "rows": rows,
                     "link_column": match.link_column,
                     "hosts": [{"host": h, "count": n} for h, n in match.hosts]},
            "steps": steps, "readiness": {"ok": not missing, "missing": missing}}


__all__ = ["DOWNLOAD_FOLDER", "FOLDER_MISSING_TEXT", "READ_FILE", "VERIFY", "WRITE_COPY",
           "sheet_preview", "work_plan"]
