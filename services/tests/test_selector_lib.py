"""Tests for replay-side volatile-state-class stripping (selector recovery).

The recorded selector for the user-reported "Selector not found at step 4" was a
multi-select trigger captured WHILE OPEN:
    div.ant-select.ant-select-multiple.ant-select-allow-clear.ant-select-open.ant-select-show-search
      > div.ant-select-selector > div.ant-select-selection-overflow
On replay the dropdown is closed (no ``ant-select-open`` / ``ant-select-show-search``), so
the as-captured selector misses. ``strip_volatile_css_classes`` recovers it by removing the
transient state classes while keeping the structural ones.
"""

from __future__ import annotations

from services.runtime.selector_lib import is_volatile_class, strip_volatile_css_classes

_STEP4 = (
    "div.ant-select.ant-select-multiple.ant-select-allow-clear.ant-select-open"
    ".ant-select-show-search > div.ant-select-selector > div.ant-select-selection-overflow"
)


def test_strips_ant_select_state_classes_keeps_structure():
    out = strip_volatile_css_classes(_STEP4)
    # volatile state classes gone
    assert "ant-select-open" not in out
    assert "ant-select-show-search" not in out
    # structural/config classes kept
    assert "ant-select-multiple" in out
    assert "ant-select-allow-clear" in out
    assert "ant-select-selection-overflow" in out
    # structure (combinators, child selectors) intact
    assert out == (
        "div.ant-select.ant-select-multiple.ant-select-allow-clear"
        " > div.ant-select-selector > div.ant-select-selection-overflow"
    )


def test_is_volatile_class_prefixed_state_words():
    # library-prefixed state classes → volatile
    assert is_volatile_class("ant-select-open")
    assert is_volatile_class("ant-select-show-search")
    assert is_volatile_class("ant-select-focused")
    assert is_volatile_class("ant-tabs-tab-active")
    # bare state words (the original whole-word behaviour) still volatile
    assert is_volatile_class("open")
    assert is_volatile_class("selected")
    # camelCase (Telerik) still volatile
    assert is_volatile_class("rmFocused")
    assert is_volatile_class("rcHover")


def test_is_volatile_class_keeps_structural():
    # structural / config classes carry no state word → kept
    assert not is_volatile_class("ant-select")
    assert not is_volatile_class("ant-select-multiple")
    assert not is_volatile_class("ant-select-allow-clear")
    assert not is_volatile_class("ant-select-selector")
    assert not is_volatile_class("ant-select-selection-overflow")
    assert not is_volatile_class("btn-primary")
    assert not is_volatile_class("col-md-6")


def test_noop_when_no_volatile_class():
    css = "div.ant-table > table > tbody > tr:nth-of-type(2)"
    assert strip_volatile_css_classes(css) == css


def test_keeps_structural_strips_state_in_compound():
    # Ant renders a selected menu item as TWO classes: structural + state. The state class
    # drops, the structural one stays.
    assert (
        strip_volatile_css_classes("li.ant-menu-item.ant-menu-item-selected")
        == "li.ant-menu-item"
    )


def test_no_dot_selector_unchanged():
    assert strip_volatile_css_classes("button") == "button"
    assert strip_volatile_css_classes("") == ""


def test_recovery_specificity_guard():
    """A volatile-class relaxation must only proceed when the TARGET segment is still
    specific — else it would guess among many bare-tag matches (never click a different
    node)."""
    from services.runtime.replay_engine import _selector_still_specific as spec

    # The step-4 case strips to a still-classed chain → recovery allowed.
    assert spec(strip_volatile_css_classes(_STEP4)) is True
    assert spec("li.ant-menu-item") is True
    assert spec("button.btn.btn-primary") is True
    assert spec("a.rmLink") is True
    assert spec("div#main > input[name='x']") is True
    assert spec("tr:nth-of-type(2)") is True
    # A class-less residue (a bare tag or tag chain) → recovery refused (honest miss).
    assert spec("div") is False
    assert spec("div > span") is False
    assert spec("") is False
    assert spec(strip_volatile_css_classes("div.ant-select-open.ant-select-focused")) is False


def test_js_python_volatile_wordlist_in_sync():
    """The JS ``isVolatileClass`` (capture side, in ``recording_engine.py``) and the Python
    mirror (``selector_lib``) MUST carry the IDENTICAL state-word lists — they cannot share
    code (one runs in the browser), so a drift would let the capture strip a class the replay
    recovery keeps (or vice-versa). Extract both and assert equality (guards the manual sync)."""
    import re

    from services.runtime import recording_engine, selector_lib

    js = recording_engine._RECORDER_JS
    # JS kebab: /(^|-)(word|word|…)(-|$)/i   ;   JS camel: /[a-z](Word|Word|…)$/
    js_kebab = re.search(r"\(\^\|-\)\(([a-z|]+)\)\(-\|\$\)", js)
    js_camel = re.search(r"\[a-z\]\(([A-Za-z|]+)\)\$", js)
    assert js_kebab is not None and js_camel is not None, "JS isVolatileClass regex not found"

    assert js_kebab.group(1) == selector_lib._STATE_WORDS, "kebab state-word lists drifted"
    # The camel alternation lives inside the Python regex pattern — extract + compare the set.
    py_camel = re.search(r"\(\?:([A-Za-z|]+)\)\$", selector_lib._VOLATILE_CAMEL.pattern)
    assert py_camel is not None
    assert set(js_camel.group(1).split("|")) == set(py_camel.group(1).split("|")), \
        "camelCase state-word lists drifted"
