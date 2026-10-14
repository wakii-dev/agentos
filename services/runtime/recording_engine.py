"""Browser recording engine — captures user interactions as replayable steps.

Stage 2 deliverable D1 — Agent Browser Recording (Phase A).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable
from urllib.parse import urlparse

import jsonschema

from .agent_types._schemas import RECORDED_STEPS_ARRAY_SCHEMA

logger = logging.getLogger(__name__)

# JS injected into every frame to capture user interactions
_RECORDER_JS = """
(() => {
  if (window.__agentopsRecorderActive) return;
  window.__agentopsRecorderActive = true;

  function cssEscape(s) {
    return (window.CSS && CSS.escape) ? CSS.escape(s) : String(s);
  }
  // Transient state classes (hover/focus/active/selected/open/show…) must NOT go into a
  // recorded selector — they're only present in the captured moment, so the selector fails
  // on replay (e.g. Telerik `a.rmLink.rmFocused`, `td.rcWeekend.rcHover`, and Ant Design
  // `div.ant-select.ant-select-open.ant-select-show-search`). The kebab match is anchored on
  // SEGMENT boundaries `(^|-)…(-|$)` (not the whole class) so a library-PREFIXED state class
  // — `ant-select-open`, `ant-select-show-search`, `ant-tabs-tab-active` — is caught, while a
  // structural/config class with no state word — `ant-select-multiple`, `ant-select-allow-clear`
  // — is KEPT. Mirror of `services/runtime/selector_lib.py::is_volatile_class` (replay side);
  // keep the word list in sync.
  function isVolatileClass(c) {
    if (/(^|-)(hover|focus|focused|active|selected|pressed|open|show|expanded|collapsed|highlight|highlighted|dragging|disabled)(-|$)/i.test(c)) return true;
    if (/[a-z](Hover|Focused|Active|Selected|Pressed|Expanded|Collapsed|Highlighted|Over|Out)$/.test(c)) return true;  // camelCase: rmFocused, rcHover…
    return false;
  }
  function elemPart(el) {
    let part = el.tagName.toLowerCase();
    if (el.className && typeof el.className === 'string') {
      const cls = el.className.trim().split(/\\s+/).filter(Boolean).filter(c => !isVolatileClass(c));
      if (cls.length) part += '.' + cls.map(cssEscape).join('.');
    }
    const parent = el.parentElement;
    if (parent) {
      const sameTag = Array.from(parent.children).filter(c => c.tagName === el.tagName);
      if (sameTag.length > 1) part += ':nth-of-type(' + (sameTag.indexOf(el) + 1) + ')';
    }
    return part;
  }
  // Build a DOCUMENT-UNIQUE css selector by climbing ancestors (with
  // nth-of-type) until querySelectorAll resolves to exactly one node. A bare
  // tag ("a") or a class-only chain shared by several elements (e.g. a toolbar
  // of identically-classed icon buttons) is ambiguous and makes replay click
  // the wrong node.
  function uniqueCss(el) {
    if (el.id) {
      const byId = '#' + cssEscape(el.id);
      try { if (document.querySelectorAll(byId).length === 1) return byId; } catch (e) {}
    }
    const parts = [];
    let cur = el;
    for (let depth = 0; cur && cur.nodeType === 1 && cur !== document.documentElement && depth < 8; depth++) {
      parts.unshift(elemPart(cur));
      const sel = parts.join(' > ');
      try { if (document.querySelectorAll(sel).length === 1) return sel; } catch (e) {}
      if (cur.id) break;
      cur = cur.parentElement;
    }
    return parts.join(' > ');
  }

  function getSelectors(el) {
    const selectors = [];
    const testId = el.getAttribute('data-testid');
    if (testId) selectors.push({strategy: 'data-testid', value: testId});
    const ariaLabel = el.getAttribute('aria-label');
    if (ariaLabel) selectors.push({strategy: 'aria-label', value: ariaLabel});
    const role = el.getAttribute('role') || el.tagName.toLowerCase();
    const name = el.getAttribute('aria-label') || el.innerText?.trim().slice(0, 40) || '';
    if (role && name && !ariaLabel) selectors.push({strategy: 'role-name', value: `${role}=${name}`});
    const text = el.innerText?.trim().slice(0, 80);
    if (text && text.length > 0 && text.length <= 80) selectors.push({strategy: 'text', value: text});
    // CSS fallback — document-unique (see uniqueCss).
    selectors.push({strategy: 'css', value: uniqueCss(el)});
    return selectors;
  }

  function retarget(el) {
    if (!el) return el;
    // A click usually lands on a deep child (e.g. an <svg>/<path> inside a
    // button), which has no stable selector. Climb to the nearest meaningful
    // interactive/identifiable ancestor so the recorded selector is robust
    // (not a bare 'svg'/'path' tag that fails on replay).
    if (el.closest) {
      // Generic ARIA "actionable item" roles (NOT site-specific): component libraries
      // (Ant Design, Material, Radix, …) render a Select/Combo dropdown as a DETACHED
      // portal whose option is `[role="option"]` inside `[role="listbox"]`, and the
      // trigger is `[role="combobox"]` — none native <select>/<option>. Retargeting to
      // these (instead of the volatile portal wrapper) lets the role-name/text/title
      // strategies below capture a STABLE selector that survives the portal re-render.
      const hit = el.closest(
        'button, a, [role="button"], [role="link"], [role="tab"], [role="menuitem"], ' +
        '[role="option"], [role="combobox"], [role="listbox"], [role="treeitem"], ' +
        '[role="menuitemcheckbox"], [role="menuitemradio"], [role="checkbox"], ' +
        '[role="radio"], [role="switch"], ' +
        '[data-testid], [aria-label], input, select, textarea, label, summary');
      if (hit) return hit;
    }
    // Fallback: climb past generic icon/wrapper nodes that carry no identity.
    let cur = el;
    for (let i = 0; i < 4 && cur && cur.parentElement && cur !== document.body; i++) {
      const tag = (cur.tagName || '').toLowerCase();
      const hasId = cur.id || (cur.getAttribute && (cur.getAttribute('data-testid') || cur.getAttribute('aria-label')));
      const generic = ['svg', 'path', 'g', 'use', 'i', 'span'].includes(tag) && !hasId;
      if (!generic) return cur;
      cur = cur.parentElement;
    }
    return cur || el;
  }

  function isSensitive(el) {
    const t = (el.getAttribute('type') || '').toLowerCase();
    const ac = (el.getAttribute('autocomplete') || '').toLowerCase();
    const n = (el.getAttribute('name') || '').toLowerCase();
    return t === 'password' || ac.includes('password') ||
           n.includes('password') || n.includes('otp') || n.includes('pin');
  }

  // ── General date-picker handling ──────────────────────────────────────────
  // Date pickers (ant-design, native, most libs) are recorded by capturing the
  // resulting input VALUE — not the calendar-cell clicks (which are picker
  // mechanics that don't replay across months/widgets). This generalises to any
  // date input whose .value is readable.
  function isDateInput(el) {
    if (!el || el.tagName !== 'INPUT') return false;
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (['date', 'datetime-local', 'month', 'week'].includes(type)) return true;
    const cls = (typeof el.className === 'string' ? el.className : '').toLowerCase();
    if (/calendar|datepicker|date-picker|picker-input/.test(cls)) return true;
    const ph = (el.getAttribute('placeholder') || '').toLowerCase();
    if (/dd|mm|yyyy|ngày|\\d{1,4}[\\/\\-.]\\d{1,2}/.test(ph)) return true;
    const al = (el.getAttribute('aria-label') || '').toLowerCase();
    if (al.includes('date') || al.includes('ngày')) return true;
    // Classic aspx (Telerik RadDatePicker, AjaxControlToolkit) name their visible
    // text box .../_dateInput or with a date-ish id/name; type stays "text".
    const idn = ((el.getAttribute('id') || '') + ' ' + (el.getAttribute('name') || '')).toLowerCase();
    return /dateinput|fromdate|todate|tu_?ngay|den_?ngay|ngaybatdau|ngayketthuc|ngay_|_ngay/.test(idn);
  }
  function inDatePopup(el) {
    // The POPUP containers only — NOT the picker WRAPPER. The Telerik RadDatePicker
    // visible input lives inside `.RadPicker` (the wrapper), so matching `.RadPicker`
    // here made recordDate() skip the real trigger field → the picked date was never
    // recorded (the exact BI/aspx bug). Match the calendar popup itself instead.
    return !!(el && el.closest && el.closest(
      '.ant-calendar, .ant-calendar-picker-container, .ant-picker-dropdown, .ant-picker-panel-container, ' +
      '.react-datepicker, .flatpickr-calendar, .MuiPickersPopper-root, .rc-calendar, ' +
      // Classic aspx: Telerik RadCalendar/RadDatePicker POPUP + AjaxControlToolkit.
      // The calendar table cells (td.rcWeekend etc.) and month-nav arrows live here;
      // recording their clicks is fatal on replay (hover-state classes + postback IDs).
      '.RadCalendar, .RadCalendarPopup, table.rcMainTable, [id*="_calendar"], .ajax__calendar'
    ));
  }
  // Value-based fallback: ANY non-sensitive text input whose value looks like a date
  // is a date field, even if its id/class/name doesn't match the heuristics above
  // (classic aspx names vary wildly). Robust across every picker widget.
  function looksLikeDate(el) {
    if (!el || el.tagName !== 'INPUT') return false;
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (type === 'password' || (el.getAttribute('autocomplete') || '') === 'one-time-code') return false;
    return /^\\s*\\d{1,4}[\\/\\-.]\\d{1,2}[\\/\\-.]\\d{1,4}\\s*$/.test(el.value || '');
  }
  function isDatePickerTrigger(el) {
    // The button/icon that OPENS a date-picker popup — clicking it is pure picker
    // mechanics; replay sets the value on the input directly, so suppress it.
    if (!el || !el.closest) return false;
    if (el.closest('[id*="popupButton"], [id*="_popup"], .rpFirstBtn, .rcCalPopup')) return true;
    const lbl = ((el.getAttribute && (el.getAttribute('aria-label') || el.getAttribute('title'))) || '').toLowerCase();
    return /open the calendar|calendar popup|mở lịch|chọn ngày/.test(lbl);
  }
  // Only the VISIBLE field the user interacts with is a real date input. Widgets like
  // Telerik RadDatePicker keep a hidden ISO mirror (e.g. id `_cbo_fromDate` = 2026-06-01
  // beside the visible `_cbo_fromDate_dateInput` = 03/06/2026); recording both yields a
  // duplicate date_field per picker. Skip hidden/zero-size inputs.
  function isVisibleInput(el) {
    if (!el) return false;
    if ((el.getAttribute('type') || '').toLowerCase() === 'hidden') return false;
    const st = (el.ownerDocument && el.ownerDocument.defaultView) ? el.ownerDocument.defaultView.getComputedStyle(el) : null;
    if (st && (st.display === 'none' || st.visibility === 'hidden')) return false;
    if (el.offsetParent === null && (!st || st.position !== 'fixed')) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }
  let __lastDateInput = null;
  const __dateRecorded = new WeakMap();
  function recordDate(el) {
    if (!el || !el.value) return;
    if (!isVisibleInput(el)) return;  // skip hidden postback mirrors (Telerik ISO field, etc.)
    if (inDatePopup(el)) return;  // popup-internal inputs are transient — capture the trigger field only
    if (__dateRecorded.get(el) === el.value) return;  // de-dup same value
    __dateRecorded.set(el, el.value);
    window.__agentopsRecordStep(JSON.stringify({
      action: 'input', selectors: getSelectors(el), value: el.value,
      sensitive: false, tags: ['date_field'], dynamic: true,
    }));
  }
  document.addEventListener('focusin', (e) => {
    if (isDateInput(e.target)) __lastDateInput = e.target;
  }, true);
  document.addEventListener('focusout', (e) => {
    if (isDateInput(e.target) || looksLikeDate(e.target)) recordDate(e.target);
  }, true);

  // ROOT-CAUSE capture for hover-revealed submenus. The recorder otherwise drops hover
  // as noise, so a click on a leaf inside a hover-opened submenu records ONLY the click
  // — and replay (with the submenu collapsed) can't find the leaf. Here, at click time
  // (the submenu is OPEN), compute the chain of disclosure TRIGGERS currently open
  // ABOVE the clicked element and emit a `hover` step for each, so replay re-opens the
  // submenu deterministically instead of guessing per-framework. Detection is GENERIC
  // W3C ARIA (aria-haspopup + aria-expanded="true") — every accessible menu library
  // (Ant Design rc-menu, MUI, Radix, Bootstrap 5, Telerik Kendo) qualifies with no
  // class names. Handles BOTH an in-DOM collapsed submenu (ancestor walk) AND a
  // body-level PORTAL popup (the leaf's popup links back to its trigger via
  // aria-controls/aria-owns or the popup's aria-labelledby — hop across the portal).
  function revealPath(el) {
    const trigs = [];
    const esc = (s) => (window.CSS && CSS.escape) ? CSS.escape(s) : s;
    const push = (t) => { if (t && t !== el && !t.contains(el) && trigs.indexOf(t) < 0) trigs.push(t); };
    let node = el.parentElement, guard = 0;
    while (node && node !== document.body && guard++ < 60) {
      if (node.matches && node.matches('[aria-haspopup]:not([aria-haspopup="false"])') &&
          node.getAttribute('aria-expanded') === 'true') push(node);
      else if (node.querySelector) {
        const c = node.querySelector(':scope > [aria-haspopup][aria-expanded="true"], :scope > * > [aria-haspopup][aria-expanded="true"]');
        if (c && !c.contains(el)) push(c);
      }
      // Portal hop: a body-level popup region linked to its owner trigger.
      const id = node.id;
      if (id) {
        let owner = document.querySelector('[aria-controls="' + esc(id) + '"], [aria-owns="' + esc(id) + '"]');
        if (!owner) { const lb = node.getAttribute && node.getAttribute('aria-labelledby'); if (lb) owner = document.getElementById(lb); }
        if (owner && !owner.contains(el)) { push(owner); node = owner.parentElement; continue; }
      }
      node = node.parentElement;
    }
    return trigs.reverse();  // outermost first — hover parent before child
  }

  document.addEventListener('click', (e) => {
    const raw = e.target;
    // Calendar-popup cell clicks AND the popup-open trigger are picker mechanics —
    // suppress them and capture the bound date input's VALUE instead (after the
    // widget commits it). Critical for classic aspx (Telerik) where day cells use
    // hover-state classes (td.rcHover) + positional selectors that never replay.
    if (inDatePopup(raw) || isDatePickerTrigger(raw)) {
      const di = (__lastDateInput && isDateInput(__lastDateInput)) ? __lastDateInput : null;
      if (di) setTimeout(() => recordDate(di), 80);
      return;
    }
    if (isDateInput(raw)) __lastDateInput = raw;
    const el = retarget(raw);
    if (!el || !el.tagName) return;
    // Checkbox/radio toggles are captured by the change handler (covers click
    // AND keyboard) — skip here to avoid recording a double-toggle on replay.
    const _it = (el.getAttribute && (el.getAttribute('type') || '').toLowerCase()) || '';
    if (el.tagName === 'INPUT' && (_it === 'checkbox' || _it === 'radio')) return;
    if (el.querySelector && el.querySelector('input[type="checkbox"], input[type="radio"]')) return;
    // Emit the reveal-hover chain (if `el` is inside a hover-opened submenu) BEFORE the
    // click, so replay re-opens the submenu deterministically. tags:['reveal'] keeps
    // these from the noise filter that drops ordinary hovers.
    try {
      revealPath(el).forEach((t) => {
        const sels = getSelectors(t);
        if (sels && sels.length) window.__agentopsRecordStep(JSON.stringify({
          action: 'hover', selectors: sels, value: null, sensitive: false, tags: ['reveal'],
        }));
      });
    } catch (_e) { /* reveal capture is best-effort, never blocks the click record */ }
    window.__agentopsRecordStep(JSON.stringify({
      action: 'click',
      selectors: getSelectors(el),
      value: null,
      sensitive: false,
    }));
  }, true);

  document.addEventListener('change', (e) => {
    const el = e.target;
    if (!el || !el.tagName) return;
    if (isDateInput(el) || looksLikeDate(el)) { recordDate(el); return; }
    const tag = el.tagName.toLowerCase();
    const itype = (el.getAttribute('type') || '').toLowerCase();
    if (tag === 'input' && (itype === 'checkbox' || itype === 'radio')) {
      // Record the toggle as a click on the VISIBLE control — libraries like
      // ant-design hide the real <input> and show a styled wrapper, so clicking
      // the hidden input on replay would not be actionable.
      let target = el;
      if (el.closest) {
        // Climb to the OUTER clickable wrapper (label), not the inner styled
        // span — closest() returns the nearest match, so the inner
        // .ant-checkbox span must NOT be in this list.
        const wrap = el.closest('label, .ant-checkbox-wrapper, .ant-radio-wrapper, [role="checkbox"], [role="radio"]');
        if (wrap) target = wrap;
      }
      window.__agentopsRecordStep(JSON.stringify({
        action: 'click', selectors: getSelectors(target), value: null,
        sensitive: false, tags: ['toggle'],
      }));
      return;
    }
    if (tag === 'select') {
      window.__agentopsRecordStep(JSON.stringify({
        action: 'select',
        selectors: getSelectors(el),
        value: el.value,
        sensitive: false,
      }));
    } else if (tag === 'input' || tag === 'textarea') {
      const sensitive = isSensitive(el);
      window.__agentopsRecordStep(JSON.stringify({
        action: 'input',
        selectors: getSelectors(el),
        value: sensitive ? null : el.value,
        sensitive: sensitive,
      }));
    }
  }, true);
})();
"""

# Noise actions to filter out during stop()
_NOISE_ACTIONS = frozenset({"hover", "focus", "scroll", "mousemove"})


class BrowserRecorder:
    """Records user interactions on a Playwright page as structured steps."""

    def __init__(self, page, *, recording_id: str, tenant_id: str, agent_id: str):
        self._page = page
        self._context = page.context
        self.recording_id = recording_id
        self.tenant_id = tenant_id
        self.agent_id = agent_id
        self._steps: list[dict] = []
        self._started = False
        self._pages: list = [page]  # index 0 = main page
        # Live step hook — set by the WS endpoint to push each captured step to
        # the client. Must NOT be wired by reassigning _on_js_step: that method
        # is already bound into the page via expose_function() before the WS
        # connects, so a later reassignment is ignored by the JS binding.
        self.on_step: Callable[[dict], Awaitable[None]] | None = None

    def _record(self, step: dict) -> None:
        """Append a step (assigning a running seq) and push it live if hooked.

        Called from both async JS handlers and sync Playwright event handlers,
        so the live emit is scheduled as a task to stay sync-safe.
        """
        step["seq"] = len(self._steps)
        step.setdefault("timeout_seconds", 30)
        step.setdefault("dynamic", False)
        step.setdefault("sensitive", False)
        step.setdefault("page_index", 0)
        self._steps.append(step)
        if self.on_step:
            try:
                asyncio.get_running_loop().create_task(self.on_step(step))
            except RuntimeError:
                pass

    async def start(self) -> None:
        """Register event handlers and inject recording JS."""
        self._page.on("framenavigated", self._on_navigate)
        self._page.on("download", self._on_download)
        # Multi-tab: listen for new pages at context level
        self._context.on("page", self._on_new_page)
        await self._page.expose_function("__agentopsRecordStep", self._on_js_step)
        await self._page.add_init_script(script=_RECORDER_JS)
        # Inject into current page immediately
        try:
            await self._page.evaluate(_RECORDER_JS)
        except Exception:
            pass
        self._started = True
        # Capture the starting page as the first navigate step. The user is often
        # already on the target (authenticated) page when recording begins, so no
        # framenavigated event fires — without this, replay starts on about:blank
        # and step 0 ("click …") fails with "selector not found". Recording the
        # initial URL makes replay open the right page before the first interaction.
        try:
            start_url = self._page.url
        except Exception:
            start_url = None
        if isinstance(start_url, str) and start_url and not start_url.startswith("about:"):
            self._record({
                "action": "navigate",
                "selectors": [],
                "value": None,
                "url": start_url,
                "page_index": 0,
                "sensitive": False,
                "description_auto": f"Mở trang: {start_url[:60]}",
            })

    def _on_new_page(self, new_page) -> None:
        """Track new tab/popup."""
        page_index = len(self._pages)
        self._pages.append(new_page)
        url = new_page.url or ""
        self._record({
            "action": "new_page",
            "selectors": [],
            "value": None,
            "url": url,
            "page_index": page_index,
            "sensitive": False,
            "description_auto": f"Tab mới #{page_index}: {url[:60]}",
        })
        # Inject recorder JS into new page and listen for navigation
        new_page.on("framenavigated", lambda frame: self._on_navigate_indexed(frame, page_index))
        new_page.on("close", lambda: self._on_page_close(page_index))

        async def _inject():
            try:
                await new_page.expose_function("__agentopsRecordStep", lambda raw: self._on_js_step_indexed(raw, page_index))
                await new_page.add_init_script(script=_RECORDER_JS)
                await new_page.evaluate(_RECORDER_JS)
            except Exception:
                pass

        import asyncio
        try:
            asyncio.get_running_loop().create_task(_inject())
        except RuntimeError:
            pass

    def _on_page_close(self, page_index: int) -> None:
        """Record page close event."""
        self._record({
            "action": "close_page",
            "selectors": [],
            "value": None,
            "page_index": page_index,
            "sensitive": False,
            "description_auto": f"Đóng tab #{page_index}",
        })

    def _on_navigate_indexed(self, frame, page_index: int) -> None:
        """Capture navigation on non-main pages."""
        if page_index < len(self._pages) and frame != self._pages[page_index].main_frame:
            return
        url = frame.url
        if not url or url == "about:blank":
            return
        domain = urlparse(url).netloc or url
        self._record({
            "action": "navigate",
            "selectors": [],
            "value": None,
            "url": url,
            "page_index": page_index,
            "sensitive": False,
            "description_auto": f"Chuyển hướng tới {domain}",
        })

    def _on_navigate(self, frame) -> None:
        """Capture navigation events (main frame only)."""
        if frame != self._page.main_frame:
            return
        url = frame.url
        if not url or url == "about:blank":
            return
        domain = urlparse(url).netloc or url
        self._record({
            "action": "navigate",
            "selectors": [],
            "value": None,
            "url": url,
            "page_index": 0,
            "sensitive": False,
            "description_auto": f"Chuyển hướng tới {domain}",
        })

    def _on_download(self, download) -> None:
        """Capture download events.

        A download is almost always triggered by the click we just recorded.
        Merge that click's selectors into the download step (so replay clicks
        the trigger inside expect_download) and drop the now-redundant click —
        otherwise the download step has no target and replay can't fire it.
        """
        filename = download.suggested_filename or "unknown"
        trigger_selectors: list[dict] = []
        if self._steps:
            last = self._steps[-1]
            if last.get("action") == "click" and last.get("selectors"):
                trigger_selectors = last.get("selectors")
                self._steps.pop()  # download step subsumes this click
        self._record({
            "action": "download",
            "selectors": trigger_selectors,
            "value": None,
            "filename_pattern": filename,
            "sensitive": False,
            "tags": [] if trigger_selectors else ["likely_download"],
            "description_auto": f"Tải xuống tệp \"{filename}\"",
        })

    async def _on_js_step(self, raw: str) -> None:
        """Receive step events from injected JS."""
        import json as _json
        try:
            step = _json.loads(raw)
        except Exception:
            return
        action = step.get("action", "")
        if action in _NOISE_ACTIONS:
            return
        # Build description_auto
        selectors = step.get("selectors", [])
        label = _extract_label(selectors)
        desc = _make_description(action, label, step.get("value"))
        step["description_auto"] = desc
        step["page_index"] = 0
        self._record(step)

    async def _on_js_step_indexed(self, raw: str, page_index: int) -> None:
        """Receive step events from injected JS on non-main pages."""
        import json as _json
        try:
            step = _json.loads(raw)
        except Exception:
            return
        action = step.get("action", "")
        if action in _NOISE_ACTIONS:
            return
        selectors = step.get("selectors", [])
        label = _extract_label(selectors)
        desc = _make_description(action, label, step.get("value"))
        step["description_auto"] = desc
        step["page_index"] = page_index
        self._record(step)

    async def stop(self) -> list[dict]:
        """Stop recording, renumber steps, validate, and return."""
        self._started = False
        # Filter noise — but KEEP a reveal-tagged hover: it's the deliberate
        # submenu-open hover the click handler emitted so replay can re-reveal a
        # hover-opened submenu deterministically (not an incidental mouse-move).
        steps = [
            s for s in self._steps
            if s.get("action") not in _NOISE_ACTIONS
            or (s.get("action") == "hover" and "reveal" in (s.get("tags") or []))
        ]
        # Renumber seq from 0
        for i, s in enumerate(steps):
            s["seq"] = i
            s.setdefault("timeout_seconds", 30)
            s.setdefault("dynamic", False)
            s.setdefault("sensitive", False)
            s.setdefault("page_index", 0)
        # Validate
        jsonschema.validate(steps, RECORDED_STEPS_ARRAY_SCHEMA)
        return steps


def _extract_label(selectors: list[dict]) -> str:
    """Extract best human-readable label from selectors."""
    for s in selectors:
        if s["strategy"] in ("aria-label", "text"):
            return s["value"][:60]
        if s["strategy"] == "data-testid":
            return s["value"]
    return ""


def _make_description(action: str, label: str, value: str | None) -> str:
    """Generate Vietnamese-first auto-description."""
    q = f"\"{label}\"" if label else ""
    if action == "click":
        return f"Click nút {q}".strip() if q else "Click phần tử"
    if action == "input":
        return f"Nhập vào trường {q}".strip() if q else "Nhập dữ liệu"
    if action == "select":
        return f"Chọn giá trị trong {q}".strip() if q else "Chọn giá trị"
    if action == "navigate":
        return f"Chuyển hướng tới {label}" if label else "Chuyển hướng"
    if action == "download":
        return f"Tải xuống tệp {q}".strip() if q else "Tải xuống tệp"
    if action == "hover":
        return f"Di chuột để mở menu {q}".strip() if q else "Di chuột mở menu"
    return f"{action} {q}".strip()
