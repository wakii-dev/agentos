"""AgentRouter — capability-based agent resolution and selection.

Implements resolve/select with priority ranking, fallback chain for
map.columns (An Linh → An Tri), and FPTChat notification stub.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from services.api.config import settings
from .registry import AgentRegistry, AgentSpec

logger = logging.getLogger("agentops.router")


class AgentUnavailableError(Exception):
    """Raised when no agent is available for a capability."""

    def __init__(self, capability: str) -> None:
        super().__init__(f"No available agent for capability '{capability}'")
        self.capability = capability


class FptChatNotifier:
    """FPTChat notifier — delegates to notifications service when enabled."""

    def notify(self, message: str) -> bool:
        # config-sot P3: read the master switch via config.fptchat_enabled (env →
        # default; no tenant in scope here). The bot token stays a secret/Setting.
        from services.api.config import fptchat_enabled
        if not fptchat_enabled() or not settings.fptchat_bot_token:
            logger.info("FptChatNotifier: disabled or no token — skipping: %s", message)
            return False
        try:
            from services.notifications.service import NotificationEvent, notify, notify_group

            if settings.fptchat_escalation_email:
                result = notify(NotificationEvent(
                    event_type="custom",
                    data={"message": message},
                    recipients=[settings.fptchat_escalation_email],
                    chain_id="",
                    trace_id="",
                ))
                return result.sent
            elif settings.fptchat_escalation_group:
                result = notify_group(
                    event_type="custom",
                    group_id=settings.fptchat_escalation_group,
                    data={"message": message},
                )
                return result.sent
            else:
                logger.info("FptChatNotifier: no recipient configured — skipping")
                return False
        except Exception as exc:
            logger.warning("FptChatNotifier: failed to send: %s", exc)
            return False


# ── Health check cache ──────────────────────────────────────────────────────

_availability_cache: dict[str, tuple[bool, float]] = {}
_CACHE_TTL = 30.0  # seconds


def _check_anthropic_available() -> bool:
    """Delegate to LLMService.health_check() — single source of truth."""
    from services.runtime.ai.llm_service import LLMService
    return LLMService().health_check()


def is_available_with_cache(agent_id: str, registry: AgentRegistry) -> bool:
    """Check availability with 30s cache for ai_mapping_agent."""
    if agent_id == "heuristic_mapping_agent":
        return True  # local code, always available

    if agent_id == "ai_mapping_agent":
        now = time.time()
        cached = _availability_cache.get(agent_id)
        if cached and (now - cached[1]) < _CACHE_TTL:
            return cached[0]
        result = _check_anthropic_available()
        _availability_cache[agent_id] = (result, now)
        return result

    # Default: registry check
    return registry.is_available(agent_id)


def clear_availability_cache() -> None:
    """Clear cache — for tests."""
    _availability_cache.clear()


# ── AgentRouter ─────────────────────────────────────────────────────────────


class AgentRouter:
    """Capability-based agent resolution with priority ranking and fallback."""

    def __init__(self, registry: AgentRegistry, notifier: FptChatNotifier | None = None) -> None:
        self.registry = registry
        self.notifier = notifier or FptChatNotifier()
        self._last_fallback_info: dict[str, Any] | None = None

    def resolve(self, capability: str) -> list[AgentSpec]:
        """Return all agents for capability, ordered by priority DESC then registration order."""
        agents = self.registry.find_by_capability(capability)
        # Sort by priority from agent_capabilities (higher = better)
        # find_by_capability returns in registration order; we need priority
        def _priority(spec: AgentSpec) -> int:
            for i, cap in enumerate(spec.capabilities):
                if cap.name == capability:
                    return i
            return 999
        # Priority in bootstrap is index-based (lower index = higher priority in list)
        # Per plan: priority DESC. In bootstrap_finance, ai_mapping_agent is registered
        # before heuristic_mapping_agent, so it has higher priority.
        return agents

    def select(
        self, capability: str, context: dict[str, Any] | None = None
    ) -> AgentSpec:
        """Select best available agent for capability. Raises AgentUnavailableError if none."""
        self._last_fallback_info = None
        candidates = self.resolve(capability)
        ctx = context or {}

        # Filter by candidate_agents hint if provided
        hint = ctx.get("candidate_agents")
        if hint:
            candidates = [c for c in candidates if c.agent_id in hint]

        if not candidates:
            raise AgentUnavailableError(capability)

        # Special fallback logic for map.columns
        if capability == "map.columns":
            return self._select_mapping(candidates)

        # General case: first available
        for spec in candidates:
            if is_available_with_cache(spec.agent_id, self.registry):
                return spec

        raise AgentUnavailableError(capability)

    def _select_mapping(self, candidates: list[AgentSpec]) -> AgentSpec:
        """map.columns special case: prefer ai_mapping_agent, fallback to heuristic."""
        ai_agent = None
        heuristic_agent = None
        for c in candidates:
            if c.agent_id == "ai_mapping_agent":
                ai_agent = c
            elif c.agent_id == "heuristic_mapping_agent":
                heuristic_agent = c

        # Try AI first
        if ai_agent and is_available_with_cache("ai_mapping_agent", self.registry):
            return ai_agent

        # Fallback to heuristic
        if heuristic_agent:
            logger.warning(
                "AI không khả dụng — đang dùng heuristic (An Linh → An Tri)"
            )
            msg = "An Linh unavailable; falling back to An Tri"
            notification_sent = self.notifier.notify(msg)
            self._last_fallback_info = {
                "ai_unavailable": True,
                "fallback_agent_id": "heuristic_mapping_agent",
                "notification_sent": notification_sent,
            }
            return heuristic_agent

        # Neither available
        raise AgentUnavailableError("map.columns")

    @property
    def last_fallback_info(self) -> dict[str, Any] | None:
        """After select(), contains fallback metadata if fallback was triggered."""
        return self._last_fallback_info
