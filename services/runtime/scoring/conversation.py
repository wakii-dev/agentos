"""Generic, data-agnostic conversation-structure analyzer for QA scoring.

Why this exists (calibration round-2): the AI judge over-penalised "late/omission"
criteria (confirm address / delivery / payment / order-summary) on chats where the
CRITERIA ITSELF says AUTO-PASS — namely when the customer stopped replying / the
chat auto-closed, or the customer had already volunteered that info. The rubric
*documented* those auto-pass rules, but they were left to the LLM to infer (it did
so unreliably — "bắt lỗi rập khuôn"). This module computes the STRUCTURAL FACTS
those auto-pass rules depend on *deterministically*, so gating no longer relies on
LLM judgement.

Nothing here is use-case specific. It parses a ``[time] Role: message`` transcript
into turns and derives generic signals (who spoke last, did the customer stop
replying, did the flow reach a transactional stage, what did the customer already
say). WHICH steps consume WHICH signals is declared as DATA on the rubric
(``RubricStep.stage_gated`` / ``auto_pass_keywords``) — the engine stays agnostic.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Role tokens → canonical role. Case-insensitive; spaces stripped for the lookup.
_ROLE_MAP = {
    "customer": "customer", "khach": "customer", "khách": "customer", "kh": "customer",
    "user": "customer", "buyer": "customer", "guest": "customer", "khachhang": "customer",
    # naming-ignore: "agent" ở đây là NHÂN VIÊN CSKH (người) trong bản ghi hội thoại khách
# naming-ignore: hàng — miền khác hẳn "agent" của nền tảng. Đổi khoá sẽ làm dòng ghi
# naming-ignore: "agent:" không còn được nhận ⇒ lượt bị bỏ ⇒ điểm QA đổi âm thầm.
# naming-ignore: Khoá của map là TOKEN NGƯỜI DÙNG GHI (vd "agent:",
    # "nv:", "cskh:"), KHÔNG phải tên nội bộ ⇒ "agent" phải tiếp tục được nhận  naming-ignore
    # (đổi tên vocab không được làm mất một nhãn hội thoại đã có). Giá trị là
    # tên canonical mới.
    "worker": "worker", "agent": "worker", "nhanvien": "worker", "nhânviên": "worker", "nv": "worker",  # naming-ignore: alias đầu vào của người dùng
    "sale": "worker", "cskh": "worker", "tuvanvien": "worker", "employee": "worker", "staff": "worker",
    "bot": "bot", "chatbot": "bot", "auto": "bot", "system": "system", "hethong": "system", "note": "system",
}
# Optional "[HH:MM:SS]" (or any bracketed) prefix, then a short role token, then ":".
_HDR = re.compile(r"^\s*(?:\[[^\]]*\]\s*)?([A-Za-zÀ-ỹ][A-Za-zÀ-ỹ ._/]{0,24}?)\s*:\s?(.*)$")
# Vietnamese phone number the customer typed (0xxxxxxxxx / +84...).
_PHONE = re.compile(r"(?<!\d)(?:0|\+?84)\d{8,10}(?!\d)")
# Strong "customer confirmed a purchase" signals → the flow reached a transactional
# stage, so an omission of a late step is a REAL lapse (do not leniently auto-pass).
# Conservative on purpose: weak/ambiguous intent leaves reached_checkout=False, which
# keeps the lenient auto-pass (the desired direction — avoid false positives).
_CHECKOUT_KW = (
    "chốt", "chot don", "chốt đơn", "cho mình đặt", "cho minh dat", "cho em đặt",
    "cho e đặt", "cho mình lấy", "cho minh lay", "cho em lấy", "cho e lấy", "đặt giúp",
    "lấy giúp", "ok đặt", "ok lấy", "đặt đơn", "mình lấy", "em lấy", "lấy đơn", "đặt mua",
)
_CHECKOUT_QTY = re.compile(
    r"\b\d+\s*(hộp|hop|vỉ|vi|lọ|lo|chai|tuýp|tuyp|gói|goi|viên|vien|hũ|hu|ống|ong|liều|lieu|ngày|ngay|cái|cai)\b"
)


def _norm_role(tok: str) -> str | None:
    t = tok.strip().lower()
    return _ROLE_MAP.get(t) or _ROLE_MAP.get(t.replace(" ", ""))


@dataclass(frozen=True)
class ConversationFacts:
    last_speaker: str            # customer | worker | bot | system | unknown
    customer_no_reply_at_end: bool  # last substantive msg was worker/bot (customer didn't reply)
    reached_checkout: bool       # customer expressed a clear purchase confirmation
    n_customer: int
    n_worker: int
    total_turns: int
    customer_text: str = ""      # lowercased concat of customer messages (keyword match)
    customer_signals: frozenset[str] = field(default_factory=frozenset)  # structural tokens e.g. __phone__


def analyze(text: str) -> ConversationFacts:
    """Parse a transcript into deterministic structural facts. Robust to unknown
    role labels and multi-line messages; never raises on malformed input."""
    turns: list[tuple[str, str]] = []
    cur_role: str | None = None
    cur: list[str] = []
    for line in (text or "").splitlines():
        m = _HDR.match(line)
        role = _norm_role(m.group(1)) if m else None
        if role:
            if cur_role is not None:
                turns.append((cur_role, " ".join(cur).strip()))
            cur_role, cur = role, [m.group(2)]
        elif cur_role is not None:
            cur.append(line.strip())
    if cur_role is not None:
        turns.append((cur_role, " ".join(cur).strip()))

    subst = [t for t in turns if t[0] in ("customer", "worker", "bot")]
    last_speaker = subst[-1][0] if subst else "unknown"
    n_customer = sum(1 for r, _ in turns if r == "customer")
    n_worker = sum(1 for r, _ in turns if r in ("worker", "bot"))
    customer_text = " ".join(t for r, t in turns if r == "customer").lower()

    signals: set[str] = set()
    if _PHONE.search(customer_text):
        signals.add("__phone__")

    reached = any(kw in customer_text for kw in _CHECKOUT_KW) or bool(_CHECKOUT_QTY.search(customer_text))

    return ConversationFacts(
        last_speaker=last_speaker,
        customer_no_reply_at_end=last_speaker in ("worker", "bot"),
        reached_checkout=reached,
        n_customer=n_customer,
        n_worker=n_worker,
        total_turns=len(turns),
        customer_text=customer_text,
        customer_signals=frozenset(signals),
    )


def should_autopass(step, facts: ConversationFacts) -> tuple[bool, str]:
    """Deterministic auto-pass decision for one rubric step, mirroring the rubric's
    own written Auto-Pass rules. Returns (auto_pass, reason).

    Rules (in order):
      1. Customer already volunteered this info (``auto_pass_keywords`` matched in the
         customer's own messages / structural signals) → worker needn't re-ask.
      2. Step is ``stage_gated`` AND the customer stopped replying AND the flow never
         reached a clear checkout → the conversation didn't get to this step.
    Otherwise no auto-pass (a genuine omission on a real order still counts).
    """
    kws = getattr(step, "auto_pass_keywords", None) or []
    for kw in kws:
        if kw in facts.customer_signals:
            return True, f"auto-pass: KH đã tự cung cấp (tín hiệu {kw})"
        if kw != "__phone__" and kw and kw in facts.customer_text:
            return True, f"auto-pass: KH đã tự cung cấp ('{kw}')"
    if getattr(step, "stage_gated", False) and facts.customer_no_reply_at_end and not facts.reached_checkout:
        return True, "auto-pass: hội thoại chưa tới bước này / KH không phản hồi"
    return False, ""


__all__ = ["ConversationFacts", "analyze", "should_autopass"]
