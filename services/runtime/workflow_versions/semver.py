"""Semver cho phiên bản Quy trình (R-21, SDD ch.1 §1.5).

Vì sao cần module riêng thay vì so chuỗi
----------------------------------------
Dữ liệu thật trong ``workflows.version`` / ``workflow_versions.version`` KHÔNG
đồng dạng: template seed ghi ``"1.0.0"``, nhiều fixture test ghi ``"1.0"`` hoặc
``"1"``, ``activate_flow`` ghi ``"1.0.0"``. So sánh CHUỖI (``MAX(version)``) xếp
``"10.0.0" < "9.0.0"`` ⇒ publish lần thứ 10 sinh phiên bản **thụt lùi** và
``resolve_pin('latest_published')`` ghim SAI bản. Đó là silent-wrong ở biên dữ
liệu (§0 bất biến 4), nên thứ tự phải tính trên **tuple số**.

Khoan dung khi đọc, nghiêm ngặt khi ghi: :func:`try_parse` nhận mọi dạng đang có
trong DB (thiếu thành phần → 0) nhưng :func:`format_version` luôn ghi đủ ba
thành phần ``MAJOR.MINOR.PATCH``. Dữ liệu cũ không cần migrate; mọi bản publish
MỚI đều chuẩn.

``publish`` tăng **MINOR** (SDD §1.5 "publish tăng version"). MAJOR/PATCH do con
người quyết (đổi I/O / chỉ đổi tham số) nên KHÔNG tự động hoá ở đây — caller
truyền ``version=`` tường minh khi muốn nâng khác (§13.1.6 không bịa quy tắc
ngoài spec).

Build metadata (``+snapshot.<hash>``) được bỏ qua khi xếp thứ tự, theo semver
2.0.0 §10. Nó là cách ``workflow_versions.store`` đánh dấu bản ghim tự động cho
một quy trình chưa publish mà vẫn không đụng ``UNIQUE (workflow_id, version)``.
"""
from __future__ import annotations

import re

#: Phiên bản đầu tiên của một quy trình chưa từng publish.
INITIAL_VERSION = "1.0.0"

# Chỉ bắt tiền tố số (tuỳ chọn ``v``); hậu tố pre-release/build (``1.2.0-rc1``,
# ``1.2.0+snapshot.ab12``) được bỏ qua khi so thứ tự. Một hậu tố lạ vẫn parse
# được phần số đứng trước ⇒ không im lặng sai.
_NUM_PREFIX = re.compile(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?")


def try_parse(version: str | None) -> tuple[int, int, int] | None:
    """``"1.2"`` → ``(1, 2, 0)``; chuỗi KHÔNG mở đầu bằng số → ``None``.

    Phân biệt rõ "không đọc được" (``None``) với ``"0.0.0"`` (``(0, 0, 0)``):
    gộp hai ca này sẽ làm :func:`bump_minor` nhảy ``0.0.0`` → ``1.0.0`` thay vì
    ``0.1.0`` (một bản publish bị đổi MAJOR âm thầm).
    """
    if version is None:
        return None
    m = _NUM_PREFIX.match(str(version))
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))


def parse(version: str | None) -> tuple[int, int, int]:
    """Như :func:`try_parse` nhưng không đọc được → ``(0, 0, 0)``.

    Dùng làm **khoá xếp thứ tự** cho dữ liệu lịch sử nên không raise.
    """
    return try_parse(version) or (0, 0, 0)


def format_version(parts: tuple[int, int, int]) -> str:
    """``(1, 3, 0)`` → ``"1.3.0"`` (luôn đủ ba thành phần)."""
    return "%d.%d.%d" % parts


def bump_minor(version: str | None) -> str:
    """Phiên bản publish kế tiếp: tăng MINOR, PATCH về 0 (``1.2.5`` → ``1.3.0``).

    Không đọc được (``None`` / ``""`` / rác) → :data:`INITIAL_VERSION`.
    ``"0.0.0"`` hợp lệ và tăng thành ``"0.1.0"``. Build metadata bị loại khỏi
    kết quả (``1.0.0+snapshot.ab`` → ``1.1.0``) nên một bản ghim tự động không
    bao giờ truyền hậu tố của nó sang bản publish kế tiếp.
    """
    parts = try_parse(version)
    if parts is None:
        return INITIAL_VERSION
    major, minor, _patch = parts
    return format_version((major, minor + 1, 0))


def latest(versions: list[str] | tuple[str, ...]) -> str | None:
    """Phiên bản lớn nhất theo thứ tự SỐ (không phải thứ tự chuỗi).

    ``["9.0.0", "10.0.0"]`` → ``"10.0.0"`` (so chuỗi trả ``"9.0.0"`` — xem
    docstring module). Danh sách rỗng → ``None``.
    """
    if not versions:
        return None
    return max(versions, key=parse)


def next_version(existing: list[str] | tuple[str, ...]) -> str:
    """Phiên bản publish kế tiếp cho quy trình đã có ``existing`` phiên bản.

    Rỗng → :data:`INITIAL_VERSION`; ngược lại tăng MINOR của bản lớn nhất. Route
    publish và ``activate`` (= publish vN+1, R-21) dùng CHUNG hàm này nên hai
    đường không bao giờ lệch quy tắc đánh số.
    """
    top = latest(existing)
    if top is None:
        return INITIAL_VERSION
    return bump_minor(top)
