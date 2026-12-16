"""What a ``folder_transfer`` step was asked to do, and the one report it gives back (spec
``cowork-folder-transfer`` R-6, R-7). Pure: no database, no machine, no tool.

Harness mapping (rules G0): **Validation**. Every file of the listing must be in exactly one
of three lists (to send, skipped, to fix) BEFORE anything is sent. The report then splits
them into four groups whose sum is the listing's count, or the step fails: a report with a
file missing would read as "all done".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..devices.file_transfers import name_key

MAX_FILE_BYTES = 10 * 1024 * 1024  # contract `EdgeJobFileUpload.max_bytes`
DEFAULT_RATE_PER_MINUTE = 30
DEFAULT_TIMEOUT_SECONDS = 12 * 3600
DONE, SKIPPED, TO_FIX, FAILED = "done", "skipped", "to_fix", "failed"
GROUPS = (DONE, SKIPPED, TO_FIX, FAILED)

#: What a person reads beside a file. A code without words here shows the generic one.
NOTES: dict[str, str] = {
    "already_sent": "Đã gửi ở lượt trước.",
    "not_moved": "Đã gửi, chưa chuyển được sang thư mục đã xong.",
    "name_taken": "Đã gửi. Thư mục đã xong có sẵn file trùng tên nên giữ nguyên chỗ cũ.",
    "not_sent_from_here": "Đã gửi từ máy khác nên máy này không chuyển file.",
    "too_large": "File vượt dung lượng cho phép.",
    "file_changed": "File đã bị sửa, đổi tên hoặc xóa sau khi đọc thư mục.",
    "file_unreadable": "Máy không đọc được file.",
    "uncertain": "Không rõ đã gửi tới chưa. Kiểm trên hệ thống nhận. Nếu chưa có, lưu lại "
                 "file rồi chạy lại.",
    "busy": "Một lượt chạy khác đang gửi file này.",
    "deadline": "Hết thời gian chạy trước khi tới file này. Chạy lại để gửi tiếp.",
    "grant_miss": "Máy không còn quyền với thư mục đã chọn.",
    "device_revoked": "Máy đã bị hủy liên kết.",
    "upload_host_miss": "Địa chỉ nhận file chưa được quản trị khai cho đơn vị.",
    "destination_down": "Hệ thống nhận file đang lỗi nên dừng gửi. Chạy lại sau để gửi tiếp.",
    "link_invalid": "Hệ thống không trả về địa chỉ nhận file hợp lệ.",
}
#: The report is a step result: past this size it could not be stored, after the sending.
MAX_REPORT_BYTES = 1_800_000
_REASON_CHARS = 300
_OTHER_NOTE = "Chưa gửi được. Chạy lại để thử lại."


class PlanError(ValueError):
    """The step was told something that cannot be carried out. A ``ValueError``: Temporal does
    not retry it."""


@dataclass(frozen=True)
class Plan:
    server: str
    tool: str
    arguments: dict[str, Any]
    argument_fields: dict[str, str]
    url_field: str
    headers_field: str
    destination: str
    max_bytes: int
    rate_per_minute: int
    timeout_s: int
    skipped_label: str
    #: ``{name_key: row}`` of the files to send, in listing order.
    to_send: dict[str, dict]
    skipped: dict[str, str | None]
    to_fix: dict[str, str | None]
    files: list[dict] = field(default_factory=list)

    def arguments_for(self, file: dict) -> dict[str, Any]:
        """The link tool's arguments for one file: the constants, plus one column each from
        the file's own row (``name`` and ``bytes`` are always there)."""
        row = {**self.to_send[name_key(file["name"])], "name": file["name"],
               "bytes": file["bytes"]}
        out = dict(self.arguments)
        for argument, column in self.argument_fields.items():
            value = row.get(column)
            if value is None or value == "":
                raise PlanError(f"file {file['name']!r} thiếu cột {column!r}")
            out[argument] = value if isinstance(value, (bool, int, float)) else str(value)
        return out


def rows_of(value: Any, where: str) -> list[dict]:
    """The rows of a list step or a table step, whichever form it crossed the boundary in."""
    from ..perf.table_transport import maybe_resolve

    if value is None or (isinstance(value, dict) and value.get("skipped") is True):
        return []  # the step that makes the list had no job on this run
    value = maybe_resolve(value)
    if hasattr(value, "to_dict") and hasattr(value, "columns"):
        value = value.to_dict(orient="records")
    if not isinstance(value, list):
        raise PlanError(f"`{where}` phải là một danh sách.")
    return [item if isinstance(item, dict) else {"name": item} for item in value]


def _text(inputs: dict, key: str, default: str = "", *, limit: int = 200) -> str:
    value = inputs.get(key, default)
    if not isinstance(value, str) or len(value) > limit:
        raise PlanError(f"`{key}` phải là chuỗi, tối đa {limit} ký tự.")
    return value.strip()


def _whole(inputs: dict, key: str, default: int, low: int, high: int) -> int:
    value = inputs.get(key)
    value = default if value is None else value
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise PlanError(f"`{key}` phải là số nguyên từ {low} đến {high}.")
    return value


def _mapping(inputs: dict, key: str) -> dict:
    value = inputs.get(key)
    value = {} if value is None else value
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise PlanError(f"`{key}` phải là một đối tượng.")
    return dict(value)


def build(inputs: dict, files: list[dict]) -> Plan:
    """Check the step's inputs against the listing ``files`` (``folder_listing`` rows)."""
    server, tool = _text(inputs, "server"), _text(inputs, "tool")
    if not server or not tool:
        raise PlanError("Thiếu `server` hoặc `tool` để xin địa chỉ nhận file.")
    argument_fields = _mapping(inputs, "argument_fields")
    if not all(isinstance(v, str) and v for v in argument_fields.values()):
        raise PlanError("`argument_fields` phải là {tham số: tên cột}.")
    name_field = _text(inputs, "name_field", "name") or "name"
    reason_field = _text(inputs, "reason_field", "reason") or "reason"
    known = {name_key(f["name"]): f for f in files}
    seen: dict[str, str] = {}

    def take(where: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for row in rows_of(inputs.get(where), where):
            name = row.get(name_field, row.get("name"))
            key = name_key(name) if isinstance(name, str) else ""
            if key not in known:
                raise PlanError(f"`{where}` có file không nằm trong thư mục đã đọc: {name!r}.")
            if key in seen:
                raise PlanError(f"file {name!r} nằm ở cả `{seen[key]}` và `{where}`.")
            seen[key] = where
            out[key] = row
        return out

    destination = _text(inputs, "destination")
    if not destination:
        # Two steps may use one tool for two categories: the same file would then be "already
        # sent" for the second. Only the author knows, so it is never guessed.
        raise PlanError("Thiếu `destination`: tên cố định của nơi nhận, dùng để nhớ file nào "
                        "đã gửi tới đó.")
    chosen, skipped, to_fix = take("files"), take("skipped"), take("to_fix")
    missing = [f["name"] for key, f in known.items() if key not in seen]
    if missing:
        raise PlanError(f"{len(missing)} file trong thư mục không thuộc nhóm nào, ví dụ "
                        f"{missing[0]!r}. Không gửi file nào.")

    def why(rows: dict[str, dict]) -> dict[str, str | None]:
        return {key: str(row[reason_field])[:_REASON_CHARS] if row.get(reason_field) else None
                for key, row in rows.items()}

    reasons = {**why(skipped), **why(to_fix)}
    longest = max(len(note.encode()) for note in (*NOTES.values(), _OTHER_NOTE))
    size = sum(len(key.encode()) + len((reasons.get(key) or "").encode() or b" " * longest) + 80
               for key in known)
    if size > MAX_REPORT_BYTES:
        raise PlanError("Báo cáo của thư mục này quá dài để lưu. Rút ngắn lý do hoặc chia "
                        "thư mục ra. Không gửi file nào.")

    return Plan(
        server=server, tool=tool, arguments=_mapping(inputs, "arguments"),
        argument_fields=argument_fields,
        url_field=_text(inputs, "url_field", "url") or "url",
        headers_field=_text(inputs, "headers_field", "headers") or "headers",
        destination=destination,
        max_bytes=_whole(inputs, "max_bytes", MAX_FILE_BYTES, 1, MAX_FILE_BYTES),
        rate_per_minute=_whole(inputs, "rate_per_minute", DEFAULT_RATE_PER_MINUTE, 1, 600),
        timeout_s=_whole(inputs, "timeout_s", DEFAULT_TIMEOUT_SECONDS, 60, 24 * 3600),
        skipped_label=_text(inputs, "skipped_label") or "Bỏ qua",
        to_send={key: chosen[key] for key in known if key in chosen},
        skipped=why(skipped), to_fix=why(to_fix), files=list(files))


def note_for(code: str | None) -> str | None:
    return None if not code else NOTES.get(code, _OTHER_NOTE)


def report(plan: Plan, results: dict[str, tuple[str, str | None]]) -> dict[str, Any]:
    """The step's result. ``results``: ``{name_key: (done|failed, code)}`` of every file to
    send. Raises when the four groups do not add up to the listing."""
    rows: list[dict[str, Any]] = []
    for file in plan.files:
        key = name_key(file["name"])
        code = None
        if key in plan.skipped:
            group, note = SKIPPED, plan.skipped[key] or plan.skipped_label
        elif key in plan.to_fix:
            group, note = TO_FIX, plan.to_fix[key]
        elif key in results:
            group, code = results[key]
            note = note_for(code)
        else:
            raise PlanError(f"Không rõ kết quả của file {file['name']!r}.")
        rows.append({"name": key, "group": group, **({"code": code} if code else {}),
                     **({"note": note} if note else {})})
    counts = {group: sum(1 for row in rows if row["group"] == group) for group in GROUPS}
    if sum(counts.values()) != len(plan.files):
        raise PlanError(f"Tổng các nhóm ({sum(counts.values())}) khác số file của thư mục "
                        f"({len(plan.files)}).")
    return {"ok": True, "count": len(plan.files), **counts,
            "skipped_label": plan.skipped_label, "rows": rows}


__all__ = ["DONE", "FAILED", "GROUPS", "MAX_FILE_BYTES", "NOTES", "Plan", "PlanError",
           "SKIPPED", "TO_FIX", "build", "note_for", "report", "rows_of"]
