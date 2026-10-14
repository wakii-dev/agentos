"""Selector-robustness helpers shared by the replay engine.

A recorded CSS selector can bake in VOLATILE component-state classes — classes a UI
library toggles for transient state: Ant Design ``ant-select-open`` /
``ant-select-show-search`` / ``ant-select-focused``, an active-tab class, Telerik
``rmFocused`` / ``rcHover``, … . They exist only in the captured moment, so on replay
(the widget now in a different state) a selector that includes them MISSES.

The capture side (``recording_engine.py::isVolatileClass``, JS, runs in the browser)
already strips these from NEW recordings. This module is the Python mirror used at REPLAY
time to RECOVER an ALREADY-RECORDED selector by stripping the same tokens before retrying —
so an existing recording need not be re-taught (the load-bearing fix for the
"Selector not found" replay failure on Ant Design multi-selects).

Keep the state-word list in sync with the JS ``isVolatileClass`` in ``recording_engine.py``
(the two cannot literally share code — one runs in the browser, one in the replay process).
"""
from __future__ import annotations

import re

# A class is volatile if ANY kebab SEGMENT is a transient UI-state word — so this matches a
# bare ``open`` AND a library-prefixed ``ant-select-open`` / ``ant-select-show-search``.
# (The capture regex in recording_engine.py:31 uses the SAME word list — keep them in sync.)
# Structural/config classes (``ant-select-multiple``, ``ant-select-allow-clear``,
# ``ant-select-selection-overflow``) carry no state word and are deliberately KEPT.
_STATE_WORDS = (
    "hover|focus|focused|active|selected|pressed|open|show|expanded|collapsed|"
    "highlight|highlighted|dragging|disabled"
)
_VOLATILE_KEBAB = re.compile(rf"(?:^|-)(?:{_STATE_WORDS})(?:-|$)", re.IGNORECASE)
# camelCase variants (Telerik rmFocused, rcHover, …): a lowercase letter then a state word.
_VOLATILE_CAMEL = re.compile(
    r"[a-z](?:Hover|Focused|Active|Selected|Pressed|Expanded|Collapsed|Highlighted|Over|Out)$"
)

# A ``.class`` token inside a CSS selector (kebab/underscore class names; CSS-escaped
# names with backslashes are left untouched — they never carry these state words).
_CLASS_TOKEN = re.compile(r"\.(-?[A-Za-z_][A-Za-z0-9_-]*)")


def is_volatile_class(cls: str) -> bool:
    """True iff ``cls`` is a transient UI-state class (kebab-prefixed OR camelCase)."""
    return bool(_VOLATILE_KEBAB.search(cls) or _VOLATILE_CAMEL.search(cls))


def strip_volatile_css_classes(css: str) -> str:
    """Remove ``.<volatile-state-class>`` tokens from a CSS selector, keep its structure.

    e.g. ``div.ant-select.ant-select-open.ant-select-show-search > div.ant-select-selector``
    → ``div.ant-select > div.ant-select-selector``. The tag, ``:nth-of-type(n)``,
    combinators (`` > ``) and every NON-volatile class are preserved, so the result still
    identifies the SAME element once it has left the transient state. Returns the input
    unchanged when it carries no volatile class (caller can skip a no-op retry).
    """
    if not css or "." not in css:
        return css

    def _drop(m: "re.Match[str]") -> str:
        return "" if is_volatile_class(m.group(1)) else m.group(0)

    return _CLASS_TOKEN.sub(_drop, css)
