"""Deterministic LLM stub for testing when model API is unavailable."""
from __future__ import annotations


# NOTE: ``stub_draft_workflow_v3`` / ``_DRAFT_V3_STEPS`` were removed when Builder-v3
# drafting moved to a real LLM path (``runtime/ai/builder_copilot.py``,
# architecture-honest-gaps-closeout §4.2). The deterministic skeleton now lives there
# as ``_DEFAULT_STEPS`` (mock branch). The stubs below back the still-stubbed
# explain-step / validate / test-run / suggest-schedule endpoints (out of scope for
# Item A; see spec follow-up R-X).


def stub_explain_step(step: dict) -> str:
    """Return deterministic step explanation."""
    step_type = step.get("type", "unknown")
    step_title = step.get("title") or step.get("data", {}).get("label", "")
    return f"Bước '{step_title}' (loại: {step_type}) thực hiện xử lý dữ liệu theo cấu hình đã định."


def stub_validate_dsl(dsl: dict) -> list[dict]:
    """Return deterministic validation — empty if valid structure."""
    nodes = dsl.get("nodes", dsl.get("steps", []))
    issues = []
    for node in nodes:
        if not node.get("id"):
            issues.append({"severity": "error", "message": "Node thiếu id", "fix": "Thêm id duy nhất"})
    return issues


def stub_suggest_schedule(workflow: dict) -> dict:
    """Return deterministic schedule suggestion."""
    return {
        "cron": "0 6 * * 1-5",
        "retry": {"max_attempts": 3, "backoff_seconds": 60},
        "rationale": "Chạy 6h sáng ngày làm việc, retry 3 lần với backoff 60s.",
    }


def stub_test_run_synthetic(dsl: dict) -> dict:
    """Return deterministic synthetic test run result."""
    steps = dsl.get("steps", dsl.get("nodes", []))
    return {
        "synthetic_input": {"sample_file": "test_data.csv", "rows": 100},
        "steps_executed": len(steps),
        "outputs_per_step": {s.get("id", f"s{i}"): {"status": "ok", "rows_out": 100} for i, s in enumerate(steps)},
        "success": True,
        "duration_ms": len(steps) * 50,
    }
