"""Menu/disclosure reveal helpers for replay (TD-0035: extracted VERBATIM from replay_engine.py).

Generic W3C-ARIA hover/click reveal of collapsed menus & disclosures so a recorded
leaf click can resolve. Re-exported by ``services.runtime.replay_engine``.
"""
from __future__ import annotations

from .resolve import _resolve_present


async def _reveal_menu_ancestors(page, loc, timeout_ms: int) -> None:
    """Expand a collapsed hover-menu so a submenu item becomes clickable.

    Recordings capture only the final click on a menu leaf — never the hovers
    that reveal it (the recorder treats hover as noise). So a Telerik RadMenu /
    Bootstrap dropdown / CSS ``:hover`` menu item is ``display:none`` at replay
    time and the click fails. We walk the leaf's ancestor menu-item chain and
    hover each trigger (outermost first) so the submenu expands down to the leaf.
    Real Playwright hover fires both JS ``onmouseover`` handlers and CSS
    ``:hover``; a synthetic-event dispatch is the fallback. Best-effort, non-fatal.
    """
    try:
        if await loc.is_visible():
            return  # already visible — nothing to expand
    except Exception:
        pass
    try:
        # Tag each ancestor disclosure TRIGGER so we can hover them as real targets.
        n = await loc.evaluate(
            """el => {
                // GENERIC reveal-trigger chain (outermost first). Detection is by W3C
                // ARIA — the disclosure contract EVERY accessible menu/dropdown/cascader
                // implements the SAME way regardless of library (Ant Design rc-menu, MUI,
                // Radix, Headless UI, Bootstrap 5, Telerik Kendo): a parent that opens a
                // child level declares aria-haspopup, OR is aria-expanded and not yet
                // expanded. NO framework class names — so a new portal's menu needs no
                // code change as long as it is accessible. A non-ARIA legacy fallback is
                // tried LAST for old portals that ship zero ARIA.
                const out = [];
                const seen = new Set();
                const isTrig = (e) =>
                    e && e.matches &&
                    e.matches('[aria-haspopup]:not([aria-haspopup="false"]), [aria-expanded]') &&
                    e.getAttribute('aria-expanded') !== 'true';
                const add = (t) => {
                    if (t && t !== el && !t.contains(el) && !seen.has(t)) { seen.add(t); out.push(t); }
                };
                // Walk ancestors; the trigger is the ancestor itself, or its header child
                // that declares the popup (Ant Design puts aria-haspopup on the submenu
                // TITLE, a child of the submenu li — this reaches it generically).
                let node = el.parentElement;
                while (node && node !== document.body) {
                    if (isTrig(node)) add(node);
                    else {
                        const child = node.querySelector(
                            ':scope > [aria-haspopup]:not([aria-haspopup="false"]), :scope > [aria-expanded], ' +
                            ':scope > * > [aria-haspopup]:not([aria-haspopup="false"])');
                        if (isTrig(child)) add(child);
                    }
                    node = node.parentElement;
                }
                out.reverse();  // ancestor walk is innermost-first → hover OUTERMOST first
                if (!out.length) {
                    // Non-ARIA LEGACY fallback ONLY (old portals with zero ARIA).
                    const legacy = 'li.rmItem, li.dropdown, .dropdown-submenu, li.nav-item, li.rmRootItem';
                    let li = el.closest(legacy);
                    while (li) {
                        const a = li.querySelector(':scope > a, :scope > .rmLink, :scope > .dropdown-toggle') || li;
                        if (a && a !== el) out.unshift(a);
                        const par = li.parentElement;
                        li = par ? par.closest(legacy) : null;
                    }
                }
                out.forEach((a, i) => a.setAttribute('data-aops-menu', String(i)));
                return out.length;
            }"""
        )
        for i in range(int(n or 0)):
            sel = f'[data-aops-menu="{i}"]'
            try:
                await page.locator(sel).first.hover(timeout=min(timeout_ms, 4000))
            except Exception:
                # Real hover couldn't reach it yet — dispatch synthetic hover events.
                await page.evaluate(
                    """s => { const a = document.querySelector(s);
                        if (a) ['pointerover','mouseover','mouseenter'].forEach(
                            t => a.dispatchEvent(new MouseEvent(t, {bubbles: true, cancelable: true}))); }""",
                    sel,
                )
            await page.wait_for_timeout(200)  # let the submenu render before the next hop
    except Exception:
        pass

async def _reveal_lazy_menu_popups(page, selectors: list[dict], timeout_ms: int) -> bool:
    """Reveal a submenu whose items are rendered into a LAZY PORTAL only on hover.

    The ancestor-walk reveal (``_reveal_menu_ancestors``) needs a DOM handle to the
    leaf so it can hover UP the chain — but a HORIZONTAL/menubar menu can render its
    submenu items into a body-level popup that does NOT exist in the DOM until the
    top-level trigger is hovered. So the leaf is absent entirely
    (``_resolve_present`` returns None) and there is nothing to walk from.

    Last resort: hover each VISIBLE disclosure trigger — detected GENERICALLY by W3C
    ARIA (``aria-haspopup`` / collapsed ``aria-expanded``), so ANY accessible menu
    library qualifies with no per-framework class names — then re-check after each
    hover whether the recorded target now resolves; stop as soon as it appears
    (leaving that popup open for the caller to click). Best-effort, bounded, never
    fatal — it can only turn an otherwise-certain "Selector not found" into a
    success, never break a working step. Returns True if the target became present."""
    try:
        n = await page.evaluate(
            """() => {
                // GENERIC: any visible element that declares a popup (aria-haspopup) or is
                // an un-expanded disclosure (aria-expanded="false"). No framework classes.
                const sel = '[aria-haspopup]:not([aria-haspopup="false"]), [aria-expanded="false"]';
                const seen = new Set();
                const trigs = Array.from(document.querySelectorAll(sel)).filter(e => {
                    const r = e.getBoundingClientRect();
                    if (r.width <= 0 || r.height <= 0) return false;  // visible only
                    if (seen.has(e)) return false; seen.add(e); return true;
                });
                trigs.forEach((t, i) => t.setAttribute('data-aops-trig', String(i)));
                return trigs.length;
            }"""
        )
        for i in range(int(n or 0)):
            s = f'[data-aops-trig="{i}"]'
            try:
                await page.locator(s).first.hover(timeout=min(timeout_ms, 3000))
            except Exception:
                await page.evaluate(
                    """s => { const a = document.querySelector(s);
                        if (a) ['pointerover','mouseover','mouseenter'].forEach(
                            t => a.dispatchEvent(new MouseEvent(t, {bubbles: true, cancelable: true}))); }""",
                    s,
                )
            await page.wait_for_timeout(250)  # let the lazy popup render
            if await _resolve_present(page, selectors) is not None:
                return True  # target appeared — leave this popup open for the click
    except Exception:
        pass
    return False

async def _reveal_collapsed_ancestors(page, loc, timeout_ms: int) -> None:
    """Expand a collapsed CLICK-disclosure so a hidden target becomes visible.

    Complements ``_reveal_menu_ancestors`` (which HOVERS hover-menus): many disclosures
    open only on CLICK — an accordion / collapse panel, a tab whose panel is hidden, an
    inline menu, or a native ``<details>``. The recorder captures only the final click on
    the leaf, never the click that expanded its container, so on replay the leaf is
    ``display:none`` and the resolve misses it. This is the click-side twin of the
    hover-reveal — the "missing element detector" for collapsed containers.

    Detection is GENERIC W3C ARIA (``aria-expanded`` togglers, ``aria-controls`` owners,
    ``role=tab`` → hidden ``role=tabpanel``) plus the native ``<details>`` element — NO
    framework class names, so ANY accessible portal (Ant Design, MUI, Radix, Bootstrap,
    Headless UI, Kendo) qualifies with no code change. We only expand disclosures on the
    PATH TO the target (its ancestors or their controllers), never arbitrary toggles —
    the same discipline as the hover reveal, so it can only turn an otherwise-certain
    miss into a hit, never mis-navigate. Best-effort, bounded, never fatal."""
    try:
        if await loc.is_visible():
            return  # already visible — nothing to expand
    except Exception:
        pass
    try:
        n = await loc.evaluate(
            """el => {
                const out = [];
                const seen = new Set();
                const add = (t) => { if (t && t !== el && !seen.has(t)) { seen.add(t); out.push(t); } };
                const doc = el.ownerDocument;
                const win = doc.defaultView || window;
                const esc = (s) => (win.CSS && win.CSS.escape) ? win.CSS.escape(s) : s;
                const isHidden = (e) => {
                    if (!e || !e.getBoundingClientRect) return false;
                    const r = e.getBoundingClientRect();
                    if (r.width > 0 && r.height > 0) return false;
                    const st = win.getComputedStyle(e);
                    return st && (st.display === 'none' || st.visibility === 'hidden');
                };
                // Walk ancestors; for each collapsed disclosure ON THE PATH, tag the
                // element to CLICK to open it (a native <details>/<summary>, a self-
                // toggling aria-expanded="false" node, an accordion header referencing
                // the ancestor via aria-controls, or a tab controlling a hidden tabpanel).
                let node = el.parentElement;
                let guard = 0;
                while (node && node !== doc.body && guard++ < 60) {
                    if (node.tagName === 'DETAILS' && !node.open) {
                        add(node.querySelector(':scope > summary') || node);
                    }
                    if (node.getAttribute && node.getAttribute('aria-expanded') === 'false') {
                        add(node);
                    }
                    if (node.id) {
                        const owner = doc.querySelector('[aria-controls~="' + esc(node.id) + '"]');
                        if (owner && owner.getAttribute('aria-expanded') === 'false') add(owner);
                        if (node.getAttribute('role') === 'tabpanel' && isHidden(node)) {
                            const tab = doc.querySelector('[role="tab"][aria-controls~="' + esc(node.id) + '"]');
                            if (tab) add(tab);
                        }
                    }
                    node = node.parentElement;
                }
                out.reverse();  // innermost-first ancestor walk → OPEN outermost first
                out.forEach((a, i) => a.setAttribute('data-aops-expand', String(i)));
                return out.length;
            }"""
        )
        for i in range(int(n or 0)):
            sel = f'[data-aops-expand="{i}"]'
            trig = page.locator(sel).first
            # A <details> without a <summary> can't be toggled by a click — open it directly.
            try:
                await trig.evaluate("el => { if (el.tagName === 'DETAILS') el.open = true; }")
            except Exception:
                pass
            try:
                await trig.click(timeout=min(timeout_ms, 4000))
            except Exception:
                try:
                    await trig.click(timeout=min(timeout_ms, 3000), force=True)
                except Exception:
                    pass
            await page.wait_for_timeout(200)  # let the panel expand before the next hop
    except Exception:
        pass
