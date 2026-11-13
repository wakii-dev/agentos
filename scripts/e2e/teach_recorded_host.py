"""teach_recorded_host.py — the simulated Cowork host of the ``teach_recorded`` lane.

What it stands in for: the Cowork app + extension on the person's machine (spec
``teach-recorded-workflow-e2e`` D-6/D-7/D-11, host contract
``docs/_handoff/teach-recorded-workflow-e2e-stage-1-S1D.md`` §1 and S1-G §2). Like
``device_e2e_lib.Machine`` (which it drives: real Ed25519 link, real gateway channel,
policy pack ENFORCED) — but where the earlier lanes only *pretended* to download, this host
runs every recorded step in a **real Chromium** against the mock sites, so the sites can
see cookies, sign-ins and downloads:

* a profile is a real Chromium ``--user-data-dir``: ``default`` (the person's everyday
  browser, R-20a) or ``<root>/<64-hex key>`` for an isolated per-row profile (R-20b) —
  exactly the directory naming of ``apps/cowork/src-tauri/src/profiles.rs``;
* the replay mirrors ``apps/cowork-extension/src/replay.ts``: steps up to
  ``__login_phase_end`` are the person's sign-in and never replayed; before EVERY step the
  sign-in page is detected (``login.ts::detectLogin``: a visible password field or a
  ``login`` path) ⇒ ``login_required``; an account check runs BEFORE its bound step acts
  (AD-S1G-4, compare = NFC + whitespace collapse + trim, case counts) ⇒ ``account_mismatch``
  and nothing after it runs; a click followed by a ``download`` step yields the file;
* ``capture_page`` (spec ``cowork-sheet-row-enrich`` H1, ``capture.ts``): an in-page
  ``text/html`` Blob of the first line ``<!--cowork:captured-url <page.url> -->`` (final URL
  after redirects; none for a non-http(s) page) + ``document.documentElement.outerHTML``
  (whole file > ``MAX_CAPTURE_BYTES`` ⇒
  ``step_<seq>_capture_too_large``) clicked through a temporary ``<a download>`` — a REAL
  Chromium download, reported like a ``download`` step's file; ``${X}`` in a step's
  ``url``/``value`` is resolved from ``dynamic_params`` (``steps.ts::resolveValue``); a
  capture-only replay (``steps.ts::isCaptureOnly``) never stops on a sign-in page;
* ``tab: "dedicated"`` / ``pace`` (spec ``cowork-sheet-row-enrich`` R-6, ``jobs/pace.rs``):
  ``tab`` must be absent or ``"dedicated"`` and ``pace`` ``{min_interval_ms, jitter_ms}``
  (whole ms, each ≤ ``PACE_MAX_MS``) — else the job fails ``payload:tab`` /
  ``payload:pace``; a paced ``replay_web`` waits until ``last start + min_interval +
  rand[0, jitter]`` for its origin ([`Pacer`]); a dedicated job runs in a fresh page that
  is always closed afterwards (``cdp.ts::attachJobWindow``), even on a sign-in stop;
* terminal frames + uploads follow the S1-G table (``replay-report.json`` always uploaded
  for a test replay, one JPEG screenshot of a failing step).

The production replay engine itself is proven by ``device2`` (real extension in a real
browser) and the extension unit tests; this module proves the SERVER side of the contract
end to end — what is dispatched, to which profile, and what the server does with each
outcome. Every deviation from the host would show up as a red check, not a silent pass.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import device_e2e_lib as L

LOGIN_PHASE_END = "__login_phase_end"
_ACT_TIMEOUT_MS = 6000
_HEX64 = set("0123456789abcdef")
#: ``capture.ts::MAX_CAPTURE_BYTES`` / ``steps.ts::CAPTURE_DEFAULT_FILENAME`` / ``CAPTURE_ONLY_ACTIONS``.
MAX_CAPTURE_BYTES = 12 * 1024 * 1024
CAPTURE_DEFAULT_FILENAME = "page.html"
CAPTURE_ONLY_ACTIONS = frozenset({"navigate", "wait", "capture_page"})
#: ``jobs/pace.rs::DEDICATED_TAB`` / ``PACE_MAX_MS`` / ``BAD_TAB`` / ``BAD_PACE``.
DEDICATED_TAB = "dedicated"
PACE_MAX_MS = 60_000
BAD_TAB, BAD_PACE = "payload:tab", "payload:pace"
_PARAM_RE = re.compile(r"\$\{([A-Za-z0-9_.-]+)\}")
#: ``capture.ts::CAPTURED_URL_PREFIX`` — the saved file's first line (TD-1912).
CAPTURED_URL_PREFIX = "<!--cowork:captured-url "
#: ``capture.ts::saveExpression`` (filename + first line are passed as the argument).
_CAPTURE_JS = """([filename, line]) => {
  const blob = new Blob([line, document.documentElement.outerHTML], { type: "text/html" });
  if (blob.size > %d) { return { bytes: blob.size }; }
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = filename; link.style.display = "none";
  (document.body || document.documentElement).appendChild(link);
  link.click(); link.remove();
  return { url, bytes: blob.size };
}""" % MAX_CAPTURE_BYTES


def resolve_value(raw: str, params: dict) -> str:
    """``steps.ts::resolveValue`` — ``${X}`` from ``dynamic_params``; a missing name raises
    (the extension refuses the step)."""
    def sub(match: re.Match) -> str:
        value = params.get(match.group(1))
        if not isinstance(value, str):
            raise RuntimeError(f"param_missing:{match.group(1)}")
        return value
    return _PARAM_RE.sub(sub, raw)


def captured_url_line(url: str) -> str:
    """``capture.ts`` first line: ``<!--cowork:captured-url <URL> -->\\n`` for an http(s)
    page (every ``-`` that starts a ``--`` written ``%2D``), ``""`` for any other page."""
    if urlsplit(url).scheme not in ("http", "https"):
        return ""
    return f"{CAPTURED_URL_PREFIX}{re.sub(r'-(?=-)', '%2D', url)} -->\n"


def is_capture_only(steps: list[dict]) -> bool:
    """``steps.ts::isCaptureOnly`` over the replayed steps."""
    actions = [s.get("action") for s in steps]
    return "capture_page" in actions and all(a in CAPTURE_ONLY_ACTIONS for a in actions)


def read_tab(payload: dict) -> str | None:
    """``jobs/pace.rs::read_tab``: absent ⇒ ``None``; ``"dedicated"``; else ``BAD_TAB``."""
    if "tab" not in payload:
        return None
    if payload["tab"] != DEDICATED_TAB:
        raise ValueError(BAD_TAB)
    return DEDICATED_TAB


def read_pace(payload: dict) -> tuple[float, float] | None:
    """``jobs/pace.rs::read_pace`` ⇒ ``(min_interval_s, jitter_s)``, else ``BAD_PACE``."""
    if "pace" not in payload:
        return None
    raw = payload["pace"]
    if not isinstance(raw, dict) or set(raw) != {"min_interval_ms", "jitter_ms"}:
        raise ValueError(BAD_PACE)
    values = [raw["min_interval_ms"], raw["jitter_ms"]]
    if any(type(v) is not int or not 0 <= v <= PACE_MAX_MS for v in values):
        raise ValueError(BAD_PACE)
    return values[0] / 1000, values[1] / 1000


def _origin(raw: Any) -> str:
    """``scheme://host[:port]`` lower-cased — the pacing key (``web_scope::web_origin``)."""
    parts = urlsplit(raw) if isinstance(raw, str) else None
    return f"{parts.scheme}://{parts.netloc}".lower() if parts and parts.netloc else ""


class Pacer:
    """``jobs/pace.rs::Pacer``: per-origin start reservations of paced replays."""

    def __init__(self, clock=time.monotonic, draw=random.uniform) -> None:
        self._clock, self._draw = clock, draw
        self._starts: dict[str, float] = {}

    def reserve(self, origin: str, pace: tuple[float, float], now: float, jitter: float) -> float:
        last = self._starts.get(origin)
        start = now if last is None else max(now, last + pace[0] + min(jitter, pace[1]))
        self._starts[origin] = start
        return start

    async def wait_for_turn(self, kind: str, payload: dict) -> None:
        """Holds a paced ``replay_web``; any other kind / no pace / a bad pace: no wait."""
        if kind != "replay_web":
            return
        try:
            pace = read_pace(payload)
        except ValueError:
            return
        if pace is None:
            return
        now = self._clock()
        start = self.reserve(_origin(payload.get("origin")), pace, now, self._draw(0, pace[1]))
        if start > now:
            await asyncio.sleep(start - now)


def norm_account(raw: str) -> str:
    """``account-check.ts::normalizeAccount``."""
    return " ".join(unicodedata.normalize("NFC", raw or "").split())


def profile_dir_name(profile: Any) -> str | None:
    """``profiles.rs::job_profile`` — ``None`` = refuse ``profile_missing``."""
    if not isinstance(profile, dict):
        return None
    mode, key = profile.get("mode"), profile.get("key")
    if mode == "default":
        return None if key else "default"
    if mode == "isolated" and isinstance(key, str) and len(key) == 64 and set(key) <= _HEX64:
        return key
    return None


@dataclass
class Outcome:
    status: str                      # ok | login_required | account_mismatch | failed | stopped
    failed_seq: int | None = None
    reason: str = ""
    key: str = ""
    file: bytes | None = None
    filename: str = ""
    rows: list[dict] = field(default_factory=list)
    screenshot: bytes | None = None
    stopped_before: int | None = None


class BrowserHost:
    """Real Chromium profiles on disk + the replay rules of the extension."""

    def __init__(self, root: Path, host_rules: str, *, executable_path: str | None = None,
                 ignore_https_errors: bool = False) -> None:
        self.root = root
        self.host_rules = host_rules
        #: a Chromium build other than the one this Playwright pins (cached build).
        self.executable_path = executable_path
        #: a lane's own self-signed mock site (the real host trusts the OS store).
        self.ignore_https_errors = ignore_https_errors
        self._pw = None
        self._contexts: dict[str, Any] = {}
        #: every profile directory a job or the person used, in order (lane assertions)
        self.used: list[str] = []
        #: sign-in windows the host opened for the person (``open_login`` / parked replay)
        self.login_windows: list[dict] = []

    async def start(self) -> None:
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()

    async def close(self) -> None:
        for ctx in self._contexts.values():
            await ctx.close()
        self._contexts.clear()
        if self._pw is not None:
            await self._pw.stop()

    async def context(self, name: str):
        if name not in self._contexts:
            directory = self.root / name
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            extra = {"executable_path": self.executable_path} if self.executable_path else {}
            self._contexts[name] = await self._pw.chromium.launch_persistent_context(
                str(directory), headless=True, accept_downloads=True,
                ignore_https_errors=self.ignore_https_errors, **extra,
                args=[f"--host-resolver-rules={self.host_rules}"])
        self.used.append(name)
        return self._contexts[name]

    # ── the person ───────────────────────────────────────────────────────────
    async def person_login(self, profile_name: str, login_url: str, *, username: str,
                           password: str, captcha: str) -> str:
        """The PERSON signs in by hand in that profile (captcha read off the page)."""
        page = await (await self.context(profile_name)).new_page()
        try:
            await page.goto(login_url)
            await page.fill("#username", username)
            await page.fill("#password", password)
            shown = (await page.inner_text("#captcha-code")).strip()
            await page.fill("#captcha", captcha if shown == captcha else shown)
            await page.click("#login-submit")
            await page.wait_for_load_state()
            return page.url
        finally:
            await page.close()

    # ── the replay ───────────────────────────────────────────────────────────
    @staticmethod
    def _locator(page, step: dict):
        for sel in step.get("selectors") or []:
            strategy, value = sel.get("strategy"), sel.get("value", "")
            if strategy == "css":
                return page.locator(value).first
            if strategy == "data-testid":
                return page.locator(f'[data-testid="{value}"]').first
            if strategy == "aria-label":
                return page.locator(f'[aria-label="{value}"]').first
            if strategy == "text":
                return page.get_by_text(value, exact=True).first
        raise RuntimeError(f"step_{step.get('seq')}_no_selector")

    @staticmethod
    async def _needs_login(page) -> bool:
        if "login" in page.url.split("?", 1)[0].rsplit("/", 1)[-1]:
            return True
        fields = page.locator('input[type="password"]')
        for i in range(await fields.count()):
            if await fields.nth(i).is_visible():
                return True
        return False

    async def replay(self, profile_name: str, payload: dict, *, test: bool,
                     dedicated: bool = False) -> Outcome:
        steps = [s for s in payload.get("steps") or [] if isinstance(s, dict)]
        marker = next((i for i, s in enumerate(steps) if s.get("action") == LOGIN_PHASE_END),
                      -1)
        checks = {c["step_seq"]: c for c in payload.get("account_checks") or []}
        stop_before = payload.get("stop_before_seq") if test else None
        rows = [{"seq": s["seq"], "action": s["action"], "status": "skipped", "error": None,
                 "screenshot_object_key": None} for s in steps[:marker + 1]]
        page = await (await self.context(profile_name)).new_page()
        pending = None
        out = Outcome("ok", rows=rows)
        params = {str(k): v for k, v in (payload.get("dynamic_params") or {}).items()}
        try:
            todo = steps[marker + 1:]
            check_login = not is_capture_only(todo)
            for i, step in enumerate(todo):
                seq = step["seq"]
                row = {"seq": seq, "action": step["action"], "status": "ok", "error": None,
                       "screenshot_object_key": None}
                if stop_before is not None and seq >= stop_before:
                    out.status, out.stopped_before = "stopped", stop_before
                    break
                if check_login and await self._needs_login(page):
                    out.status, out.failed_seq = "login_required", seq
                    self.login_windows.append({"profile": profile_name, "url": page.url,
                                               "from": "replay"})
                    rows.append({**row, "status": "failed", "error": "login_required"})
                    return out
                try:
                    if seq in checks:
                        seen = await self._locator(page, step).inner_text(timeout=_ACT_TIMEOUT_MS)
                        want = norm_account(checks[seq].get("expected", ""))
                        op = checks[seq].get("op") or "equals"
                        ok = (norm_account(seen) == want) if op == "equals" \
                            else (want in norm_account(seen))
                        if not ok:
                            out.status, out.failed_seq = "account_mismatch", seq
                            out.key = checks[seq]["key"]
                            rows.append({**row, "status": "failed", "error": "account_mismatch"})
                            return out
                    action = step["action"]
                    nxt = todo[i + 1]["action"] if i + 1 < len(todo) else None
                    if action == "navigate":
                        await page.goto(resolve_value(str(step["url"]), params))
                    elif action == "hover":
                        await self._locator(page, step).hover(timeout=_ACT_TIMEOUT_MS)
                    elif action == "input":
                        await self._locator(page, step).fill(
                            resolve_value(str(step.get("value") or ""), params),
                            timeout=_ACT_TIMEOUT_MS)
                    elif action == "click" and nxt == "download":
                        async with page.expect_download(timeout=_ACT_TIMEOUT_MS * 2) as info:
                            await self._locator(page, step).click(timeout=_ACT_TIMEOUT_MS)
                        pending = await info.value
                    elif action == "click":
                        await self._locator(page, step).click(timeout=_ACT_TIMEOUT_MS)
                        await page.wait_for_load_state()
                    elif action == "capture_page":
                        out.file, out.filename = await self._capture(page, step)
                    elif action == "download":
                        if pending is None:
                            raise RuntimeError(f"step_{seq}_download_timeout")
                        target = self.root / f"dl-{time.time_ns()}"
                        await pending.save_as(target)
                        out.file, out.filename = target.read_bytes(), pending.suggested_filename
                        target.unlink()
                        pending = None
                    else:
                        raise RuntimeError(f"unsupported_action:{action}")
                except Exception as exc:  # noqa: BLE001 — a failed step is the outcome
                    out.status, out.failed_seq = "failed", seq
                    # a step code (``step_<seq>_…``) is reported as is, like the extension
                    named = str(exc)
                    out.reason = named if named.startswith("step_") else type(exc).__name__
                    if test:
                        out.screenshot = await page.screenshot(type="jpeg", quality=60)
                    rows.append({**row, "status": "failed", "error": out.reason})
                    return out
                rows.append(row)
            return out
        finally:
            # a parked sign-in tab stays open — but a job's own window always closes
            if dedicated or out.status != "login_required":
                await page.close()

    async def _capture(self, page, step: dict) -> tuple[bytes, str]:
        """``capture.ts::capturePage`` in the real Chromium: Blob → ``<a download>`` →
        the browser's own download (Playwright's watcher stands in for ``downloads.ts``)."""
        seq = step.get("seq")
        filename = str(step.get("filename") or CAPTURE_DEFAULT_FILENAME)
        await page.wait_for_load_state()
        line = captured_url_line(page.url)       # the FINAL url, after redirects
        async with page.expect_download(timeout=_ACT_TIMEOUT_MS * 2) as info:
            saved = await page.evaluate(_CAPTURE_JS, [filename, line])
            if not isinstance((saved or {}).get("url"), str):
                big = (saved or {}).get("bytes", 0) > MAX_CAPTURE_BYTES
                raise RuntimeError(f"step_{seq}_{'capture_too_large' if big else 'capture_failed'}")
        download = await info.value
        target = self.root / f"cap-{time.time_ns()}"
        await download.save_as(target)
        try:
            body = target.read_bytes()
        finally:
            target.unlink()
        await page.evaluate("(u) => URL.revokeObjectURL(u)", saved["url"])
        return body, download.suggested_filename

    async def probe(self, profile_name: str, url: str) -> str:
        page = await (await self.context(profile_name)).new_page()
        await page.goto(url)
        if await self._needs_login(page):
            return "login_required"              # tab left open (S1-G)
        await page.close()
        return "ok"

    async def open_login(self, profile_name: str, url: str, label: str | None) -> None:
        page = await (await self.context(profile_name)).new_page()
        await page.goto(url)
        self.login_windows.append({"profile": profile_name, "url": url, "label": label,
                                   "from": "open_login"})


def _grant_upload(grant: dict, body: bytes) -> dict:
    """PUT to ANY presigned grant of the job (``device_e2e_lib.upload`` dials it)."""
    return L.upload({"payload": {"upload": grant}}, body)


class HostRunner:
    """Serves every job the gateway leases to ``machine`` in a background task."""

    def __init__(self, machine: L.Machine, browser: BrowserHost) -> None:
        self.machine, self.browser = machine, browser
        self.handled: list[dict] = []
        self.pacer = Pacer()
        self._task: asyncio.Task | None = None
        self.errors: list[str] = []

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    async def _loop(self) -> None:
        while True:
            try:
                frame = await self.machine.expect("job", timeout=30)
            except TimeoutError:
                continue
            job = frame["job"]
            try:
                record = await self.handle(job)
            except Exception as exc:  # noqa: BLE001 — recorded, the lane reports it
                self.errors.append(f"{job.get('kind')} {job.get('job_id')}: "
                                   f"{type(exc).__name__}: {exc}")
                record = {"outcome": "host_error"}
            self.handled.append({"job_id": job.get("job_id"), "kind": job.get("kind"),
                                 "run_id": job.get("run_id"), "step_id": job.get("step_id"),
                                 "profile": job.get("profile"), "at": time.time(), **record})

    async def wait(self, predicate, *, timeout: float, what: str) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            hit = next((h for h in self.handled if predicate(h)), None)
            if hit:
                return hit
            await asyncio.sleep(0.5)
        raise TimeoutError(f"timed out after {timeout}s waiting for host job: {what} "
                           f"(handled={[(h['kind'], h['step_id'], h['outcome']) for h in self.handled[-6:]]})")

    async def handle(self, job: dict) -> dict:
        kind, payload = job.get("kind"), job.get("payload") or {}
        name = profile_dir_name(job.get("profile"))
        report = L.report_job
        if name is None:
            await report(self.machine, job, status="degraded", degrade_reason="profile_missing")
            return {"outcome": "profile_missing"}
        if kind == "session_probe":
            result = await self.browser.probe(name, payload.get("url") or payload["origin"])
            if result == "ok":
                await report(self.machine, job, status="succeeded")
            else:
                await report(self.machine, job, status="degraded",
                             degrade_reason="login_required")
            return {"outcome": result, "profile_name": name}
        if kind == "open_login":
            await self.browser.open_login(name, payload.get("url") or payload["origin"],
                                          payload.get("label"))
            await report(self.machine, job, status="succeeded")
            return {"outcome": "opened", "profile_name": name, "label": payload.get("label")}
        if kind not in ("replay_web", "replay_test"):
            await report(self.machine, job, status="failed", error=f"unsupported:{kind}")
            return {"outcome": "unsupported"}
        test = kind == "replay_test"
        await self.pacer.wait_for_turn(kind, payload)   # before the host checks, like execute()
        try:
            tab = read_tab(payload)
            read_pace(payload)
        except ValueError as exc:
            await report(self.machine, job, status="failed", error=str(exc))
            return {"outcome": "payload_invalid", "reason": str(exc)}
        started_at = time.time()
        out = await self.browser.replay(name, payload, test=test, dedicated=tab is not None)
        record = {"outcome": out.status, "profile_name": name, "failed_seq": out.failed_seq,
                  "tab": tab, "started_at": started_at,
                  "dynamic_params": payload.get("dynamic_params"),
                  "account_checks": payload.get("account_checks"),
                  "stop_before_seq": payload.get("stop_before_seq")}
        if test:
            shot_key = None
            if out.screenshot and payload.get("screenshot_upload"):
                shot_key = _grant_upload(payload["screenshot_upload"], out.screenshot)["object_key"]
                for row in out.rows:
                    if row["seq"] == out.failed_seq:
                        row["screenshot_object_key"] = shot_key
            fail = {"login_required": "login_required", "account_mismatch": "account_mismatch",
                    "failed": "step_failed"}.get(out.status)
            doc = {"steps": out.rows, "failed_step_seq": out.failed_seq, "fail_reason": fail,
                   "account_mismatch": [out.key] if out.key else [],
                   "stopped_before_seq": out.stopped_before}
            _grant_upload(payload["report_upload"], json.dumps(doc).encode())
            record["screenshot"] = shot_key
        if out.status == "ok" or out.status == "stopped":
            ref = L.upload(job, out.file) if out.file is not None else None
            await report(self.machine, job, status="succeeded", result_ref=ref)
            record["bytes"] = len(out.file or b"")
        elif out.status == "login_required":
            await report(self.machine, job, status="degraded", degrade_reason="login_required")
        elif out.status == "account_mismatch":
            if test:
                await report(self.machine, job, status="failed",
                             error=f"account_mismatch:{out.failed_seq}:{out.key}")
            else:
                await report(self.machine, job, status="degraded",
                             degrade_reason="account_mismatch",
                             error=f"account_mismatch:{out.failed_seq}:{out.key}")
        else:
            await report(self.machine, job, status="failed",
                         error=f"step_failed:{out.failed_seq}:{out.reason}")
        return record
