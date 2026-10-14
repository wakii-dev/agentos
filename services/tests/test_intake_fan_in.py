"""teams-unified-flow B2/B3 — generic auto fan-in for multi-source intake.

The honesty guard the original uc10 e2e lacked: a multi-source intake with NO join must
NOT be treated as ready/buildable. ``ensure_fan_in`` repairs it generically (prepends a
proposed ``join`` so the report can't silently use one source), and this test proves:
  * multi-source + no fan-in → a fan-in IS injected and the readiness refusal clears;
  * single-source / already-has-fan-in → untouched;
  * use-case AGNOSTIC (driven by producer/fan-in counts, never a specific source);
  * the injected step is a real FAN_IN primitive (``op`` maps into ``FAN_IN_PRIMITIVES``).

Pure-logic — no Postgres / LLM.
"""
from __future__ import annotations

from services.runtime.ai.intake_schema import (
    FAN_IN_PRIMITIVES,
    TRANSFORM_OP_TO_PRIMITIVE,
    ensure_fan_in,
    multi_source_join_issue,
)


def _intake(n_producers: int, transforms: list[dict]) -> dict:
    sources = [{"role": "input", "kind": "file"} for _ in range(n_producers)]
    sources.append({"role": "output", "kind": "file"})  # a deliverable, not a producer
    return {"sources": sources, "transforms": list(transforms)}


def test_multi_source_no_join_gets_a_proposed_fan_in() -> None:
    intake = _intake(3, [{"op": "filter"}, {"op": "group"}])
    # precondition: the readiness refusal fires (the user's "còn thiếu để chạy")
    assert multi_source_join_issue(intake, {}) is not None

    injected = ensure_fan_in(intake)
    assert injected is True

    head = intake["transforms"][0]
    assert head["op"] == "join"
    assert head.get("auto_proposed") is True
    # the injected op is a REAL fan-in primitive (else readiness would still block)
    assert TRANSFORM_OP_TO_PRIMITIVE.get(head["op"]) in FAN_IN_PRIMITIVES
    # the refusal now clears — map-readiness can legitimately proceed (key still to confirm)
    assert multi_source_join_issue(intake, {}) is None
    # the data steps are preserved (fan-in is PREPENDED, nothing dropped)
    assert [t["op"] for t in intake["transforms"]] == ["join", "filter", "group"]


def test_idempotent_no_double_inject() -> None:
    intake = _intake(2, [{"op": "filter"}])
    assert ensure_fan_in(intake) is True
    n = len(intake["transforms"])
    assert ensure_fan_in(intake) is False  # a fan-in now exists → no-op
    assert len(intake["transforms"]) == n


def test_single_source_is_untouched() -> None:
    intake = _intake(1, [{"op": "filter"}])
    assert multi_source_join_issue(intake, {}) is None
    assert ensure_fan_in(intake) is False
    assert [t["op"] for t in intake["transforms"]] == ["filter"]


def test_existing_fan_in_is_untouched() -> None:
    intake = _intake(2, [{"op": "merge"}, {"op": "group"}])
    assert ensure_fan_in(intake) is False
    assert [t["op"] for t in intake["transforms"]] == ["merge", "group"]
