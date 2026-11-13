"""pick_stable(items, seed): deterministic sha256-based pick (spec ams-w1-auto-access-monitor R-3)."""
from __future__ import annotations

import subprocess
import sys

from services.runtime.specs.expr_engine import SAFE_FUNCTION_DOCS, SAFE_FUNCTIONS, evaluate
from services.runtime.specs.expr_text import _pick_stable

ITEMS = ["an", "binh", "chi"]


def test_registered_with_docs():
    assert SAFE_FUNCTIONS["pick_stable"] is _pick_stable
    assert "pick_stable" in SAFE_FUNCTION_DOCS


def test_empty_or_non_list_is_none():
    assert _pick_stable([], "AMS-1") is None
    assert _pick_stable(None, "AMS-1") is None
    assert evaluate("pick_stable([], 'AMS-1')", {}) is None


def test_same_seed_same_pick_and_across_processes():
    first = _pick_stable(ITEMS, "AMS-42")
    assert all(_pick_stable(list(ITEMS), "AMS-42") == first for _ in range(20))
    code = ("from services.runtime.specs.expr_text import _pick_stable;"
            f"print(_pick_stable({ITEMS!r}, 'AMS-42'))")
    for hashseed in ("1", "999"):
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             check=True, env={"PYTHONHASHSEED": hashseed,
                                              **{k: v for k, v in __import__("os").environ.items()
                                                 if k != "PYTHONHASHSEED"}})
        assert out.stdout.strip() == first


def test_pinned_value_is_sha256_based():
    import hashlib
    idx = int.from_bytes(hashlib.sha256(b"AMS-42").digest()[:8], "big") % 3
    assert _pick_stable(ITEMS, "AMS-42") == ITEMS[idx]


def test_coverage_over_1000_seeds_every_item_picked():
    counts = {i: 0 for i in ITEMS}
    for n in range(1000):
        counts[_pick_stable(ITEMS, f"AMS-{n}")] += 1
    assert all(c >= 1 for c in counts.values()), counts


def test_changing_list_changes_some_choices():
    longer = ITEMS + ["dung"]
    assert any(_pick_stable(ITEMS, f"K-{n}") != _pick_stable(longer, f"K-{n}") for n in range(50))


def test_usage_in_column_derive_expression():
    ctx = {"col": {"key": "AMS-7", "monitors": [{"username": u} for u in ITEMS]}}
    got = evaluate("pick_stable([r['username'] for r in col['monitors']], col['key'])", ctx)
    assert got == _pick_stable(ITEMS, "AMS-7")
    assert evaluate("pick_stable([r['username'] for r in col['monitors']], col['key'])", ctx) == got
