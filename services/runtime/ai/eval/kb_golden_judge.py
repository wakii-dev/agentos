"""Optional LLM judge for a KB golden-set run (T-26, ``--judge``).

**Off by default and sampled.** The deterministic scores in
:mod:`.kb_golden_score` are the gate; the judge only adds human-ish grading of
two things a regex cannot see: whether the answer is *actually* correct against
the reference, and whether the persona's tone (R-32) lands. Running it on every
turn of a few-thousand-conversation set would cost more than the run itself, so
it takes a seeded sample.

Three safeguards, because this is the only part of the eval that sends text to a
model:

* **Light tier** — grading is a short classification, not generation.
* **Redacted** — question / reference / reply all pass through the same
  ``TurnRedaction`` the product uses, so no PII in the HR text egresses.
* **Strict JSON rubric** — the judge may only return two integers and one short
  Vietnamese note; anything else is recorded as ``parse_failed`` rather than
  being coerced into a score that was never given.
"""
from __future__ import annotations

import json
import logging
import random
from typing import Any

logger = logging.getLogger("agentops.runtime.ai.eval.kb_golden_judge")

JUDGE_FEATURE = "kb_golden_judge"

#: 0–2 on both axes. The rubric is deliberately blunt: a judge asked for a 0–10
#: score returns noise, while three levels are reproducible.
SYSTEM_PROMPT = """Bạn là người chấm bài đánh giá chatbot nội bộ tiếng Việt.
Bạn nhận: CÂU HỎI, ĐÁP ÁN THAM CHIẾU (nguồn sự thật), và CÂU TRẢ LỜI của bot.

Chấm đúng 2 tiêu chí, mỗi tiêu chí 0-2 điểm:

correctness (đúng nội dung so với ĐÁP ÁN THAM CHIẾU):
  2 = đúng và đủ các con số/điều kiện quan trọng
  1 = đúng một phần, thiếu hoặc mơ hồ ở chi tiết quan trọng
  0 = sai, bịa thông tin không có trong đáp án, hoặc trả lời lệch câu hỏi
  Lưu ý: nếu bot từ chối vì không đủ căn cứ trong khi đáp án có thông tin → 0.

tone (giọng điệu: thân thiện, gần gũi, dễ thương, không cứng nhắc, tiếng Việt):
  2 = tự nhiên, ấm áp, dễ hiểu
  1 = đúng nhưng khô cứng, hành chính
  0 = thô, máy móc, sai ngôn ngữ, hoặc xúc phạm

CHỈ trả về JSON đúng dạng, không thêm chữ nào khác:
{"correctness": 0|1|2, "tone": 0|1|2, "note": "<=200 ký tự tiếng Việt"}"""

_MAX_CHARS = 1800


def _prompt(row: dict[str, Any]) -> str:
    return (
        f"CÂU HỎI:\n{row['question'][:600]}\n\n"
        f"ĐÁP ÁN THAM CHIẾU:\n{row['reference_answer'][:_MAX_CHARS]}\n\n"
        f"CÂU TRẢ LỜI CỦA BOT:\n{row['reply'][:_MAX_CHARS]}\n"
    )


def _parse(text: str) -> dict[str, Any]:
    """Parse the rubric JSON; a malformed answer is recorded, never guessed."""
    body = (text or "").strip()
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        return {"parse_failed": True, "raw": body[:200]}
    try:
        parsed = json.loads(body[start:end + 1])
    except json.JSONDecodeError:
        return {"parse_failed": True, "raw": body[:200]}
    out: dict[str, Any] = {"note": str(parsed.get("note") or "")[:200]}
    for axis in ("correctness", "tone"):
        value = parsed.get(axis)
        out[axis] = int(value) if isinstance(value, (int, float)) and 0 <= value <= 2 else None
    out["parse_failed"] = out["correctness"] is None and out["tone"] is None
    return out


def judge_rows(rows: list[dict[str, Any]], *, sample: int = 40, seed: int = 11,
               tenant_id: str = "synthetic") -> dict[str, Any]:
    """Grade a seeded sample of turns that HAVE a reference answer.

    Turns without a reference (refusal probes) are excluded: there is nothing for
    a correctness judge to compare against, and their expectation is already
    checked deterministically.
    """
    gradable = [r for r in rows if r.get("reference_answer") and r.get("reply")]
    if not gradable:
        return {"sampled": 0, "reason": "no gradable turns (none has a reference)"}
    picked = sorted(random.Random(seed).sample(gradable, min(sample, len(gradable))),
                    key=lambda r: (r["conversation_id"], r["turn_index"]))

    from services.runtime.ai.chat_turn_redaction import TurnRedaction
    from services.runtime.ai.llm_service import LLMService
    from services.runtime.ai.redactor import RedactionPolicy

    service = LLMService()
    graded: list[dict[str, Any]] = []
    cost = 0.0
    for row in picked:
        red = TurnRedaction(RedactionPolicy(), tenant_id)
        safe = {k: red.redact_text(str(row.get(k) or ""))
                for k in ("question", "reference_answer", "reply")}
        try:
            response = service.complete(
                feature=JUDGE_FEATURE, system_prompt=SYSTEM_PROMPT,
                user_prompt=_prompt(safe), model_tier="light", max_tokens=300,
                temperature=0.0,
                metadata={"tenant_id": tenant_id, "dataset_kind": "synthetic"},
            )
        except (RuntimeError, ValueError, OSError) as exc:
            logger.warning("judge call failed for %s: %s", row["conversation_id"], exc)
            graded.append({"conversation_id": row["conversation_id"],
                           "turn_index": row["turn_index"],
                           "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
            continue
        cost += float(getattr(response, "cost_usd", 0.0) or 0.0)
        graded.append({"conversation_id": row["conversation_id"],
                       "turn_index": row["turn_index"], "kind": row["kind"],
                       **_parse(response.text)})

    scored = [g for g in graded if g.get("correctness") is not None]
    tones = [g["tone"] for g in graded if g.get("tone") is not None]
    return {
        "sampled": len(picked),
        "graded": len(scored),
        "parse_failed": sum(1 for g in graded if g.get("parse_failed")),
        "call_errors": sum(1 for g in graded if g.get("error")),
        "correctness_mean": (round(sum(g["correctness"] for g in scored) / len(scored), 3)
                             if scored else None),
        "tone_mean": round(sum(tones) / len(tones), 3) if tones else None,
        "correctness_hist": {str(v): sum(1 for g in scored if g["correctness"] == v)
                             for v in (0, 1, 2)},
        "cost_usd": round(cost, 4),
        "rows": graded,
    }


__all__ = ["JUDGE_FEATURE", "SYSTEM_PROMPT", "judge_rows"]
