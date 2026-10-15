"""MA-5 alignment tests — verify stale worker display names stay removed.

The multi-worker conversion plan was archived under ``docs/plans/_archive/ma/``
at commit ``b301921`` (W3.1 — roadmap reset). The plan is no longer the
canonical source-of-truth, but we still assert the archived copy has the
post-rename names so anyone restoring it from history does not reintroduce
the banned ``An Tam`` / ``An Phuc`` identifiers (those are now enforced via
``BANNED_DISPLAY_NAMES`` in ``services/runtime/workers/registry.py``).
"""
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# Moved by the 2026-06-02 docs restructure (commit c5f9d04):
# docs/plans/_archive/ma/ → docs/_archive/plans-old/ma/
_PLAN = os.path.join(
    _ROOT, "docs", "_archive", "plans-old", "ma",
    # docs/** is in the map's exclude_paths: the archived plan keeps its v2 filename
    # on disk, so this literal must NOT be renamed.
    "multi-agent-conversion-finance-tax-fptshop-plan.html",  # naming-ignore: real filename
)
# Same reason: the docs directory keeps its v2 name on disk.
_PLAYBOOK = os.path.join(_ROOT, "docs", "agents", "onboarding-playbook.html")  # naming-ignore
# NOTE (TD-0407, 2026-10-15): this module used to also assert that the legacy FE's
# RunDetail screen imported the multi-worker panels + the work hook. That tree
# (the v2 `ui` app) was deleted from this repo — v3 ships only the Portal
# (`services/ui-v2`), which has no RunDetail screen and no equivalent contract to
# re-point the assertion at. The check was REMOVED rather than weakened; the Portal
# needs its own wiring test when the run-detail experience lands there (TD-0411).


def test_no_stale_an_tam_in_plan():
    text = open(_PLAN, encoding="utf-8").read()
    assert text.count("An Tam") == 0, f"Found {text.count('An Tam')} occurrences of 'An Tam' in archived plan"


def test_no_stale_an_phuc_in_plan():
    text = open(_PLAN, encoding="utf-8").read()
    assert text.count("An Phuc") == 0, f"Found {text.count('An Phuc')} occurrences of 'An Phuc' in archived plan"


def test_no_stale_names_in_playbook():
    text = open(_PLAYBOOK, encoding="utf-8").read()
    # The note explaining the rename is allowed to mention old names in context
    # but the actual worker references (outside the explanatory pill) must be gone
    # We check that the functional references are replaced:
    # Line 52 example and line 55 example should now say An Trung / An Long
    assert "An Tam policy/governance" not in text
    assert "An Phuc e-invoice resubmit" not in text
