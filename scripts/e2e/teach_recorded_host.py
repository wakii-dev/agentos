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
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import device_e2e_lib as L

LOGIN_PHASE_END = "__login_phase_end"
_ACT_TIMEOUT_MS = 6000
_HEX64 = set("0123456789abcdef")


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

    def __init__(self, root: Path, host_rules: str) -> None:
        self.root = root
        self.host_rules = host_rules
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
            self._contexts[name] = await self._pw.chromium.launch_persistent_context(
                str(directory), headless=True, accept_downloads=True,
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

    async def replay(self, profile_name: str, payload: dict, *, test: bool) -> Outcome:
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
        try:
            todo = steps[marker + 1:]
            for i, step in enumerate(todo):
                seq = step["seq"]
                row = {"seq": seq, "action": step["action"], "status": "ok", "error": None,
                       "screenshot_object_key": None}
                if stop_before is not None and seq >= stop_before:
                    out.status, out.stopped_before = "stopped", stop_before
                    break
                if await self._needs_login(page):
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
                        await page.goto(step["url"])
                    elif action == "hover":
                        await self._locator(page, step).hover(timeout=_ACT_TIMEOUT_MS)
                    elif action == "input":
                        await self._locator(page, step).fill(str(step.get("value") or ""),
                                                             timeout=_ACT_TIMEOUT_MS)
                    elif action == "click" and nxt == "download":
                        async with page.expect_download(timeout=_ACT_TIMEOUT_MS * 2) as info:
                            await self._locator(page, step).click(timeout=_ACT_TIMEOUT_MS)
                        pending = await info.value
                    elif action == "click":
                        await self._locator(page, step).click(timeout=_ACT_TIMEOUT_MS)
                        await page.wait_for_load_state()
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
                    out.reason = type(exc).__name__
                    if test:
                        out.screenshot = await page.screenshot(type="jpeg", quality=60)
                    rows.append({**row, "status": "failed", "error": out.reason})
                    return out
                rows.append(row)
            return out
        finally:
            if out.status != "login_required":   # a parked sign-in tab stays open
                await page.close()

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
        out = await self.browser.replay(name, payload, test=test)
        record = {"outcome": out.status, "profile_name": name, "failed_seq": out.failed_seq,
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
