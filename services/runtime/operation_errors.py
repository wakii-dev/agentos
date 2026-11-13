"""Shared operation failures without importing the operation registry package."""

from __future__ import annotations


class OperationError(Exception):
    """An operation failed in a way that must stop the worker (fail-closed)."""

    def __init__(self, message: str, *, op_id: str | None = None, kind: str | None = None) -> None:
        self.op_id = op_id
        self.kind = kind
        self._raw_message = message
        prefix = ""
        if op_id or kind:
            prefix = f"[{op_id or '?'}:{kind or '?'}] "
        super().__init__(prefix + message)

    def stamp_op(self, op_id: str, kind: str | None = None) -> None:
        """Attach missing operation identity and render the prefix idempotently."""
        if not self.op_id:
            self.op_id = op_id
        if not self.kind and kind:
            self.kind = kind
        self.args = (f"[{self.op_id or '?'}:{self.kind or '?'}] {self._raw_message}",)
