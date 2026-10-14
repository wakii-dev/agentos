"""Selector resolution for replay (TD-0035: extracted VERBATIM from replay_engine.py).

Locator building + actionable-pick + priority resolution + volatile-class recovery.
Re-exported by ``services.runtime.replay_engine`` so existing imports stay unchanged.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time

from ..selector_lib import strip_volatile_css_classes

logger = logging.getLogger(__name__)


# Volatile-class recovery (see ``_resolve_locator``) only proceeds when the stripped
# selector is still near-unique, so we never silently click the wrong one of many matches.
_MAX_RECOVERED_MATCHES = 5

# The LAST (target) segment of a ``a > b > c`` css selector must carry a distinguishing
# token — a class (``.x``), id (``#x``), attribute (``[..]``) or ``:nth-of-type`` — for a
# volatile-class relaxation to be a SAFE re-identification of the SAME node (not a bare-tag
# guess). Matches any of those tokens anywhere in the final segment.
_SPECIFIC_TOKEN_RE = re.compile(r"[.#\[]|:nth-")

def _selector_still_specific(css: str) -> bool:
    """True iff the css selector's TARGET (last combinator segment) still carries a
    distinguishing token after volatile-class stripping — so retrying it relaxes the SAME
    element rather than guessing among many bare-tag matches. A pure-tag residue
    (``div`` / ``div > span``) returns False (recovery is skipped). Library-agnostic, pure."""
    if not css or not css.strip():
        return False
    # The target is the last segment after a child/descendant/sibling combinator.
    last = re.split(r"\s*[>~+]\s*|\s+", css.strip())[-1]
    return bool(_SPECIFIC_TOKEN_RE.search(last))

def _build_locator(page, strategy: str, value: str):
    """Map a recorded selector to a Playwright locator matching ALL candidates
    (no ``.first``) so the caller can disambiguate among multiple matches."""
    if strategy == "data-testid":
        return page.get_by_test_id(value)
    if strategy == "aria-label":
        return page.get_by_label(value)
    if strategy == "role-name":
        parts = value.split("=", 1)
        role = parts[0] if parts else "button"
        name = parts[1] if len(parts) > 1 else ""
        return page.get_by_role(role, name=name)
    if strategy == "text":
        return page.get_by_text(value, exact=False)
    if strategy == "css":
        return page.locator(value)
    return None

async def _pick_actionable(loc_all, *, prefer_enabled: bool, timeout_ms: int, occurrence: int = 0):
    """Pick the best actionable element among ``loc_all`` matches.

    Portal toolbars often render several buttons sharing one class chain (e.g.
    refresh / settings / export), so a recorded class-only selector is
    ambiguous and ``.first`` may land on a permanently-disabled sibling. We
    prefer the first *visible* match and, for click/download actions, the first
    visible *and enabled* one. Polls until ``timeout_ms`` so a button that only
    enables after an async result-load is still caught.

    ``occurrence`` selects the Nth eligible (visible[, enabled]) match instead of
    the first — used when the SAME ambiguous selector is filled more than once in
    a recording (e.g. a from/to date-range whose two pickers share one class), so
    the second fill targets the second picker rather than overwriting the first.
    ``occurrence`` clamps to the last eligible match, so it never makes a
    previously-working single-match step fail. Returns ``None`` if nothing
    visible appears in time."""
    deadline = time.time() + max(timeout_ms, 1000) / 1000.0
    last_visible = None
    while True:
        try:
            count = await loc_all.count()
        except Exception:
            count = 0
        eligible: list = []
        for i in range(min(count, 30)):
            cand = loc_all.nth(i)
            try:
                if not await cand.is_visible():
                    continue
            except Exception:
                continue
            if last_visible is None:
                last_visible = cand
            if prefer_enabled:
                try:
                    if not await cand.is_enabled():
                        continue
                except Exception:
                    continue
            eligible.append(cand)
            # Return as soon as we have enough to satisfy the requested occurrence
            # (occurrence=0 keeps the original "first eligible" fast path).
            if len(eligible) > occurrence:
                return eligible[occurrence]
        if time.time() >= deadline:
            if eligible:
                return eligible[min(occurrence, len(eligible) - 1)]
            return last_visible
        await asyncio.sleep(0.25)

async def _resolve_locator(page, selectors: list[dict], timeout_ms: int, *, prefer_enabled: bool = False, occurrence: int = 0):
    """Try selectors in priority order, return (locator, strategy_used) or (None, None)."""
    for sel in selectors:
        strategy = sel["strategy"]
        value = sel["value"]
        try:
            loc_all = _build_locator(page, strategy, value)
            if loc_all is None:
                continue
            loc = await _pick_actionable(loc_all, prefer_enabled=prefer_enabled, timeout_ms=timeout_ms, occurrence=occurrence)
            if loc is None:
                continue
            return loc, strategy
        except Exception:
            continue

    # ── Recovery: stale VOLATILE-STATE-CLASS selector ───────────────────────────
    # A recorded css selector can bake in transient component-state classes
    # (Ant Design ``ant-select-open`` / ``ant-select-show-search`` / ``*-focused``, an
    # active-tab class, Telerik ``rmFocused``/``rcHover``…) that exist ONLY in the captured
    # moment — on replay the widget is in another state so the selector misses (the
    # "Selector not found at step N" on a multi-select trigger). Retry each css selector with
    # those tokens stripped: the result identifies the SAME element out of its transient
    # state. Generic to any component library (not ant-specific) and SAFE — it only relaxes
    # the recorded selector, never guesses a different node (an honest miss stays a miss).
    for sel in selectors:
        if sel.get("strategy") != "css":
            continue
        stripped = strip_volatile_css_classes(sel.get("value", ""))
        if not stripped or stripped == sel.get("value"):
            continue
        # SAFETY (never click a DIFFERENT node): a relaxation is only legitimate if the
        # stripped selector is still SPECIFIC. Stripping every class off a node can leave a
        # bare tag chain (``div`` / ``div > span``) that matches many unrelated elements;
        # picking the "first actionable" of those WOULD be guessing a different node. Require
        # the stripped selector to retain a distinguishing token — a class, id, attribute, or
        # ``:nth-of-type`` — on its LAST (target) segment; else skip recovery (an honest miss
        # stays a miss). Generic, library-agnostic.
        if not _selector_still_specific(stripped):
            continue
        try:
            loc_all = page.locator(stripped)
            # A relaxation that still matches MANY nodes is ambiguous — the recorded selector
            # was document-unique by construction (recording_engine.uniqueCss), so a recovered
            # one resolving to a large set means we lost the target's identity. Cap it: recover
            # only when the stripped selector is near-unique (≤ a small candidate set), so we
            # never silently click the wrong one of dozens.
            try:
                match_count = await loc_all.count()
            except Exception:
                match_count = 0
            if match_count > _MAX_RECOVERED_MATCHES:
                continue
            loc = await _pick_actionable(
                loc_all, prefer_enabled=prefer_enabled,
                timeout_ms=min(timeout_ms, 5000), occurrence=occurrence,
            )
            if loc is not None:
                logger.info("replay: recovered stale volatile-class selector %r → %r",
                            sel.get("value"), stripped)
                return loc, "css-volatile-recovered"
        except Exception:
            continue
    return None, None

async def _resolve_present(page, selectors: list[dict]):
    """Resolve to the first element matching any selector that EXISTS in the DOM,
    **visible or not**. Used for the hover-menu recovery: a collapsed submenu leaf
    (Telerik RadMenu, dropdowns) is display:none until its parent is hovered, so
    the visibility-gated `_resolve_locator` returns None and we never get a handle
    to reveal it. This gives us that handle so `_reveal_menu_ancestors` can hover
    the chain open."""
    for sel in selectors:
        try:
            loc_all = _build_locator(page, sel["strategy"], sel["value"])
            if loc_all is None:
                continue
            loc = loc_all.first
            if await loc.count() > 0:
                return loc
        except Exception:
            continue
    return None
