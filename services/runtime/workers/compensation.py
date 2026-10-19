"""Compensation (saga) layer for risky_action workers — the tested "undo".

A ``risky_action`` worker (e.g. An Long resubmitting e-invoices to the tax
authority) performs an externally-visible, non-trivially-reversible side effect.
The forward path is already gated (pre-action audit + policy + idempotency +
human approval — see ``workers/runtime.py``). What was missing is the *reverse*:
a recorded, approval-gated, idempotent compensating action so an operator can
undo a mistaken live action.

This module provides three pieces, deliberately domain-agnostic:

  * ``EffectLedger`` — records what each risky action actually did (its scope),
    keyed by run, so a later compensation knows exactly what to reverse.
  * ``CompensationRegistry`` — maps a capability (e.g. ``resubmit.einvoice``) to
    its compensator callable. Domains register their own compensator at import
    time (keeps this module free of domain imports → no cycle).
  * ``CompensationManager`` — ties them together: look up the latest uncompensated
    effect for a run, enforce approval for live undo, run the compensator, and
    mark the effect compensated (idempotent: a second call is a no-op).

In-memory with a persistence hook, mirroring ``ai/directive_history.py`` (which
is likewise documented as Temporal-backed in production). The compensator
itself decides dry-run vs live; ``dry_run=True`` is the safe default and does
not require approval (it only records intent).
"""
from __future__ import annotations

import copy
import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)


class ApprovalRequired(Exception):
    """Raised when a LIVE compensation is attempted without an approval token."""

    def __init__(self, message: str = "Approval is required before a live (non-dry-run) compensation") -> None:
        super().__init__(message)


class NoCompensator(Exception):
    """Raised when no compensator is registered for a capability."""


@dataclass
class CompensationResult:
    """Outcome of a compensating action."""

    status: str  # 'compensated' | 'dry_run' | 'already_compensated' | 'no_effect' | 'blocked'
    capability: str = ""
    affected: int = 0
    message: str = ""
    dry_run: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


# A compensator reverses a previously-recorded effect.
# Signature: (effect: dict, *, dry_run: bool) -> CompensationResult
Compensator = Callable[..., CompensationResult]


@dataclass
class _EffectEntry:
    run_id: str
    capability: str
    invocation_id: str
    effect: dict[str, Any]
    live: bool
    compensated: bool = False
    # A live undo *claims* the entry under the ledger lock before it runs the
    # (slow, side-effecting) compensator. A claimed-but-not-yet-compensated entry
    # is invisible to a concurrent ``latest_uncompensated``/``claim_*`` call, so
    # two simultaneous live undos of the same run cannot both file the real
    # cancellation notice (TOCTOU guard). The claim is released if the
    # compensator fails, so the operator can retry.
    claimed: bool = False
    compensation: CompensationResult | None = None


class CompensationRegistry:
    """Capability → compensator map. Process-wide, populated at import time."""

    def __init__(self) -> None:
        self._compensators: dict[str, Compensator] = {}

    def register(self, capability: str, compensator: Compensator) -> None:
        self._compensators[capability] = compensator

    def get(self, capability: str) -> Compensator | None:
        return self._compensators.get(capability)

    def has(self, capability: str) -> bool:
        return capability in self._compensators


class EffectLedger:
    """Append-only record of risky-action effects, keyed by run_id."""

    _persistence_callback: Callable[[str, str, dict[str, Any]], None] | None = None

    def __init__(self) -> None:
        self._runs: dict[str, list[_EffectEntry]] = {}
        self._lock = threading.Lock()

    def _notify(self, run_id: str, action: str, data: dict[str, Any]) -> None:
        if self._persistence_callback:
            try:
                self._persistence_callback(run_id, action, data)
            except Exception as exc:  # persistence must never break the flow
                logger.warning("Effect-ledger persistence hook failed: %s", exc)

    def record(self, run_id: str, capability: str, invocation_id: str, effect: dict[str, Any], *, live: bool) -> None:
        with self._lock:
            self._runs.setdefault(run_id, []).append(
                _EffectEntry(
                    run_id=run_id, capability=capability, invocation_id=invocation_id,
                    effect=copy.deepcopy(effect), live=live,
                )
            )
        self._notify(run_id, "record_effect", {"capability": capability, "invocation_id": invocation_id, "live": live})

    def latest_uncompensated(self, run_id: str, capability: str | None = None) -> _EffectEntry | None:
        with self._lock:
            return self._latest_uncompensated_locked(run_id, capability)

    def _latest_uncompensated_locked(self, run_id: str, capability: str | None) -> _EffectEntry | None:
        """Caller must already hold ``self._lock``. A *claimed* entry counts as
        in-flight and is skipped so concurrent undos don't double-fire."""
        for entry in reversed(self._runs.get(run_id, [])):
            if entry.compensated or entry.claimed:
                continue
            if capability is not None and entry.capability != capability:
                continue
            return entry
        return None

    def claim_latest_uncompensated(self, run_id: str, capability: str | None = None) -> _EffectEntry | None:
        """Atomically select the latest uncompensated, unclaimed effect AND mark
        it claimed in one critical section. This is the TOCTOU guard for live
        undo: a second concurrent caller sees nothing to claim."""
        with self._lock:
            entry = self._latest_uncompensated_locked(run_id, capability)
            if entry is not None:
                entry.claimed = True
            return entry

    def release_claim(self, entry: _EffectEntry) -> None:
        """Undo a claim (compensator failed) so the operator can retry."""
        with self._lock:
            if not entry.compensated:
                entry.claimed = False

    def mark_compensated(self, entry: _EffectEntry, result: CompensationResult) -> None:
        with self._lock:
            entry.compensated = True
            entry.claimed = True
            entry.compensation = result
        self._notify(entry.run_id, "compensated", {"capability": entry.capability, "invocation_id": entry.invocation_id})

    def list_effects(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "capability": e.capability, "invocation_id": e.invocation_id,
                    "live": e.live, "compensated": e.compensated,
                    "effect": copy.deepcopy(e.effect),
                }
                for e in self._runs.get(run_id, [])
            ]

    def status_of(self, run_id: str, capability: str | None = None) -> str:
        """Classify a run's effects without claiming. Returns one of
        ``in_flight`` (claimed by a concurrent live undo, not yet finalized),
        ``already_compensated`` (a matching effect was compensated), or
        ``no_effect`` (nothing matching recorded). Used to give a concurrent
        caller a truthful status instead of a misleading ``no_effect``."""
        with self._lock:
            matching = [
                e for e in self._runs.get(run_id, [])
                if capability is None or e.capability == capability
            ]
            if any(e.claimed and not e.compensated for e in matching):
                return "in_flight"
            if any(e.compensated for e in matching):
                return "already_compensated"
            return "no_effect"


class CompensationManager:
    """Orchestrates undo of a risky action's recorded effect."""

    def __init__(self, registry: CompensationRegistry, ledger: EffectLedger) -> None:
        self.registry = registry
        self.ledger = ledger

    def record_effect(self, run_id: str, capability: str, invocation_id: str, effect: dict[str, Any], *, live: bool) -> None:
        """Record what a risky action did, so it can be undone later."""
        self.ledger.record(run_id, capability, invocation_id, effect, live=live)

    def can_compensate(self, capability: str) -> bool:
        return self.registry.has(capability)

    def compensate(
        self,
        run_id: str,
        *,
        capability: str | None = None,
        approval_granted: bool = False,
        dry_run: bool = True,
    ) -> CompensationResult:
        """Undo the latest uncompensated effect for ``run_id``.

        - ``dry_run=True`` (default): simulate, record intent, no approval needed.
        - ``dry_run=False``: requires ``approval_granted=True`` → else ApprovalRequired.
        - Idempotent: once an effect is compensated, a repeat call is a no-op.
        """
        # Validate the request (approval, compensator existence) BEFORE we mutate
        # ledger state, using a non-claiming peek. ``compensator``/``approval``
        # errors must not leave an entry claimed.
        peek = self.ledger.latest_uncompensated(run_id, capability)
        if peek is None:
            return self._no_uncompensated_result(run_id, capability, dry_run)

        compensator = self.registry.get(peek.capability)
        if compensator is None:
            raise NoCompensator(f"No compensator registered for capability '{peek.capability}'")
        if not dry_run and not approval_granted:
            raise ApprovalRequired()

        if dry_run:
            # A dry-run only simulates: it does NOT claim or consume the effect,
            # so the operator can still perform the real undo afterwards. Reading
            # the effect without holding the lock across the compensator is safe
            # here precisely because nothing is mutated.
            result = compensator(peek.effect, dry_run=True)
            result.capability = peek.capability
            result.dry_run = True
            return result

        # Live undo: atomically claim the entry so a concurrent live undo of the
        # same run finds nothing to claim and cannot double-file the real notice.
        entry = self.ledger.claim_latest_uncompensated(run_id, capability)
        if entry is None:
            # A concurrent live undo claimed/consumed it first — treat as no-op.
            return self._no_uncompensated_result(run_id, capability, dry_run=False)

        try:
            result = compensator(entry.effect, dry_run=False)
        except Exception:
            self.ledger.release_claim(entry)
            raise
        result.capability = entry.capability
        result.dry_run = False
        if result.status == "blocked":
            # The compensator could not complete (e.g. live portal error). Release
            # the claim so the effect stays undoable on retry.
            self.ledger.release_claim(entry)
        else:
            self.ledger.mark_compensated(entry, result)
        return result

    def _no_uncompensated_result(self, run_id: str, capability: str | None, dry_run: bool) -> CompensationResult:
        # Nothing claimable: either nothing recorded, already compensated, or a
        # concurrent live undo is currently in flight (claimed, not yet finalized).
        status = self.ledger.status_of(run_id, capability)
        # An in-flight effect is being undone by another caller: from this
        # caller's perspective it is effectively already (being) compensated.
        result_status = "already_compensated" if status in ("already_compensated", "in_flight") else "no_effect"
        return CompensationResult(status=result_status, capability=capability or "", dry_run=dry_run,
                                  message=f"No uncompensated effect for run {run_id}")


# ── Process-wide singletons ─────────────────────────────────────────────────

_registry = CompensationRegistry()
_ledger = EffectLedger()
_manager = CompensationManager(_registry, _ledger)


def get_compensation_registry() -> CompensationRegistry:
    return _registry


def get_compensation_manager() -> CompensationManager:
    return _manager


def reset_compensation_state() -> None:
    """Test hook: clear the in-memory ledger (registry/compensators persist)."""
    _ledger._runs.clear()
