"""v3 prod deploy scripts (spec docs/specs/prod-readiness.html R-7 / T-8b).

``deploy-prod.sh`` / ``rollback-prod.sh`` / ``preflight.sh`` / ``smoke-prod.sh`` under fake
tools: every kubectl/helm/crane/curl on PATH is a stub, so nothing here reaches a cluster, a
registry or a host. Pinned:

* ``--plan`` calls NO tool (stubs fail + log if called) and prints the steps in order: preflight
  → ExternalSecrets applied WITH the Helm ownership label/annotations → wait → helm
  upgrade per chart in HELM_ARGS_CHARTS order → smoke;
* the helm argv the plan prints (and ``--apply`` runs) is the ``lib/helm-args.sh`` argv that
  ``render-helm.sh`` renders, plus only ``--kube-context/--wait/--timeout``;
* preflight refuses a context whose cluster is not the prod cluster, before any API call;
  stops at an unreachable API server naming prod-jump (the prod API is private), and checks
  that DevOps' Gateway (PUBLIC_ROUTE_GATEWAY_REF) serves PROD_HOST (spec prod-devops-alignment
  R-3, R-5);
* the public route binds to that Gateway and renders none; render-helm.sh prints the Secrets
  Manager table parsed from the rendered ExternalSecrets, names only (R-2, R-3);
* smoke compares every live probe of ``probes.yaml`` (one table, R-8) and restart counts.

The fake prod env + chart fixtures are the ones of test_deploy_render_helm.py (reused).
"""
from __future__ import annotations

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from services.tests.test_deploy_render_helm import (
    CHARTS, ECR, ROOT, WAVE_1, _docs, _env, _helm_command,
)

DEPLOY = ROOT / "scripts" / "deploy"
PROBES = ROOT / "infra" / "helm" / "agentos-public-route" / "probes.yaml"
CTX = "arn:aws:eks:ap-southeast-1:123456789012:cluster/han1a-prod-agentos"
GW_REF = "istio-system/istio-external-gateway"
ESO_CHARTS = ("agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
              "agentos-mcp-external-gateway")
#: Charts whose pre-install hook envFroms {release}-config (the migrate Job): pre-applied.
HOOK_CONFIG_CHARTS = ("agentos-api",)
NS = {c: ("agentos-external" if c == "agentos-mcp-external-gateway" else "agentos")
      for c in CHARTS}
BASHES = sorted({b for b in (shutil.which("bash"), "/bin/bash") if b and Path(b).exists()})

# One stub for every tool: logs "<tool> <argv…>" (one line, \x1f-separated), then answers from a
# small table. FAIL_ALL=1 makes it fail every call (proves --plan calls nothing). The line is
# written with ONE append: piped stubs (kubectl label | kubectl annotate) run concurrently.
_STUB = r"""#!/bin/bash
tool="$(basename "$0")"
line="$tool"; for a in "$@"; do line="$line"$'\037'"$a"; done
printf '%s\n' "$line" >> "$STUB_LOG"
[ "${FAIL_ALL:-0}" = 1 ] && { echo "stub $tool must not be called" >&2; exit 97; }
all=" $* "
case "$tool" in
  kubectl)
    case "$all" in
      *" config view "*) printf '%s\t%s' "$STUB_CLUSTER" "https://ABCDEF.gr7.ap-southeast-1.eks.amazonaws.com" ;;
      *" label --local "*) cat >/dev/null
        printf '{\n    "apiVersion": "external-secrets.io/v1",\n    "kind": "ExternalSecret",\n    "metadata": {"name": "x", "namespace": "agentos"},\n    "spec": {"data": [], "target": {"name": "x", "template": {"data": {"A": "{{ .a }}"}}}}\n}\n' ;;
      *" annotate --local "*) cat ;;
      *" get clustersecretstore "*) printf 'True' ;;
      *" get storageclass "*) printf "${STUB_SC:-true\tgp3\tebs.csi.aws.com\n}" ;;
      *" -l istio=external-gateway "*) echo pod/istio-external-gateway-1 ;;
      *" get --raw /readyz "*) [ -z "${STUB_API_ERR:-}" ] || { printf '%s\n' "$STUB_API_ERR" >&2; exit 1; }
        echo ok ;;
      *" get gateway.networking.istio.io "*)
        [ -z "${STUB_GW_ERR:-}" ] || { printf '%s\n' "$STUB_GW_ERR" >&2; exit 1; }
        printf '%s' "${STUB_GW_HOSTS-agentos.example.com}" ;;
      *" get -f "*) echo "agentos x ${STUB_ESO_READY:-True} ${STUB_ESO_REASON:-SecretSynced}" ;;
      *" get externalsecret.external-secrets.io "*) echo "could not execute template: map has no entry for key \"gone\"" ;;
      *" get events "*) echo "2026-12-03T22:00:00Z UpdateFailed error applying template" ;;
      *" get deployments "*) echo deployment.apps/agentos-api ;;
      *" get pods "*) printf "agentos-api-1\t${STUB_RESTARTS:-0} \n" ;;
      *" get namespace "*|*" get crd "*) echo "ok/$3" ;;
    esac ;;
  helm)
    case "$1" in
      version) printf 'v4.1.4' ;;
      status) case " ${STUB_HELM_MISSING:-} " in *" $2 "*) echo "Error: release: not found" >&2; exit 1 ;; esac ;;
      template) printf -- '---\napiVersion: external-secrets.io/v1\nkind: ExternalSecret\nmetadata:\n  name: x\n  namespace: agentos\nspec:\n  secretStoreRef:\n    name: vault-backend\n    kind: ClusterSecretStore\n  target:\n    name: x\n---\nspec:\n  containers:\n    - image: "123456789012.dkr.ecr.ap-southeast-1.amazonaws.com/frt/agentos/agentos-api:dev-0123456789ab"\n' ;;
    esac ;;
  crane) echo "sha256:0000000000000000000000000000000000000000000000000000000000000000" ;;
  aws) [ -z "${STUB_SCAN_ERR:-}" ] || { printf '%s\n' "$STUB_SCAN_ERR" >&2; exit 254; }
    printf '%s' "${STUB_SCAN-COMPLETE	None}" ;;
  curl)
    url="${*: -1}"; path="${url#https://agentos.example.com}"
    case "$all" in *" -D - "*)
      for h in ${STUB_HEADERS-X-Content-Type-Options X-Frame-Options Referrer-Policy Permissions-Policy Content-Security-Policy-Report-Only}; do
        printf '%s: v\r\n' "$h"; done
      exit 0 ;; esac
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
            "TMPDIR": str(tmp), "PUBLIC_ROUTE_GATEWAY_REF": GW_REF}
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
    assert _step_lines(res.stdout) == ["1", "2", "3", "4", "5"]
    out = res.stdout
    order = [out.index("STEP 1 preflight"), out.index("STEP 2 eso-apply"),
             out.index("STEP 3 eso-wait"), out.index("STEP 4 helm-upgrade"),
             out.index("STEP 5 smoke")]
    assert order == sorted(order)
    assert "scripts/deploy/smoke-prod.sh" in out[order[4]:]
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
        assert f"kubectl --context {CTX} apply -n {NS[chart]} --server-side" in apply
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
        assert f"apply -n {NS[chart]} --server-side" in lines[i + 3]
        assert f"{chart}.config.json" in lines[i + 3]
    assert lines.index(f"  HOOK-CONFIG {HOOK_CONFIG_CHARTS[0]}") < next(
        i for i, ln in enumerate(lines) if ln.startswith("STEP 4"))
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
        assert printed[chart][n:] == ["--kube-context", CTX, "--server-side=true",
                                     "--force-conflicts", "--wait", "--timeout", "10m"], chart
        assert "--atomic" not in printed[chart] and "--rollback-on-failure" not in printed[chart]


def test_plan_has_no_promote_step_and_preflight_checks_images(tmp_path: Path) -> None:
    """prod-data-relay R-1: images reach prod ECR by the relay, never a dev-ECR pull."""
    res, calls = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1", PROMOTE="1")
    assert res.returncode == 0, res.stderr
    assert calls == []
    assert not [ln for ln in res.stdout.splitlines() if ln.startswith("STEP ") and "promote" in ln]
    assert "promote-images" not in res.stdout
    assert "  run: scripts/deploy/preflight.sh\n" in res.stdout  # no --skip-images


@pytest.mark.parametrize(("over", "needle"), [
    ({"PROD_KUBE_CONTEXT": ""}, "PROD_KUBE_CONTEXT is required"),
    ({"PROD_HOST": ""}, "Missing required env: PROD_HOST"),
    ({"PUBLIC_ROUTE_GATEWAY_REF": ""}, "Missing required env: PUBLIC_ROUTE_GATEWAY_REF"),
    ({"PUBLIC_ROUTE_GATEWAY_REF": "istio-external-gateway"},
     "PUBLIC_ROUTE_GATEWAY_REF is malformed"),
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
    # Prod 2026-11-18: the ConfigMap render carries no namespace and the apply had no -n, so it
    # landed in the context's namespace and the migrate hook never found it.
    assert [c[c.index("-n") + 1] for c in calls if is_apply(c)] == [
        NS[c] for c in (*ESO_CHARTS, *HOOK_CONFIG_CHARTS)]
    assert {(Path(c[c.index("-f") + 1]).stem, c[c.index("-n") + 1])
            for c in calls if is_wait(c)} == {(c, NS[c]) for c in ESO_CHARTS}
    applied = [c[c.index("-f") + 1] for c in calls if is_apply(c)]
    assert [Path(a).name for a in applied] == [
        *(f"{c}.json" for c in ESO_CHARTS), *(f"{c}.config.json" for c in HOOK_CONFIG_CHARTS)]
    config_renders = [c for c in calls if is_eso_render(c) and "templates/configmap.yaml" in c]
    assert [c[2] for c in config_renders] == list(HOOK_CONFIG_CHARTS)
    # Every kube call names the context; helm upgrade argv = render lib argv + extras.
    assert all(c[1:3] == ["--context", CTX] or c[1:6] == ["config", "view", "--minify",
                                                          "--context", CTX]
               for c in calls if c[0] == "kubectl"), flat
    # #2327 H-12: --apply reads each app image's digest once (crane), then every upgrade
    # renders <image>:<tag>@<digest> — the render lib argv with PROD_IMAGE_DIGESTS set.
    zero = "sha256:" + "0" * 64
    apps = ("agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
            "agentos-ui-v2", "agentos-mcp-vendor-rest")
    pins = [c[2] for c in calls if c[0] == "crane" and c[1] == "digest" and "@" not in c[2]
            and c[2].endswith(":dev-0123456789ab")]
    # Pinned FIRST (before preflight, which scans those digests): the first crane reads.
    assert pins[:len(apps)] == [f"{ECR}/{a}:dev-0123456789ab" for a in apps]
    assert last(lambda c: c[0] == "crane") < first(is_apply)
    upgrade = _helm_command(tmp_path, "upgrade",
                            PROD_IMAGE_DIGESTS=",".join(f"{a}={zero}" for a in apps))
    ups = [c[1:] for c in calls if is_upgrade(c)]
    for chart, argv in zip(CHARTS, ups):
        assert argv == [*upgrade[chart], "--kube-context", CTX, "--server-side=true",
                        "--force-conflicts", "--wait", "--timeout", "10m"]
    assert (tmp_path / "run" / "helm-agentos-api.log").exists()


def test_apply_converges_every_preapplied_object_to_the_render(tmp_path: Path) -> None:
    """#2723: a key a deploy DROPS must leave the cluster in step 2. Server-side apply keeps a
    map key helm co-owns, so each applied object's content is then set to the render by a JSON
    patch — after its apply, before eso-wait."""
    res, calls = _run(tmp_path, "deploy-prod.sh", "--apply")
    assert res.returncode == 0, res.stdout + res.stderr
    is_apply = lambda c: c[0] == "kubectl" and "apply" in c  # noqa: E731
    is_patch = lambda c: c[0] == "kubectl" and c[3] == "patch"  # noqa: E731
    is_wait = lambda c: c[0] == "kubectl" and c[3:5] == ["get", "-f"]  # noqa: E731
    order = [("apply" if is_apply(c) else "patch", c[c.index("-n") + 1])
             for c in calls if is_apply(c) or is_patch(c)]
    stems = (*ESO_CHARTS, *HOOK_CONFIG_CHARTS)
    assert order == [(step, NS[c]) for c in stems for step in ("apply", "patch")]
    last_patch = max(i for i, c in enumerate(calls) if is_patch(c))
    assert last_patch < next(i for i, c in enumerate(calls) if is_wait(c))
    for c in (c for c in calls if is_patch(c)):
        assert c[1:3] == ["--context", CTX] and c[4:6] == ["ExternalSecret.external-secrets.io", "x"]
        assert "--type=json" in c
        ops = json.loads(Path(c[c.index("--patch-file") + 1]).read_text())
        # The WHOLE content field, so nothing the render no longer has can survive in it.
        assert ops == [{"op": "add", "path": "/spec", "value": {
            "data": [], "target": {"name": "x", "template": {"data": {"A": "{{ .a }}"}}}}}]
    plan, _ = _run(tmp_path, "deploy-prod.sh", "--plan")
    assert plan.stdout.count("    converge: kubectl") == len(stems)


def test_eso_wait_failure_prints_why_each_externalsecret_is_not_ready(tmp_path: Path) -> None:
    """#2723: the job log must say WHY (Ready message + Warning events), not only the reason."""
    res, calls = _run(tmp_path, "deploy-prod.sh", "--apply", ESO_WAIT_TIMEOUT="0",
                      STUB_ESO_READY="False", STUB_ESO_REASON="SecretSyncedError")
    assert res.returncode == 1
    assert "--- agentos/x" in res.stderr
    assert 'map has no entry for key "gone"' in res.stderr
    assert "UpdateFailed error applying template" in res.stderr
    assert "eso-wait failed — nothing was helm-upgraded" in res.stderr
    assert not [c for c in calls if c[0] == "helm" and c[1] == "upgrade"]
    events = next(c for c in calls if c[0] == "kubectl" and c[3:5] == ["get", "events"])
    assert "involvedObject.kind=ExternalSecret,involvedObject.name=x,type=Warning" in events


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
    for name in ("context", "env", "tools", "api", "namespace", "crd", "store", "storage",
                 "istio", "gateway", "images"):
        assert f"PASS  {name}" in res.stdout, name
    gw = [c for c in calls if c[0] == "kubectl" and "gateway.networking.istio.io" in c]
    assert [c[3:7] for c in gw] == [["get", "gateway.networking.istio.io",
                                     "istio-external-gateway", "-n"]]
    assert gw[0][7] == "istio-system"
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


def _kube_api_calls(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if c[0] == "kubectl" and c[1:3] == ["--context", CTX]]


@pytest.mark.parametrize("err", [
    "Unable to connect to the server: dial tcp 10.0.12.34:443: i/o timeout",
    "Unable to connect to the server: net/http: TLS handshake timeout",
    "error: context deadline exceeded (Client.Timeout exceeded while awaiting headers)",
])
def test_preflight_names_prod_jump_when_the_api_is_unreachable(tmp_path: Path, err: str) -> None:
    """R-5: the prod EKS API is private — one bounded probe, then stop, saying where to run."""
    res, calls = _run(tmp_path, "preflight.sh", "--skip-images", STUB_API_ERR=err)
    assert res.returncode == 1
    row = next(ln for ln in res.stdout.splitlines() if ln.startswith("FAIL  api"))
    assert "private" in row and "prod-jump" in row and err in row
    assert " exited " not in res.stderr, "a handled probe failure must not trip the ERR trap"
    api = _kube_api_calls(calls)
    assert [c[3:5] for c in api] == [["get", "--raw"]], "no API call after the failed probe"
    assert "--request-timeout=10s" in api[0]


def test_preflight_api_error_that_is_not_network_is_printed_as_is(tmp_path: Path) -> None:
    err = "error: You must be logged in to the server (Unauthorized)"
    res, _ = _run(tmp_path, "preflight.sh", "--skip-images", STUB_API_ERR=err)
    assert res.returncode == 1
    row = next(ln for ln in res.stdout.splitlines() if ln.startswith("FAIL  api"))
    assert err in row and "prod-jump" not in row


@pytest.mark.parametrize("hosts", [
    "agentos.example.com", "other.example.com agentos.example.com", "*/agentos.example.com",
    "agentos/agentos.example.com", "*.example.com", "*",
])
def test_preflight_gateway_serves_the_prod_host(tmp_path: Path, hosts: str) -> None:
    res, _ = _run(tmp_path, "preflight.sh", "--skip-images", STUB_GW_HOSTS=hosts)
    assert res.returncode == 0, res.stdout + res.stderr
    assert f"PASS  gateway    Gateway {GW_REF} serves agentos.example.com" in res.stdout


@pytest.mark.parametrize(("over", "needle"), [
    ({"STUB_GW_HOSTS": "other.example.com"}, "does not serve agentos.example.com"),
    ({"STUB_GW_HOSTS": ""}, "(hosts: none)"),
    ({"STUB_GW_HOSTS": "./agentos.example.com"}, "does not serve"),
    ({"STUB_GW_HOSTS": "istio-system/agentos.example.com"}, "does not serve"),
    ({"STUB_GW_HOSTS": "*.agentos.example.com"}, "does not serve"),
    ({"STUB_GW_ERR": 'Error from server (NotFound): gateways.networking.istio.io '
                     '"istio-external-gateway" not found'}, f"Gateway {GW_REF} not found"),
    ({"STUB_GW_ERR": "Error from server (Forbidden): gateways is forbidden"},
     "cannot read Gateway"),
])
def test_preflight_fails_when_the_gateway_does_not_serve_the_host(
        tmp_path: Path, over: dict, needle: str) -> None:
    res, _ = _run(tmp_path, "preflight.sh", "--skip-images", **over)
    assert res.returncode == 1
    row = next(ln for ln in res.stdout.splitlines() if ln.startswith("FAIL  gateway"))
    assert needle in row
    assert " exited " not in res.stderr


# ---- public route + render-helm.sh secret table --------------------------------------------

needs_helm = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")
RENDER = DEPLOY / "render-helm.sh"
TABLE_HEAD = ("SECRETS MANAGER — secret → required properties (from the rendered "
              "ExternalSecrets; names only)")


def _render(tmp: Path, path: str | None = None,
            bash: str = "bash") -> subprocess.CompletedProcess[str]:
    return subprocess.run([bash, str(RENDER), "--output", str(tmp / "out")], capture_output=True,
                          text=True, env=_env(tmp, path=path, PUBLIC_ROUTE_GATEWAY_REF=GW_REF))


def _table(stdout: str) -> list[str]:
    lines = stdout.splitlines()
    return lines[lines.index(TABLE_HEAD) + 1:]


@needs_helm
def test_prod_public_route_binds_to_the_devops_gateway(tmp_path: Path) -> None:
    """R-3: DevOps owns the prod Gateway — the chart renders none, the route binds to the ref."""
    res = _render(tmp_path)
    assert res.returncode == 0, res.stderr
    docs = _docs(tmp_path, "agentos-public-route")
    assert not [d for d in docs if d["kind"] == "Gateway"]
    (vs,) = [d for d in docs if d["kind"] == "VirtualService"]
    assert vs["spec"]["gateways"] == [GW_REF]
    assert vs["spec"]["hosts"] == ["agentos.example.com"]


@needs_helm
def test_secret_table_is_every_rendered_remote_ref(tmp_path: Path) -> None:
    """R-2: the table equals the (key, property) pairs of the rendered ExternalSecrets —
    whatever key layout the charts use — sorted, one row per secret."""
    res = _render(tmp_path)
    assert res.returncode == 0, res.stderr
    want: dict[str, set[str]] = {}
    for chart in CHARTS:
        for d in _docs(tmp_path, chart):
            if d["kind"] == "ExternalSecret":
                for row in d["spec"].get("data", []):
                    ref = row["remoteRef"]
                    want.setdefault(ref["key"], set()).add(ref.get("property", "(whole value)"))
    assert want
    rows = [ln.split(None, 1) for ln in _table(res.stdout)]
    assert [k for k, _ in rows] == sorted(want)
    assert {k: set(p.split(", ")) for k, p in rows} == want
    assert all(p.split(", ") == sorted(p.split(", ")) for _, p in rows)


_FAKE_HELM = r"""#!/bin/bash
[ "$1" = template ] || exit 0
case "$2" in
  agentos-api) cat <<'YAML'
---
# Source: agentos-api/templates/externalsecret.yaml
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: agentos-api-secret
spec:
  secretStoreRef:
    name: aws-secretsmanager
    kind: SecretStore
  target:
    template:
      data:
        AGENTOS_DB_URL: "postgresql://{{ .db_username }}@h/n"
  data:
    - secretKey: redis_url
      remoteRef:
        key: "/agentos/prod/agentos-api"
        property: redis.url
    - secretKey: db_username
      remoteRef:
        key: /agentos/prod/agentos-api
        property: 'db.username'
    - secretKey: s3_access_key
      remoteRef:
        key: /agentos/prod/s3/agentos-prod
        property: access_key
---
apiVersion: v1
kind: ConfigMap
metadata:
  name: not-a-secret
data:
  remoteRef: ignored
YAML
  ;;
  agentos-bff) cat <<'YAML'
---
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: agentos-bff-secret
spec:
  data:
    - secretKey: blob
      remoteRef:
        key: /agentos/prod/agentos-bff
    - secretKey: db_username
      remoteRef:
        key: /agentos/prod/agentos-api
        property: db.username
YAML
  ;;
esac
"""


def _fake_helm(tmp: Path, body: str = _FAKE_HELM) -> str:
    bindir = tmp / "fakebin"
    bindir.mkdir()
    (bindir / "helm").write_text(body)
    (bindir / "helm").chmod(0o755)
    return f"{bindir}:{os.environ['PATH']}"


@pytest.mark.parametrize("bash", BASHES)
def test_secret_table_shape_and_order(tmp_path: Path, bash: str) -> None:
    """Only spec.data[].remoteRef of ExternalSecret documents, quotes stripped, keys and
    properties sorted + unique, "(whole value)" when no property — never template data."""
    res = _render(tmp_path, path=_fake_helm(tmp_path), bash=bash)
    assert res.returncode == 0, res.stderr
    assert _table(res.stdout) == [
        "  /agentos/prod/agentos-api      db.username, redis.url",
        "  /agentos/prod/agentos-bff      (whole value)",
        "  /agentos/prod/s3/agentos-prod  access_key",
    ]
    assert "postgresql" not in res.stdout and "ignored" not in res.stdout


def test_secret_table_says_none_when_nothing_reads_a_secret(tmp_path: Path) -> None:
    res = _render(tmp_path, path=_fake_helm(tmp_path, "#!/bin/bash\nexit 0\n"))
    assert res.returncode == 0, res.stderr
    assert _table(res.stdout) == ["  (none — no ExternalSecret remoteRef in the render)"]


def test_secret_table_fails_loud_on_a_remote_ref_without_key(tmp_path: Path) -> None:
    body = _FAKE_HELM.replace("        key: /agentos/prod/agentos-bff\n", "        version: v1\n")
    res = _render(tmp_path, path=_fake_helm(tmp_path, body))
    assert res.returncode == 1
    assert "ExternalSecret agentos-bff-secret: remoteRef without key" in res.stderr
    assert "G4 render gate PASS" not in res.stdout


def test_secret_table_fails_loud_on_data_from(tmp_path: Path) -> None:
    """spec.dataFrom reads whole secrets the table cannot list: refuse, never omit."""
    body = _FAKE_HELM.replace(
        "  data:\n    - secretKey: blob\n",
        "  dataFrom:\n    - extract:\n        key: /agentos/prod/agentos-bff\n"
        "  data:\n    - secretKey: blob\n")
    assert body != _FAKE_HELM
    res = _render(tmp_path, path=_fake_helm(tmp_path, body))
    assert res.returncode == 1
    assert "ExternalSecret agentos-bff-secret: spec.dataFrom" in res.stderr
    assert "G4 render gate PASS" not in res.stdout


# ---- smoke-prod.sh -------------------------------------------------------------------------

def test_smoke_checks_every_live_probe_from_the_shared_table(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "smoke-prod.sh")
    assert res.returncode == 0, res.stdout + res.stderr
    curls = [c for c in calls if c[0] == "curl" and "-D" not in c]
    assert [c[-1] for c in curls] == [f"https://agentos.example.com{p}" for _, p in _live_probes()]
    assert all("--path-as-is" in c for c in curls)
    # #2327 H-8: the security headers are checked on the Portal, on the api and on a path the
    # gateway answers itself (directResponse) — the deny routes carry them too.
    heads = [c[-1] for c in calls if c[0] == "curl" and "-D" in c]
    assert heads == [f"https://agentos.example.com{p}" for p in ("/", "/api/healthz", "/api/metrics")]
    assert sum(line.startswith("header ") for line in res.stdout.splitlines()) == 15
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


# ---- PROD_CHARTS: one wave of charts (spec prod-devops-alignment R-11) -----------------------

_WAVE_ENV = {"PROD_CHARTS": " ".join(WAVE_1), "PROD_MCP_GATEWAY_VALUES": "",
             "PROD_MCP_EXTERNAL_GATEWAY_VALUES": "", "PROD_OIDC_JWKS_FILE": "",
             "PROD_OTEL_ENDPOINT": "", "PROD_EGRESS_S3": "none", "PROD_EGRESS_MCP": "none"}


def test_plan_with_prod_charts_is_only_that_wave(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "deploy-prod.sh", "--plan", FAIL_ALL="1", **_WAVE_ENV)
    assert res.returncode == 0, res.stderr
    assert calls == []
    lines = res.stdout.splitlines()
    assert [ln.split()[1].rstrip(":") for ln in lines if ln.startswith("  HELM ")] == list(WAVE_1)
    assert [ln.split()[1] for ln in lines if ln.startswith("  ESO ")] == [
        c for c in ESO_CHARTS if c in WAVE_1]
    assert not [ln for ln in lines if "mcp" in ln and not ln.startswith("NOTE ")
                and "MCP_GATEWAY_URL" not in ln and "mcpGateway" not in ln]
    for needle in ("NOTE chart agentos-mcp-gateway is not in this run",
                   "NOTE PROD_OTEL_ENDPOINT unset", "NOTE PROD_EGRESS_S3=none"):
        assert needle in res.stdout


@pytest.mark.parametrize("value", [
    "agentos-api agentos-worker\nagentos-bff",       # newline-separated
    "agentos-api,agentos-worker\tagentos-bff",       # tab-separated
])
def test_prod_charts_takes_any_whitespace_and_never_drops_an_entry(tmp_path: Path,
                                                                   value: str) -> None:
    res, _ = _run(tmp_path, "rollback-prod.sh", "--plan", FAIL_ALL="1", PROD_CHARTS=value)
    assert res.returncode == 0, res.stderr
    rows = [ln.split()[1].rstrip(":") for ln in res.stdout.splitlines()
            if ln.startswith("ROLLBACK ")]
    assert rows == ["agentos-bff", "agentos-worker", "agentos-api"]


def test_prod_charts_glob_is_a_name_not_a_pattern(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "rollback-prod.sh", "--plan", FAIL_ALL="1", PROD_CHARTS="*")
    assert res.returncode != 0 and calls == []
    assert "PROD_CHARTS: unknown chart '*'" in res.stderr
    assert res.stderr.count("unknown chart") == 1, "the cwd must not be globbed into the message"


def test_rollback_with_prod_charts_is_that_wave_reversed(tmp_path: Path) -> None:
    res, _ = _run(tmp_path, "rollback-prod.sh", "--plan", FAIL_ALL="1", **_WAVE_ENV)
    assert res.returncode == 0, res.stderr
    rows = [ln.split()[1].rstrip(":") for ln in res.stdout.splitlines()
            if ln.startswith("ROLLBACK ")]
    assert rows == list(reversed(WAVE_1))
    res, _ = _run(tmp_path, "rollback-prod.sh", "--plan", "--release", "agentos-mcp-gateway",
                  FAIL_ALL="1", **_WAVE_ENV)
    assert res.returncode != 0 and "unknown release 'agentos-mcp-gateway'" in res.stderr


def test_rollback_apply_refuses_before_the_first_rollback_when_a_release_is_missing(
        tmp_path: Path) -> None:
    """A deploy that left charts out (PROD_CHARTS) rolled back without it must not stop half-way."""
    res, calls = _run(tmp_path, "rollback-prod.sh", "--apply",
                      STUB_HELM_MISSING="agentos-mcp-gateway agentos-mcp-external-gateway")
    assert res.returncode != 0
    assert "not installed: agentos-mcp-external-gateway agentos-mcp-gateway" in res.stderr
    assert "PROD_CHARTS" in res.stderr
    assert not [c for c in calls if c[:2] == ["helm", "rollback"]]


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


def test_header_parser_matches_yaml() -> None:
    spec = importlib.util.spec_from_file_location("probes", DEPLOY / "lib" / "probes.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    values = ROOT / "infra" / "helm" / "agentos-public-route" / "values.yaml"
    want = list(yaml.safe_load(values.read_text())["securityHeaders"])
    assert mod.security_headers(values.read_text()) == want and len(want) == 5
    with pytest.raises(ValueError):
        mod.security_headers("host: x\n")
