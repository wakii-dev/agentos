"""#2625 — ``scripts/deploy-fast.sh`` failure diagnostics select the pods the charts create.

The diagnostics selected ``app.kubernetes.io/name=agentos-<svc>`` but the charts label pods
``app: <release>``, so every failed rollout printed ``No resources found`` and lost the
cause. The selector is checked against the chart templates (not a second hard-coded copy),
and ``diagnose_pods`` is run against a fake ``kc`` to prove it prints the init-container
status and log tail of a stuck pod. No cluster.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "deploy-fast.sh"
HELM = ROOT / "infra" / "helm"
SERVICES = ["api", "worker", "bff", "ui-v2", "edge-gateway"]

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")


def _function(name: str) -> str:
    text = SCRIPT.read_text()
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.S | re.M)
    assert m, f"{name}() not found in deploy-fast.sh"
    return m.group(0)


def _bash(body: str) -> subprocess.CompletedProcess[str]:
    prelude = 'IMAGE_PREFIX=agentos APP_NS=agentos-ns\n' + _function("pod_selector")
    return subprocess.run(["bash", "-c", prelude + body], capture_output=True, text=True,
                          timeout=30, check=False)


def _chart_pod_apps(svc: str) -> set[str]:
    """The `app` values of every Deployment's selector in the chart, release = agentos-<svc>."""
    apps: set[str] = set()
    for tpl in sorted((HELM / f"agentos-{svc}" / "templates").glob("*deployment*.yaml")):
        m = re.search(r"selector:\s*\n\s*matchLabels:\s*\n\s*app:[ \t]*([^\n]+)", tpl.read_text())
        assert m, f"{tpl.name}: no `app` matchLabels"
        apps.add(m.group(1).strip().replace("{{ .Release.Name }}", f"agentos-{svc}"))
    return apps


def test_script_parses() -> None:
    assert subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True).returncode == 0


@pytest.mark.parametrize("svc", SERVICES)
def test_pod_selector_matches_the_chart_selector_label(svc: str) -> None:
    out = _bash(f'pod_selector {svc}').stdout.strip()
    chart = _chart_pod_apps(svc)
    m = re.fullmatch(r"app=(\S+)|app in \((.+)\)", out)
    assert m, out
    assert set((m.group(1) or m.group(2)).split(",")) == chart, (out, chart)


def test_worker_selector_covers_the_browser_pool_deployment() -> None:
    assert "agentos-worker-browser" in _chart_pod_apps("worker")
    assert "agentos-worker-browser" in _bash("pod_selector worker").stdout


def test_no_diagnostic_selects_by_the_label_the_charts_do_not_set() -> None:
    assert not re.search(r'-l\s+"app\.kubernetes\.io/name', SCRIPT.read_text())


FAKE_KC = r'''
err() { echo "ERR: $*" >&2; }
kc() {
  echo "kc $*" >>"$CALLS"
  case "$*" in
    *"-o name"*)  printf 'pod/%s\n' "$PODS" ;;
    *"ready==false"*) printf '%s' "$FAILING_INIT" ;;
    *"restartCount"*) printf '%s' "$RESTARTS" ;;
    *logs*)       echo "LOG-LINE migration advisory lock busy" ;;
    *)            : ;;
  esac
}
'''


def _diagnose(tmp_path: Path, *, failing_init: str, restarts: str) -> tuple[str, str]:
    calls = tmp_path / "calls"
    calls.touch()
    proc = _bash(
        f'CALLS={calls} PODS=agentos-api-x FAILING_INIT="{failing_init}" RESTARTS={restarts}\n'
        + FAKE_KC + _function("diagnose_pods") + "diagnose_pods api\n")
    assert proc.returncode == 0, proc.stderr
    return calls.read_text(), proc.stderr


def test_diagnose_prints_init_container_status_and_log_tail_of_the_stuck_pod(tmp_path) -> None:
    calls, stderr = _diagnose(tmp_path, failing_init="migrate-db", restarts="3")
    assert "kc get pods -n agentos-ns -l app=agentos-api" in calls
    assert "initContainerStatuses" in calls                      # init statuses are printed
    assert "kc logs pod/agentos-api-x -n agentos-ns -c migrate-db --tail=30" in calls
    assert "kc logs pod/agentos-api-x -n agentos-ns -c migrate-db --previous --tail=30" in calls
    assert "LOG-LINE migration advisory lock busy" in stderr     # evidence reaches stderr


def test_diagnose_skips_logs_when_every_init_container_is_ready(tmp_path) -> None:
    calls, _ = _diagnose(tmp_path, failing_init="", restarts="0")
    assert "kc logs" not in calls
