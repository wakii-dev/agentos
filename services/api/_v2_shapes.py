"""Portal v2 BFF — outcome-first reshape helpers (pure, side-effect free).

Tầng D of ``docs/specs/portal_v2/`` (spec ``portal-v2-bff-facade``). These are the
COMPOSE-ONLY projections the ``/v2/*`` facade returns: they take an engine payload
(already produced + tenant-scoped by the engine handler) and reshape it outcome-first,
hiding runtime jargon (op-chain / DAG / persona / skill_spec) from the Tier-0/1
surfaces. They NEVER compute business numbers, parse artifacts, or hit the DB — that
would violate the BFF compose-only invariant (spec CR-2). Trust metrics
(reconciliation / provenance / coverage) are intentionally ABSENT here; they arrive via
the deferred engine spec (ER-2) and are wrapped in the D-wrap phase, not composed.

Kept as pure functions so they are unit-testable and shared across the route modules
(DRY) instead of being inlined per endpoint.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from services.runtime.specs.run_form import run_form_layout


# ── Workflows ────────────────────────────────────────────────────────────────

def run_brief(r: dict) -> dict:
    """One run row → the compact "last run / history item" projection.

    ``r`` is a ``store.list_runs`` / ``get_run`` row (columns: run_id, workflow_id,
    status, started_at, finished_at, initiator, workflow_name). No jargon to hide here
    — this is already an outcome-level record."""
    return {
        "run_id": r.get("run_id") or r.get("id"),
        "workflow_id": r.get("workflow_id"),
        "workflow_name": r.get("workflow_name"),
        "status": r.get("status"),
        "started_at": r.get("started_at"),
        "finished_at": r.get("finished_at"),
        # A1 (HANDOFF-E §A): fields already present in the engine list_runs row that the
        # v1 History tab renders — surfaced here so UI-V2 reaches parity. Absent field →
        # None (engine row is the authority; BFF never computes these).
        "initiator": r.get("initiator"),
        "duration_ms": r.get("duration_ms"),
        "workflow_created_by": r.get("workflow_created_by"),
        "created_at": r.get("created_at"),
    }


def session_start(resp: dict) -> dict:
    """Return a v2-relative browser WS path; never forward the engine's localhost host."""
    out = dict(resp or {})
    sid = out.get("session_id")
    url = out.get("browser_ws_url")
    if isinstance(url, str) and sid:
        parsed = urlsplit(url)
        if parsed.path.endswith(f"/sessions/{sid}/browser"):
            path = f"/v2/sessions/{sid}/browser"
            out["browser_ws_url"] = f"{path}?{parsed.query}" if parsed.query else path
    return out


def workflow_list_item(w: dict, last_run: dict | None) -> dict:
    """One ``GET /workflows`` item → outcome-first list card.

    Drops runtime jargon (version, owner_role, based_on, created_by, definition) the
    Tier-0/1 "Chạy quy trình" list never shows; keeps only what the card renders."""
    return {
        "id": w.get("id"),
        "name": w.get("name"),
        "description": w.get("description") or "",
        "domain": w.get("domain") or "",
        "status": w.get("status"),
        "scheduled": bool(w.get("is_scheduled")),
        "step_count": w.get("step_count"),
        "input_count": w.get("input_count"),
        "updated_at": w.get("updated_at"),
        "last_run": last_run,
    }


def _definition_of(w: dict) -> dict:
    """Defensive extraction of the parsed workflow definition from a ``get_workflow``
    payload — ``store._row`` decodes ``definition_json`` into ``definition`` but be
    robust to either key / a missing row (never raise on reshape)."""
    d = w.get("definition")
    if isinstance(d, dict):
        return d
    raw = w.get("definition_json")
    if isinstance(raw, dict):
        return raw
    return {}


def _step_brief(step: dict) -> dict:
    """One definition step → a human-readable "bước xử lý" line WITHOUT surfacing the
    op-chain / skill_spec internals. Picks the first present human label/description
    field defensively so an unknown step schema degrades to just the id."""
    if not isinstance(step, dict):
        return {"id": None}
    name = (
        step.get("name")
        or step.get("label")
        or step.get("title")
        or step.get("display_name")
    )
    if not name:
        cfg = step.get("config") if isinstance(step.get("config"), dict) else {}
        spec = cfg.get("skill_spec") if isinstance(cfg.get("skill_spec"), dict) else {}
        name = spec.get("display_name") or spec.get("name")
    return {
        "id": step.get("id") or step.get("step_id"),
        "name": name,
        "description": step.get("description") or step.get("task") or "",
    }


def workflow_detail(w: dict, schedule: dict | None, presentation: dict | None = None) -> dict:
    """``GET /workflows/{id}`` (+ ``/schedule``) → outcome-first detail.

    Surfaces the run-affordance fields the engine already computed (``inputs`` = the
    run form, ``required_sessions``, ``pending_recordings``), a lightweight step
    summary, and the schedule summary. Op-chain / DAG / skill_spec internals stay
    hidden. NOTE: per-report output columns and run-result trust metrics are NOT here
    — the former is not a stable definition field (would require parsing the op-chain,
    forbidden in the BFF) and the latter is the deferred ER-2 trust surface."""
    defn = _definition_of(w)
    steps = [
        _step_brief(s)
        for s in (defn.get("steps") or [])
        if isinstance(s, dict)
    ]
    # Run-form layout (R-9): only the keys ``run_form_layout`` knows; a malformed ``form``
    # raises (fail loud — the loader refuses it at install, so it cannot be stored by a pack).
    layout = run_form_layout(defn)
    detail = {
        "id": w.get("id"),
        "name": w.get("name"),
        "description": w.get("description") or "",
        "domain": w.get("domain") or "",
        "status": w.get("status"),
        "scheduled": bool(w.get("is_scheduled")),
        "schedule": _schedule_brief(schedule),
        "steps": steps,
        "presentation": presentation,
        # Run-form inputs the "Chạy ngay" action collects (engine-derived).
        "inputs": w.get("inputs") or [],
        "required_sessions": w.get("required_sessions") or [],
        "pending_recordings": w.get("pending_recordings") or [],
        "updated_at": w.get("updated_at"),
    }
    if layout is not None:  # absent = one column, the form unchanged
        detail["form"] = layout
    return detail


def _schedule_brief(schedule: dict | None) -> dict | None:
    """``GET /workflows/{id}/schedule`` → compact schedule summary or None.

    The engine returns ``{"schedule": {...}|None}``; callers pass the INNER value.
    Hides the Temporal schedule id + raw db ids."""
    if not isinstance(schedule, dict):
        return None
    return {
        "enabled": bool(schedule.get("enabled")),
        "mode": schedule.get("schedule_mode") or "auto",
        "cron_expression": schedule.get("cron_expression") or "",
        "timezone": schedule.get("timezone") or "Asia/Ho_Chi_Minh",
        "default_inputs": schedule.get("default_inputs") or {},
    }


# ── Runs ───────────────────────────────────────────────────────────────────

def run_detail(run: dict, source_files: list[dict], *, can_rerun: bool = False) -> dict:
    """``GET /runs/{id}`` (+ source-files) → the result FRAME + download links.

    Deliberately excludes reconciliation/provenance/coverage numbers — those are the
    ER-2 trust surface delivered by the deferred engine spec and wrapped in D-wrap.
    Artifacts + source files are surfaced as download references (no numbers parsed).
    ``can_rerun`` is decided by the caller (``_run_rerun_service.can_rerun``, spec
    run-rerun D-5) — the Portal shows the re-run buttons only on it.
    """
    artifacts = [
        _artifact_brief(a)
        for a in (run.get("artifacts") or [])
        if isinstance(a, dict)
    ]
    return {
        "run_id": run.get("run_id") or run.get("id"),
        "workflow_id": run.get("workflow_id"),
        "workflow_name": run.get("workflow_name"),
        "status": run.get("status"),
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at"),
        "error": run.get("error"),
        # AD-S5-4: ``rejected`` = a person said no at an approval (status succeeded)
        "outcome": run.get("outcome"),
        "outcome_detail": run.get("outcome_detail"),
        "steps": [_step_status(s) for s in (run.get("steps") or []) if isinstance(s, dict)],
        "artifacts": artifacts,
        "source_files": [
            {"name": f.get("name"), "size_bytes": f.get("size_bytes")}
            for f in (source_files or [])
            if isinstance(f, dict)
        ],
        "can_rerun": bool(can_rerun),
        # trust metrics intentionally absent (ER-2 / D-wrap).
    }


def _artifact_brief(a: dict) -> dict:
    """Artifact row → a download reference (id + name + type). The actual URL is
    fetched by the FE via the existing ``/artifacts/{id}/download-url`` endpoint."""
    return {
        "id": a.get("id"),
        "name": a.get("name"),
        "content_type": a.get("content_type"),
    }


def _step_status(s: dict) -> dict:
    """Run step → status line for the result frame (no outputs payload dumped)."""
    return {
        "id": s.get("step_id") or s.get("id"),
        "status": s.get("status"),
        "started_at": s.get("started_at"),
        "finished_at": s.get("finished_at"),
        "error": s.get("error"),
    }


# ── Sessions ─────────────────────────────────────────────────────────────────

# ``actor`` (who captured / owns the session) and ``key`` (the vault key — the SAME value
# already exposed as ``session_id``) let the card tell apart many unnamed sessions of one
# portal and recognise a machine credential (``api_cred:`` / ``social_token:``) instead of
# showing N identical "api" cards (#1709). Neither adds information the caller cannot
# already see on the engine ``GET /sessions`` row it is entitled to.
_SESSION_PUBLIC_KEYS = (
    "name", "actor", "key", "status", "source_system", "entity", "target_url",
    "expires_at", "ttl_remaining", "expires_in_days", "expiry_unknown",
    "created_at", "revoked", "bound_skills", "bound_workflows",
    "bound_workflow_count",
)


def session_item(s: dict) -> dict:
    """One session row (``list_sessions`` / ``get_session``) → the "Phiên đăng nhập
    portal" projection. Keeps only the user-facing fields (name, owner, portal, liveness,
    bindings); drops internal provenance (``name_source``, …). ``key`` is kept because it
    is the session's identity (== ``session_id``), not extra provenance."""
    key = s.get("key") or s.get("session_id")
    out: dict[str, Any] = {"session_id": key}
    for k in _SESSION_PUBLIC_KEYS:
        if k in s:
            out[k] = s[k]
    return out


# ── Recording "Dạy Portal" (§(f)): keep the v2 UI on /v2 paths only ──────────
# The engine recording handlers embed self-referential URLs that point at the
# engine's own paths (poll_url, downloads[].download_url). The v2 UI must
# never see the engine path shape (spec R-4 invariant "UI chỉ gọi /v2"), so we
# rewrite ONLY those URL fields' path prefix. This is a pure string reshape
# (compose-time) — no business logic, no recomputation; the query string
# (?invocation_id=, ?key=) is preserved byte-for-byte. All v2 recording
# endpoints are registered under ``/v2/setup/skills/*`` (``routes_v2_setup`` and
# ``routes_v2_recording``, router prefix ``/v2/setup``), so the mapping is a
# single prefix swap: ``/skills/`` → ``/v2/setup/skills/``.
#
# A recording belongs to a SKILL (D-4b, table ``skill_recordings``), so both
# halves of the swap say "skills". The v2 name must match the registered route
# or the FE receives a ws_url/poll_url that 404s — it takes these URLs from the
# response and only validates the ``/v2/`` prefix.

_ENGINE_SKILLS_PREFIX = "/skills/"
_V2_SKILLS_PREFIX = "/v2/setup/skills/"


def _to_v2_skills_path(url: Any) -> Any:
    """Swap a self-referential engine ``/skills/...`` URL to its ``/v2/setup``
    facade path. Leaves non-str / non-matching values untouched (idempotent)."""
    if isinstance(url, str) and url.startswith(_ENGINE_SKILLS_PREFIX):
        return _V2_SKILLS_PREFIX + url[len(_ENGINE_SKILLS_PREFIX):]
    return url


def recording_stream_ticket(ticket_resp: dict, skill_id: str, recording_id: str) -> dict:
    """``POST stream-ticket`` engine resp ``{ticket, expires_in}`` → add the ``ws_url``
    the v2 UI connects to (a /v2 path; the FE appends ``?ticket=``)."""
    out = dict(ticket_resp or {})
    out["ws_url"] = (
        f"{_V2_SKILLS_PREFIX}{skill_id}/recordings/{recording_id}/stream"
    )
    return out


def recording_test_run_start(resp: dict) -> dict:
    """``POST test-run`` engine resp → rewrite ``poll_url`` to the /v2 facade path."""
    out = dict(resp or {})
    if "poll_url" in out:
        out["poll_url"] = _to_v2_skills_path(out["poll_url"])
    return out


def recording_test_run_status(resp: dict) -> dict:
    """``GET test-run/status`` engine resp → rewrite each ``downloads[].download_url``
    (engine → /v2). Returns a shallow copy with a rewritten ``downloads`` list; all other
    fields (status/error/screenshots/columns/…) pass through untouched."""
    out = dict(resp or {})
    downloads = out.get("downloads")
    if isinstance(downloads, list):
        out["downloads"] = [
            ({**d, "download_url": _to_v2_skills_path(d["download_url"])}
             if isinstance(d, dict) and "download_url" in d else d)
            for d in downloads
        ]
    return out


def recording_detail(resp: dict) -> dict:
    """``GET recordings/{rid}`` engine row → rewrite the embedded last
    ``test_result.downloads[].download_url`` (engine → /v2). The saved recording row
    carries the LAST test-run result, whose downloads embed the engine's own ``/skills/``
    retrieval URL (persisted by ``routes_recording_library._attach_download_urls``);
    a plain passthrough would leak the engine path to the v2 UI (spec R-4). Reuses
    ``recording_test_run_status`` (DRY) on the nested result; all other row fields
    (recorded_steps / status / version / …) pass through untouched."""
    out = dict(resp or {})
    tr = out.get("test_result")
    if isinstance(tr, dict):
        out["test_result"] = recording_test_run_status(tr)
    return out


def recording_start(resp: dict) -> dict:
    """``POST recordings/start`` engine resp → rewrite the ``ws_url`` (the live-view
    stream URL the FE connects to) from the engine's ``/skills/`` path to its ``/v2``
    facade path, so the v2 UI never learns it (spec R-4). §(f) live-view boundary."""
    out = dict(resp or {})
    if "ws_url" in out:
        out["ws_url"] = _to_v2_skills_path(out["ws_url"])
    return out
