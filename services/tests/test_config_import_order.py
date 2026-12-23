"""Every ``services.api.config*`` module must import cleanly as the FIRST import.

``config.py`` re-exports ``config_flags`` / ``config_flags_extra`` / ``config_tunables``
via late imports; those modules used to pull ``settings`` from ``config`` at their own
top, so importing one of them first (``worker.py`` → ``config_flags_extra``) hit
``ImportError: cannot import name … from partially initialized module`` and made
``test_worker_graceful_shutdown.py`` uncollectable. A fresh interpreter per module
is the only honest check — inside pytest ``config`` is already in ``sys.modules``.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_MODULES = sorted(
    ["config"]
    + [f"config.{p.stem}"
       for p in (_ROOT / "services" / "api" / "config").glob("*.py")
       if p.name != "__init__.py"]
)


@pytest.mark.parametrize("module", _MODULES)
def test_config_module_imports_first_in_a_fresh_interpreter(module: str) -> None:
    proc = subprocess.run(
        [sys.executable, "-c",
         f"import services.api.{module}; from services.api.config import settings; "
         "assert settings.__class__.__name__ in ('Settings', '_Fallback')"],
        cwd=_ROOT, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]


def test_lazy_settings_handle_forwards_to_the_live_settings_object() -> None:
    from services.api import config
    from services.api.config.flag_overrides import settings as lazy

    assert lazy.environment == config.settings.environment
    assert getattr(lazy, "no_such_field_s1e", "dflt") == "dflt"
