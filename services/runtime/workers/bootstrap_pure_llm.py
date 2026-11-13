"""Bootstrap the W4 pure-LLM personas (spec: teams-new-ai-native-redesign T-4.3).

Three read-/reason-only personas whose single step is an ``llm_generate`` op (the
W4 op kind, T-4.1) routed through the existing ``LLMService`` gateway — the first
workers that are *pure language* rather than deterministic table work:

* **An Tóm Lược** (``summarize.text``)  — summarise free text into a short blurb.
* **An Trích Xuất** (``extract.fields``) — extract structured fields from prose.
* **An Phân Loại** (``classify.label``)  — classify a row into a fixed label set.

SkillType reuse (NOT ``register_skill_type`` — no new skill_type is needed): summarise +
extract reuse ``narrative`` (L1, LLM drafts / human reviews); classify reuses
``evaluator`` (L4, LLM-as-judge). Each persona ships a DEFAULT ``skill_spec`` that
the team-composer can drop in directly; the spec validates against the live
``skill_spec`` schema (``llm_generate`` op + a taxonomy ``invariant`` AC on the
classifier so the label set is enforced, not just suggested).

Registration follows the roster pattern of ``bootstrap_finance``: ``register`` into
an :class:`WorkerRegistry` (write-through to the ``workers`` + ``worker_capabilities``
tables via ``save_to_db``) so ``find_by_capability`` resolves these personas at run
time and ``GET /workers`` surfaces their Vietnamese ``display_name``. Idempotent —
``WorkerRegistry.register`` upserts.

In trial (pre-activation) the ``llm_generate`` op is fail-closed to a deterministic
mock and never calls the real model on sample data (T-4.1) — these personas are safe
to compose and trial before a key is configured.
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.workers.registry import WorkerRegistry, Worker, Capability

logger = logging.getLogger("agentos.bootstrap_pure_llm")

_NO_CODE_GEN: dict[str, Any] = {"escape_hatch": False, "custom_python": None}

# ── Capability ids (English identifiers; one stable name each) ────────────────
SUMMARIZE_CAPABILITY = "summarize.text"
EXTRACT_CAPABILITY = "extract.fields"
CLASSIFY_CAPABILITY = "classify.label"

# Default classifier taxonomy (sentiment) — a SMALL fixed label set the invariant
# AC enforces. A composed classifier overrides this per use case; the point of the
# default is a self-contained, schema-valid persona spec.
_CLASSIFY_LABELS = ("positive", "neutral", "negative")


def _spec(skill_id: str, name: str, skill_type: str, mission: str,
          operation: dict[str, Any], *,
          acceptance_criteria: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Assemble ONE pure-LLM persona default spec (one input table → one output
    table, a single ``llm_generate`` step writing into a column)."""
    return {
        "skill_id": skill_id,
        "name": name,
        "skill_type": skill_type,
        "mission": mission,
        "inputs": [{"name": "records", "type": "table"}],
        "outputs": [{"name": "records", "type": "table"}],
        "operations": [operation],
        "acceptance_criteria": acceptance_criteria or [],
        "code_gen": dict(_NO_CODE_GEN),
        "provenance": {
            "source_br": [],
            "generated_by": "bootstrap_pure_llm",
            "confidence": 1.0,
        },
        "version": 1,
    }


# 1. An Tóm Lược — summarise the `text` column into a `summary` column.
SUMMARIZE_SPEC: dict[str, Any] = _spec(
    "an_tom_luoc", "An Tóm Lược", "narrative",
    "Tóm tắt nội dung văn bản tự do thành một đoạn ngắn, dễ đọc.",
    {
        "id": "op_summarize", "kind": "llm_generate", "input_ref": "records",
        "description": "Tóm tắt cột văn bản thành cột tóm tắt ngắn gọn.",
        "source_br": [],
        "params": {
            "prompt": "Tóm tắt ngắn gọn (2–3 câu) nội dung sau, giữ ý chính:\n${input.text}",
            "system_prompt": "Bạn là trợ lý tóm tắt. Trả lời bằng tiếng Việt, không thêm bình luận.",
            "feature": "summary",
            "model_tier": "light",
            "output": "text",
            "output_field": "summary",
            "max_tokens": 512,
        },
    },
)

# 2. An Trích Xuất — extract structured fields from the `text` column into `fields`.
EXTRACT_SPEC: dict[str, Any] = _spec(
    "an_trich_xuat", "An Trích Xuất", "narrative",
    "Trích xuất các trường có cấu trúc từ văn bản tự do.",
    {
        "id": "op_extract", "kind": "llm_generate", "input_ref": "records",
        "description": "Trích xuất các trường cần thiết từ cột văn bản thành JSON.",
        "source_br": [],
        "params": {
            "prompt": "Trích xuất các trường yêu cầu từ nội dung sau, trả về JSON đúng "
                      "schema, để trống trường không có:\n${input.text}",
            "system_prompt": "Bạn là trợ lý trích xuất dữ liệu. Chỉ trả về JSON, "
                             "không kèm giải thích.",
            "feature": "narrative",
            "model_tier": "standard",
            "output": "text",
            "output_field": "fields",
            "max_tokens": 1024,
        },
    },
)

# 3. An Phân Loại — classify the `text` column into a fixed `label` set, enforced
#    by a taxonomy `invariant` AC (output_field carries the label; the AC pins the
#    value into the allowed set — output_schema only checks the column exists).
CLASSIFY_SPEC: dict[str, Any] = _spec(
    "an_phan_loai", "An Phân Loại", "evaluator",
    "Phân loại mỗi dòng vào một nhãn trong tập nhãn cố định.",
    {
        "id": "op_classify", "kind": "llm_generate", "input_ref": "records",
        "description": "Gán nhãn cho cột văn bản theo tập nhãn cố định.",
        "source_br": [],
        "params": {
            "prompt": "Phân loại nội dung sau vào ĐÚNG MỘT nhãn trong: "
                      + ", ".join(_CLASSIFY_LABELS) + ".\n${input.text}",
            "system_prompt": "Chỉ trả về đúng một nhãn trong tập đã cho, không thêm chữ nào khác.",
            "feature": "classify",
            "model_tier": "light",
            "output": "text",
            "output_field": "label",
            "max_tokens": 16,
        },
    },
    acceptance_criteria=[{
        "id": "ac_label_in_taxonomy",
        "kind": "invariant",
        # Pin every produced label into the allowed taxonomy — the LLM output is
        # never trusted blind; an off-taxonomy label fails the contract at verify.
        "expect": "expr: label.isin(["
                  + ", ".join(repr(label) for label in _CLASSIFY_LABELS) + "])",
        "source_br": [],
    }],
)


# ── Persona roster (display_name + kind + capability + risk) ─────────────────
# All three are AI_REASONING (pure-LLM, read/reason-only) at risk_level "normal"
# (no external side effects, no risky_action). owner_role is the platform AI role.
_PURE_LLM_WORKERS: list[dict[str, Any]] = [
    {
        "worker_id": SUMMARIZE_SPEC["skill_id"],
        "display_name": SUMMARIZE_SPEC["name"],
        "capabilities": [SUMMARIZE_CAPABILITY],
        "owner_role": "platform.ai",
        "risk_level": "normal",
        "default_spec": SUMMARIZE_SPEC,
    },
    {
        "worker_id": EXTRACT_SPEC["skill_id"],
        "display_name": EXTRACT_SPEC["name"],
        "capabilities": [EXTRACT_CAPABILITY],
        "owner_role": "platform.ai",
        "risk_level": "normal",
        "default_spec": EXTRACT_SPEC,
    },
    {
        "worker_id": CLASSIFY_SPEC["skill_id"],
        "display_name": CLASSIFY_SPEC["name"],
        "capabilities": [CLASSIFY_CAPABILITY],
        "owner_role": "platform.ai",
        "risk_level": "normal",
        "default_spec": CLASSIFY_SPEC,
    },
]

#: Map capability_id → the persona's default skill_spec (composer / one-click).
PURE_LLM_DEFAULT_SPECS: dict[str, dict[str, Any]] = {
    a["capabilities"][0]: a["default_spec"] for a in _PURE_LLM_WORKERS
}


def register_pure_llm_workers(registry: WorkerRegistry) -> int:
    """Register the 3 pure-LLM personas + capabilities into ``registry``.

    Returns the count registered. Idempotent (``WorkerRegistry.register`` upserts).
    The capability is attached so ``find_by_capability`` resolves the persona, and
    the Vietnamese ``display_name`` is what ``GET /workers`` surfaces.
    """
    count = 0
    for defn in _PURE_LLM_WORKERS:
        spec = Worker(
            worker_id=defn["worker_id"],
            display_name=defn["display_name"],
            capabilities=[
                Capability(name=c, description=_capability_description(c))
                for c in defn["capabilities"]
            ],
            owner_role=defn["owner_role"],
            version="1.0.0",
            risk_level=defn["risk_level"],
        )
        registry.register(spec)
        from services.runtime.ai.skill_labels import register_persona
        for _cap in defn["capabilities"]:
            register_persona(_cap, defn["display_name"])  # T-1: one persona resolver
        count += 1
        logger.info("Registered pure-LLM persona %s → %s", defn["worker_id"], defn["display_name"])
    return count


def _capability_description(name: str) -> str:
    return {
        SUMMARIZE_CAPABILITY: "Tóm tắt văn bản tự do bằng LLM (read-only).",
        EXTRACT_CAPABILITY: "Trích xuất trường có cấu trúc từ văn bản bằng LLM.",
        CLASSIFY_CAPABILITY: "Phân loại văn bản vào tập nhãn cố định bằng LLM.",
    }.get(name, "")


__all__ = [
    "register_pure_llm_workers",
    "PURE_LLM_DEFAULT_SPECS",
    "SUMMARIZE_SPEC",
    "EXTRACT_SPEC",
    "CLASSIFY_SPEC",
    "SUMMARIZE_CAPABILITY",
    "EXTRACT_CAPABILITY",
    "CLASSIFY_CAPABILITY",
]
