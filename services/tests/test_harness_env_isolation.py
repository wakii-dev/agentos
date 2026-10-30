"""#1578: an env write in one test must not reach the next test on the same worker.

``test_dag_validator._mock_spec`` set ``LLM_MOCK=1`` with a raw ``os.environ`` write. Every
later chat turn on that xdist worker took the mock path, and ``test_process_ir_clarify``
failed only in the full run. The harness now restores the process env after every test
(``services/tests/_env_isolation.py``). These tests are self-contained. One runs a tiny
inner session in a subprocess (writer test, then reader test), with and without the
plugin. The other checks that THIS suite really has the hook wired in.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_INNER = '''
import os

def test_a_writes_the_env_raw():
    os.environ["AGENTOS_ZZ_ENV_LEAK_PROBE"] = "1"

def test_b_never_sees_it():
    assert os.environ.get("AGENTOS_ZZ_ENV_LEAK_PROBE") is None  # never print the whole env
'''


def _inner_run(tmp_path: Path, *plugin: str) -> subprocess.CompletedProcess:
    (tmp_path / "test_inner_env.py").write_text(_INNER, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "AGENTOS_ZZ_ENV_LEAK_PROBE"}
    env["PYTHONPATH"] = str(_REPO)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:randomly",
         "-p", "no:xdist", "-o", "addopts=", "--rootdir", str(tmp_path), *plugin,
         str(tmp_path / "test_inner_env.py")],
        cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=120,
    )


def test_an_env_write_does_not_outlive_its_test(tmp_path):
    leaky = _inner_run(tmp_path)  # control: without the harness the leak is real
    assert leaky.returncode == 1 and "1 failed, 1 passed" in leaky.stdout, leaky.stdout
    isolated = _inner_run(tmp_path, "-p", "services.tests._env_isolation")
    assert isolated.returncode == 0 and "2 passed" in isolated.stdout, isolated.stdout


def test_this_suite_runs_with_the_env_reset_hook(request):
    from services.tests import _env_isolation

    impls = request.config.pluginmanager.hook.pytest_runtest_protocol.get_hookimpls()
    assert any(i.function is _env_isolation.pytest_runtest_protocol for i in impls)
