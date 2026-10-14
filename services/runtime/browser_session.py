"""Interactive browser session for user-assisted login via WebSocket."""
from __future__ import annotations

import asyncio
import json
import logging
import re

from fastapi import WebSocket

logger = logging.getLogger(__name__)

# Active sessions registry
_sessions: dict[str, "BrowserSession"] = {}


class BrowserNavigationError(Exception):
    """Initial navigation to the target URL failed on EVERY attempt — no page ever
    loaded (invalid URL, DNS failure, connection refused, timeout). Distinct from a
    blank-but-LOADED page (which stays lenient so the user can still interact). The
    recording/replay caller maps this to a clear, actionable client error instead of
    leaving the user on a silent blank/"stuck" browser."""

    def __init__(self, url: str, cause: BaseException | None = None):
        self.url = url
        self.reason = str(cause) if cause is not None else "navigation failed"
        super().__init__(f"cannot navigate to {url!r}: {self.reason}")


async def ws_keepalive(ws: WebSocket, *, interval: float = 20.0) -> None:
    """Send a periodic ping frame so the WebSocket never idles past a proxy/
    ingress read-timeout while the page produces no screencast frames.

    Legacy aspx portals (e.g. a BI report that takes 20-40 min to generate)
    sit visually static for long stretches — the CDP screencast then emits no
    frames, and nginx (proxy-read-timeout) would drop the connection. A small
    server→client frame every `interval`s resets that timer. The client ignores
    `{"type":"ping"}` messages.
    """
    try:
        while True:
            await asyncio.sleep(interval)
            await ws.send_text(json.dumps({"type": "ping"}))
    except Exception:
        return  # connection closed / stream ended — let the other tasks finish


class BrowserSession:
    def __init__(self, session_id: str, on_captured=None):
        self.session_id = session_id
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._streaming = False
        self._success_pattern: str | None = None
        self._captured_state: dict | None = None
        self._on_captured = on_captured
        self._captured_bearer: str | None = None
        # True when the browser runs on the run-server pool (connect) rather than an
        # in-process launch (spec browser-record-multiuser-isolation, T-5).
        self._pooled = False
        # Native <select> the user last clicked. Its OS-native popup can't be
        # rendered into the CDP screencast, so we surface its options to the
        # client as an overlay and apply the choice via select_option.
        self._pending_select = None

    async def start(self, url: str, success_pattern: str | None = None,
                    source_system: str | None = None,
                    storage_state: dict | None = None,
                    on_progress=None) -> None:
        """Launch the browser and navigate to ``url``.

        R-07: when ``storage_state`` (a Playwright storage_state dict from a
        previously captured login session) is provided, it is injected into the
        new context so the page loads already authenticated — the recording
        then only captures the data-fetch steps, not the login.

        ``on_progress(phase)`` — optional async callback fired at the boot
        milestones ("launching" → "navigating" → "ready"). A cold Chromium launch
        plus a heavy-portal navigation routinely takes 20-40s; without a liveness
        signal the client's first-frame timeout false-alarms "no frames yet" even
        though the worker is healthy and still loading. The caller relays each
        phase to the WS so the FE paints a soft progress note instead.
        """
        from playwright.async_api import async_playwright
        from services.api.config import get_browser_proxy
        self._success_pattern = success_pattern
        self._source_system = source_system
        if on_progress:
            await on_progress("launching")
        self._playwright = await async_playwright().start()
        launch_args = ['--no-sandbox', '--disable-dev-shm-usage']
        proxy_server = get_browser_proxy()
        proxy_cfg = {"server": proxy_server} if proxy_server else None
        # Browser-server pool (spec browser-record-multiuser-isolation, T-5): when
        # isolation is ON, connect to the pool so Chromium runs OFF the API event loop
        # in an isolated context — N users record concurrently without freezing each
        # other. Fail-safe: a pool connect failure falls back to the in-process launch
        # (the flag-OFF behaviour) rather than failing the recording outright.
        from .browser_pool_client import acquire_browser
        self._browser, self._pooled = await acquire_browser(
            self._playwright, launch_args=launch_args, proxy=proxy_cfg,
        )
        context_kwargs: dict = {
            "viewport": {"width": 1280, "height": 720},
            # Some VN gov portals (CQT, e-invoice) gate by user-agent and refuse
            # to render a real shell on the default headless UA.
            "user_agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        }
        # connect() can't set launch-level args, so a pooled browser carries the
        # per-portal proxy at CONTEXT level instead (same effect).
        if self._pooled and proxy_cfg:
            context_kwargs["proxy"] = proxy_cfg
        if storage_state:
            context_kwargs["storage_state"] = storage_state
        # TD-0055 bridge: honour AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS (CI-only, default
        # OFF) via the ONE shared helper so this credential-bearing login context and
        # every other browser context stay in sync. Durable fix = trust the FPT CA in
        # the image (TD-0054, docs/runbook/browser-tls-corporate-ca.md).
        from services.runtime.browser_context_opts import apply_tls_opts
        self._context = await self._browser.new_context(**apply_tls_opts(context_kwargs))
        self._page = await self._context.new_page()
        # Intercept Bearer tokens from outgoing requests
        self._page.on("request", self._intercept_bearer)
        # Intercept responses to log Set-Cookie
        self._page.on("response", self._intercept_response)
        if on_progress:
            await on_progress("navigating")
        await self._goto_with_retry(url, max_attempts=3)
        if on_progress:
            await on_progress("ready")
        _sessions[self.session_id] = self

    @staticmethod
    async def _backoff_sleep(attempt: int, base: float = 1.0, max_delay: float = 10.0):
        import random
        delay = min(base * (2 ** attempt) + random.uniform(0, 0.5), max_delay)
        await asyncio.sleep(delay)

    async def _goto_with_retry(self, url: str, *, max_attempts: int = 3) -> None:
        """Navigate to ``url`` and retry on a blank page.

        Some external portals (notably CQT / hoadondientu.gdt.gov.vn) often
        return an empty shell on first load — the SPA needs a second request
        to fully hydrate. Detect blank state and reload up to ``max_attempts``
        times before giving up.
        """
        last_err: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                await self._page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            except Exception as exc:  # network/timeout
                last_err = exc
                logger.warning(
                    "BrowserSession %s: goto attempt %d/%d failed: %s",
                    self.session_id, attempt, max_attempts, exc,
                )
                # Brief backoff before retry
                await self._backoff_sleep(attempt - 1)
                continue

            # Give the SPA a moment to hydrate before measuring
            try:
                await self._page.wait_for_load_state("networkidle", timeout=8_000)
            except Exception:
                # networkidle isn't reached on portals that long-poll — fall
                # back to a brief wait so the body still has a chance.
                await self._backoff_sleep(attempt - 1, base=1.5)

            if not await self._is_page_blank():
                if attempt > 1:
                    logger.info(
                        "BrowserSession %s: page rendered on attempt %d",
                        self.session_id, attempt,
                    )
                return

            logger.warning(
                "BrowserSession %s: blank page detected on attempt %d/%d, refreshing",
                self.session_id, attempt, max_attempts,
            )
            await self._backoff_sleep(attempt - 1)

        # All attempts exhausted — keep whatever the last navigation produced
        # (the user can still try to interact); just record the symptom.
        if last_err is not None:
            logger.error(
                "BrowserSession %s: %d goto attempts failed; last error: %s",
                self.session_id, max_attempts, last_err,
            )
            # Fail LOUD: no page ever loaded (invalid URL / unreachable / timeout).
            # Swallowing here left the caller with a blank browser and the user
            # staring at a silent "stuck" screen. Raise so the recording/replay start
            # surfaces a clear, actionable error. (The blank-but-LOADED branch below
            # stays lenient — the page did load, so the user may still interact.)
            raise BrowserNavigationError(url, last_err)
        else:
            logger.error(
                "BrowserSession %s: page still appears blank after %d attempts",
                self.session_id, max_attempts,
            )

    async def _is_page_blank(self) -> bool:
        """Heuristic blank-page detector.

        A page is considered blank when ALL of the following hold:
        - body element exists but has near-zero rendered text
        - body has very few descendant elements (typical empty SPA shell)
        - no visible images and no visible inputs/buttons

        We require multiple signals to avoid false positives on legitimate
        minimal portals (e.g. an OAuth consent screen).
        """
        try:
            metrics = await self._page.evaluate(
                """() => {
                    const body = document.body;
                    if (!body) return { noBody: true };
                    const text = (body.innerText || '').trim();
                    return {
                        textLen: text.length,
                        descendantCount: body.querySelectorAll('*').length,
                        imgCount: body.querySelectorAll('img').length,
                        inputCount: body.querySelectorAll('input,button,a,select,textarea').length,
                        scrollHeight: body.scrollHeight,
                    };
                }"""
            )
        except Exception as exc:
            logger.warning("BrowserSession %s: blank-detect eval failed: %s",
                           self.session_id, exc)
            return False  # be conservative: don't refresh on error

        if metrics.get("noBody"):
            return True

        text_len = metrics.get("textLen", 0)
        descendants = metrics.get("descendantCount", 0)
        interactive = metrics.get("inputCount", 0)
        scroll_h = metrics.get("scrollHeight", 0)

        # Blank if: tiny text + tiny DOM + no interactive elements + viewport
        # height fallback (no scroll content). Threshold values are intentionally
        # generous so a legitimate minimal page won't trip the refresh.
        return (
            text_len < 20
            and descendants < 8
            and interactive == 0
            and scroll_h < 200
        )

    def _intercept_response(self, response) -> None:
        # NOTE: response.headers is intentionally not bound — reserved hook for
        # future set-cookie/auth-header logging; currently only URL+status logged.
        url = response.url
        if "/api/" in url or "login" in url.lower() or "auth" in url.lower() or "token" in url.lower():
            logger.info("BrowserSession %s: response %s %s", self.session_id, response.status, url[:100])

    def _intercept_bearer(self, request) -> None:
        url = request.url
        headers = request.headers
        auth = headers.get("authorization", "")
        if auth.startswith("Bearer ") and len(auth) > 50:
            self._captured_bearer = auth[7:]
            logger.info("BrowserSession %s: Bearer from %s", self.session_id, url[:100])
            return
        for hdr in ("x-access-token", "token", "x-token", "x-auth-token"):
            val = headers.get(hdr, "")
            if len(val) > 30:
                self._captured_bearer = val
                logger.info("BrowserSession %s: token via '%s' from %s", self.session_id, hdr, url[:100])
                return
        # Debug: log all non-static requests
        if not any(url.endswith(ext) for ext in (".js", ".css", ".png", ".jpg", ".svg", ".woff", ".woff2", ".ico")):
            logger.info("BrowserSession %s: req %s", self.session_id, url[:120])

    async def stream_frames(self, ws: WebSocket) -> None:
        """Start screencast and forward JPEG frames as binary WS messages."""
        self._streaming = True
        loop = asyncio.get_running_loop()
        frame_count = [0]

        async def on_frame(frame_info) -> None:
            if self._streaming:
                try:
                    data = frame_info["data"] if isinstance(frame_info, dict) else frame_info
                    await ws.send_bytes(data)
                    frame_count[0] += 1
                    if frame_count[0] == 1:
                        logger.info("BrowserSession %s: first frame sent (%d bytes)", self.session_id, len(data))
                except Exception as exc:
                    logger.warning("BrowserSession %s: frame send failed: %s", self.session_id, exc)
                    self._streaming = False

        # Use CDP screencast via page.screencast
        logger.info("BrowserSession %s: starting screencast", self.session_id)
        await self._page.screencast.start(on_frame=on_frame, quality=50)

        # Monitor URL for auto-detect login success
        if self._success_pattern:
            self._page.on("framenavigated", lambda frame: loop.create_task(
                self._check_url(ws, frame.url)
            ))

        # Keep alive while streaming
        while self._streaming:
            await asyncio.sleep(0.1)

    async def _check_url(self, ws: WebSocket, url: str) -> None:
        if self._success_pattern and re.search(self._success_pattern, url):
            state = await self.capture()
            self._captured_state = state
            if self._on_captured:
                await self._on_captured(state)
            try:
                await ws.send_text(json.dumps({"type": "captured", "state": state}))
            except Exception:
                pass

    async def handle_input(self, event: dict) -> dict | None:
        """Apply a client input event to the page.

        Returns an optional message to relay back to the client — currently
        only a ``select_open`` payload when the click landed on a native
        ``<select>`` (whose OS popup cannot be screencast).
        """
        if not self._page:
            return None
        t = event.get("type")
        if t == "click":
            return await self._handle_click(event["x"], event["y"])
        elif t == "mousemove":
            await self._page.mouse.move(event["x"], event["y"])
        elif t == "type":
            await self._page.keyboard.type(event["text"])
        elif t == "paste":
            # Paste from the user's local clipboard into the focused field.
            text = event.get("text") or ""
            if text:
                await self._page.keyboard.insert_text(text)
        elif t == "keydown":
            key = event.get("key", "")
            # Printable single characters are inserted directly so shifted /
            # special chars (@ ! É …) and accented input land correctly,
            # regardless of the headless keymap. Named keys (Enter, Backspace,
            # Tab, Arrow*, …) still go through press() to drive key handlers.
            if len(key) == 1:
                await self._page.keyboard.insert_text(key)
            elif key:
                await self._page.keyboard.press(key)
        elif t == "scroll":
            await self._page.mouse.wheel(event.get("deltaX", 0), event.get("deltaY", 0))
        elif t == "select_option":
            if self._pending_select is not None:
                pending = self._pending_select
                self._pending_select = None
                try:
                    await pending.select_option(value=str(event["value"]))
                except Exception as exc:
                    logger.warning("BrowserSession %s: select_option failed: %s", self.session_id, exc)
                finally:
                    try:
                        await pending.dispose()
                    except Exception:
                        pass
        return None

    async def _handle_click(self, x: float, y: float) -> dict | None:
        """Click at (x, y). If the target is a native <select>, surface its
        options to the client instead of issuing a mouse click (the native
        dropdown popup is invisible to the screencast)."""
        # A click anywhere supersedes any previously-opened select: discard the
        # stale handle so it doesn't leak and so a later select_option can't
        # target the wrong element.
        await self._discard_pending_select()
        handle = None
        try:
            handle = await self._page.evaluate_handle(
                "([x, y]) => { let el = document.elementFromPoint(x, y);"
                " while (el && el.tagName !== 'SELECT') el = el.parentElement; return el; }",
                [x, y],
            )
            el = handle.as_element()
            if el is not None:
                tag = await el.evaluate("e => e.tagName")
                if tag == "SELECT":
                    rect = await el.bounding_box()
                    # No box means the element isn't rendered/visible; a native
                    # popup wouldn't open either, so fall through to a real click.
                    if rect is not None:
                        options = await el.evaluate(
                            "e => [...e.options].map(o => ({value: o.value, label: o.text, selected: o.selected}))"
                        )
                        self._pending_select = el
                        handle = None  # ownership transferred to _pending_select
                        return {"type": "select_open", "options": options, "rect": rect}
        except Exception as exc:
            logger.warning("BrowserSession %s: select detection failed: %s", self.session_id, exc)
        finally:
            if handle is not None:
                try:
                    await handle.dispose()
                except Exception:
                    pass
        await self._page.mouse.click(x, y)
        return None

    async def _discard_pending_select(self) -> None:
        if self._pending_select is not None:
            stale = self._pending_select
            self._pending_select = None
            try:
                await stale.dispose()
            except Exception:
                pass

    async def check_login_success(self, indicators: dict) -> bool:
        if not self._page:
            return False
        url = self._page.url
        if pattern := indicators.get("url_pattern"):
            if re.search(pattern, url):
                return True
        if cookie_name := indicators.get("cookie"):
            cookies = await self._context.cookies()
            if any(c["name"] == cookie_name for c in cookies):
                return True
        return False

    async def capture(self) -> dict:
        state = await self._context.storage_state()
        if self._page:
            # Capture ALL cookies for current page URL
            try:
                page_url = self._page.url
                all_cookies = await self._context.cookies([page_url])
                if len(all_cookies) > len(state.get("cookies", [])):
                    state["cookies"] = all_cookies
            except Exception:
                pass
            # Extract token by intercepting XHR from within the page
            try:
                token = await self._page.evaluate("""() => {
                    return new Promise((resolve) => {
                        // Hook XMLHttpRequest to capture Authorization header
                        const origOpen = XMLHttpRequest.prototype.open;
                        const origSend = XMLHttpRequest.prototype.send;
                        let captured = '';
                        XMLHttpRequest.prototype.send = function() {
                            const authHeader = this._reqHeaders?.['Authorization'] || '';
                            if (authHeader.startsWith('Bearer ') && authHeader.length > 50) {
                                captured = authHeader.slice(7);
                            }
                            return origSend.apply(this, arguments);
                        };
                        const origSetHeader = XMLHttpRequest.prototype.setRequestHeader;
                        XMLHttpRequest.prototype.setRequestHeader = function(name, value) {
                            if (!this._reqHeaders) this._reqHeaders = {};
                            this._reqHeaders[name] = value;
                            return origSetHeader.apply(this, arguments);
                        };

                        // Also check AngularJS $http defaults
                        try {
                            const inj = angular.element(document.body).injector();
                            if (inj) {
                                const $http = inj.get('$http');
                                const auth = $http.defaults?.headers?.common?.['Authorization'] || '';
                                if (auth.startsWith('Bearer ') && auth.length > 50) {
                                    resolve(auth.slice(7));
                                    return;
                                }
                            }
                        } catch(e) {}

                        // Try triggering a request by navigating
                        try {
                            const inj = angular.element(document.body).injector();
                            const $http = inj.get('$http');
                            $http.get('/api/sea?start=0&count=1&filter={}').then(() => {
                                resolve(captured);
                            }).catch(() => {
                                resolve(captured);
                            });
                            // Timeout fallback
                            setTimeout(() => resolve(captured), 3000);
                        } catch(e) {
                            setTimeout(() => resolve(captured), 1000);
                        }
                    });
                }""")
                if token:
                    state["jwt"] = token
                    logger.info("BrowserSession %s: captured JWT via XHR hook (%d chars)", self.session_id, len(token))
            except Exception as exc:
                logger.warning("BrowserSession %s: XHR token capture failed: %s", self.session_id, exc)
            # Extract sessionStorage
            try:
                ss = await self._page.evaluate("""() => {
                    const items = {};
                    for (let i = 0; i < sessionStorage.length; i++) {
                        const k = sessionStorage.key(i);
                        items[k] = sessionStorage.getItem(k);
                    }
                    return items;
                }""")
                if ss:
                    state["sessionStorage"] = ss
            except Exception:
                pass
        # Include intercepted Bearer token (from request listener)
        if self._captured_bearer:
            state["jwt"] = self._captured_bearer
        return state

    async def close(self) -> None:
        self._streaming = False
        _sessions.pop(self.session_id, None)
        await self._discard_pending_select()
        try:
            if self._page:
                await self._page.screencast.stop()
        except Exception:
            pass
        try:
            if self._browser:
                await self._browser.close()
        except Exception:
            pass
        try:
            if self._playwright:
                await self._playwright.stop()
        except Exception:
            pass
