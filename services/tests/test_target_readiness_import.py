"""#2559 slice 1 — layering of the runnable rule: ``targets`` (the rule) imports no activity,
and ``activities.handoff`` keeps ``tenant_instance`` as a MODULE-LEVEL name (two tests patch it)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_targets_pulls_no_activities_module():
    code = ("import sys, services.runtime.triggers.targets as t;"
            "bad = sorted(m for m in sys.modules if m.startswith('services.runtime.activities'));"
            "assert not bad, bad; assert callable(t.tenant_instance)")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_handoff_re_exports_the_one_tenant_instance_at_module_level():
    from services.runtime.activities import handoff
    from services.runtime.triggers import targets

    assert handoff.__dict__["tenant_instance"] is targets.tenant_instance
    assert "tenant_instance" in handoff.__all__


def test_start_handoff_resolves_through_the_patchable_module_name(monkeypatch):
    """A lazy import inside ``start_handoff`` would bypass ``monkeypatch.setattr(handoff, ...)``."""
    import inspect

    from services.runtime.activities import handoff

    src = inspect.getsource(handoff.start_handoff)
    assert "tenant_instance(" in src and "import tenant_instance" not in src
    assert "def tenant_instance" not in inspect.getsource(handoff)
