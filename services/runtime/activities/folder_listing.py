"""The listing a machine made of a person's folder becomes the step's result (spec
``cowork-folder-transfer`` R-1, R-2, D-4).

Harness mapping (rules G0): **Validation**. ``edge_dispatch`` has already checked that the
uploaded object is the one the server asked for; this module holds its content to the
contract (``edge-job.schema.json#/$defs/EdgeJobFileListing``) and refuses anything that
would make the official file count wrong: a count that is not the number of files, two files
whose names read the same, a listing of another folder.

``files[].name`` is the NFC form: macOS may hand back a Vietnamese name decomposed, and every
later comparison (an employee code, a report row) must see one spelling. ``disk_name`` is
present only when the disk spells it differently; ``folder_transfer`` sends that one back to
the machine.
"""
from __future__ import annotations

import json
import unicodedata
from typing import Any

#: Most files one listing carries (contract ``EdgeJobFileListing.files``).
MAX_FILES = 5000
#: Bound on the uploaded document.
MAX_LISTING_BYTES = 4 * 1024 * 1024
#: Bound on the step result as Temporal stores it (its own limit is 2 MiB per payload).
MAX_OUTPUT_BYTES = 1_500_000
LISTING_FILENAME = "folder-listing.json"
LISTING_CONTENT_TYPE = "application/json"


def _refuse(message: str) -> Exception:
    from temporalio.exceptions import ApplicationError

    return ApplicationError(
        f"bad_result: {message}", "bad_result", type="EdgeResultInvalid", non_retryable=True)


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _entry(item: object) -> dict[str, Any]:
    if not isinstance(item, dict) or set(item) != {"name", "bytes", "modified_at"}:
        raise _refuse("một dòng trong danh sách file sai cấu trúc")
    name = item["name"]
    if (not isinstance(name, str) or not 1 <= len(name) <= 255 or "/" in name or "\\" in name
            or name in {".", ".."} or any(ord(ch) < 32 for ch in name)):
        raise _refuse("danh sách có tên file không hợp lệ")
    if not _whole(item["bytes"]) or not _whole(item["modified_at"]):
        raise _refuse("dung lượng hoặc giờ sửa của file không hợp lệ")
    shown = unicodedata.normalize("NFC", name)
    return {"name": shown, "bytes": item["bytes"], "modified_at": item["modified_at"],
            **({"disk_name": name} if name != shown else {})}


def parse_listing(raw: bytes, *, grant_id: str) -> dict[str, Any]:
    """``{grant_id, count, skipped_hidden, skipped_dirs, files}`` or a non-retryable error."""
    if len(raw) > MAX_LISTING_BYTES:
        raise _refuse("danh sách file quá lớn")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _refuse("danh sách file từ máy không phải JSON hợp lệ") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise _refuse("danh sách file từ máy sai cấu trúc")
    if not grant_id or data.get("grant_id") != grant_id:
        raise _refuse("danh sách file không thuộc thư mục đã chọn")
    if len(data["files"]) > MAX_FILES:
        raise _refuse(f"thư mục có hơn {MAX_FILES} file")
    if data.get("count") != len(data["files"]):
        raise _refuse("tổng số file không khớp với danh sách")
    skipped = {key: data.get(key) for key in ("skipped_hidden", "skipped_dirs")}
    if not all(_whole(value) for value in skipped.values()):
        raise _refuse("số mục bỏ qua không hợp lệ")
    files = [_entry(item) for item in data["files"]]
    seen: set[str] = set()
    for item in files:
        if item["name"] in seen:
            raise _refuse(f"hai file đọc lên cùng một tên: {item['name']!r}. Đổi tên một file "
                          "rồi chạy lại")
        seen.add(item["name"])
    out = {"grant_id": grant_id, "count": len(files), **skipped, "files": files}
    if len(json.dumps(out)) > MAX_OUTPUT_BYTES:
        raise _refuse("thư mục có quá nhiều file cho một lượt. Chia thành nhiều thư mục nhỏ "
                      "hơn rồi chạy lại")
    return out


def listing_outputs(job: dict, object_key: str) -> dict[str, Any]:
    """The outputs of a succeeded ``file_list`` job, beside the generic ones."""
    from .device_result import _read_object

    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    listing = parse_listing(_read_object(object_key, max_bytes=MAX_LISTING_BYTES),
                            grant_id=str(payload.get("grant_id") or ""))
    return {**listing, "done_dir": payload.get("done_dir")}


__all__ = ["LISTING_CONTENT_TYPE", "LISTING_FILENAME", "MAX_FILES", "listing_outputs",
           "parse_listing"]
