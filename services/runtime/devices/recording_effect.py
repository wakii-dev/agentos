"""Read or write: what a taught recording does to the portal (B 2026-10-21, TD-0674).

Harness mapping (rules §0): **Governance** — the classification decides whether a
``replay_web`` job on a person's machine pauses for a confirmation before its commit
point (``edge_dispatch`` → ``write_approvals.confirm_block``).

* ``skill_recordings.effect`` is ``'read'`` (download / lookup), ``'write'`` (send /
  submit) or NULL (never classified — every recording older than this column).
* **Fail-closed:** anything that is not exactly ``'read'`` is a write
  (:func:`effect_of`). A read recording never pauses; a write one always does.
* Loosening is the dangerous direction: ``read`` on a frozen recording (one a pinned
  run replays — ``recording_lifecycle.IMMUTABLE_STATUSES``) is refused; the teacher
  re-records or edits it, which makes a new draft that is classified again.
  Tightening (``write``) is always allowed.

The ONE writer of the column outside an insert / steps replacement is :func:`set_effect`.
"""
from __future__ import annotations

from typing import Any

EFFECT_READ = "read"
EFFECT_WRITE = "write"
#: The column's vocabulary (``_status_vocab`` ``skill_recordings.effect``).
EFFECTS: tuple[str, ...] = (EFFECT_READ, EFFECT_WRITE)


class RecordingEffectError(ValueError):
    """``reason`` ∈ {not_found, conflict} — the route maps it to 404 / 409."""

    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(message)


def effect_of(value: Any) -> str:
    """The effective classification: ``'read'`` only when stored as exactly that."""
    return EFFECT_READ if value == EFFECT_READ else EFFECT_WRITE


def set_effect(store: Any, connection: Any, *, tenant_id: str, recording_id: str,
               effect: str) -> dict:
    """Store ``effect`` on one recording of ``tenant_id``.

    Returns ``{"recording_id", "effect", "from"}`` (``from`` is the stored value
    before, possibly None). Raises :class:`RecordingEffectError` ``not_found`` for a
    recording outside the tenant (no oracle) and ``conflict`` for ``read`` on a frozen
    recording. The caller audits in the same transaction."""
    from ..skills.recording_lifecycle import IMMUTABLE_STATUSES

    if effect not in EFFECTS:
        raise ValueError(f"effect must be one of {EFFECTS}, got {effect!r}")
    record = store._fetchone(  # noqa: SLF001 — runtime store boundary
        connection,
        "SELECT status, effect FROM skill_recordings WHERE id = ? AND tenant_id = ? "
        "FOR UPDATE", (recording_id, tenant_id))
    if record is None:
        raise RecordingEffectError("not_found", f"Không tìm thấy bản ghi {recording_id!r}.")
    row = dict(record)
    if effect == EFFECT_READ and row.get("status") in IMMUTABLE_STATUSES:
        raise RecordingEffectError(
            "conflict",
            "Bản ghi đang được dùng để chạy nên không thể chuyển sang chỉ đọc. Hãy ghi "
            "lại hoặc sửa bản ghi (tạo bản nháp mới) rồi phân loại lại.")
    store._exec(  # noqa: SLF001
        connection, "UPDATE skill_recordings SET effect = ?, updated_at = NOW() "
        "WHERE id = ? AND tenant_id = ?", (effect, recording_id, tenant_id))
    return {"recording_id": recording_id, "effect": effect, "from": row.get("effect")}


__all__ = [
    "EFFECTS",
    "EFFECT_READ",
    "EFFECT_WRITE",
    "RecordingEffectError",
    "effect_of",
    "set_effect",
]
