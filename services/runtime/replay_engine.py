"""Replay engine — executes recorded browser steps against a live page.

Stage 2 deliverable D2 — Worker Browser Recording (Phase A).

Selector strategy priority (tried in order):
    data-testid → aria-label → role-name → text → css

If all strategies fail for a step, SelectorNotFound is raised with an
optional screenshot_url attribute for debugging.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .observability import get_meter, span
from .replay_settle import settle_after_state_change

# TD-0035: selector-resolution / reveal / date / diagnose helpers were extracted
# VERBATIM into the ``services.runtime.replay`` package. They are re-exported here so
# every existing ``from services.runtime.replay_engine import ...`` (callers + tests)
# keeps working UNCHANGED, and ``replay()`` below calls them exactly as before.
from .replay.dates import (
    _DATE_PARSE_FORMATS, _DATE_RENDER_FORMATS, _date_candidates, _parse_date_flexible,
    _set_date_value)
from .replay.diagnose import _diagnose_download_failure, _diagnose_hidden_target
from .replay.resolve import (
    _MAX_RECOVERED_MATCHES,
    _SPECIFIC_TOKEN_RE,
    _build_locator,
    _pick_actionable,
    _resolve_locator,
    _resolve_present,
    _selector_still_specific,
)
from .replay.reveal import (
    _reveal_collapsed_ancestors, _reveal_lazy_menu_popups, _reveal_menu_ancestors)
from .replay.screenshot import SCREENSHOT_ACTION, take_screenshot

logger = logging.getLogger(__name__)

# Public surface (incl. TD-0035 re-exports): keeps every historical import path
# working and marks the re-exported names as intentional (not unused).
__all__ = [
    "replay",
    "ReplayResult",
    "SelectorNotFound",
    "settle_after_state_change",
    "_substitute",
    "_step_label",
    "_capture_failure_screenshot",
    "_process_download",
    "_MAX_RECOVERED_MATCHES",
    "_SPECIFIC_TOKEN_RE",
    "_selector_still_specific",
    "_build_locator",
    "_pick_actionable",
    "_resolve_locator",
    "_resolve_present",
    "_reveal_menu_ancestors",
    "_reveal_lazy_menu_popups",
    "_reveal_collapsed_ancestors",
    "_DATE_PARSE_FORMATS",
    "_DATE_RENDER_FORMATS",
    "_parse_date_flexible",
    "_date_candidates",
    "_set_date_value",
    "_diagnose_hidden_target",
    "_diagnose_download_failure",
]


# --- Metrics (no-op safe) ---
_meter = get_meter("ho-agentos.replay")
_replay_total = None
_replay_step_duration = None
if _meter:
    _replay_total = _meter.create_counter(
        "replay_total", unit="1", description="Total replay executions"
    )
    _replay_step_duration = _meter.create_histogram(
        "replay_duration_seconds", unit="s", description="Per-step replay duration"
    )


@dataclass
class ReplayResult:
    status: str  # 'success' | 'failed' (persisted as succeeded/failed — TD-0383)
    steps_completed: int = 0
    total_steps: int = 0
    downloads: list[dict] = field(default_factory=list)
    screenshots: list[dict] = field(default_factory=list)
    error: str | None = None
    failed_step_seq: int | None = None
    duration_ms: int = 0


class SelectorNotFound(Exception):
    """Raised when no selector resolves to an actionable element during replay.

    ``reason`` (optional) carries a specific, human-readable cause when the recorded
    element WAS found in the DOM but never became visible/actionable (present-but-hidden)
    — a distinct, more diagnosable failure than a genuine "selector not found". When
    ``reason`` is set it becomes the exception message (callers surface ``str(exc)``),
    so the user sees WHY (page not ready / results empty / element conditionally hidden)
    instead of a misleading Playwright "Element is not visible" on an inner ``<span>``."""

    def __init__(self, step_seq: int, screenshot_url: str | None = None,
                 reason: str | None = None):
        self.step_seq = step_seq
        self.screenshot_url = screenshot_url
        self.reason = reason
        super().__init__(reason or f"Selector not found at step {step_seq}")


async def _capture_failure_screenshot(page, minio_writer, seq: int) -> "str | None":
    """Best-effort: screenshot the current page on a step failure and upload it,
    returning the MinIO key (or ``None``).

    Called on EVERY step failure — not just SelectorNotFound — so an actionability
    failure (click 'not visible', an uncommitted date, a covered element) also
    leaves a visual, which is what made the ``report_frt`` export failure so hard
    to diagnose blind. Never raises: a diagnostics aid must not mask the real
    failure it is documenting."""
    if not minio_writer or page is None:
        return None
    try:
        png = await page.screenshot()
        return minio_writer.upload(
            name=f"fail_step_{seq}.png", body=png, content_type="image/png"
        )
    except Exception:  # noqa: BLE001 — screenshot is best-effort, never fatal
        logger.debug("failure screenshot capture failed at step %s", seq, exc_info=True)
        return None


def _substitute(text: str | None, dynamic_params: dict[str, str]) -> str | None:
    """Replace {{runtime.X}} placeholders. Raise on {{credentials.X}}."""
    if not text:
        return text
    # Check for credentials placeholders (Phase B/C)
    if "{{credentials." in text:
        raise ValueError(
            "credentials.* substitution is not supported in Phase A. "
            "Supply credentials via session cookies or dynamic_params."
        )
    # Replace runtime placeholders
    def _repl(m):
        key = m.group(1)
        if key not in dynamic_params:
            raise ValueError(f"Missing dynamic_param: {key}")
        return dynamic_params[key]
    return re.sub(r"\{\{runtime\.([^}]+)\}\}", _repl, text)


def _step_label(step: dict) -> str:
    """Best human-readable label for a step, for actionable failure messages.

    Prefers the semantic selectors (aria-label / visible text / role name) the user
    recognises; falls back to the recorded description or the raw selector value."""
    sels = step.get("selectors") or []
    for s in sels:
        strat, val = s.get("strategy"), (s.get("value") or "").strip()
        if not val:
            continue
        if strat in ("aria-label", "text"):
            return val[:60]
        if strat == "role-name":
            return (val.split("=", 1)[1] if "=" in val else val)[:60]
    for s in sels:
        if (s.get("value") or "").strip():
            return s["value"].strip()[:60]
    return (step.get("description_user") or step.get("description_auto")
            or f"bước {step.get('seq')}")


async def _process_download(download, minio_writer, seq: int) -> dict:
    """Persist a Playwright download to MinIO and return a result entry.

    Uses ``download.save_as()`` (which STREAMS the file from the browser to a local
    path) rather than ``download.path()`` + local ``read_bytes``. ``path()`` assumes
    the file is on the LOCAL filesystem — true for an in-process browser, but FALSE
    when the browser runs on the pool via ``chromium.connect()`` (the file lives on
    the pool pod). ``save_as()`` works for both modes; without it a pooled replay
    "downloaded no file" (spec browser-record-multiuser-isolation, found via usecase6).
    """
    filename = download.suggested_filename or f"download_{seq}"
    dl_key = None
    size = 0
    if minio_writer:
        import os
        import tempfile
        from pathlib import Path as _P
        tmp = _P(tempfile.gettempdir()) / f"agentos_dl_{seq}_{os.getpid()}_{filename}"
        try:
            await download.save_as(str(tmp))   # streams from in-process OR pooled browser
            body = tmp.read_bytes()
            size = len(body)
            dl_key = minio_writer.upload(
                name=filename, body=body, content_type="application/octet-stream"
            )
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    return {"filename": filename, "minio_key": dl_key, "size_bytes": size}


async def replay(
    page,
    recorded_steps: list[dict],
    *,
    session_cookies: list[dict] | None = None,
    dynamic_params: dict[str, str] | None = None,
    session_phase_end: int = 0,
    minio_writer=None,
    invocation_id: str | None = None,
    store=None,
    worker_id: str | None = None,
    recording_id: str | None = None,
    tenant_id: str | None = None,
    session_key: str | None = None,
    progress: dict | None = None,
    download_timeout_s: int | None = None,
) -> ReplayResult:
    """Execute recorded steps against a Playwright page.

    ``progress`` (optional): a shared mutable dict the caller also hands to the
    heartbeat loop. This function mutates it in-memory as it advances —
    ``current_step_seq`` (the seq about to run) and ``steps_completed`` (count
    done) — and the heartbeat tick stamps those into test_result so the UI can
    show live per-step progress. No DB access here: replay stays decoupled from
    the store; the heartbeat loop is the single writer.

    ``session_key`` (optional, MR !394 package 2B): the login session this replay runs
    as. Used only to KEY the typed session verdict when the portal bounces the replay to
    a login page, so the worker's audit row carries the same ``session_key`` +
    ``status``/``reason``/``evidence_kind`` the probe route and run gate emit. Absent →
    the worker id is used as the correlation key (the verdict itself is unchanged)."""
    dynamic_params = dynamic_params or {}
    t0 = time.time()
    # The ``__login_phase_end`` step is a phase-boundary ANNOTATION inserted by
    # smart_detection, not an executable action — it has no selectors, so the
    # generic action handler would resolve nothing and raise SelectorNotFound.
    # The StepEditor save path strips it (and maps its index to session_phase_end),
    # but a recording that was only stopped/re-detected still carries it in
    # recorded_steps; if session_phase_end lands at-or-before the marker's seq
    # (e.g. the manual session_phase_end stamp, or a re-``detect`` after an edit),
    # it would otherwise be replayed and fail. Drop it here so replay is robust to
    # the boundary regardless of how session_phase_end relates to the marker.
    steps_to_run = [
        s for s in recorded_steps
        if s.get("seq", 0) >= session_phase_end and s.get("action") != "__login_phase_end"
    ]
    result = ReplayResult(status="success", total_steps=len(steps_to_run))

    # Multi-tab: track pages by index
    pages: dict[int, object] = {0: page}
    context = page.context

    # Listen for new pages at context level
    new_page_queue: list = []

    def _on_new_page(p):
        new_page_queue.append(p)

    context.on("page", _on_new_page)

    # Downloads fired by clicks — queued so a download step that captured no
    # explicit trigger element (older recordings) can still wait for the file.
    # NOTE: page.on("download") fires for EVERY download, including those a
    # selector-path step consumes via expect_download. We track the ids of
    # downloads already consumed so a later selector-less step never pops a
    # file that another step already handled (avoids cross-step double-consume).
    download_queue: list = []
    consumed_download_ids: set[int] = set()

    def _on_download(d):
        download_queue.append(d)

    page.on("download", _on_download)

    def _next_queued_download():
        """Pop the oldest queued download not yet consumed elsewhere."""
        while download_queue:
            d = download_queue.pop(0)
            if id(d) not in consumed_download_ids:
                consumed_download_ids.add(id(d))
                return d
        return None

    # Create worker_invocations row at start. Phase-2a: stamp tenant_id directly —
    # this replay invocation has no run_id, so the run-via backfill can never
    # resolve it; without a direct stamp the row would stay untagged forever. (Both
    # live callers omit ``store=`` today, so this path is dormant.)
    if store and invocation_id and worker_id:
        try:
            store.execute(
                "INSERT INTO worker_invocations (invocation_id, worker_id, status, display_name_at_decision, started_at, tenant_id) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                # tenant_id is NOT NULL DEFAULT '' — '' (untagged), never explicit NULL.
                (invocation_id, worker_id, "running", "replay",
                 datetime.now(timezone.utc), tenant_id or ""),
            )
        except Exception:
            logger.debug("worker_invocations INSERT skipped (table may not exist)")

    # Apply cookies
    if session_cookies:
        await context.add_cookies(session_cookies)

    # Timeout floors for slow legacy portals (env-tunable; see Settings). A
    # per-step timeout_seconds overrides UP, never below the floor — so a report
    # export that takes 20-40 min doesn't die at the recorded 30 s default.
    try:
        from services.api.config import settings as _cfg
        _step_floor = int(_cfg.replay_step_timeout_s)
        _nav_floor = int(_cfg.replay_nav_timeout_s)
        _dl_floor = int(_cfg.replay_download_timeout_s)
    except Exception:
        _step_floor, _nav_floor, _dl_floor = 60, 180, 5400
    # A caller (recording Test Run) may cap the download wait far below the 90-min
    # production floor: a test-run is interactive, and an export gated by a live OTP
    # (recorded OTP is always stale on replay) NEVER produces a file — so waiting the
    # full floor just hangs the UI. Fail fast with an actionable error instead.
    if download_timeout_s and download_timeout_s > 0:
        _dl_floor = int(download_timeout_s)

    # When the SAME ambiguous selector is filled more than once (a from/to date
    # range whose two pickers share one class chain), each fill must target the
    # NEXT matching element, not overwrite the first. Track how many inputs have
    # used each selector; a click uses the index its upcoming input will use.
    input_occurrence: dict[str, int] = {}
    # Format that last committed a date field — reused first on the next date field so
    # a linked RANGE picker's second segment never re-types a format that resets it.
    date_fmt_hint: "str | None" = None

    for step in steps_to_run:
        seq = step.get("seq", 0)
        action = step.get("action", "")
        if progress is not None:
            # Mark the step about to execute — the heartbeat tick stamps this into
            # test_result so the UI highlights the running step (matched by seq, so
            # session_phase_end skipping earlier steps doesn't shift the highlight).
            progress["current_step_seq"] = seq
        _recorded_to = int(step.get("timeout_seconds") or 0)
        timeout_s = max(_recorded_to, _step_floor)
        timeout_ms = timeout_s * 1000
        # Navigation and download/export get their own (longer) floors.
        nav_ms = max(timeout_ms, _nav_floor * 1000)
        dl_s = max(timeout_s, _dl_floor)
        dl_ms = dl_s * 1000
        page_index = step.get("page_index", 0)
        step_t0 = time.time()
        strategy_used = ""

        # Resolve target page for this step
        current_page = pages.get(page_index, page)

        with span(f"replay.step.{action}", **{"step.seq": seq, "step.action": action}):
            try:
                # Substitute placeholders
                value = _substitute(step.get("value"), dynamic_params)
                url = _substitute(step.get("url"), dynamic_params)

                # Positional disambiguation for a selector reused across inputs:
                # `occ` is the index of the matching element this step targets. A
                # click adopts the index its upcoming input will use; an input then
                # consumes that index and advances the counter. Only inputs advance,
                # so a click-only flow is unchanged (occ stays 0 = original "first").
                # Key on the FULL selector set (not just the primary css): two steps
                # must share ALL candidate selectors to be treated as the same field
                # sequence, so two distinct fields that merely share a class don't get
                # mis-targeted into each other (e.g. a data field vs a login field).
                _sel_key = "|".join(s.get("value", "") for s in (step.get("selectors") or []) if s.get("value"))
                occ = input_occurrence.get(_sel_key, 0) if _sel_key else 0
                if action == "input" and _sel_key:
                    input_occurrence[_sel_key] = occ + 1

                if action == "navigate":
                    await current_page.goto(url or "", wait_until="domcontentloaded", timeout=nav_ms)
                    # Bug 2.2 (layer 3): if we navigated to an APP url but the portal
                    # bounced us to a LOGIN page, the session is dead — stop NOW with a
                    # classified SESSION_EXPIRED instead of failing later at a missing
                    # post-login selector (the raw-401 symptom the user saw).
                    #
                    # MR !394 package 2B: the classification itself now comes from the ONE
                    # typed producer layer (``session_probe.replay_bounce_outcome``), so the
                    # worker reports the SAME closed enums the probe route and the run gate
                    # report (``dead`` / ``AUTH_REQUIRED`` / ``auth_url``) instead of a
                    # hand-rolled rule. Still precise: it fires only when the TARGET was
                    # not itself a login/auth url, using the one generic auth-url
                    # definition (no per-portal list).
                    from .session_probe import replay_bounce_outcome
                    _bounce = replay_bounce_outcome(
                        session_key or worker_id or "unknown",
                        target_url=url, landed_url=current_page.url,
                    )
                    if _bounce is not None:
                        result.status = "failed"
                        result.error = ("SESSION_EXPIRED: phiên đăng nhập đã hết hạn — "
                                        "hãy đăng nhập lại cổng rồi chạy lại.")
                        result.failed_step_seq = seq
                        result.duration_ms = int((time.time() - t0) * 1000)
                        if store and recording_id:
                            try:
                                store.audit(
                                    event_type="recording.failure.session_expired",
                                    payload={"worker_id": worker_id, "recording_id": recording_id,
                                             "step_seq": seq, "landed": current_page.url[:200],
                                             "session_key": _bounce.session_key,
                                             "probe_status": _bounce.status.value,
                                             "probe_reason": _bounce.reason.value,
                                             "evidence_kind": _bounce.evidence_kind.value},
                                )
                            except Exception:  # noqa: BLE001 - audit best-effort
                                logger.debug("audit session_expired failed")
                        break
                elif action == "new_page":
                    # Wait for new page from context event
                    deadline = time.time() + timeout_s
                    while not new_page_queue and time.time() < deadline:
                        await asyncio.sleep(0.1)
                    if new_page_queue:
                        new_p = new_page_queue.pop(0)
                        await new_p.wait_for_load_state("domcontentloaded")
                        new_p.on("download", _on_download)
                        pages[page_index] = new_p
                    else:
                        raise Exception(f"Timeout waiting for new page at step {seq}")
                elif action == "close_page":
                    p = pages.pop(page_index, None)
                    if p and p != page:
                        await p.close()
                elif action == "wait_manual":
                    # Human-in-the-loop via human_inbox
                    try:
                        from .human_inbox import create_task, wait_for_task
                        task_timeout = step.get("timeout_seconds", 300)
                        task_id = await create_task(
                            task_type="manual_data_entry",
                            title=step.get("description_user") or step.get("description_auto") or "Manual step",
                            description=step.get("value") or "",
                            input_fields=step.get("input_fields", [{"name": "value", "label": "Value", "type": "text", "required": True}]),
                            timeout_seconds=task_timeout,
                            tenant_id=tenant_id or "",
                            worker_id=worker_id or "",
                            recording_id=recording_id,
                            step_seq=seq,
                            store=store,
                        )
                        response = await wait_for_task(task_id, timeout_seconds=task_timeout, store=store)
                        # Store response in dynamic_params for potential use in next steps
                        if isinstance(response, dict):
                            for k, v in response.items():
                                dynamic_params[f"task_{seq}_{k}"] = str(v)
                    except (ImportError, TimeoutError) as exc:
                        if isinstance(exc, TimeoutError):
                            result.status = "failed"
                            result.error = str(exc)
                            result.failed_step_seq = seq
                            result.duration_ms = int((time.time() - t0) * 1000)
                            break
                        # ImportError: graceful fallback — skip
                        pass
                elif action == "download":
                    # A download can be produced three ways. Try them in order so
                    # both clean recordings and ones whose trigger was a transient
                    # JS-created <a download> (gone by replay time) succeed.
                    # 1) Already fired by a preceding step?
                    download = _next_queued_download()
                    if download is None:
                        sels = step.get("selectors", [])
                        loc = None
                        if sels:
                            loc, _ = await _resolve_locator(
                                current_page, sels, timeout_ms, prefer_enabled=True, occurrence=occ)
                        # 2) Click the captured trigger inside expect_download.
                        #    Uses the long download floor — report exports on legacy
                        #    aspx portals can take 20-40 min to generate the file.
                        if loc is not None:
                            try:
                                async with current_page.expect_download(timeout=dl_ms) as dl_info:
                                    await loc.click(timeout=timeout_ms)
                                download = await dl_info.value
                                consumed_download_ids.add(id(download))
                            except Exception:
                                download = None
                        # 3) Wait for a file the click (or a prior step) fired —
                        # covers transient/removed trigger anchors.
                        if download is None:
                            deadline = time.time() + dl_s
                            download = _next_queued_download()
                            while download is None and time.time() < deadline:
                                await asyncio.sleep(0.1)
                                download = _next_queued_download()
                    if download is None:
                        raise Exception(
                            f"No download received at step {seq}"
                            + await _diagnose_download_failure(current_page)
                        )
                    result.downloads.append(await _process_download(download, minio_writer, seq))
                elif action == SCREENSHOT_ACTION:  # stored PNG ref (replay/screenshot.py)
                    result.screenshots.append(await take_screenshot(
                        current_page, step, minio_writer=minio_writer, timeout_ms=timeout_ms,
                        taken=result.screenshots))
                elif action == "hover":
                    # A reveal-hover the recorder captured (tags ['reveal']) to OPEN a
                    # hover-revealed submenu before the following click — the root-cause
                    # capture so replay re-opens it deterministically instead of guessing.
                    # NON-FATAL: if the trigger isn't found (page changed), the next
                    # click step's own generic ARIA reveal still recovers — a reveal-hover
                    # must NEVER fail the whole replay.
                    selectors = step.get("selectors", [])
                    loc, _hs = await _resolve_locator(current_page, selectors, timeout_ms, occurrence=occ)
                    if loc is None:
                        hidden = await _resolve_present(current_page, selectors)
                        if hidden is None and await _reveal_lazy_menu_popups(current_page, selectors, timeout_ms):
                            hidden = await _resolve_present(current_page, selectors)
                        if hidden is not None:
                            await _reveal_menu_ancestors(current_page, hidden, timeout_ms)
                            loc, _hs = await _resolve_locator(current_page, selectors, timeout_ms, occurrence=occ)
                            if loc is None:
                                loc = hidden
                    if loc is not None:
                        try:
                            await loc.hover(timeout=min(timeout_ms, 5000))
                        except Exception:
                            try:
                                await loc.evaluate(
                                    """el => ['pointerover','mouseover','mouseenter'].forEach(
                                        t => el.dispatchEvent(new MouseEvent(t, {bubbles: true, cancelable: true})))"""
                                )
                            except Exception:
                                pass
                        await current_page.wait_for_timeout(250)  # let the submenu render
                else:
                    selectors = step.get("selectors", [])
                    present_but_hidden = False  # the recorded target exists but is not visible
                    loc, strategy_used = await _resolve_locator(
                        current_page, selectors, timeout_ms,
                        prefer_enabled=action in ("click", "download"),
                        occurrence=occ,
                    )
                    # Hover-menu recovery: a submenu leaf (e.g. Telerik RadMenu
                    # a.rmLink) is display:none until its parent menu is hovered, so
                    # the visibility-gated resolution above misses it entirely.
                    # Grab a DOM handle ignoring visibility, hover its ancestor menu
                    # chain to expand it, then re-resolve actionably.
                    if loc is None and action == "click":
                        hidden = await _resolve_present(current_page, selectors)
                        if hidden is None:
                            # Leaf absent from the DOM entirely — a LAZY portal submenu
                            # (Ant Design horizontal menu / MUI render the items only on
                            # hover of the top-level trigger). Hover top-level triggers
                            # to render the popup, then re-grab the now-present leaf.
                            if await _reveal_lazy_menu_popups(current_page, selectors, timeout_ms):
                                hidden = await _resolve_present(current_page, selectors)
                        if hidden is not None:
                            present_but_hidden = True
                            # Reveal a collapsed container the recorder never captured a
                            # trigger for: HOVER hover-menus, then CLICK-open disclosures
                            # (accordion / tab / collapse / inline-menu / <details>). Both
                            # are generic W3C ARIA, no framework classes.
                            await _reveal_menu_ancestors(current_page, hidden, timeout_ms)
                            await _reveal_collapsed_ancestors(current_page, hidden, timeout_ms)
                            loc, strategy_used = await _resolve_locator(
                                current_page, selectors, timeout_ms, prefer_enabled=True, occurrence=occ,
                            )
                            if loc is None:
                                # The reveal may have made the recorded target visible even
                                # if the actionable re-resolve missed it (timing). Use the
                                # handle ONLY if it is now GENUINELY visible — NEVER blind-
                                # click a still-hidden node: that is what produced the
                                # misleading "Element is not visible" on an inner <span>
                                # (report_frt seq-16 export). A still-hidden target falls
                                # through to the fail-loud below with a specific reason.
                                try:
                                    if await hidden.is_visible():
                                        loc = hidden
                                except Exception:
                                    pass
                    if loc is None:
                        # Take screenshot on failure (shared helper: crash-safe)
                        screenshot_key = await _capture_failure_screenshot(current_page, minio_writer, seq)
                        # Distinguish "present but never became visible" from a genuine
                        # "selector not found" so the user gets an actionable reason (page
                        # not ready / results empty / conditionally hidden → re-teach)
                        # instead of a blind, misleading Playwright click error.
                        if present_but_hidden:
                            diag = await _diagnose_hidden_target(current_page)
                            reason = (
                                f"Bước {seq}: phần tử {_step_label(step)!r} CÓ trên trang nhưng "
                                f"không hiển thị/không bấm được sau khi thử cuộn + mở rộng vùng chứa "
                                f"(hover-menu, accordion/tab/collapse). Có thể trang chưa tải xong "
                                f"(vd chưa ra kết quả tìm kiếm) hoặc phần tử bị ẩn theo điều kiện — "
                                f"kiểm tra bước trước hoặc ghi lại (re-record).{diag}"
                            )
                            event_type = "recording.failure.not_visible"
                        else:
                            reason = None
                            event_type = "recording.failure.selector_not_found"
                        result.status = "failed"
                        result.error = reason or f"Selector not found at step {seq}"
                        result.failed_step_seq = seq
                        if screenshot_key:
                            result.screenshots.append({"step_seq": seq, "minio_key": screenshot_key})
                        result.duration_ms = int((time.time() - t0) * 1000)
                        # Failure recovery: emit audit_event + set recording status
                        if store and recording_id:
                            try:
                                store.audit(
                                    event_type=event_type,
                                    payload={"worker_id": worker_id, "recording_id": recording_id,
                                             "step_seq": seq, "screenshot_url": screenshot_key or "",
                                             "reason": reason or ""},
                                )
                                with store._conn() as c:
                                    store._exec(c, "UPDATE skill_recordings SET status='needs_rerecord' WHERE id=%s", (recording_id,))
                            except Exception:
                                logger.debug("Failed to emit audit_event for selector failure")
                        raise SelectorNotFound(seq, screenshot_url=screenshot_key, reason=reason)

                    if action == "click":
                        # Expand any collapsed container before clicking (no-op if the
                        # target is already visible): HOVER hover-menus, then CLICK-open
                        # disclosures (accordion / tab / collapse / <details>).
                        await _reveal_menu_ancestors(current_page, loc, timeout_ms)
                        await _reveal_collapsed_ancestors(current_page, loc, timeout_ms)
                        # Best-effort: bring a visible-but-off-screen target into view (a
                        # nested scroll container Playwright's click auto-scroll can miss).
                        try:
                            await loc.scroll_into_view_if_needed(timeout=min(timeout_ms, 4000))
                        except Exception:
                            pass
                        try:
                            await loc.click(timeout=timeout_ms)
                        except Exception:
                            # An overlaying sibling can intercept pointer events even
                            # though the target is visible+enabled+stable — e.g. an Ant
                            # Design date-picker's calendar icon sitting over the
                            # close-circle "clear" button. The locator already resolved
                            # to the right element, so dispatch a force click (skips the
                            # actionability/interception gate) as a last resort.
                            await loc.click(timeout=timeout_ms, force=True)
                        # TD-0034: a click is the state-changing (nav/submit) action in
                        # a recording — after it, wait BOUNDED + best-effort for the page
                        # to settle (load-state + generic spinner clear) before the NEXT
                        # step resolves, so a slow post-click re-render doesn't make it miss.
                        await settle_after_state_change(current_page, timeout_ms=timeout_ms)
                    elif action == "input":
                        if "date_field" in (step.get("tags") or []):
                            committed, used_fmt = await _set_date_value(
                                current_page, loc, value or "", timeout_ms,
                                prefer_fmt=date_fmt_hint,
                            )
                            # Cache the format that committed: a linked RANGE picker's
                            # NEXT segment must lead with it — typing the wrong format
                            # into 'to' RESETS the whole range (wipes the committed
                            # 'from'), so we never re-try the corrupting format.
                            if used_fmt is not None or committed.strip():
                                date_fmt_hint = used_fmt
                            # FAIL LOUD at the real culprit: a required date that
                            # never commits makes the portal block the search
                            # ('Bắt buộc nhập') → empty results → a downstream step
                            # (search / export) fails with a MISLEADING error far
                            # from the cause. Stop HERE, at the date step, with an
                            # actionable message instead of proceeding blind.
                            if (value or "").strip() and not (committed or "").strip():
                                raise RuntimeError(
                                    f"Không nhập được giá trị ngày '{value}' vào ô ở bước {seq} "
                                    f"— ô vẫn trống sau khi thử fill + gõ phím. Kiểm tra định dạng "
                                    f"ngày hoặc ghi lại (re-record) ô chọn ngày."
                                )
                        else:
                            await loc.fill(value or "", timeout=timeout_ms)
                    elif action == "select":
                        await loc.select_option(value or "", timeout=timeout_ms)
                    elif action == "wait":
                        await loc.wait_for(state="visible", timeout=timeout_ms)

                result.steps_completed += 1
                if progress is not None:
                    progress["steps_completed"] = result.steps_completed

                # Record per-step metrics
                step_duration = time.time() - step_t0
                if _replay_step_duration:
                    _replay_step_duration.record(step_duration, {"action": action})

            except SelectorNotFound:
                raise
            except ValueError:
                raise
            except Exception as exc:
                # Any step-level failure (click actionability, uncommitted date,
                # covered element, timeout): capture a screenshot so the failure is
                # never blind, then record + stop.
                screenshot_key = await _capture_failure_screenshot(current_page, minio_writer, seq)
                result.status = "failed"
                result.error = str(exc)
                result.failed_step_seq = seq
                if screenshot_key:
                    result.screenshots.append({"step_seq": seq, "minio_key": screenshot_key})
                result.duration_ms = int((time.time() - t0) * 1000)
                break

    result.duration_ms = int((time.time() - t0) * 1000)

    # Record replay_total metric
    if _replay_total:
        _replay_total.add(1, {"status": result.status, "worker_id": worker_id or ""})

    if store and invocation_id and worker_id:
        try:
            error_code = result.error[:200] if result.error else None
            store.execute(
                "UPDATE worker_invocations SET status=%s, finished_at=%s, error_code=%s WHERE invocation_id=%s",
                ("succeeded" if result.status == "success" else "failed",  # TD-0383 vocab
                 datetime.now(timezone.utc), error_code, invocation_id),
            )
        except Exception:
            logger.debug("worker_invocations UPDATE skipped")

    return result
