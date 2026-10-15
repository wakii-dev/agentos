"""DEAD_END_STEP — a data step whose work reaches NOTHING.

``ORPHAN_NODE`` catches a step with no incoming edge and an unused output. The mirror
defect slipped through: a step that IS wired in (it has an upstream) but that no later step
depends on — e.g. the "hours = end − start" derive a join skipped (``join.left_ref = T3``
instead of ``T4``). Its column then never reaches the deliverable, and the build still said
"ready". Only an INGEST / TRANSFORM step is judged, and only in a flow that HAS a
deliverable step (output category: report, notify, …): an assess step (detect / reconcile /
evaluator) legitimately ends a flow — its findings ARE the result — and a flow with no
deliverable at all ends wherever its author stopped.

Applied by the INTAKE builder (an intake declares its deliverables in ``output[]``), NOT by
the generic contract gate: seeded templates deliberately end on a findings transform whose
result the run asserts directly. Pure + deterministic.
"""

from __future__ import annotations

from typing import Any

CODE_DEAD_END_STEP = "DEAD_END_STEP"
FRIENDLY_DEAD_END = (
    "Bước \"{step}\" không chuyển kết quả cho bước nào — kết quả của bước đó sẽ không có "
    "trong đầu ra. Hãy nối bước đó vào bước sau (ví dụ bước gộp/xuất báo cáo) hoặc bỏ bước."
)
_MUST_HAND_ON = frozenset({"ingest", "transform"})


def _category(skill_type: str | None) -> str | None:
    if not skill_type:
        return None  # unknown/untyped: never guess a defect
    try:
        from services.runtime.skill_types import get_category

        return get_category(skill_type)
    except Exception:  # noqa: BLE001 - an unregistered skill_type is judged elsewhere
        return None


def _spec(step: dict[str, Any]) -> dict[str, Any] | None:
    spec = (step.get("config") or {}).get("skill_spec") if step.get("type") == "ai_generated" else None
    return spec if isinstance(spec, dict) else None


def dead_end_issues(steps: list[Any]) -> list[dict[str, Any]]:
    """One ``DEAD_END_STEP`` issue per wired-in, non-sink step nothing depends on."""
    rows = [s for s in steps if isinstance(s, dict) and s.get("id")]
    if len(rows) < 2:
        return []
    categories = {s["id"]: _category((_spec(s) or {}).get("skill_type")) for s in rows}
    if "output" not in categories.values():
        return []  # no deliverable in this flow → nothing a branch could fail to reach
    depended_on = {d for s in rows for d in (s.get("depends_on") or [])}
    issues: list[dict[str, Any]] = []
    for step in rows:
        if not step.get("depends_on") or step["id"] in depended_on:
            continue
        spec = _spec(step)
        if spec is None or categories[step["id"]] not in _MUST_HAND_ON:
            continue
        issues.append({
            "code": CODE_DEAD_END_STEP, "severity": "error", "where": f"step:{step['id']}",
            "message": FRIENDLY_DEAD_END.format(step=step.get("title") or step["id"]),
            "detail": f"step {step['id']!r} ({spec.get('skill_type')}) has an upstream but no "
                      f"downstream step consumes it (dead-end — its result never reaches an output)",
        })
    return issues


__all__ = ["CODE_DEAD_END_STEP", "FRIENDLY_DEAD_END", "dead_end_issues"]
