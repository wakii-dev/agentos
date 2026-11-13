"""Planner/Executor/Critic multi-worker pattern.

Planner (sonnet) → plan; Executor (sonnet) → execute steps;
Critic (haiku, cheaper) → review; if critic rejects → planner with feedback (max 2 cycles).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable

logger = logging.getLogger("agentos.patterns.planner_executor_critic")

MAX_CYCLES = 2


@dataclass
class WorkerMessage:
    role: str
    content: str
    model: str = ""
    cost: float = 0.0
    latency_ms: float = 0.0


@dataclass
class PECResult:
    """Result of a Planner/Executor/Critic run."""
    success: bool
    plan: str = ""
    execution_output: str = ""
    critic_verdict: str = ""
    cycles_used: int = 0
    messages: list[WorkerMessage] = field(default_factory=list)
    total_cost: float = 0.0
    error: str = ""


class PlannerExecutorCritic:
    """Orchestrates Planner → Executor → Critic loop with cost tracking."""

    def __init__(
        self,
        planner_fn: Callable[[str, str], tuple[str, float]],
        executor_fn: Callable[[str], tuple[str, float]],
        critic_fn: Callable[[str, str, str], tuple[str, bool, float]],
        max_cycles: int = MAX_CYCLES,
    ) -> None:
        """
        Args:
            planner_fn: (task, feedback) -> (plan_text, cost)
            executor_fn: (plan) -> (output, cost)
            critic_fn: (task, plan, output) -> (verdict, approved, cost)
            max_cycles: max planner→executor→critic iterations
        """
        self.planner_fn = planner_fn
        self.executor_fn = executor_fn
        self.critic_fn = critic_fn
        self.max_cycles = max_cycles

    def run(self, task: str) -> PECResult:
        """Execute the PEC loop."""
        messages: list[WorkerMessage] = []
        total_cost = 0.0
        feedback = ""

        for cycle in range(1, self.max_cycles + 1):
            # Plan
            t0 = time.time()
            plan, plan_cost = self.planner_fn(task, feedback)
            plan_ms = (time.time() - t0) * 1000
            total_cost += plan_cost
            messages.append(WorkerMessage(role="planner", content=plan, model="sonnet", cost=plan_cost, latency_ms=plan_ms))

            # Execute
            t0 = time.time()
            output, exec_cost = self.executor_fn(plan)
            exec_ms = (time.time() - t0) * 1000
            total_cost += exec_cost
            messages.append(WorkerMessage(role="executor", content=output, model="sonnet", cost=exec_cost, latency_ms=exec_ms))

            # Critic
            t0 = time.time()
            verdict, approved, critic_cost = self.critic_fn(task, plan, output)
            critic_ms = (time.time() - t0) * 1000
            total_cost += critic_cost
            messages.append(WorkerMessage(role="critic", content=verdict, model="haiku", cost=critic_cost, latency_ms=critic_ms))

            if approved:
                logger.info("PEC: approved at cycle %d, cost=%.4f", cycle, total_cost)
                return PECResult(
                    success=True, plan=plan, execution_output=output,
                    critic_verdict=verdict, cycles_used=cycle,
                    messages=messages, total_cost=total_cost,
                )

            # Feedback for next cycle
            feedback = f"Critic rejected (cycle {cycle}): {verdict}"
            logger.info("PEC: critic rejected cycle %d, retrying", cycle)

        # Exhausted cycles
        logger.warning("PEC: exhausted %d cycles", self.max_cycles)
        return PECResult(
            success=False, plan=plan, execution_output=output,
            critic_verdict=verdict, cycles_used=self.max_cycles,
            messages=messages, total_cost=total_cost,
            error=f"Critic did not approve after {self.max_cycles} cycles",
        )
