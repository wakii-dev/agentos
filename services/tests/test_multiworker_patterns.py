"""Tests for WS 2.6 multi-worker patterns."""
from __future__ import annotations

import pytest

from services.runtime.workers.patterns.planner_executor_critic import (
    PlannerExecutorCritic, PECResult,
)
from services.runtime.workers.patterns.debate import Debate, DebateResult
from services.runtime.workers.patterns.model_router import ModelRouter, CostLedger


# ── PlannerExecutorCritic ───────────────────────────────────────────────────


class TestPlannerExecutorCritic:
    def _make_pec(self, approve_on_cycle: int = 1):
        """Create PEC with mock functions that approve on given cycle."""
        call_count = {"critic": 0}

        def planner(task: str, feedback: str) -> tuple[str, float]:
            prefix = "[revised] " if feedback else ""
            return f"{prefix}Plan for: {task}", 0.003

        def executor(plan: str) -> tuple[str, float]:
            return f"Executed: {plan}", 0.005

        def critic(task: str, plan: str, output: str) -> tuple[str, bool, float]:
            call_count["critic"] += 1
            approved = call_count["critic"] >= approve_on_cycle
            verdict = "APPROVED" if approved else "Needs improvement: missing edge cases"
            return verdict, approved, 0.001

        return PlannerExecutorCritic(planner, executor, critic)

    def test_approves_first_cycle(self):
        pec = self._make_pec(approve_on_cycle=1)
        result = pec.run("Summarize document")
        assert result.success is True
        assert result.cycles_used == 1
        assert result.total_cost == pytest.approx(0.009, abs=1e-6)
        assert len(result.messages) == 3  # planner + executor + critic

    def test_approves_second_cycle(self):
        pec = self._make_pec(approve_on_cycle=2)
        result = pec.run("Complex task")
        assert result.success is True
        assert result.cycles_used == 2
        assert len(result.messages) == 6  # 2 cycles × 3 workers

    def test_exhausts_cycles(self):
        """Critic never approves → failure after max_cycles."""
        def planner(task, fb):
            return "plan", 0.001

        def executor(plan):
            return "output", 0.001

        def critic(task, plan, output):
            return "REJECTED: always", False, 0.001

        pec = PlannerExecutorCritic(planner, executor, critic, max_cycles=2)
        result = pec.run("Impossible task")
        assert result.success is False
        assert result.cycles_used == 2
        assert "did not approve" in result.error

    def test_cost_tracking(self):
        pec = self._make_pec(approve_on_cycle=1)
        result = pec.run("task")
        assert result.total_cost > 0
        assert all(m.cost > 0 for m in result.messages)

    def test_feedback_passed_to_planner(self):
        """On rejection, feedback from critic reaches planner."""
        received_feedback = []

        def planner(task, feedback):
            received_feedback.append(feedback)
            return "plan", 0.001

        def executor(plan):
            return "output", 0.001

        call_count = {"n": 0}

        def critic(task, plan, output):
            call_count["n"] += 1
            if call_count["n"] < 2:
                return "Fix X", False, 0.001
            return "OK", True, 0.001

        pec = PlannerExecutorCritic(planner, executor, critic)
        pec.run("task")
        assert received_feedback[0] == ""  # first call: no feedback
        assert "Fix X" in received_feedback[1]  # second call: has feedback


# ── Debate ──────────────────────────────────────────────────────────────────


class TestDebate:
    def _make_debate(self, confidence: float = 0.8):
        def pro(question, context):
            return f"PRO: {question} should be done", 0.003

        def con(question, context):
            return f"CON: {question} should NOT be done", 0.003

        def judge(question, pro_arg, con_arg):
            return "approve", "Pro argument stronger", confidence, 0.001

        return Debate(pro, con, judge)

    def test_basic_debate(self):
        debate = self._make_debate()
        result = debate.run("Should we migrate to microservices?")
        assert result.decision == "approve"
        assert result.confidence == 0.8
        assert result.pro_argument != ""
        assert result.con_argument != ""
        assert len(result.messages) == 3

    def test_cost_tracking(self):
        debate = self._make_debate()
        result = debate.run("question")
        assert result.total_cost == pytest.approx(0.007, abs=1e-6)

    def test_context_passed(self):
        received_ctx = []

        def pro(q, ctx):
            received_ctx.append(ctx)
            return "pro", 0.001

        def con(q, ctx):
            received_ctx.append(ctx)
            return "con", 0.001

        def judge(q, p, c):
            return "yes", "reason", 0.9, 0.001

        debate = Debate(pro, con, judge)
        debate.run("q", context="important context")
        assert all(c == "important context" for c in received_ctx)


# ── ModelRouter ─────────────────────────────────────────────────────────────


class TestModelRouter:
    def test_default_routing(self):
        router = ModelRouter()
        assert router.select_model("critic") == "haiku"
        assert router.select_model("judge") == "haiku"
        assert router.select_model("planner") == "sonnet"
        assert router.select_model("executor") == "sonnet"
        assert router.select_model("unknown_role") == "sonnet"

    def test_high_risk_escalation(self):
        router = ModelRouter(risk_level="high")
        assert router.select_model("critic") == "opus"
        assert router.select_model("planner") == "opus"
        assert router.select_model("executor") == "opus"

    def test_cost_recording(self):
        router = ModelRouter()
        entry = router.record_call("planner", "sonnet", input_tokens=1000, output_tokens=500)
        assert entry.cost_usd > 0
        assert entry.model == "sonnet"
        assert router.ledger.total_cost == entry.cost_usd

    def test_audit_log(self):
        router = ModelRouter()
        router.record_call("planner", "sonnet", input_tokens=1000, output_tokens=500)
        router.record_call("critic", "haiku", input_tokens=500, output_tokens=200)
        log = router.get_audit_log()
        assert log["risk_level"] == "normal"
        assert log["summary"]["num_calls"] == 2
        assert "sonnet" in log["summary"]["cost_by_model"]
        assert "haiku" in log["summary"]["cost_by_model"]
        assert len(log["entries"]) == 2

    def test_cost_ledger_summary(self):
        router = ModelRouter()
        router.record_call("planner", "sonnet", input_tokens=2000, output_tokens=1000)
        summary = router.ledger.summary()
        assert summary["total_input_tokens"] == 2000
        assert summary["total_output_tokens"] == 1000
        assert summary["total_cost_usd"] > 0

    def test_cycle_limit_respected(self):
        """PEC with max_cycles=1 stops after 1 cycle."""
        def planner(t, f):
            return "p", 0.001

        def executor(p):
            return "o", 0.001

        def critic(t, p, o):
            return "NO", False, 0.001

        pec = PlannerExecutorCritic(planner, executor, critic, max_cycles=1)
        result = pec.run("task")
        assert result.success is False
        assert result.cycles_used == 1
