"""v3 prod deploy scripts (spec docs/specs/prod-readiness.html R-7 / T-8b).

``deploy-prod.sh`` / ``rollback-prod.sh`` / ``preflight.sh`` / ``smoke-prod.sh`` under fake
tools: every kubectl/helm/crane/curl on PATH is a stub, so nothing here reaches a cluster, a
registry or a host. Pinned:

* ``--plan`` calls NO tool (stubs fail + log if called) and prints the steps in order: preflight
  → promote → ExternalSecrets applied WITH the Helm ownership label/annotations → wait → helm
  upgrade per chart in HELM_ARGS_CHARTS order → smoke;
* the helm argv the plan prints (and ``--apply`` runs) is the ``lib/helm-args.sh`` argv that
  ``render-helm.sh`` renders, plus only ``--kube-context/--wait/--timeout``;
* preflight refuses a context whose cluster is not the prod cluster, before any API call;
* smoke compares every live probe of ``probes.yaml`` (one table, R-8) and restart counts.

The fake prod env + chart fixtures are the ones of test_deploy_render_helm.py (reused).
"""
from __future__ import annotations

import importlib.util
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from services.tests.test_deploy_render_helm import CHARTS, ROOT, _env, _helm_command

DEPLOY = ROOT / "scripts" / "deploy"
PROBES = ROOT / "infra" / "helm" / "agentos-public-route" / "probes.yaml"
CTX = "arn:aws:eks:ap-southeast-1:123456789012:cluster/han1a-prod-agentos"
ESO_CHARTS = ("agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
              "agentos-mcp-external-gateway")
#: Charts whose pre-install hook envFroms {release}-config (the migrate Job): pre-applied.
HOOK_CONFIG_CHARTS = ("agentos-api",)
NS = {c: ("agentos-external" if c == "agentos-mcp-external-gateway" else "agentos")
      for c in CHARTS}
BASHES = sorted({b for b in (shutil.which("bash"), "/bin/bash") if b and Path(b).exists()})

# One stub for every tool: logs "<tool> <argv…>" (one line, \x1f-separated), then answers from a
# small table. FAIL_ALL=1 makes it fail every call (proves --plan calls nothing).
_STUB = r"""#!/bin/bash
tool="$(basename "$0")"
{ printf '%s' "$tool"; for a in "$@"; do printf '\037%s' "$a"; done; printf '\n'; } >> "$STUB_LOG"
[ "${FAIL_ALL:-0}" = 1 ] && { echo "stub $tool must not be called" >&2; exit 97; }
all=" $* "
case "$tool" in
  kubectl)
    case "$all" in
      *" config view "*) printf '%s\t%s' "$STUB_CLUSTER" "https://ABCDEF.gr7.ap-southeast-1.eks.amazonaws.com" ;;
      *" label --local "*) cat >/dev/null
        printf '{\n    "apiVersion": "external-secrets.io/v1",\n    "kind": "ExternalSecret",\n    "metadata": {"name": "x", "namespace": "agentos"}\n}\n' ;;
      *" annotate --local "*) cat ;;
      *" get clustersecretstore "*) printf 'True' ;;
      *" get storageclass "*) printf "${STUB_SC:-true\tgp3\tebs.csi.aws.com\n}" ;;
      *" -l istio=external-gateway "*) echo pod/istio-external-gateway-1 ;;
      *" get -f "*) echo "agentos x True SecretSynced" ;;
      *" get deployments "*) echo deployment.apps/agentos-api ;;
      *" get pods "*) printf "agentos-api-1\t${STUB_RESTARTS:-0} \n" ;;
      *" get namespace "*|*" get crd "*) echo "ok/$3" ;;
    esac ;;
  helm)
    case "$1" in
      version) printf 'v4.1.4' ;;
      template) printf -- '---\napiVersion: external-secrets.io/v1\nkind: ExternalSecret\nmetadata:\n  name: x\n  namespace: agentos\nspec:\n  secretStoreRef:\n    name: vault-backend\n    kind: ClusterSecretStore\n  target:\n    name: x\n---\nspec:\n  containers:\n    - image: "123456789012.dkr.ecr.ap-southeast-1.amazonaws.com/frt/agentos/agentos-api:dev-0123456789ab"\n' ;;
    esac ;;
  crane) echo "sha256:0000000000000000000000000000000000000000000000000000000000000000" ;;
  curl)
    url="${*: -1}"; path="${url#https://agentos.example.com}"
    code="$(awk -v p="$path" '$2 == p { print $1; exit }' "$STUB_CURL_MAP")"
    case " $STUB_CURL_WRONG " in *" $path "*) code=599 ;; esac
    printf '%s' "${code:-000}" ;;
esac
exit 0
"""


def _stubs(tmp: Path) -> Path:
    bindir = tmp / "stubbin"
    bindir.mkdir(exist_ok=True)
    for tool in ("kubectl", "helm", "crane", "curl", "aws"):
        p = bindir / tool
        p.write_text(_STUB)
        p.chmod(0o755)
    return bindir


def _live_probes() -> list[tuple[int, str]]:
    return [(e["live_status"], e["path"]) for e in yaml.safe_load(PROBES.read_text())
            if e["live_status"] is not None]


def _run(tmp: Path, script: str, *args: str, bash: str = "bash", **over: str):
    bindir = _stubs(tmp)
    log = tmp / "calls.log"
    curl_map = tmp / "curl.map"
    curl_map.write_text("".join(f"{s} {p}\n" for s, p in _live_probes()))
    base = {"PROD_KUBE_CONTEXT": CTX, "STUB_LOG": str(log), "STUB_CLUSTER": CTX,
            "STUB_CURL_MAP": str(curl_map), "STUB_CURL_WRONG": "", "RUN_DIR": str(tmp / "run"),
            "TMPDIR": str(tmp)}
    env = _env(tmp, path=f"{bindir}:{os.environ['PATH']}", **{**base, **over})
    res = subprocess.run([bash, str(DEPLOY / script), *args], capture_output=True, text=True,
                         env=env)
    calls = [line.split("\x1f") for line in log.read_text().splitlines()] if log.exists() else []
    return res, calls


def _step_lines(out: str) -> list[str]:
    return [line.split()[1] for line in out.splitlines() if line.startswith("STEP ")]


# ---- deploy-prod.sh --plan -------------------------------------------------------------------

@pytest.mark.parametrize("bash", BASHES)
def test_plan_calls_no_tool_and_orders_every_step(tmp_path: Path, bash: str) -> None:
    res, calls = _run(tmp_path, "deploy-prod.sh", "--plan", bash=bash, FAIL_ALL="1")
    assert res.returncode == 0, res.stderr
    assert calls == [], f"--plan called a tool: {calls}"
    assert _step_lines(res.stdout) == ["1", "2", "3", "4", "5", "6"]
    out = res.stdout
    order = [out.index("STEP 1 preflight"), out.index("STEP 2 promote"),
             out.index("STEP 3 eso-apply"), out.index("STEP 4 eso-wait"),
             out.index("STEP 5 helm-upgrade"), out.index("STEP 6 smoke")]
    assert order == sorted(order)
    assert "scripts/deploy/smoke-prod.sh" in out[order[5]:]
    assert [line.split()[1] for line in out.splitlines() if line.startswith("  ESO ")] == list(
        ESO_CHARTS)
    helm = [line.split()[1].rstrip(":") for line in out.splitlines() if line.startswith("  HELM ")]
    assert helm == list(CHARTS)
    assert "agentos-ui " not in out and "ho-agentos" not in out  # the v2 paths are gone


def test_plan_applies_every_externalsecret_with_helm_ownership(tmp_path: Path) -> None:
    res, _ = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1")
    assert res.returncode == 0, res.stderr
    lines = res.stdout.splitlines()
    template = _helm_command(tmp_path, "template")
    for chart in ESO_CHARTS:
        i = lines.index(f"  ESO {chart}")
        render, owner, apply = lines[i + 1], lines[i + 2], lines[i + 3]
        argv = shlex.split(render.split("render:", 1)[1].rsplit(" > ", 1)[0])
        assert argv == ["helm", *template[chart], "--show-only", "templates/externalsecret.yaml"]
        assert "label --local -f - app.kubernetes.io/managed-by=Helm" in owner
        assert f"meta.helm.sh/release-name={chart} " in owner
        assert f"meta.helm.sh/release-namespace={NS[chart]} " in owner
        assert f"--context {CTX}" in owner
        assert f"kubectl --context {CTX} apply --server-side" in apply
        assert f"{chart}.json" in apply


def test_plan_preapplies_the_configmap_the_migrate_hook_reads(tmp_path: Path) -> None:
    """First install: Helm creates {release}-config only AFTER pre-install hooks, so the
    migrate Job (envFrom configMapRef) would hang — the deploy pre-applies it, Helm-owned."""
    res, _ = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1")
    assert res.returncode == 0, res.stderr
    lines = res.stdout.splitlines()
    assert [ln.split()[1] for ln in lines if ln.startswith("  HOOK-CONFIG ")] == list(
        HOOK_CONFIG_CHARTS)
    template = _helm_command(tmp_path, "template")
    for chart in HOOK_CONFIG_CHARTS:
        i = lines.index(f"  HOOK-CONFIG {chart}")
        argv = shlex.split(lines[i + 1].split("render:", 1)[1].rsplit(" > ", 1)[0])
        assert argv == ["helm", *template[chart], "--show-only", "templates/configmap.yaml"]
        assert f"meta.helm.sh/release-name={chart} " in lines[i + 2]
        assert "apply --server-side" in lines[i + 3] and f"{chart}.config.json" in lines[i + 3]
    assert lines.index(f"  HOOK-CONFIG {HOOK_CONFIG_CHARTS[0]}") < next(
        i for i, ln in enumerate(lines) if ln.startswith("STEP 5"))
    migrate = (ROOT / "infra/helm/agentos-api/templates/migrate-job.yaml").read_text()
    assert "pre-install" in migrate and "configMapRef" in migrate  # why it is needed


def test_plan_helm_argv_is_the_render_lib_argv(tmp_path: Path) -> None:
    res, _ = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1")
    assert res.returncode == 0, res.stderr
    upgrade = _helm_command(tmp_path, "upgrade")
    printed = {line.split()[1].rstrip(":"): shlex.split(line.split(":", 1)[1])
               for line in res.stdout.splitlines() if line.startswith("  HELM ")}
    for chart in CHARTS:
        n = len(upgrade[chart])
        assert printed[chart][:n] == upgrade[chart], chart
        assert printed[chart][n:] == ["--kube-context", CTX, "--wait", "--timeout", "10m"], chart
        assert "--atomic" not in printed[chart] and "--rollback-on-failure" not in printed[chart]


def _promote_env() -> dict[str, str]:
    from services.tests.test_deploy_render_helm import ECR
    registry, prefix = ECR.split("/", 1)
    return {"PROMOTE": "1", "TARGET_REGISTRY": registry, "TARGET_PREFIX": prefix}


def test_plan_promote_refuses_a_target_other_than_the_helm_prefix(tmp_path: Path) -> None:
    env = {**_promote_env(), "TARGET_PREFIX": "frt/other"}
    res, calls = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1", **env)
    assert res.returncode != 0 and "!= PROD_ECR_PREFIX" in res.stderr and calls == []


def test_plan_promote_runs_and_preflight_skips_images(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1", **_promote_env())
    assert res.returncode == 0, res.stderr
    assert calls == []
    assert "scripts/deploy/preflight.sh --skip-images" in res.stdout
    assert "scripts/deploy/promote-images.sh --apply" in res.stdout
    res, _ = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1")
    assert "promote (skipped" in res.stdout and "--skip-images" not in res.stdout


@pytest.mark.parametrize(("over", "needle"), [
    ({"PROD_KUBE_CONTEXT": ""}, "PROD_KUBE_CONTEXT is required"),
    ({"PROD_HOST": ""}, "Missing required env: PROD_HOST"),
])
def test_plan_fails_loud_on_missing_env(tmp_path: Path, over: dict, needle: str) -> None:
    res, calls = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1", **over)
    assert res.returncode != 0 and needle in res.stderr
    assert calls == []


def test_mode_is_required(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "deploy-prod.sh", FAIL_ALL="1")
    assert res.returncode == 2 and calls == []


# ---- deploy-prod.sh --apply (recording stubs) ----------------------------------------------

def test_apply_runs_the_steps_in_order_with_ownership(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "deploy-prod.sh", "--apply")
    assert res.returncode == 0, res.stdout + res.stderr
    flat = [" ".join(c) for c in calls]

    def first(pred) -> int:
        return next(i for i, c in enumerate(calls) if pred(c))

    def last(pred) -> int:
        return max(i for i, c in enumerate(calls) if pred(c))

    is_ctx = lambda c: c[0] == "kubectl" and "config" in c  # noqa: E731
    is_eso_render = lambda c: c[0] == "helm" and "--show-only" in c  # noqa: E731
    is_apply = lambda c: c[0] == "kubectl" and "apply" in c  # noqa: E731
    is_wait = lambda c: c[0] == "kubectl" and c[3:5] == ["get", "-f"]  # noqa: E731
    is_upgrade = lambda c: c[0] == "helm" and c[1] == "upgrade"  # noqa: E731
    is_curl = lambda c: c[0] == "curl"  # noqa: E731
    assert first(is_ctx) == 0, "the context guard is the first call"
    assert [c[1:3] for c in calls if is_upgrade(c)] == [["upgrade", "--install"]] * len(CHARTS)
    assert sum(map(is_apply, calls)) == len(ESO_CHARTS) + len(HOOK_CONFIG_CHARTS)
    assert last(is_eso_render) < first(is_apply) < last(is_apply) < first(is_wait)
    assert last(is_wait) < first(is_upgrade) and last(is_upgrade) < first(is_curl)
    # Ownership: one label + one annotate per chart, release name/namespace of that chart.
    labels = [c for c in calls if c[0] == "kubectl" and "label" in c]
    annos = [c for c in calls if c[0] == "kubectl" and "annotate" in c]
    assert len(labels) == len(ESO_CHARTS) + len(HOOK_CONFIG_CHARTS)
    assert all("app.kubernetes.io/managed-by=Helm" in c and "--local" in c for c in labels)
    assert [(a[a.index("--local") + 3], a[a.index("--local") + 4]) for a in annos] == [
        (f"meta.helm.sh/release-name={c}", f"meta.helm.sh/release-namespace={NS[c]}")
        for c in (*ESO_CHARTS, *HOOK_CONFIG_CHARTS)]
    applied = [c[c.index("-f") + 1] for c in calls if is_apply(c)]
    assert [Path(a).name for a in applied] == [
        *(f"{c}.json" for c in ESO_CHARTS), *(f"{c}.config.json" for c in HOOK_CONFIG_CHARTS)]
    config_renders = [c for c in calls if is_eso_render(c) and "templates/configmap.yaml" in c]
    assert [c[2] for c in config_renders] == list(HOOK_CONFIG_CHARTS)
    # Every kube call names the context; helm upgrade argv = render lib argv + extras.
    assert all(c[1:3] == ["--context", CTX] or c[1:6] == ["config", "view", "--minify",
                                                          "--context", CTX]
               for c in calls if c[0] == "kubectl"), flat
    upgrade = _helm_command(tmp_path, "upgrade")
    ups = [c[1:] for c in calls if is_upgrade(c)]
    for chart, argv in zip(CHARTS, ups):
        assert argv == [*upgrade[chart], "--kube-context", CTX, "--wait", "--timeout", "10m"]
    assert (tmp_path / "run" / "helm-agentos-api.log").exists()


def test_apply_stops_before_helm_when_preflight_refuses(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "deploy-prod.sh", "--apply",
                      STUB_CLUSTER="arn:aws:eks:ap-southeast-1:1:cluster/eks-agentos-dev")
    assert res.returncode != 0
    assert "REFUSED" in res.stdout + res.stderr
    assert not [c for c in calls if c[0] == "helm" and c[1] == "upgrade"]
    assert not [c for c in calls if c[0] == "kubectl" and "apply" in c]


# ---- preflight.sh --------------------------------------------------------------------------

@pytest.mark.parametrize("cluster", [
    "arn:aws:eks:ap-southeast-1:1:cluster/eks-agentos-dev",
    "kind-agentos",
    "arn:aws:eks:ap-southeast-1:1:cluster/han1a-nonprod-agentos",
    "arn:aws:eks:ap-southeast-1:1:cluster/some-other-cluster",
])
def test_preflight_refuses_a_non_prod_context_before_any_api_call(
        tmp_path: Path, cluster: str) -> None:
    res, calls = _run(tmp_path, "preflight.sh", STUB_CLUSTER=cluster)
    assert res.returncode != 0
    assert "REFUSED" in res.stderr
    assert [c[1:3] for c in calls] == [["config", "view"]], calls


def test_preflight_needs_an_explicit_context(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "preflight.sh", PROD_KUBE_CONTEXT="")
    assert res.returncode != 0 and "PROD_KUBE_CONTEXT is required" in res.stderr
    assert calls == []


def test_preflight_passes_on_a_ready_prod_cluster(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "preflight.sh")
    assert res.returncode == 0, res.stdout + res.stderr
    for name in ("context", "env", "tools", "namespace", "crd", "store", "storage", "istio",
                 "images"):
        assert f"PASS  {name}" in res.stdout, name
    assert "ClusterSecretStore/vault-backend Ready" in res.stdout
    assert [c for c in calls if c[0] == "crane" and c[1] == "digest"]


@pytest.mark.parametrize(("sc", "needle"), [
    ("true\\tgp2\\tkubernetes.io/aws-ebs\\n", "in-tree gp2"),
    ("\\tgp3\\tebs.csi.aws.com\\n", "no default StorageClass"),
])
def test_preflight_fails_on_storage_class(tmp_path: Path, sc: str, needle: str) -> None:
    res, _ = _run(tmp_path, "preflight.sh", "--skip-images", STUB_SC=sc)
    assert res.returncode == 1
    assert "FAIL  storage" in res.stdout and needle in res.stdout


# ---- smoke-prod.sh -------------------------------------------------------------------------

def test_smoke_checks_every_live_probe_from_the_shared_table(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "smoke-prod.sh")
    assert res.returncode == 0, res.stdout + res.stderr
    curls = [c for c in calls if c[0] == "curl"]
    assert [c[-1] for c in curls] == [f"https://agentos.example.com{p}" for _, p in _live_probes()]
    assert all("--path-as-is" in c for c in curls)
    assert "rollout  agentos/agentos-api" in res.stdout


def test_smoke_fails_with_a_table_on_a_status_mismatch(tmp_path: Path) -> None:
    res, _ = _run(tmp_path, "smoke-prod.sh", STUB_CURL_WRONG="/api/metrics")
    assert res.returncode == 1
    row = next(line for line in res.stdout.splitlines() if " /api/metrics " in line)
    assert row.split()[2:] == ["403", "599", "FAIL"]


def test_smoke_fails_on_a_restarted_pod(tmp_path: Path) -> None:
    res, _ = _run(tmp_path, "smoke-prod.sh", STUB_RESTARTS="2")
    assert res.returncode == 1
    assert any(line.startswith("restarts") and line.endswith("FAIL")
               for line in res.stdout.splitlines())


def test_probe_parser_matches_yaml() -> None:
    spec = importlib.util.spec_from_file_location("probes", DEPLOY / "lib" / "probes.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    assert mod.live_probes(PROBES.read_text()) == _live_probes()
    with pytest.raises(ValueError):
        mod.live_probes("- path: /x\n  live_status: 200\n")


# ---- rollback-prod.sh ----------------------------------------------------------------------

def test_rollback_plan_is_reverse_order_and_calls_nothing(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "rollback-prod.sh", "--plan", FAIL_ALL="1")
    assert res.returncode == 0, res.stderr
    assert calls == []
    rows = [line for line in res.stdout.splitlines() if line.startswith("ROLLBACK ")]
    assert [r.split()[1].rstrip(":") for r in rows] == list(reversed(CHARTS))
    for r in rows:
        chart = r.split()[1].rstrip(":")
        argv = shlex.split(r.split(":", 1)[1])
        assert argv == ["helm", "rollback", chart, "-n", NS[chart], "--kube-context", CTX,
                        "--wait", "--timeout", "10m", "--force-conflicts"]
    assert "forward-only" in res.stderr and "PITR" in res.stderr


def test_rollback_plan_one_release_to_a_revision(tmp_path: Path) -> None:
    res, _ = _run(tmp_path, "rollback-prod.sh", "--plan", "--release", "agentos-api",
                  "--revision", "7", FAIL_ALL="1")
    assert res.returncode == 0, res.stderr
    rows = [line for line in res.stdout.splitlines() if line.startswith("ROLLBACK ")]
    assert len(rows) == 1 and " rollback agentos-api 7 -n agentos " in rows[0]


@pytest.mark.parametrize("args", [
    ("--release", "agentos-ui"),
    ("--release", "agentos-api", "--release", "agentos-bff", "--revision", "3"),
])
def test_rollback_rejects_bad_selection(tmp_path: Path, args: tuple[str, ...]) -> None:
    res, calls = _run(tmp_path, "rollback-prod.sh", "--plan", *args, FAIL_ALL="1")
    assert res.returncode != 0 and calls == []


def test_rollback_apply_refuses_a_dev_context(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "rollback-prod.sh", "--apply",
                      STUB_CLUSTER="arn:aws:eks:ap-southeast-1:1:cluster/eks-agentos-dev")
    assert res.returncode != 0 and "REFUSED" in res.stderr
    assert not [c for c in calls if c[0] == "helm"]
