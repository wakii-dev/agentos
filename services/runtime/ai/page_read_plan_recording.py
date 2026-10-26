"""The platform-made page-reader recording (spec cowork-sheet-row-enrich OQ-14 A, H1/H2/H3).

Harness mapping (rules §0): **Tool** — a recording is the machine capability a device
step replays (``devices/replay_payload.replay_web_material`` loads its steps from
``skill_recordings``); for a site the platform already knows how to read (a page-reader
profile, H3) the recording is two steps the platform writes itself — open the row's link,
capture the page — so the person never has to teach it:

    [{seq: 0, action: "navigate", url: "${url}"}, {seq: 1, action: "capture_page",
      filename: "page.html"}]

* ``effect = 'read'`` (H2: no input/select, no submit, a ``capture_page``) — the replay
  never pauses for a write confirmation; ``target_url`` = the reader's origin (the job's
  origin, H9 — a row link on another site is ``origin_mismatch``, a failed row).
* ``dynamic_param_config`` = ONE ``iterate`` parameter ``url`` bound to the navigate
  (``recording_params.validate_schema``, the one validator) — the input-fed map hands each
  row's link to it (``workflow_param_sets_store.input_rows``).
* Owned by a per-person ``fetch`` skill (``skills`` row, ``visibility = personal``): the
  ``skill_recordings`` owner rule needs a skill or a teach session, and the recording
  outlives any one teach session. Idempotent per tenant × person × profile × origin: the
  skill id is a digest of those four, the first live recording of it is reused.

No store function creates a recording (the writers — ``routes_device_recordings``,
``recording_lifecycle.save_step_list`` — insert inline); the INSERT below has their column
set and is parameterised (rules §6.5).
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any
from uuid import uuid4

logger = logging.getLogger("agentos.runtime.ai.page_read_plan_recording")

#: The iterate parameter the input-fed map fills with each row's link (H4 ``values.url``).
URL_PARAM = "url"
#: File name the captured page is downloaded as (H1 default; H4 dispatches on ``.html``).
PAGE_FILENAME = "page.html"
#: The two steps of every reader recording.
READER_STEPS: tuple[dict[str, Any], ...] = (
    {"seq": 0, "action": "navigate", "url": "${" + URL_PARAM + "}"},
    {"seq": 1, "action": "capture_page", "filename": PAGE_FILENAME},
)
_URL_PARAM_SCHEMA: dict[str, Any] = {
    "key": URL_PARAM, "label": "Link", "type": "text", "format": None, "enum_values": None,
    "required": True, "mode": "iterate", "default": None, "min": None, "max": None,
    "bind": {"step_seq": 0, "field": "url"}, "check": None}


def reader_skill_id(*, tenant_id: str, user_sub: str, profile_id: str, origin: str) -> str:
    """The per-person reader skill id (stable digest — ``skills.id`` is a global key)."""
    blob = "\x1f".join((tenant_id, user_sub, profile_id, origin)).encode("utf-8")
    return "skl_pr_" + hashlib.sha256(blob).hexdigest()[:16]


def param_schema() -> dict[str, Any]:
    """The recording's typed parameters, through the one validator (fail-loud)."""
    from ..recording_params import validate_schema

    return validate_schema({"schema_version": 2, "params": [dict(_URL_PARAM_SCHEMA)],
                            "expectations": None}, steps=[dict(s) for s in READER_STEPS])


def provision(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
              profile: dict[str, Any], origin: str) -> str:
    """The id of the person's reader recording for ``profile`` on ``origin`` — created on
    first use (skill + recording, ``effect = 'read'``), reused afterwards."""
    profile_id = str(profile["id"])
    skill_id = reader_skill_id(tenant_id=tenant_id, user_sub=user_sub,
                               profile_id=profile_id, origin=origin)
    row = store._fetchone(  # noqa: SLF001 — runtime store boundary
        connection,
        "SELECT id FROM skill_recordings WHERE tenant_id = ? AND skill_id = ? "
        "AND status NOT IN ('archived', 'needs_rerecord') ORDER BY version DESC LIMIT 1",
        (tenant_id, skill_id))
    if row is not None:
        return str(dict(row)["id"])
    label = str(profile.get("label") or profile_id)[:120]
    _ensure_skill(store, connection, skill_id=skill_id, tenant_id=tenant_id,
                  user_sub=user_sub, name=f"Đọc trang — {label}")
    recording_id = f"rec_{uuid4().hex[:12]}"
    store._exec(  # noqa: SLF001
        connection,
        "INSERT INTO skill_recordings (id, skill_id, tenant_id, name, version, "
        "current_version, recorded_steps, recorded_by, created_by, status, target_url, "
        "dynamic_param_config, effect) VALUES (?,?,?,?,1,1,?,?,?,'active',?,?,'read')",
        (recording_id, skill_id, tenant_id, f"Đọc trang — {label}"[:200],
         store._json([dict(s) for s in READER_STEPS]), user_sub, user_sub, origin,
         store._json(param_schema())))
    logger.info("page reader recording %s provisioned (profile=%s origin=%s)",
                recording_id, profile_id, origin)
    return recording_id


def _ensure_skill(store: Any, connection: Any, *, skill_id: str, tenant_id: str,
                  user_sub: str, name: str) -> None:
    """The personal ``fetch`` skill the recording hangs off; an id of ANOTHER tenant is
    refused (``skills.id`` is global — same guard as ``_recording_shared.ensure_skill_row``)."""
    store._exec(  # noqa: SLF001
        connection,
        "INSERT INTO skills (id, tenant_id, skill_type, name, owner_sub) "
        "VALUES (?, ?, 'fetch', ?, ?) ON CONFLICT (id) DO NOTHING",
        (skill_id, tenant_id, name[:200], user_sub))
    row = store._fetchone(connection, "SELECT tenant_id FROM skills WHERE id = ?", (skill_id,))
    if (dict(row).get("tenant_id") if row else None) != tenant_id:
        raise ValueError(f"reader skill {skill_id!r} belongs to another tenant")


__all__ = ["PAGE_FILENAME", "READER_STEPS", "URL_PARAM", "param_schema", "provision",
           "reader_skill_id"]
