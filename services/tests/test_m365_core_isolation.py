"""M365 connector core stays embeddable (spec R-11) and never leaks the token.

AST scans prove the core has no ``services`` import; a clean subprocess loads the package
as a standalone top-level package and drives it with a fake transport.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

PKG_DIR = Path(__file__).resolve().parents[1] / "runtime" / "m365_connector"
CORE_FILES = ["models.py", "connector.py", "graph_paths.py", "graph_adapter.py",
              "mock_adapter.py", "token_provider.py", "metrics.py"]
STDLIB = set(sys.stdlib_module_names)


def _imports(path: Path):
    """Yield (level, module) for every import in the file, at any nesting depth."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield 0, a.name
        elif isinstance(node, ast.ImportFrom):
            yield node.level, node.module or ""


@pytest.mark.parametrize("name", CORE_FILES)
def test_core_file_has_no_services_import(name):
    bad = [m for lvl, m in _imports(PKG_DIR / name)
           if lvl == 0 and m.split(".")[0] == "services"]
    assert bad == []


@pytest.mark.parametrize("name", CORE_FILES)
def test_core_file_imports_only_stdlib_relative_or_prometheus(name):
    allowed_extra = {"prometheus_client"} if name == "metrics.py" else set()
    bad = [m for lvl, m in _imports(PKG_DIR / name)
           if lvl == 0 and m.split(".")[0] not in STDLIB | allowed_extra]
    assert bad == []


def test_no_environ_or_sqlite_anywhere_in_package():
    for path in PKG_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "os.environ" not in text and "os.getenv" not in text, path.name
        assert "sqlite" not in text.lower(), path.name


_STANDALONE = r"""
import asyncio, importlib.util, sys
init = {init!r}
spec = importlib.util.spec_from_file_location(
    'm365_embedded', init, submodule_search_locations=[{pkg!r}])
mod = importlib.util.module_from_spec(spec)
sys.modules['m365_embedded'] = mod
spec.loader.exec_module(mod)

class Fake:
    async def request(self, method, url, **kw):
        return mod.TransportResult(200, b'{{"id":"1","mail":"a@b.co"}}')

conn = mod.GraphM365Connector(transport=Fake(), tokens=mod.StaticTokenProvider('x'))
profile = asyncio.run(conn.whoami())
loaded = any(k == 'services' or k.startswith('services.') for k in sys.modules)
print('OK', profile.address, 'services_loaded=' + str(loaded))
"""


def test_package_works_standalone_without_services():
    code = _STANDALONE.format(init=str(PKG_DIR / "__init__.py"), pkg=str(PKG_DIR))
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "OK" in proc.stdout
    assert "services_loaded=False" in proc.stdout


# ── token provider ──────────────────────────────────────────────────────────

def test_token_never_in_repr_or_str():
    from services.runtime.m365_connector import StaticTokenProvider

    p = StaticTokenProvider("SECRET")
    assert "SECRET" not in repr(p) and "SECRET" not in str(p)


@pytest.mark.parametrize("token", ["", "   ", None])
def test_empty_token_rejected(token):
    from services.runtime.m365_connector import StaticTokenProvider

    with pytest.raises(ValueError):
        StaticTokenProvider(token)


def test_invalid_mode_rejected():
    from services.runtime.m365_connector import StaticTokenProvider

    with pytest.raises(ValueError):
        StaticTokenProvider("t", mode="bogus")
