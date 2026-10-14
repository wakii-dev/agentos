"""Repository guard for the shared UTC ISO timestamp source (TD-0059)."""
from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path

from services.runtime import _store_base
from services.time_utils import utc_now_iso
from services.tests._reexport_guard import (
    ReexportOwner,
    wrong_owner_monkeypatch_offenders,
)

_ROOT = Path(__file__).resolve().parents[2]

# The clock is re-exported under compatibility aliases; every consumer alias-imported
# it, so patching ANY single binding (an alias on a facade OR the SoT itself) reaches
# nobody. Freeze time through an injected clock instead — this owner makes the wrong
# monkeypatch fail loud rather than pass silently (TD-0059 follow-up / re-export trap).
_CLOCK_OWNER = ReexportOwner(
    owner_dotted="services.time_utils",
    public_names=frozenset({"utc_now_iso"}),
    guidance=(
        "freeze time via an injected clock/fixture — do NOT monkeypatch a re-export "
        "alias or services.time_utils.utc_now_iso itself; aliases are bound at import "
        "and will not see the patch"
    ),
    forbid_direct=True,
)


def _is_utc_iso_expression(node: ast.AST) -> bool:
    """Match ``datetime.now(timezone.utc).isoformat()`` structurally."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "isoformat"
        and isinstance(node.func.value, ast.Call)
        and isinstance(node.func.value.func, ast.Attribute)
        and isinstance(node.func.value.func.value, ast.Name)
        and node.func.value.func.value.id == "datetime"
        and node.func.value.func.attr == "now"
        and len(node.func.value.args) == 1
        and isinstance(node.func.value.args[0], ast.Attribute)
        and isinstance(node.func.value.args[0].value, ast.Name)
        and node.func.value.args[0].value.id == "timezone"
        and node.func.value.args[0].attr == "utc"
    )


def test_utc_now_iso_is_timezone_aware_utc() -> None:
    value = utc_now_iso()
    parsed = datetime.fromisoformat(value)
    assert parsed.utcoffset() == timezone.utc.utcoffset(parsed)


def test_store_compatibility_surface_is_the_shared_function() -> None:
    assert _store_base.now_iso is utc_now_iso


def test_product_code_has_one_utc_iso_implementation() -> None:
    owner = (_ROOT / "services" / "time_utils.py").resolve()
    offenders: list[str] = []
    for path in sorted((_ROOT / "services").rglob("*.py")):
        if path.resolve() == owner or "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if _is_utc_iso_expression(node):
                offenders.append(f"{path.relative_to(_ROOT).as_posix()}:{node.lineno}")
    assert offenders == [], "use services.time_utils.utc_now_iso:\n" + "\n".join(offenders)


def test_no_test_monkeypatches_the_clock_through_a_reexport() -> None:
    """The re-export trap (same class as TD-0109): patching an alias or the SoT is a
    silent no-op for alias importers, so it must fail loud in review, not in prod."""
    offenders = wrong_owner_monkeypatch_offenders(
        [_CLOCK_OWNER], test_root=_ROOT / "services" / "tests", repo_root=_ROOT
    )
    assert offenders == [], "clock frozen through a re-export binding:\n" + "\n".join(offenders)
