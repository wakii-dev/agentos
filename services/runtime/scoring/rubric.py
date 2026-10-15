"""Generic rubric config for Conversation/Document QA scoring.

Design (plan: docs/plans/conversation-qa-scoring.html):
    A rubric is DATA, not code. Any QA-scoring use case (pharmacist chat, call-center
    QA, contract review, another shop's chat) is expressed as a ``RubricConfig`` —
    the rule surface. NOTHING here is use-case specific: the pharmacist rubric is a
    seed fixture (``pharma_chat_v1``), not hardcoded logic.

Score model:
    total = sum(step.score for steps applicable to the conversation's intent)
            + communication deduction (<= 0)
    then a CRITICAL penalty (điểm liệt) multiplies the whole: total *= (1 - pct/100).
    The arithmetic is DETERMINISTIC (see ``aggregate.py``) — the LLM only judges
    per-step scores + flags violations; it never does the math (a POC found the LLM
    mis-computes totals, e.g. critical=100% but total=2.5).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

APPLIES_ALL = "*"


@dataclass(frozen=True)
class RubricStep:
    id: str
    label: str
    max: float
    criteria: str
    applies_to: list[str] = field(default_factory=lambda: [APPLIES_ALL])
    #: Deduction mode: explicit named violations to check. Each = {"id","desc","deduct"}.
    #: The LLM returns which violation ids it observed; aggregate sums their deducts
    #: (capped at ``max``). Forcing a concrete yes/no per violation makes the judge
    #: actually FIND lapses instead of defaulting to full marks.
    violations: list[dict] = field(default_factory=list)
    #: GENERIC auto-pass gating (data-agnostic; driven by structural conversation
    #: facts computed in ``conversation.py``, not by any use-case logic):
    #: * ``stage_gated`` — a "late/omission" step: if the conversation did NOT reach it
    #:   (the customer stopped replying / seen-no-reply / chat auto-closed) the step is
    #:   AUTO-PASSED deterministically (its violations are cleared before aggregation),
    #:   because you cannot fault the worker for a step the flow never got to.
    #: * ``auto_pass_keywords`` — if the CUSTOMER themselves already supplied this info
    #:   (their messages contain any keyword), the step AUTO-PASSES (the worker needn't
    #:   re-ask; re-asking would hurt CX). Keywords are DATA in the rubric, so the engine
    #:   stays use-case-agnostic. Both mirror the rubric's own written "Auto Pass" rules.
    stage_gated: bool = False
    auto_pass_keywords: list[str] = field(default_factory=list)

    def applies(self, intent: str | None) -> bool:
        if APPLIES_ALL in self.applies_to:
            return True
        return (intent or "") in self.applies_to


@dataclass(frozen=True)
class RubricPenalty:
    """A non-additive rule. ``deduction`` subtracts up to ``max_deduct`` from the
    total; ``critical`` (điểm liệt) multiplies the total by ``(1 - pct/100)``."""
    id: str
    label: str
    type: str  # "deduction" | "critical"
    max_deduct: float = 0.0
    levels: list[dict[str, Any]] = field(default_factory=list)  # critical: [{"pct":50,"when":...}]


@dataclass(frozen=True)
class RubricConfig:
    id: str
    total_max: float
    steps: list[RubricStep]
    intents: list[str] = field(default_factory=list)
    penalties: list[RubricPenalty] = field(default_factory=list)
    locale: str = "vi"
    #: "additive" — steps EARN points from 0 (must-do); a step not done = 0.
    #: "deduction" — steps start at FULL and AUTO-PASS when not reached; the LLM only
    #: reports DEDUCTIONS for observed violations. Real QA baselines are deduction-style
    #: (a short-but-fine chat keeps a high score), so ``deduction`` matches human/Gemini
    #: grading far better than ``additive`` (proven by the AI_vs_Baseline calibration).
    mode: str = "additive"

    def step_ids(self) -> list[str]:
        return [s.id for s in self.steps]

    def validate(self) -> None:
        """Fail-loud on a malformed rubric (fixture/config error must never ship silently)."""
        if not self.id:
            raise ValueError("rubric.id required")
        if not self.steps:
            raise ValueError("rubric.steps must be non-empty")
        ids = self.step_ids()
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate step ids in rubric {self.id}")
        for s in self.steps:
            if s.max <= 0:
                raise ValueError(f"step {s.id}: max must be > 0")
        for p in self.penalties:
            if p.type not in ("deduction", "critical"):
                raise ValueError(f"penalty {p.id}: type must be deduction|critical")
            if p.type == "critical":
                for lv in p.levels:
                    pct = lv.get("pct")
                    if not isinstance(pct, (int, float)) or not (0 <= pct <= 100):
                        raise ValueError(f"penalty {p.id}: critical level pct must be 0..100")

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RubricConfig":
        steps = [RubricStep(id=s["id"], label=s.get("label", s["id"]), max=float(s["max"]),
                            criteria=s.get("criteria", ""),
                            applies_to=list(s.get("applies_to", [APPLIES_ALL])),
                            violations=list(s.get("violations", [])),
                            stage_gated=bool(s.get("stage_gated", False)),
                            auto_pass_keywords=list(s.get("auto_pass_keywords", []))) for s in d.get("steps", [])]
        pens = [RubricPenalty(id=p["id"], label=p.get("label", p["id"]), type=p["type"],
                             max_deduct=float(p.get("max_deduct", 0.0)),
                             levels=list(p.get("levels", []))) for p in d.get("penalties", [])]
        rc = cls(id=d["id"], total_max=float(d.get("total_max", 0.0)), steps=steps,
                 intents=list(d.get("intents", [])), penalties=pens, locale=d.get("locale", "vi"),
                 mode=d.get("mode", "additive"))
        rc.validate()
        return rc


# ── Seed fixture (TEST/DATA, not production logic) ────────────────────────────
#: The pharmacist-chat rubric from docs/requirements/ecom. Lives here as a seed so
#: the generic engine has a concrete rubric to exercise; a real deployment stores
#: rubrics in Postgres and edits them via config — this is just the bootstrap row.
PHARMA_CHAT_V1: dict[str, Any] = {
    "id": "pharma_chat_v1", "locale": "vi", "total_max": 10,
    "intents": ["tu_van_mua", "khieu_nai", "kiem_tra_don", "hoi_chung", "spam"],
    "steps": [
        {"id": "buoc1", "label": "Chào & xác định nhu cầu", "max": 1,
         "applies_to": ["tu_van_mua", "khieu_nai", "kiem_tra_don", "hoi_chung"],
         "criteria": "Chào đúng mẫu ('Cảm ơn Quý khách đã liên hệ nhà thuốc FPT Long Châu!') + xin tên KH + xưng hô đúng tuổi (18-59 Anh/Chị; >=60 Cô/Chú)."},
        {"id": "buoc2", "label": "Tư vấn sản phẩm", "max": 2, "applies_to": ["tu_van_mua"],
         "criteria": "2.1 (0.5) hỏi/xác nhận SĐT + địa chỉ. 2.2 (1.5) báo giá SP + tồn kho, tư vấn CTKM/khuyến mãi hoặc SP thay thế nếu hết hàng."},
        {"id": "buoc3", "label": "Nhận hàng & thanh toán", "max": 2, "applies_to": ["tu_van_mua"],
         "criteria": "3.1 (0.5) phương thức nhận hàng + phí ship. 3.2 (1) tư vấn FSell/cài app/đổi điểm. 3.3 (0.5) mời thanh toán online trước."},
        {"id": "buoc4", "label": "Tổng hợp đơn & chào kết", "max": 2, "applies_to": ["tu_van_mua"],
         "criteria": "4.1 (1) tổng hợp đơn (SP, SL, thành tiền, tên, địa chỉ). 4.2 (1) chào kết đầy đủ."},
        {"id": "xu_ly_tinh_huong", "label": "Xử lý tình huống", "max": 3, "applies_to": [APPLIES_ALL],
         "criteria": "Xử lý đúng tình huống phát sinh (hết hàng, đổi ý, khiếu nại, đổi COD...)."},
    ],
    "penalties": [
        {"id": "giao_tiep", "label": "Giao tiếp - trình bày", "type": "deduction", "max_deduct": 1,
         "criteria": "Thiếu cảm ơn/xin lỗi khi cần, bố cục lộn xộn, sai chính tả, không in đậm thông tin quan trọng, câu cụt."},
        {"id": "thai_do", "label": "Ý thức - thái độ (điểm liệt)", "type": "critical",
         "levels": [
             {"pct": 50, "when": "Câu từ thiếu lịch sự; tự ý kết thúc chat không rõ lý do."},
             {"pct": 100, "when": "Vi phạm nghiêm trọng; không tạo đơn khi đủ 3 điều kiện (có SĐT + nhu cầu mua + không trùng đơn cũ)."},
         ]},
    ],
}


def pharma_chat_v1() -> RubricConfig:
    return RubricConfig.from_dict(PHARMA_CHAT_V1)


# ── AI deduction rubric (the "AI chấm chat thuốc (HT)" barem the QA team actually
#    uses; deduction-from-full + auto-pass unreached steps). This matches the human/
#    Gemini baseline; the earlier additive PHARMA_CHAT_V1 over-failed short chats. ──
_AUTOPASS_NOTE = ("AUTO-PASS (đủ điểm, deduction=0) nếu bước này KHÔNG áp dụng / hội thoại "
                  "CHƯA đi tới bước này / KH chủ động cung cấp trước. Chỉ trừ khi có VI PHẠM quan sát được.")
PHARMA_CHAT_AI_V2: dict[str, Any] = {
    "id": "pharma_chat_ai_v2", "locale": "vi", "total_max": 10, "mode": "deduction",
    "intents": ["tu_van_mua", "khieu_nai", "kiem_tra_don", "hoi_chung", "spam"],
    "steps": [
        {"id": "chao_dau", "label": "Chào đầu", "max": 1, "applies_to": [APPLIES_ALL],
         "criteria": "Worker chào mẫu ('Cảm ơn quý khách đã liên hệ', 'Nhà thuốc Long Châu xin chào'…). " + _AUTOPASS_NOTE,
         "violations": [{"id": "no_greeting", "deduct": 1,
             "desc": "Worker (người) tiếp nhận và trả lời KH nhưng KHÔNG có bất kỳ lời chào mẫu nào (không cụm 'cảm ơn quý khách'/'Long Châu xin chào'/'nhà thuốc … xin chào'…). CHỈ xét khi có worker người tham gia. Nếu CÓ chào mẫu (kể cả bot) → false."}]},
        {"id": "xac_dinh_nhu_cau", "label": "Xác định nhu cầu KH", "max": 3, "applies_to": ["tu_van_mua"],
         "criteria": "Khai thác/xác nhận đủ thông tin bán hàng theo KB. " + _AUTOPASS_NOTE,
         "violations": [
             {"id": "repeat_question", "deduct": 3, "desc": "Worker HỎI LẠI đúng thông tin/vấn đề KH VỪA nhắn (bắt KH lặp lại)."},
             {"id": "abandon_after_wait", "deduct": 3, "desc": "Worker nói 'đợi ít phút kiểm tra' rồi BỎ RƠI KH (không quay lại trả lời trong đoạn chat)."},
             {"id": "instock_no_price", "deduct": 1, "desc": "CHỈ vi phạm khi: KH hỏi MUA/hỏi GIÁ một SP cụ thể VÀ worker xác nhận CÒN HÀNG, nhưng KHÔNG nêu giá bằng text HAY hình ảnh trong cả cuộc chat. Nếu KH không hỏi giá, giá đã gửi (kể cả qua ảnh/bảng giá/link SP), hết hàng, hoặc chat không nhằm mua SP đó → false."},
             {"id": "wrong_oos_kb", "deduct": 3, "desc": "LỖI NẶNG (-3, điểm liệt tiêu chí): SP KH hỏi bị HẾT HÀNG/không kinh doanh, VÀ worker KHÔNG đề xuất bất kỳ SP/hoạt chất thay thế nào. CHỈ xét khi trong chat worker xác nhận hết hàng/kkd. Nếu worker CÓ gợi ý SP khác (dù tên khác) → false."}]},
        {"id": "xac_nhan_dia_chi", "label": "Xác nhận địa chỉ", "max": 1, "applies_to": ["tu_van_mua"],
         "criteria": "Xác nhận SĐT/địa chỉ theo KB. " + _AUTOPASS_NOTE,
         "stage_gated": True,
         "auto_pass_keywords": ["địa chỉ", "dia chi", "số nhà", "so nha", "quận", "huyện", "phường", "xã", "đường", "thôn", "sđt", "sdt", "số điện thoại", "so dien thoai", "__phone__"],
         "violations": [{"id": "reask_provided_addr", "deduct": 1,
             "desc": "CHỈ vi phạm khi: KH đã GÕ RÕ số điện thoại HOẶC địa chỉ cụ thể trong chat, VÀ sau đó worker HỎI LẠI đúng thông tin đó (bắt cung cấp lần nữa). Nếu worker chỉ ĐỌC LẠI để xác nhận, hoặc KH chưa cung cấp → false."}]},
        {"id": "pt_giao_hang", "label": "PT giao hàng", "max": 1, "applies_to": ["tu_van_mua"],
         "criteria": "Xác nhận phương thức giao hàng (ghé shop/giao). " + _AUTOPASS_NOTE,
         "stage_gated": True,
         "auto_pass_keywords": ["giao hàng", "giao hang", "ship", "giao tận", "giao tan", "ghé shop", "ghe shop", "qua shop", "đến shop", "ra shop", "giao về", "giao ve", "gửi về", "gui ve", "giao đến", "cod", "giao nhanh"],
         "violations": [{"id": "no_delivery_method", "deduct": 1,
             "desc": "CHỈ vi phạm khi: KH đã CHỐT MUA và cần nhận hàng, worker KHÔNG hỏi/xác nhận phương thức nhận (ghé shop hay giao) VÀ KH chưa tự nêu. Nếu chat CHƯA tới bước mua/chốt, KH chỉ hỏi giá/thông tin, hoặc KH đã tự nói cách nhận → false (auto-pass)."}]},
        {"id": "pt_thanh_toan", "label": "PT thanh toán", "max": 1, "applies_to": ["tu_van_mua"],
         "criteria": "Xác nhận phương thức thanh toán. " + _AUTOPASS_NOTE,
         "stage_gated": True,
         "auto_pass_keywords": ["thanh toán", "thanh toan", "chuyển khoản", "chuyen khoan", "ck ", "tiền mặt", "tien mat", "tratic", "cod", "quẹt thẻ", "the tin dung", "thẻ tín dụng", "atm", "momo", "vnpay", "zalopay", "trả trước", "tra truoc", "trả sau", "ttol", "thanh toán online", "chuyển trước"],
         "violations": [{"id": "no_payment_method", "deduct": 1,
             "desc": "CHỈ vi phạm khi: KH đã CHỐT MUA và đơn cần thanh toán, worker KHÔNG hỏi/xác nhận phương thức thanh toán VÀ KH chưa tự nêu. Nếu chat CHƯA tới bước chốt/thanh toán → false (auto-pass)."}]},
        {"id": "tong_hop_don", "label": "Tổng hợp đơn", "max": 1, "applies_to": ["tu_van_mua"],
         "criteria": "Tổng hợp đơn khi KH đã chốt. " + _AUTOPASS_NOTE,
         "stage_gated": True,
         "violations": [{"id": "no_summary_after_confirm", "deduct": 1,
             "desc": "CHỈ vi phạm khi: KH đã CHỐT MUA RÕ RÀNG (đồng ý mua số lượng cụ thể) nhưng worker KHÔNG gửi tổng hợp đơn. Nếu KH chưa chốt / mới hỏi / hết hàng / không phải chat mua → false (auto-pass)."}]},
        {"id": "chao_ket", "label": "Chào kết thúc", "max": 1, "applies_to": [APPLIES_ALL],
         "criteria": "Chào kết theo KB. " + _AUTOPASS_NOTE,
         "violations": [{"id": "no_closing", "deduct": 1,
             "desc": "CHỈ vi phạm khi: cuộc trao đổi đã KẾT THÚC RÕ (worker đã giải quyết xong và KH không hỏi thêm) nhưng worker/bot KHÔNG có câu chào kết. Nếu chat còn dang dở, KH ngừng trả lời giữa chừng, hoặc bot đã chào kết → false (auto-pass)."}]},
        {"id": "thai_do", "label": "Ý thức, thái độ", "max": 1, "applies_to": [APPLIES_ALL],
         "criteria": "Ngôn từ lịch sự.",
         "violations": [{"id": "impolite", "deduct": 1,
             "desc": "Worker thể hiện thái độ THIẾU lịch sự: cộc lốc, tranh luận, gắt gỏng, HOẶC (LOẠI TRỪ câu chào đầu) các câu trả lời còn lại của worker đều KHÔNG có 'dạ/ạ/vâng'. Nếu worker nhìn chung lịch sự → false."}]},
    ],
    "penalties": [],
}


def pharma_chat_ai_v2() -> RubricConfig:
    return RubricConfig.from_dict(PHARMA_CHAT_AI_V2)
