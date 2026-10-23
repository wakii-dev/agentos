"""Process-IR base package (spec teach-compose-v2 T-3, R-12, D-6, D-9, D-14).

Pins (1) the six D-14 metrics are on the default registry the ``/metrics`` endpoints serve,
with bounded labels; (2) the shared enums match the spec (D-6 reasons, D-9 intents) and the
executor's REAL normalizer tables (imported, not re-typed — a drift goes red here).
"""
from __future__ import annotations

import pandas as pd
import pytest
from prometheus_client import REGISTRY, generate_latest

from services.runtime.ai.process_ir import enums
from services.runtime.ai.process_ir import metrics as m
from services.runtime.operations import _key_normalize, reconcile
from services.runtime.operations.transform import _normalize_series
from services.runtime.operations.base import OperationError

_D14 = {
    "agentos_teach_ir_extract_total": ("element", "outcome"),
    "agentos_teach_ir_extract_seconds": ("element",),
    "agentos_teach_ir_consensus_total": ("element", "result"),
    "agentos_teach_ir_pending_total": ("reason",),
    "agentos_teach_ir_rule_compile_total": ("node_kind", "result"),
    "agentos_teach_ir_dryrun_total": ("result",),
}


def _sample(name: str, labels: dict[str, str]) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_d14_metrics_registered_on_default_registry_with_spec_labels() -> None:
    collectors = {
        "agentos_teach_ir_extract_total": m.IR_EXTRACT,
        "agentos_teach_ir_extract_seconds": m.IR_EXTRACT_SECONDS,
        "agentos_teach_ir_consensus_total": m.IR_CONSENSUS,
        "agentos_teach_ir_pending_total": m.IR_PENDING,
        "agentos_teach_ir_rule_compile_total": m.IR_RULE_COMPILE,
        "agentos_teach_ir_dryrun_total": m.IR_DRYRUN,
    }
    for name, labels in _D14.items():
        assert tuple(collectors[name]._labelnames) == labels, name
    m.record_extract("source", "valid")
    m.observe_extract_seconds("source", 1.5)
    m.record_consensus("notification", "agreed")
    m.record_pending("rule_needs_values")
    m.record_rule_compile("derive", "compiled")
    m.record_dryrun("pass")
    exposition = generate_latest(REGISTRY).decode()
    for name in _D14:
        assert name in exposition, f"{name} missing from /metrics exposition"


def test_recorders_increment_the_labelled_series() -> None:
    before = _sample("agentos_teach_ir_pending_total", {"reason": "column_missing"})
    m.record_pending(enums.PendingReason.COLUMN_MISSING)
    assert _sample("agentos_teach_ir_pending_total", {"reason": "column_missing"}) == before + 1

    labels = {"element": "step", "outcome": "repaired"}
    before = _sample("agentos_teach_ir_extract_total", labels)
    m.record_extract(enums.IrElement.STEP, "repaired")
    assert _sample("agentos_teach_ir_extract_total", labels) == before + 1

    labels = {"node_kind": "reconcile", "result": "refused"}
    before = _sample("agentos_teach_ir_rule_compile_total", labels)
    m.record_rule_compile("reconcile", enums.RuleCompileResult.REFUSED)
    assert _sample("agentos_teach_ir_rule_compile_total", labels) == before + 1

    before = _sample("agentos_teach_ir_extract_seconds_count", {"element": "param"})
    m.observe_extract_seconds("param", 0.25)
    assert _sample("agentos_teach_ir_extract_seconds_count", {"element": "param"}) == before + 1


@pytest.mark.parametrize(
    ("call", "args"),
    [
        (m.record_extract, ("Tổng giờ công", "valid")),  # user text never a label
        (m.record_extract, ("source", "ok")),
        (m.record_consensus, ("source", "maybe")),
        (m.record_pending, ("tenant-42",)),
        (m.record_rule_compile, ("pivot", "compiled")),
        (m.record_dryrun, ("unverified_no_rows",)),
        (m.observe_extract_seconds, ("nodes", 1.0)),
    ],
)
def test_unknown_label_rejected_without_new_series(call, args, caplog) -> None:
    before = generate_latest(REGISTRY).decode()
    call(*args)
    assert generate_latest(REGISTRY).decode().count("agentos_teach_ir_") == before.count(
        "agentos_teach_ir_"
    )
    assert "rejected unknown" in caplog.text


def test_metric_failure_never_breaks_compose(monkeypatch, caplog) -> None:
    def boom(**_kw):
        raise RuntimeError("registry unavailable")

    monkeypatch.setattr(m.IR_DRYRUN, "labels", boom)
    m.record_dryrun("fail")
    assert "metric write failed" in caplog.text


def test_pending_reasons_match_d6() -> None:
    assert [r.value for r in enums.PendingReason] == [
        "rule_not_expressible", "rule_needs_values", "schema_invalid", "evidence_missing",
        "rule_no_effect", "column_missing", "business_check_failed",
        "nothing_extracted",  # stage-3 R5: an extraction that grounded nothing asks
        "sample_unbound",  # f15 D-F15-1: no uploaded sample decidable for a source
        "ir_field_ungrounded",  # T-29 D-34: a model-written value leaf without evidence
        "executor_error",  # rf2 K4: an executor failure no other reason names
    ]
    assert enums.PENDING == "pending"
    # one source: the code enum IS the contract enum (process-ir.schema.json)
    import json
    from pathlib import Path

    schema = json.loads((Path(__file__).resolve().parents[2] / "contracts" / "schemas"
                         / "process-ir.schema.json").read_text(encoding="utf-8"))
    assert [r.value for r in enums.PendingReason] == \
        schema["$defs"]["ProcessIrPendingReason"]["enum"]


def test_approval_intents_match_d9_and_only_approve_is_kept() -> None:
    assert {i.value for i in enums.ApprovalIntent} == {"approve", "notify", "output", "none"}
    assert enums.KEPT_APPROVAL_INTENTS == frozenset({enums.ApprovalIntent.APPROVE})


def test_key_normalizers_are_the_executor_table() -> None:
    assert enums.KEY_NORMALIZERS is _key_normalize.KEY_NORMALIZERS
    assert reconcile._KEY_NORMALIZERS is enums.KEY_NORMALIZERS


def test_transform_normalizers_all_run_in_the_executor() -> None:
    assert enums.TRANSFORM_NORMALIZERS, "empty normalizer enum"
    assert "number" not in enums.TRANSFORM_NORMALIZERS  # a cast, not a normalize op
    assert len(set(enums.TRANSFORM_NORMALIZERS)) == len(enums.TRANSFORM_NORMALIZERS)
    s = pd.Series(["'00123", " ab-c ", "17/05/2026"])
    for op in enums.TRANSFORM_NORMALIZERS:
        frame = pd.Series(["17/05/2026"]) if op == "date" else s
        _normalize_series(frame, [op], None, field="x")  # raises on an unknown op
    with pytest.raises(OperationError):
        _normalize_series(s, ["not_a_normalizer"], None, field="x")


def test_compile_node_kinds_cover_rule_and_ir_steps() -> None:
    assert {k.value for k in enums.RuleStepKind} == {
        "keep_rows", "drop_rows", "select_columns", "rename", "derive", "normalize",
        "dedupe", "aggregate",
    }
    assert {k.value for k in enums.StepKind} == {
        "clean", "merge_concat", "join", "aggregate", "reconcile",
    }
    assert enums.COMPILE_NODE_KINDS == (
        {k.value for k in enums.RuleStepKind} | {k.value for k in enums.StepKind}
    )


# ── teaching loop (T-16, D-28) ───────────────────────────────────────────────

_D28 = {
    "agentos_teach_skill_transition_total": ("from", "to", "cause"),
    "agentos_teach_skill_test_total": ("result",),
    "agentos_teach_skill_corrections": ("step_kind",),
    "agentos_teach_wiring_parse_total": ("source", "outcome"),
    "agentos_teach_exam_total": ("result",),
}


def test_d28_metrics_registered_on_default_registry_with_spec_labels() -> None:
    collectors = {
        "agentos_teach_skill_transition_total": m.SKILL_TRANSITION,
        "agentos_teach_skill_test_total": m.SKILL_TEST,
        "agentos_teach_skill_corrections": m.SKILL_CORRECTIONS,
        "agentos_teach_wiring_parse_total": m.WIRING_PARSE,
        "agentos_teach_exam_total": m.EXAM,
    }
    for name, labels in _D28.items():
        assert tuple(collectors[name]._labelnames) == labels, name
    m.record_skill_transition("testing", "locked", "confirm")
    m.record_skill_test("explain_mismatch")
    m.observe_skill_corrections("reconcile", 2)
    m.record_wiring_parse("grammar", "applied")
    m.record_exam("key_error")
    exposition = generate_latest(REGISTRY).decode()
    for name in _D28:
        assert name in exposition, f"{name} missing from /metrics exposition"


def test_d28_label_vocabularies_match_spec() -> None:
    assert [c.value for c in enums.SkillTransitionCause] == [
        "test", "confirm", "correction", "unlock", "upstream_changed", "wiring"]
    assert [r.value for r in enums.SkillTestResult] == [
        "pass", "fail", "no_rows", "pending", "no_effect", "explain_mismatch"]
    assert [s.value for s in enums.WiringSource] == ["grammar", "llm", "tim"]
    assert [o.value for o in enums.WiringOutcome] == [
        "applied", "proposed", "rejected", "unparsed"]
    assert [r.value for r in enums.ExamVerdict] == ["pass", "fail", "key_error"]
    assert [s.value for s in enums.SkillState] == ["proposed", "testing", "locked"]


def test_d28_recorders_increment_the_labelled_series() -> None:
    labels = {"from": "locked", "to": "proposed", "cause": "upstream_changed"}
    before = _sample("agentos_teach_skill_transition_total", labels)
    m.record_skill_transition(enums.SkillState.LOCKED, enums.SkillState.PROPOSED,
                              enums.SkillTransitionCause.UPSTREAM_CHANGED)
    assert _sample("agentos_teach_skill_transition_total", labels) == before + 1

    before = _sample("agentos_teach_skill_test_total", {"result": "no_effect"})
    m.record_skill_test(enums.SkillTestResult.NO_EFFECT)
    assert _sample("agentos_teach_skill_test_total", {"result": "no_effect"}) == before + 1

    before = _sample("agentos_teach_skill_corrections_count", {"step_kind": "source"})
    m.observe_skill_corrections(enums.SkillKind.SOURCE, 0)
    assert _sample("agentos_teach_skill_corrections_count", {"step_kind": "source"}) == before + 1

    labels = {"source": "llm", "outcome": "proposed"}
    before = _sample("agentos_teach_wiring_parse_total", labels)
    m.record_wiring_parse(enums.WiringSource.LLM, enums.WiringOutcome.PROPOSED)
    assert _sample("agentos_teach_wiring_parse_total", labels) == before + 1

    before = _sample("agentos_teach_exam_total", {"result": "pass"})
    m.record_exam(enums.ExamVerdict.PASS)
    assert _sample("agentos_teach_exam_total", {"result": "pass"}) == before + 1


@pytest.mark.parametrize(
    ("call", "args"),
    [
        (m.record_skill_transition, ("testing", "done", "confirm")),
        (m.record_skill_transition, ("testing", "locked", "Đúng rồi")),  # user text never
        (m.record_skill_test, ("ok",)),
        (m.observe_skill_corrections, ("approval", 1)),  # not a skill (D-21)
        (m.record_wiring_parse, ("model", "applied")),
        (m.record_wiring_parse, ("grammar", "A rồi B")),
        (m.record_exam, ("partial",)),
    ],
)
def test_d28_unknown_label_rejected_without_new_series(call, args, caplog) -> None:
    before = generate_latest(REGISTRY).decode()
    call(*args)
    assert generate_latest(REGISTRY).decode().count("agentos_teach_") == before.count(
        "agentos_teach_"
    )
    assert "rejected unknown" in caplog.text


# ── long lesson + context (T-29, D-33…D-36) ──────────────────────────────────

_D33_36 = {
    "agentos_teach_context_tokens": ("kind",),
    "agentos_teach_context_trimmed_total": ("kind", "part"),
    "agentos_teach_context_budget_exceeded_total": ("kind",),
    "agentos_teach_lesson_state_bytes": (),
    "agentos_teach_ungrounded_field_total": ("source", "leaf"),
    "agentos_teach_locked_edit_rejected_total": ("source",),
    "agentos_teach_route_total": ("route",),
}


def test_d33_d36_metrics_registered_on_default_registry_with_spec_labels() -> None:
    collectors = {
        "agentos_teach_context_tokens": m.CONTEXT_TOKENS,
        "agentos_teach_context_trimmed_total": m.CONTEXT_TRIMMED,
        "agentos_teach_context_budget_exceeded_total": m.CONTEXT_BUDGET_EXCEEDED,
        "agentos_teach_lesson_state_bytes": m.LESSON_STATE_BYTES,
        "agentos_teach_ungrounded_field_total": m.UNGROUNDED_FIELD,
        "agentos_teach_locked_edit_rejected_total": m.LOCKED_EDIT_REJECTED,
        "agentos_teach_route_total": m.ROUTE,
    }
    for name, labels in _D33_36.items():
        assert tuple(collectors[name]._labelnames) == labels, name
    m.observe_context_tokens("skill_correct", 4200)
    m.record_context_trimmed("plan_element", "other_skill_lines")
    m.record_context_budget_exceeded("route_classify")
    m.observe_lesson_state_bytes(120_000)
    m.record_ungrounded_field("plan_exit", "value")
    m.record_locked_edit_rejected("tim_proposal")
    m.record_route("classifier_confirmed")
    exposition = generate_latest(REGISTRY).decode()
    for name in _D33_36:
        assert name in exposition, f"{name} missing from /metrics exposition"


def test_long_lesson_label_vocabularies_match_spec() -> None:
    """D-33 call kinds (budget table), D-33 optional parts in cut order O4→O2→O3→O1, D-36
    routes, D-34 leaf classes / grounding sources, named refusals (R-30…R-32)."""
    assert [k.value for k in enums.ContextCallKind] == [
        "plan_element", "skill_correct", "rule_correct", "skill_add", "wiring_fallback",
        "route_classify"]
    assert [p.value for p in enums.ContextPart] == [
        "other_skill_lines", "skill_turns", "sample_rows", "neighbour_summaries"]
    assert [r.value for r in enums.RouteKind] == [
        "cursor", "explicit", "classifier_confirmed", "wiring", "general", "ambiguous"]
    assert [v.value for v in enums.LeafKind] == ["value", "ref", "structure"]
    assert [v.value for v in enums.GroundingBy] == ["turn", "cell", "enum", "schema"]
    assert enums.UNGROUNDED_SOURCES == frozenset(
        {s.value for s in enums.IrEditSource} | {"plan_exit", "exam"})
    assert [c.value for c in enums.LessonErrorCode] == [
        "CONTEXT_BUDGET_EXCEEDED", "LOCKED_ELEMENT_TOUCHED", "IR_UNGROUNDED"]
    assert enums.LESSON_SCHEMA == "1"


def test_d33_d36_recorders_increment_the_labelled_series() -> None:
    before = _sample("agentos_teach_context_tokens_count", {"kind": "wiring_fallback"})
    m.observe_context_tokens(enums.ContextCallKind.WIRING_FALLBACK, 900)
    assert _sample("agentos_teach_context_tokens_count", {"kind": "wiring_fallback"}) == before + 1

    labels = {"kind": "skill_add", "part": "sample_rows"}
    before = _sample("agentos_teach_context_trimmed_total", labels)
    m.record_context_trimmed(enums.ContextCallKind.SKILL_ADD, enums.ContextPart.SAMPLE_ROWS)
    assert _sample("agentos_teach_context_trimmed_total", labels) == before + 1

    labels = {"kind": "rule_correct"}
    before = _sample("agentos_teach_context_budget_exceeded_total", labels)
    m.record_context_budget_exceeded(enums.ContextCallKind.RULE_CORRECT)
    assert _sample("agentos_teach_context_budget_exceeded_total", labels) == before + 1

    before = _sample("agentos_teach_lesson_state_bytes_count", {})
    m.observe_lesson_state_bytes(2048)
    assert _sample("agentos_teach_lesson_state_bytes_count", {}) == before + 1

    labels = {"source": "teacher_turn", "leaf": "value"}
    before = _sample("agentos_teach_ungrounded_field_total", labels)
    m.record_ungrounded_field(enums.IrEditSource.TEACHER_TURN, enums.LeafKind.VALUE)
    assert _sample("agentos_teach_ungrounded_field_total", labels) == before + 1

    labels = {"source": "exam", "leaf": "value"}
    before = _sample("agentos_teach_ungrounded_field_total", labels)
    m.record_ungrounded_field(enums.GroundingAudit.EXAM, "value")
    assert _sample("agentos_teach_ungrounded_field_total", labels) == before + 1

    labels = {"source": "wiring_llm_confirmed"}
    before = _sample("agentos_teach_locked_edit_rejected_total", labels)
    m.record_locked_edit_rejected(enums.IrEditSource.WIRING_LLM_CONFIRMED)
    assert _sample("agentos_teach_locked_edit_rejected_total", labels) == before + 1

    before = _sample("agentos_teach_route_total", {"route": "ambiguous"})
    m.record_route(enums.RouteKind.AMBIGUOUS)
    assert _sample("agentos_teach_route_total", {"route": "ambiguous"}) == before + 1


def test_corrections_histogram_is_open_beyond_the_v2_cap() -> None:
    """v3 has no correction cap (AD-SPEC4-1): 7 corrections land in a finite bucket."""
    before = _sample("agentos_teach_skill_corrections_bucket", {"step_kind": "join", "le": "10.0"})
    m.observe_skill_corrections("join", 7)
    assert _sample("agentos_teach_skill_corrections_bucket",
                   {"step_kind": "join", "le": "10.0"}) == before + 1


@pytest.mark.parametrize(
    ("call", "args"),
    [
        (m.observe_context_tokens, ("chat", 10)),
        (m.record_context_trimmed, ("skill_correct", "O4")),
        (m.record_context_trimmed, ("skill_correct", "lượt cũ")),       # user text never
        (m.record_context_budget_exceeded, ("plan",)),
        (m.record_ungrounded_field, ("model", "value")),
        (m.record_ungrounded_field, ("plan_exit", "Dung sai")),
        (m.record_locked_edit_rejected, ("plan_exit",)),               # audits never edit
        (m.record_route, ("classifier",)),
        (m.record_route, ("C",)),                                     # a letter is not a route
    ],
)
def test_d33_d36_unknown_label_rejected_without_new_series(call, args, caplog) -> None:
    before = generate_latest(REGISTRY).decode()
    call(*args)
    assert generate_latest(REGISTRY).decode().count("agentos_teach_") == before.count(
        "agentos_teach_"
    )
    assert "rejected unknown" in caplog.text


@pytest.mark.parametrize("size", [-1, 1.5, "120", True, None])
def test_lesson_state_bytes_rejects_non_sizes(size, caplog) -> None:
    before = _sample("agentos_teach_lesson_state_bytes_count", {})
    m.observe_lesson_state_bytes(size)  # type: ignore[arg-type]
    assert _sample("agentos_teach_lesson_state_bytes_count", {}) == before
    assert "rejected size" in caplog.text
