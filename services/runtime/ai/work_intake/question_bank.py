"""The bank of common ask-back questions — deterministic, no LLM (spec work-intake R-25,
R-26, AD-9; prototype ``qSrc/qGet/qPer/qOdd/qApp/qScale``, P:292-298).

Eight closed questions are ALWAYS asked, in the order of the spec table (D42): files,
source, login, changes, writes, unknown, review, scale. ``source`` stays before ``login``:
the 6 RÕ "Lấy dữ liệu" line reads the FIRST answered group-get question. Each is built in the ONE question shape the LLM
questions use (contract ``WorkIntakeAskBackQuestion``): ``question_id = bank.<key>``
(stable, so asking again keeps an earlier answer), ``origin = bank``, the 6 RÕ field
the answer fills, ``from`` (story / file / missing), the text, 2..4 options. ``group``
is never written here: it is the field's lane from ``six_ro.GROUP`` (the one table),
except that the file-map question is not a diagram node.

``allow_other`` follows the prototype's ``x``: the LAST option is the open one — choosing
it opens a free-text box (e.g. "Còn thứ khác", "Người khác duyệt"; for ``bank.files``,
"Còn thiếu file" opens the missing-file picker). The texts are the prototype's own; the
three dynamic ones read the story (recipient), the files (counts) and the workplace mode
(unit word).
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from services.runtime.work_intake import six_ro
from services.runtime.work_intake import story as _story

#: Text bounds of the contract (``WorkIntakeAskBackQuestion.text``).
TEXT_MIN, TEXT_MAX = 8, 160
#: Placeholder of the recipient when the story has none or it does not fit the text.
DEFAULT_RECIPIENT = "người nhận"


def _files_text(files: list[Mapping[str, Any]], _story_: Mapping[str, Any], _mode: str) -> str:
    inputs = len(_story.file_names(files, "input"))
    results = len(_story.file_names(files, "result"))
    if inputs + results:
        head = f"Oshin số nhận được {inputs} file mẫu" + (
            f" và {results} file kết quả" if results else "") + "."
    else:
        head = "Oshin số chưa nhận được file nào."
    return head + " Anh/chị xem lại từng bước bên dưới: còn thiếu file nào không?"


def _review_text(_files: list, story: Mapping[str, Any], _mode: str) -> str:
    def text(to: str) -> str:
        return f"Trước khi gửi kết quả cho {to}, có cần ai xem lại không?"
    rendered = text(_story._text(story.get("recipient")) or DEFAULT_RECIPIENT)
    return rendered if len(rendered) <= TEXT_MAX else text(DEFAULT_RECIPIENT)


def _scale_text(_files: list, _story_: Mapping[str, Any], mode: str) -> str:
    return f"Các {_story.MODE_UNIT[mode]} khác có làm việc này giống anh/chị không?"


def _fixed(text: str):
    return lambda _files, _story_, _mode: text


#: key → (field, from, node label, options, allow_other, kind, text(files, story, mode)).
BANK: dict[str, tuple[str, str, str, tuple[str, ...], bool, str, Any]] = {
    "files": ("goal.systems", "file", "File đã gửi", ("Đủ file rồi", "Còn thiếu file"),
              True, "files", _files_text),
    "source": ("goal.systems", "story", "Nguồn dữ liệu",
               ("Tôi tải lên mỗi lần", "Oshin số tự đăng nhập và lấy về",
                "Người khác gửi qua email"), False, "choice",
               _fixed("Mỗi lần làm, số liệu hoặc tài liệu đầu vào đến từ đâu?")),
    "login": ("goal.systems", "missing", "Cách đăng nhập",
              ("Không cần đăng nhập", "Tài khoản và mật khẩu", "Có mã OTP hoặc captcha",
               "Cách khác"), True, "choice",
              _fixed("Khi lấy dữ liệu trên hệ thống hoặc trang web, anh/chị đăng nhập thế nào?")),
    "changes": ("output.steps", "story", "Thay đổi mỗi lần chạy", ("Đúng", "Còn thứ khác"),
                True, "choice",
                _fixed("Mỗi lần chạy chỉ thay đổi khoảng thời gian (ngày, tuần hoặc tháng). "
                       "Đúng không?")),
    "writes": ("output.steps", "missing", "Ghi vào hệ thống",
               ("Chỉ xem và lấy số liệu", "Chưa rõ", "Có, nhập hoặc sửa vào hệ thống"), True,
               "choice",
               _fixed("Oshin số có cần nhập hoặc sửa dữ liệu trong hệ thống nào không?")),
    "unknown": ("output.steps", "missing", "Gặp trường hợp lạ",
                ("Dừng lại hỏi tôi", "Ghi chú lại rồi làm tiếp", "Bỏ qua"), False, "choice",
                _fixed("Gặp trường hợp chưa từng kể (thiếu số liệu, sai mẫu) thì Oshin số "
                       "làm gì?")),
    "review": ("output.result", "missing", "Người duyệt",
               ("Tôi xem trước rồi mới gửi", "Gửi thẳng", "Người khác duyệt"), True, "choice",
               _review_text),
    "scale": ("goal.why", "missing", "Đơn vị khác",
              ("Nơi nào cũng làm", "Chỉ một số nơi", "Không rõ"), False, "choice",
              _scale_text),
}

#: Ids of the bank questions, in the order they are shown.
QUESTION_IDS: tuple[str, ...] = tuple(f"bank.{key}" for key in BANK)
if six_ro.SCALE_QUESTION_ID not in QUESTION_IDS:  # six_ro reads this question's answer
    raise RuntimeError("bank has no scale question for six_ro")


def build(*, mode: str, story: Mapping[str, Any],
          files: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """The eight bank questions for this ticket, in display order (contract shape)."""
    rows = list(files)
    out = []
    for key, (field, source, node, options, allow_other, kind, text) in BANK.items():
        out.append({
            "question_id": f"bank.{key}", "origin": "bank", "field": field, "from": source,
            "file_ref": None, "evidence": None, "text": text(rows, story, mode),
            "options": list(options), "allow_other": allow_other,
            "group": six_ro.group_of(field) if kind == "choice" else None,
            "node_label": node, "kind": kind,
        })
    return out


def bank_fields() -> tuple[str, ...]:
    """6 RÕ fields the bank already asks about (the LLM must not ask them again)."""
    return tuple(dict.fromkeys(v[0] for v in BANK.values()))


__all__ = ["BANK", "DEFAULT_RECIPIENT", "QUESTION_IDS", "TEXT_MAX", "TEXT_MIN", "bank_fields",
           "build"]
