"""The aspect checklist a derived FAQ set is asked to cover (spec kb-harness-hardening R-12).

**Data, not logic.** One row per aspect an internal-policy section can state — who it applies
to, the conditions, the amount, the deadline, the paperwork, the steps, the exceptions, the
penalty, the contact point, the effective date. :mod:`faq_gen` renders these rows INTO the
derivation prompt, so the model is asked for a question per aspect the section actually
states instead of stopping at whichever fact it noticed first (the B6 gap: one section
yielded a FAQ about its amount and nothing about its paperwork or its deadline, so an
employee asking the other half of the same article matched no FAQ at T1).

Why a prompt is the right place, and why that does not weaken anything (rules.md §0
invariant 2): asking cannot make an answer true, so nothing here is relied upon for
correctness. The publish gate (:func:`faq_gate.verify_spans`) still proves every answer span
verbatim against the section text, and an aspect the section does not state simply yields a
proposal the gate throws away. The checklist moves *question coverage* — recall — which is
exactly what R-12 is about.

Order is meaning: :data:`ASPECTS` is listed most-asked first and the prompt asks the model to
keep that order, because the per-section cap (``config_tunables.get_kb_faq_max_per_section``)
truncates the model's list from the END (``faq_gen._coerce_faqs``). A section richer than the
cap therefore loses its least-central aspects deterministically rather than an arbitrary one.

Adding, re-wording or dropping an aspect is a data edit in this file and nothing else.
:data:`ASPECT_IDS` is the stable ascii vocabulary a captured prompt or a review can be keyed
on; the ``label``/``instruction`` are the Vietnamese text the model reads.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Aspect:
    """One checklist row: a stable ascii id, the Vietnamese label the model reads, and a
    one-line Vietnamese instruction saying what that aspect means."""

    aspect_id: str
    label: str
    instruction: str


#: The checklist, most-asked first (see the module docstring on why the order matters).
ASPECTS: tuple[Aspect, ...] = (
    Aspect("applies_to", "Đối tượng áp dụng",
           "ai thuộc diện áp dụng (chức danh, khối, chi nhánh, loại hợp đồng)"),
    Aspect("conditions", "Điều kiện",
           "phải thoả điều kiện gì mới được hưởng hoặc được làm"),
    Aspect("amount", "Mức tiền / quyền lợi",
           "số tiền, số ngày, tỷ lệ, hạn mức hoặc quyền lợi cụ thể"),
    Aspect("deadline", "Thời hạn",
           "thời hạn, hạn chót, thời điểm phải nộp hoặc phải hoàn thành"),
    Aspect("documents", "Hồ sơ / chứng từ",
           "giấy tờ, biểu mẫu, chứng từ phải có"),
    Aspect("procedure", "Thủ tục / các bước",
           "trình tự các bước phải làm và ai duyệt"),
    Aspect("exceptions", "Ngoại lệ",
           "trường hợp không áp dụng hoặc áp dụng khác"),
    Aspect("penalties", "Chế tài",
           "hậu quả khi làm sai, không nộp hoặc nộp trễ"),
    Aspect("contact", "Đầu mối liên hệ",
           "bộ phận hoặc đầu mối phải liên hệ, hệ thống phải dùng"),
    Aspect("effective_date", "Ngày hiệu lực",
           "ngày bắt đầu, ngày hết hiệu lực, văn bản bị thay thế"),
)

#: Stable ascii vocabulary, in :data:`ASPECTS` order.
ASPECT_IDS: tuple[str, ...] = tuple(a.aspect_id for a in ASPECTS)


def checklist_block() -> str:
    """:data:`ASPECTS` as prompt lines — ``- <label> (<id>): <instruction>``.

    Pure and deterministic, and generated from the table rather than written beside it, so
    the prompt cannot drift from the data (a test pins the rendered block against
    :data:`ASPECTS`).
    """
    return "\n".join(f"- {a.label} ({a.aspect_id}): {a.instruction}" for a in ASPECTS)


__all__ = ["ASPECTS", "ASPECT_IDS", "Aspect", "checklist_block"]
