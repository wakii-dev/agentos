"""Daily cap on automatic re-hands of one item (GitLab #2375, spec ams-ticket-content-version R-5).

Governance (rules §0). A content fingerprint (``sha256:…``, :mod:`.handoff_version`) re-hands
an item whenever its content differs from the last hand. Should a write AgentOS makes slip
past the fingerprint's exclusions, every poll would re-run the use case (TADS-67285: 16
rounds). So before a fingerprinted item is handed again, the AUTOMATIC hands of
``(tenant, target, item_key)`` made today (Asia/Ho_Chi_Minh) are counted from ``run_spawns``;
at the limit the hand is refused with the fixed code :data:`RERUN_LIMIT` (a
``SpawnRefused`` — the step fails terminally and the run page / #2352 shows the reason). No
Jira comment is written.

* limit = the step's ``rerun_limit_per_day`` (an integer ≥ 1), else :data:`DEFAULT_LIMIT`
  for a fingerprint version; a moment / no version is never capped (W2 steps unchanged);
* automatic = the hand's parent run was not started by a person
  (``run_owner.is_person_initiator``): a run started from chat or the re-run button is
  neither capped nor counted;
* metric ``agentos_handoff_rerun_total{reason}`` (``factory_metrics``): ``content_changed``
  / ``reopen`` for a re-hand that was made, ``limit`` for one refused.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

#: Spec R-5 (B 2026-11-20): at most 10 automatic re-runs per ticket / use case / day.
DEFAULT_LIMIT = 10
#: ``SpawnRefused.code`` (= the ApplicationError type) of a refused hand.
RERUN_LIMIT = "rerun_limit"
LIMIT_PARAM = "rerun_limit_per_day"
#: The business day the cap counts in.
BUSINESS_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

_COUNT_SQL = (
    "SELECT COUNT(*) AS n FROM run_spawns s JOIN runs p ON p.run_id = s.parent_run_id "
    "WHERE s.tenant_id = %s AND s.origin = %s AND s.workflow_id = %s AND s.item_key = %s "
    "AND s.claimed_at >= %s AND COALESCE(p.initiator, '') = ANY(%s)")


def limit_of(payload: dict[str, Any], item_version: str) -> int | None:
    """The cap for this hand, or ``None`` when it is not capped (module docstring)."""
    from ..triggers.targets import SpawnRefused
    from .handoff_version import is_fingerprint

    if not is_fingerprint(item_version):
        return None
    raw = payload.get(LIMIT_PARAM)
    if raw is None:
        return DEFAULT_LIMIT
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise SpawnRefused(f"{LIMIT_PARAM} của bước chuyển giao phải là số nguyên ≥ 1",
                           code="HandoffInputInvalid")
    return raw


def day_start(now: datetime | None = None) -> datetime:
    """Midnight (Asia/Ho_Chi_Minh) of the day ``now`` falls in, timezone-aware."""
    local = (now or datetime.now(BUSINESS_TZ)).astimezone(BUSINESS_TZ)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def hands_today(store: Any, *, tenant_id: str, target_id: str, item_key: str,
                now: datetime | None = None) -> int:
    """Automatic hands of ``item_key`` to ``target_id`` claimed since today's midnight."""
    from ..run_owner import NON_PERSON_INITIATORS
    from .handoff import ORIGIN

    with store._conn() as conn:
        row = store._fetchone(conn, _COUNT_SQL,
                              (tenant_id, ORIGIN, target_id, item_key, day_start(now),
                               sorted(NON_PERSON_INITIATORS)))
    return int((row or {}).get("n") or 0)


def check(store: Any, payload: dict[str, Any], *, parent: dict[str, Any], tenant_id: str,
          target_id: str, item_key: str, item_version: str) -> None:
    """Refuse (``SpawnRefused`` code :data:`RERUN_LIMIT`) a hand that would exceed the cap."""
    from ..factory_metrics import record_handoff_rerun
    from ..run_owner import is_person_initiator
    from ..triggers.targets import SpawnRefused

    limit = limit_of(payload, item_version)
    if limit is None or not item_key or is_person_initiator(parent):
        return
    count = hands_today(store, tenant_id=tenant_id, target_id=target_id, item_key=item_key)
    if count >= limit:
        record_handoff_rerun("limit")
        raise SpawnRefused(f"Ticket đã tự kiểm tra lại {count} lần hôm nay — cần AMS xử lý tay",
                           code=RERUN_LIMIT)


def rerun_reason(item_version: str, previous: dict[str, Any] | None) -> str | None:
    """Why a hand that was just made re-runs a fingerprinted item (``None``: not a re-run of
    one): a fingerprint carrying a Re-Open moment (``sha256:…@<updated>``, the
    ``requester_version`` op's Re-Open branch, AD-11) ⇒ ``reopen``; another fingerprint ⇒
    ``content_changed``; a moment after a fingerprint ⇒ ``reopen`` (pre-AD-11 shape)."""
    from .handoff_version import is_fingerprint, split_fingerprint

    if previous is None:
        return None
    if is_fingerprint(item_version):
        return "reopen" if split_fingerprint(item_version)[1] else "content_changed"
    if item_version and is_fingerprint(str(previous.get("item_version") or "")):
        return "reopen"
    return None


__all__ = ["BUSINESS_TZ", "DEFAULT_LIMIT", "LIMIT_PARAM", "RERUN_LIMIT", "check", "day_start",
           "hands_today", "limit_of", "rerun_reason"]
