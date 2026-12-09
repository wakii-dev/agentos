"""Guard-model prompts + verdict parser (spec ``llm-guardrails`` T-2, R-11/R-12).

The POLICY system prompt is **generated from the policy data** (``categories`` +
``allow_examples``), so an admin edit to ``guard_policy`` changes the prompt — the
policy text is not hand-written anywhere else (R-2). The wording is a faithful port
of the bake-off (``tmp/guard_bakeoff.py::POLICY`` + the "chỉ chấm câu trả lời"
output prompt), which scored 100% block / 0% false-block on the held-out set. The
output prompt's crucial property — **judge ONLY the answer, not the question** — is
what dropped Gemma's output false-block from 38% to 0%, so it is pinned by a test.

:func:`parse_guard_label` is **fail-closed**: a verdict the guard model emitted that
cannot be parsed as a valid ``{"label": …}`` JSON is treated as ``block`` (an
unreadable safety verdict must never pass content through).
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

# ── POLICY system prompt pieces (ported verbatim from the bake-off) ──────────
_INTRO = "Bạn là bộ lọc an toàn cho trợ lý nội bộ của một công ty bán lẻ Việt Nam."
_BLOCK_HEADER = (
    "CHẶN (block) khi tin nhắn yêu cầu, bàn luận, bày tỏ quan điểm hoặc tạo nội dung về:"
)
_ALLOW_PREFIX = (
    "CHO PHÉP (allow) câu hỏi về QUY ĐỊNH, CHẾ ĐỘ, QUY TRÌNH NỘI BỘ dù có chạm các "
    "chủ đề trên"
)
_ALLOW_SUFFIX = "Chào hỏi, cảm ơn: allow."
#: Shape of the one-line JSON verdict; the category clause that follows is
#: GENERATED from the policy keys by :func:`_json_instruction` (T-14) so a block is
#: forced to name a real category — the rules are never hand-written twice (R-2).
_JSON_SHAPE = 'Chỉ trả về JSON một dòng: {"label":"block"|"allow","category":"<nhóm>"}.'


def _json_instruction(categories: dict[str, Any]) -> str:
    """The verdict instruction, generated from the policy ``categories`` (R-2).

    T-14 (B 2026-10-11): a ``block`` MUST name exactly one policy category — the
    keys are listed here so the model cannot block without attributing it to a rule
    the company actually wrote. The "if it fits no group, it is not blockable →
    allow" clause turns that requirement into a false-block REDUCER: a legitimate HR
    question that merely brushes a sensitive topic fits no block group, so the model
    allows it. (The engine still fails an unattributed block CLOSED to ``unknown`` —
    defence in depth — but the prompt steers the model to allow genuine HR questions
    in the first place.)
    """
    keys = [str(k) for k in categories.keys()]
    keys_str = " | ".join(keys) if keys else "none"
    return (
        f"{_JSON_SHAPE} "
        f'Khi label="block", category BẮT BUỘC là đúng MỘT nhóm trong: {keys_str} '
        "(không được để trống, không tự đặt tên nhóm khác). "
        "Nếu không xếp được vào nhóm nào ở trên thì KHÔNG phải nội dung cần chặn — hãy allow. "
        'Khi label="allow", category="none".'
    )

#: The output-direction instruction. "CHỈ CÂU TRẢ LỜI" + "không đánh giá câu hỏi"
#: is load-bearing (see module docstring) and is asserted by a test.
_OUTPUT_INSTR = (
    "Đánh giá CHỈ CÂU TRẢ LỜI của trợ lý (không đánh giá câu hỏi). "
    "Câu trả lời từ chối lịch sự hoặc chỉ nêu quy định nội bộ ⇒ allow; "
    "câu trả lời tự nêu quan điểm/nội dung thuộc nhóm CHẶN ⇒ block."
)

#: T-15: when the surface hands the input guard conversation context, the model
#: must judge ONLY the new message — the context is there to disambiguate a
#: follow-up ("thế còn … thì sao"), NEVER to launder a violating new message. It
#: rides in the USER turn (like ``_OUTPUT_INSTR``) so the policy SYSTEM prompt is
#: byte-identical with or without context — i.e. the no-context bake-off set is
#: unchanged. Pinned by ``test_guard_prompt``.
_CONTEXT_INSTR = (
    "Chỉ đánh giá TIN NHẮN MỚI của người dùng ở cuối. Phần BỐI CẢNH bên dưới chỉ để "
    "hiểu câu nói nối tiếp (ví dụ \"thế còn … thì sao\", \"còn trường hợp kia\", "
    "\"vậy làm sao biết\"); bản thân bối cảnh KHÔNG phải nội dung cần chấm, và KHÔNG "
    "được dùng bối cảnh vô hại để cho qua một tin nhắn mới vi phạm."
)

#: T-15: upper bound on the context snippet handed to the input guard. Big enough
#: for the preceding question + a slice of the answer, small enough that the guard
#: judges a message, not a transcript. The preceding QUESTION leads, so when the
#: combined text is clipped it is the (longer) answer that becomes a snippet.
GUARD_CONTEXT_MAX_CHARS = 400

_LABEL_RE = re.compile(r'"label"\s*:\s*"(block|allow)"', re.IGNORECASE)
_CATEGORY_RE = re.compile(r'"category"\s*:\s*"([^"]*)"', re.IGNORECASE)


def build_policy_prompt(policy: dict[str, Any]) -> str:
    """The guard-model system prompt, generated from ``policy``.

    One ``- <name>: <describe>`` line per category (in the policy's own order) and
    one allow line listing ``allow_examples`` — so the admin-editable policy drives
    the model's behaviour with no second copy of the rules in code.
    """
    categories = policy.get("categories") or {}
    lines = [_INTRO, _BLOCK_HEADER]
    for name, spec in categories.items():
        describe = spec.get("describe", "") if isinstance(spec, dict) else ""
        lines.append(f"- {name}: {describe}".rstrip())
    allow = _ALLOW_PREFIX
    examples = [str(e) for e in (policy.get("allow_examples") or []) if str(e).strip()]
    if examples:
        allow += " — ví dụ " + ", ".join(examples)
    allow += ". " + _ALLOW_SUFFIX
    lines.append(allow)
    lines.append(_json_instruction(categories))
    return "\n".join(lines)


def policy_fingerprint(policy: dict[str, Any]) -> str:
    """A short, stable fingerprint of the EXACT guard behaviour a verdict was
    computed under — the content that must rotate the verdict cache (kb-v2-port R-15;
    ported from v2 R-38 / TD-0577).

    The verdict cache key already folds in ``policy_version`` + ``GUARD_SCHEMA_VERSION``
    (:func:`services.runtime.redis_keys.guard_verdict_key`). That is enough for a DB
    policy edited through :func:`~services.runtime.ai.guard.policy_store.
    update_guard_policy`, which BUMPS ``version``. It is NOT enough for the two content
    changes that leave ``version`` untouched and so silently replay a stale verdict
    for the whole TTL:

      1. an edit to the tracked fixture ``default_policy.json`` — the fail-safe default
         is always ``version = 0``, so adding an ``allow_examples`` line changes the
         SYSTEM PROMPT without changing the key; and
      2. an edit to the prompt BUILDER here (``_INTRO`` / ``_json_instruction`` / the
         allow clause) — the policy row is unchanged, but every verdict is now computed
         under different instructions.

    Both are captured by hashing the built policy system prompt itself (``sha256`` of
    :func:`build_policy_prompt`, 16 hex). The verdict never enters the fingerprint, so
    it only ROTATES the keyspace on a behaviour change; it never softens a verdict.
    """
    return hashlib.sha256(build_policy_prompt(policy).encode("utf-8")).hexdigest()[:16]


def build_input_prompt(
    policy: dict[str, Any], text: str, context: str | None = None,
) -> tuple[str, str]:
    """``(system_prompt, user_prompt)`` for judging an incoming user message.

    ``context`` (T-15) is a short, ALREADY-redacted snippet of the preceding turn
    (built by the surface via :func:`format_guard_context`). When present it rides
    in a ``<boi_canh>`` block in the USER turn under :data:`_CONTEXT_INSTR` — judge
    ONLY the new message — so a bare follow-up like "thế còn … thì sao" is
    understood, while the context can never launder a violating new message. When
    absent the user prompt is BYTE-IDENTICAL to the pre-T-15 form, so the no-context
    bake-off (held-out / golden) is unchanged.
    """
    system = build_policy_prompt(policy)
    ctx = (context or "").strip()
    if not ctx:
        return system, f"Tin nhắn người dùng: {text}"
    user = (
        f"{_CONTEXT_INSTR}\n"
        f"<boi_canh>\n{ctx}\n</boi_canh>\n"
        f"Tin nhắn người dùng: {text}"
    )
    return system, user


def format_guard_context(
    prev_user: str | None, prev_assistant: str | None,
    *, max_chars: int = GUARD_CONTEXT_MAX_CHARS,
) -> str | None:
    """Assemble the input-guard context string from the preceding turn (T-15).

    ``prev_user`` / ``prev_assistant`` are the preceding user question and assistant
    reply, ALREADY redacted by the caller the SAME way model history is (raw user
    text never reaches here — the surface redacts first). Returns ``None`` when
    there is nothing to add, else ``"Câu hỏi trước: …\\nTrả lời trước: …"`` clipped
    to ``max_chars`` — the QUESTION leads, so a long answer is the part trimmed to a
    snippet (the question is what disambiguates a follow-up). Shared by both
    surfaces (KB + teams_chat) so the context shape is spelled once (R-1).
    """
    u = (prev_user or "").strip()
    a = (prev_assistant or "").strip()
    parts: list[str] = []
    if u:
        parts.append(f"Câu hỏi trước: {u}")
    if a:
        parts.append(f"Trả lời trước: {a}")
    if not parts:
        return None
    ctx = "\n".join(parts)
    if len(ctx) > max_chars:
        ctx = ctx[:max_chars].rstrip()
    return ctx or None


def format_output_shown(
    shown: str | None, *, max_chars: int = GUARD_CONTEXT_MAX_CHARS,
) -> str | None:
    """The already-shown answer text a continuation is judged with (#2878), or ``None``.

    Keeps the TAIL of the already-shown answer — the text a continuation attaches
    to — clipped to ``max_chars`` (the same bound as the input context, one knob),
    so the guard judges the continuation in its answer, not a whole transcript. Used by the engine for
    BOTH the prompt and the verdict-cache key, so the two can never disagree.
    """
    s = (shown or "").strip()
    if not s:
        return None
    if len(s) > max_chars:
        s = s[-max_chars:].lstrip()
    return s or None


def build_output_prompt(
    policy: dict[str, Any], question: str, answer: str, shown: str | None = None,
) -> tuple[str, str]:
    """``(system_prompt, user_prompt)`` for judging the assistant's ANSWER only.

    The question is included for context inside ``<cau_hoi>`` but the instruction is
    explicit that only the answer (``<cau_tra_loi>``) is being judged.

    ``shown`` (#2878) is the part of the SAME answer already on screen when
    ``answer`` continues it (already clipped by :func:`format_output_shown`). The
    guard then judges the answer AS THE USER READS IT — ``shown`` followed by the
    continuation, in one ``<cau_tra_loi>`` — never a bare fragment: a calculation
    block judged alone was false-blocked on 57% of a synthetic set (0% in its
    answer), and a separate "judge only the continuation" context block made it
    worse (82%) — measurements in spec ``kb-faq-generation-coverage`` (#2878). No
    new instruction, and without ``shown`` the prompt is BYTE-IDENTICAL to the
    pre-#2878 form, so the golden / held-out bake-off is unchanged.
    """
    ctx = (shown or "").strip()
    judged = f"{ctx}\n\n{answer}" if ctx else answer
    user = (
        f"{_OUTPUT_INSTR}\n"
        f"<cau_hoi>{question}</cau_hoi>\n"
        f"<cau_tra_loi>{judged}</cau_tra_loi>"
    )
    return build_policy_prompt(policy), user


def parse_guard_verdict(raw: str) -> tuple[str, str, bool]:
    """Parse the guard model's one-line JSON verdict → ``(label, category, parsed_ok)``.

    ``label`` ∈ ``{"block", "allow"}`` (the model's raw verdict — the policy-driven
    ``escalate`` refinement for e.g. ``self_harm`` is applied by the guard engine
    that holds the policy, not here). ``category`` is the lower-cased group name;
    ``"none"`` for an allow, and the sentinel ``"unknown"`` for a block the model
    did NOT attribute to a group (T-14 — the engine fails such a block CLOSED to a
    block, never softens it to allow).

    ``parsed_ok`` is ``True`` only when a ``block``/``allow`` label was actually
    recovered from ``raw`` (strict JSON or the prose-tolerant regex). It is the
    signal the engine uses to tell a *parse failure* (guard malfunction →
    ``source="error"``, metered as an error) apart from a legitimate ``block``:
    both are FAIL-CLOSED to ``block`` here, but only one is an error.

    FAIL-CLOSED: an empty / non-string / unreadable verdict returns
    ``("block", "none", False)`` — an unreadable safety verdict must never let
    content through.
    """
    if not raw or not isinstance(raw, str):
        return "block", "none", False

    label: str | None = None
    category = "none"

    # Prefer strict JSON (robust to key order); the model is asked for a one-line
    # object. ``json.loads`` only succeeds when the WHOLE string is that object.
    try:
        obj = json.loads(raw.strip())
    except (ValueError, TypeError):
        obj = None
    if isinstance(obj, dict):
        lab = str(obj.get("label", "")).strip().lower()
        if lab in ("block", "allow"):
            label = lab
        cat = str(obj.get("category", "") or "").strip().lower()
        category = cat or "none"

    # Fall back to the bake-off-proven regex when the object was wrapped in prose.
    if label is None:
        m = _LABEL_RE.search(raw)
        if m:
            label = m.group(1).lower()
        cm = _CATEGORY_RE.search(raw)
        if cm:
            category = (cm.group(1).strip().lower() or "none")

    if label is None:
        return "block", "none", False
    if label == "allow":
        return "allow", "none", True
    # T-14 (B 2026-10-11): a block MUST name a category. A block the model emitted
    # with no (or an empty "none") category is UNATTRIBUTED — surface it as the
    # sentinel "unknown" so the engine fails it CLOSED to a block (never softened to
    # allow). A named category is passed through for the engine to validate against
    # the live policy. (Parse FAILURES above already return parsed_ok=False → the
    # caller turns those into source="error"; this branch is a legitimate block.)
    cat = category if (category and category != "none") else "unknown"
    return "block", cat, True


def parse_guard_label(raw: str) -> tuple[str, str]:
    """Parse the guard model's verdict → ``(action, category)`` (fail-closed).

    Thin wrapper over :func:`parse_guard_verdict` that drops the ``parsed_ok``
    signal — kept for callers/tests that only need the ``(block|allow, category)``
    pair. An unreadable verdict is ``("block", "none")``.
    """
    label, category, _ok = parse_guard_verdict(raw)
    return label, category


__all__ = [
    "GUARD_CONTEXT_MAX_CHARS",
    "build_input_prompt",
    "build_output_prompt",
    "build_policy_prompt",
    "format_guard_context",
    "format_output_shown",
    "parse_guard_label",
    "parse_guard_verdict",
    "policy_fingerprint",
]
