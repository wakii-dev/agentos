"""Hand-written cards for the labels no source row produces (spec R-1, T-4b).

``kb:default``, ``status``, ``teach``, ``smalltalk``, ``out_of_scope`` — written once,
here, as DATA, and versioned like every other card: :func:`cards.ensure_system_cards`
installs them as ``draft`` cards per tenant and a reviewer approves them (no card
reaches the router unreviewed, B 2026-10-24). The reserved "none of these" option is
not a stored card: :mod:`.card_render` appends it to every shortlist.

Phrasings are CLASSES, not transcripts of any golden (rules §7.3). The EN texts are
written alongside (bilingual, R-1) and are reviewed with the VI ones.
"""
from __future__ import annotations

from typing import Any

#: Bumped by hand whenever a text below changes (the hash changes anyway; this is
#: the human-readable marker in ``source.ref``).
SYSTEM_CARDS_REVISION = "2026-10-24.1"


def _lang(name: str, purpose: str, keys: list[str], examples: list[str]) -> dict[str, Any]:
    return {"name": name, "purpose": purpose, "keys": keys, "examples": examples,
            "not_this": []}


_DATA: dict[str, dict[str, Any]] = {
    "kb:default": {
        "kind": "kb", "family": "question",
        "vi": _lang("Hỏi đáp quy định, chính sách",
                    "Trả lời câu hỏi về quy trình, quy định nội bộ dựa trên tài liệu.",
                    ["quy định", "chính sách", "hướng dẫn", "thủ tục"],
                    ["quy định nghỉ phép năm thế nào",
                     "thủ tục hoàn ứng cần giấy tờ gì"]),
        "en": _lang("Policy and procedure questions",
                    "Answer questions about internal procedures and policies from documents.",
                    ["policy", "procedure", "guideline", "rule"],
                    ["what is the annual leave policy",
                     "which papers do I need to settle an advance"]),
    },
    "status": {
        "kind": "status", "family": "status",
        "vi": _lang("Xem tình hình các việc đã giao",
                    "Cho biết các lượt chạy gần đây của tôi đang ở đâu, xong hay lỗi.",
                    ["tiến độ", "trạng thái", "lượt chạy"],
                    ["việc em giao hôm qua xong chưa", "các lượt chạy gần đây của em"]),
        "en": _lang("Status of my requests",
                    "Show where my recent runs are, finished or failed.",
                    ["progress", "status", "run"],
                    ["is the job I gave yesterday done", "my recent runs"]),
    },
    "teach": {
        "kind": "teach", "family": "teach",
        "vi": _lang("Dạy việc mới cho nhân viên số",
                    "Bắt đầu dạy một quy trình mới để nhân viên số làm thay.",
                    ["dạy việc", "quy trình mới", "tự động hoá"],
                    ["em muốn dạy một việc mới", "tạo quy trình tự động cho việc này"]),
        "en": _lang("Teach a digital worker a new task",
                    "Start teaching a new procedure for a digital worker to do.",
                    ["teach", "new procedure", "automate"],
                    ["I want to teach a new task", "automate this job for me"]),
    },
    "smalltalk": {
        "kind": "smalltalk", "family": "question",
        "vi": _lang("Chào hỏi, nói chuyện thường",
                    "Lời chào, cảm ơn, câu xã giao không yêu cầu việc gì.",
                    ["chào", "cảm ơn"], ["chào em", "cảm ơn nhiều nhé"]),
        "en": _lang("Greetings and small talk",
                    "Greetings, thanks, social phrases that ask for no work.",
                    ["hello", "thanks"], ["hi there", "thanks a lot"]),
    },
    "out_of_scope": {
        "kind": "out_of_scope", "family": "question",
        "vi": _lang("Ngoài phạm vi công việc",
                    "Yêu cầu không thuộc công việc của công ty.",
                    ["ngoài phạm vi"], ["kể chuyện cười đi", "dự báo giá vàng tuần sau"]),
        "en": _lang("Out of scope",
                    "Requests that are not company work.",
                    ["out of scope"], ["tell me a joke", "forecast next week's gold price"]),
    },
}


def system_card_bodies(tenant_id: str) -> list[dict[str, Any]]:
    """The system card BODIES for ``tenant_id`` (pure, deterministic order)."""
    out = []
    for label in sorted(_DATA):
        data = _DATA[label]
        en = dict(data["en"], translated_by="platform", reviewed_by=None)
        out.append({
            "kind": data["kind"], "family": data["family"], "label": label,
            "vi": dict(data["vi"]), "en": en, "slots": [],
            "filters": {"tenant": tenant_id},
            "source": {"ref": f"system@{SYSTEM_CARDS_REVISION}", "version_hash": ""},
        })
    return out


__all__ = ["SYSTEM_CARDS_REVISION", "system_card_bodies"]
