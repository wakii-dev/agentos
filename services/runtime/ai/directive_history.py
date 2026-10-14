"""Directive history with undo stack and two-phase approval (G5).

In-memory storage keyed by session_id.
TODO: Production will back this with Temporal workflow history (per addendum B2).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class _Entry:
    directive_id: str
    before_graph: dict
    after_graph: dict
    operations: list[dict]
    interpretation: str
    status: str  # 'pending' | 'approved' | 'rejected'


class DirectiveHistory:
    """Per-session directive history with undo/redo and two-phase approval.

    Production hook: set `_persistence_callback` to persist state changes
    to Temporal workflow history or external store.
    """

    _persistence_callback: Callable[[str, str, dict[str, Any]], None] | None = None

    def __init__(self) -> None:
        self._sessions: dict[str, list[_Entry]] = {}

    def _entries(self, session_id: str) -> list[_Entry]:
        return self._sessions.setdefault(session_id, [])

    def _notify(self, session_id: str, action: str, data: dict[str, Any]) -> None:
        if self._persistence_callback:
            self._persistence_callback(session_id, action, data)

    def record(
        self,
        session_id: str,
        directive_id: str,
        before_graph: dict,
        after_graph: dict,
        operations: list[dict],
        interpretation: str,
    ) -> None:
        """Record a directive as 'pending' (preview phase)."""
        entry = _Entry(
            directive_id=directive_id,
            before_graph=copy.deepcopy(before_graph),
            after_graph=copy.deepcopy(after_graph),
            operations=operations,
            interpretation=interpretation,
            status="pending",
        )
        self._entries(session_id).append(entry)
        self._notify(session_id, "record", {"directive_id": directive_id})

    def approve(self, session_id: str, directive_id: str) -> None:
        """Finalize a pending directive."""
        for entry in self._entries(session_id):
            if entry.directive_id == directive_id and entry.status == "pending":
                entry.status = "approved"
                self._notify(session_id, "approve", {"directive_id": directive_id})
                return
        raise ValueError(f"No pending directive {directive_id} in session {session_id}")

    def reject(self, session_id: str, directive_id: str) -> None:
        """Reject and remove a pending directive."""
        entries = self._entries(session_id)
        for i, entry in enumerate(entries):
            if entry.directive_id == directive_id and entry.status == "pending":
                entries.pop(i)
                self._notify(session_id, "reject", {"directive_id": directive_id})
                return
        raise ValueError(f"No pending directive {directive_id} in session {session_id}")

    def undo(self, session_id: str, directive_id: str | None = None, *, force: bool = False) -> dict:
        """Revert to before-state of the specified (or last) directive.

        If directive_id is given and is not the most recent, raises ValueError
        unless force=True (which drops all more-recent entries).

        Returns the graph state to revert TO (before_graph of the target entry).
        """
        entries = self._entries(session_id)
        if not entries:
            raise ValueError(f"No history for session {session_id}")

        if directive_id is None:
            target = entries[-1]
            entries.pop()
            self._notify(session_id, "undo", {"directive_id": target.directive_id})
            return copy.deepcopy(target.before_graph)

        # Find by id
        idx = next((i for i, e in enumerate(entries) if e.directive_id == directive_id), None)
        if idx is None:
            raise ValueError(f"Directive {directive_id} not found in session {session_id}")

        if idx < len(entries) - 1 and not force:
            raise ValueError(
                f"Directive {directive_id} is not the most recent. "
                "Pass force=True to drop all more-recent entries."
            )

        target = entries[idx]
        # Drop target and everything after it
        self._sessions[session_id] = entries[:idx]
        self._notify(session_id, "undo", {"directive_id": directive_id, "force": force})
        return copy.deepcopy(target.before_graph)

    def list_history(self, session_id: str) -> list[dict]:
        """Return chronological list of all entries for session."""
        return [
            {
                "directive_id": e.directive_id,
                "interpretation": e.interpretation,
                "operations": e.operations,
                "status": e.status,
            }
            for e in self._entries(session_id)
        ]

    def get_pending(self, session_id: str) -> dict | None:
        """Return the most recent unfinalized (pending) directive, or None."""
        entries = self._entries(session_id)
        for entry in reversed(entries):
            if entry.status == "pending":
                return {
                    "directive_id": entry.directive_id,
                    "interpretation": entry.interpretation,
                    "operations": entry.operations,
                    "before_graph": entry.before_graph,
                    "after_graph": entry.after_graph,
                }
        return None
