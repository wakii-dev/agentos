"""Debate multi-worker pattern.

Two debater workers argue opposite sides; a judge worker decides.
Used for high-uncertainty decisions where multiple perspectives reduce bias.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable

logger = logging.getLogger("agentos.patterns.debate")


@dataclass
class DebateMessage:
    role: str  # "debater_pro", "debater_con", "judge"
    content: str
    model: str = ""
    cost: float = 0.0
    latency_ms: float = 0.0


@dataclass
class DebateResult:
    """Result of a Debate run."""
    decision: str
    reasoning: str
    confidence: float  # 0.0-1.0
    pro_argument: str = ""
    con_argument: str = ""
    messages: list[DebateMessage] = field(default_factory=list)
    total_cost: float = 0.0


class Debate:
    """Two debaters + judge pattern for high-uncertainty decisions."""

    def __init__(
        self,
        debater_pro_fn: Callable[[str, str], tuple[str, float]],
        debater_con_fn: Callable[[str, str], tuple[str, float]],
        judge_fn: Callable[[str, str, str], tuple[str, str, float, float]],
    ) -> None:
        """
        Args:
            debater_pro_fn: (question, context) -> (argument_for, cost)
            debater_con_fn: (question, context) -> (argument_against, cost)
            judge_fn: (question, pro_arg, con_arg) -> (decision, reasoning, confidence, cost)
        """
        self.debater_pro_fn = debater_pro_fn
        self.debater_con_fn = debater_con_fn
        self.judge_fn = judge_fn

    def run(self, question: str, context: str = "") -> DebateResult:
        """Execute debate: pro argues, con argues, judge decides."""
        messages: list[DebateMessage] = []
        total_cost = 0.0

        # Pro argument
        t0 = time.time()
        pro_arg, pro_cost = self.debater_pro_fn(question, context)
        pro_ms = (time.time() - t0) * 1000
        total_cost += pro_cost
        messages.append(DebateMessage(role="debater_pro", content=pro_arg, model="sonnet", cost=pro_cost, latency_ms=pro_ms))

        # Con argument
        t0 = time.time()
        con_arg, con_cost = self.debater_con_fn(question, context)
        con_ms = (time.time() - t0) * 1000
        total_cost += con_cost
        messages.append(DebateMessage(role="debater_con", content=con_arg, model="sonnet", cost=con_cost, latency_ms=con_ms))

        # Judge
        t0 = time.time()
        decision, reasoning, confidence, judge_cost = self.judge_fn(question, pro_arg, con_arg)
        judge_ms = (time.time() - t0) * 1000
        total_cost += judge_cost
        messages.append(DebateMessage(role="judge", content=f"{decision}: {reasoning}", model="haiku", cost=judge_cost, latency_ms=judge_ms))

        logger.info("Debate: decision=%s confidence=%.2f cost=%.4f", decision, confidence, total_cost)
        return DebateResult(
            decision=decision, reasoning=reasoning, confidence=confidence,
            pro_argument=pro_arg, con_argument=con_arg,
            messages=messages, total_cost=total_cost,
        )
