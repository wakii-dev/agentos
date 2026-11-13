"""Spec dev-env-eks T-5 (stage 3): the E2E lanes run INSIDE the dev EKS cluster.

``scripts/lib/e2e-incluster.sh`` renders the runner's RBAC and Job offline; these tests pin
the parts a reviewer must be able to trust without a cluster: least-privilege RBAC (no
wildcard, no secrets, writes limited to restarting agentos-api), a Job that never retries a
red run, runs non-root with the accounts only as a Secret volume (never as env/argv), and
reaches the ingress through hostAliases on the PUBLIC host.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts" / "lib" / "e2e-incluster.sh"
JOBLIB = ROOT / "scripts" / "lib" / "eks-job.sh"
TESTLIB = ROOT / "scripts" / "lib" / "test-eks.sh"
ENTRY = ROOT / "scripts" / "e2e" / "incluster-entrypoint.sh"


def _bash(script: str, **env: str) -> str:
    base = {"PATH": "/usr/bin:/bin", "E2E_KCTX": "eks-agentos-dev", "PY": sys.executable}
    out = subprocess.run(["bash", "-c", f". {LIB}; {script}"], env={**base, **env},
                         capture_output=True, text=True, timeout=30, check=True)
    return out.stdout


def _rbac(tmp_path: Path) -> list[dict]:
    target = tmp_path / "rbac.yaml"
    # _ekb_write is the cluster call — stub it so only the rendering runs.
    _bash(f'_ekb_write() {{ :; }}; e2e_incluster_rbac "{target}"')
    return [d for d in yaml.safe_load_all(target.read_text()) if d]


def test_rbac_is_least_privilege(tmp_path):
    docs = _rbac(tmp_path)
    kinds = sorted(d["kind"] for d in docs)
    assert kinds == ["ClusterRole", "ClusterRoleBinding", "Role", "Role", "RoleBinding",
                     "RoleBinding", "ServiceAccount"]
    for doc in docs:
        assert "agentops" not in json.dumps(doc)  # naming-ignore: asserts the v2 name is absent
        for rule in doc.get("rules", []):
            assert "*" not in rule["verbs"] and "*" not in rule["resources"]
            assert "secrets" not in rule["resources"]
            writes = set(rule["verbs"]) - {"get", "list", "watch"}
            if writes:   # only exec and the API restart may write
                assert (rule["resources"], sorted(writes)) in (
                    (["pods/exec"], ["create"]), (["deployments"], ["patch"]))
                if rule["resources"] == ["deployments"]:
                    assert rule["resourceNames"] == ["agentos-api"]
    roles = {d["metadata"]["namespace"]: d for d in docs if d["kind"] == "Role"}
    assert set(roles) == {"agentos", "agentos-infra"}
    cluster = next(d for d in docs if d["kind"] == "ClusterRole")
    assert cluster["rules"] == [{"apiGroups": [""], "resources": ["namespaces"],
                                 "resourceNames": ["agentos", "agentos-infra"], "verbs": ["get"]}]


def test_job_never_retries_and_carries_no_secret(tmp_path):
    target = tmp_path / "job.json"
    _bash(f'e2e_incluster_job "{target}" agentos-e2e-x registry.example/e2e:e2e-1 10.0.0.9 '
          '--quick --skip device2',
          E2E_HOST="dev-agentos.example.vn", SA="agentos-e2e-runner",
          DEV_CLUSTER="han1a-nonprod-agentos-eks", DEADLINE="600",
          DEV_EKS_OIDC_ISSUER="https://realm.example.test/realms/dev")
    job = json.loads(target.read_text())
    spec = job["spec"]
    assert spec["backoffLimit"] == 0 and spec["activeDeadlineSeconds"] == 600
    pod = spec["template"]["spec"]
    assert pod["restartPolicy"] == "Never"
    assert pod["serviceAccountName"] == "agentos-e2e-runner"
    assert pod["hostAliases"] == [{"ip": "10.0.0.9", "hostnames": [
        "dev-agentos.example.vn", "s3.dev-agentos.example.vn"]}]
    assert pod["securityContext"]["runAsNonRoot"] is True
    (container,) = pod["containers"]
    assert container["args"] == ["--quick", "--skip", "device2"]
    env = {e["name"]: e["value"] for e in container["env"]}
    assert env["E2E_INGRESS_ADDR"] == "10.0.0.9"
    # the sandbox guard's rule: the cluster entry must end in cluster/<dev cluster>
    assert env["E2E_KUBE_CLUSTER"].endswith(":cluster/han1a-nonprod-agentos-eks")
    assert not any(k for k in env if "PASSWORD" in k or "SECRET" in k)
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    vol = next(v for v in pod["volumes"] if v["name"] == "accounts")
    assert vol["secret"] == {"secretName": "agentos-e2e-runner", "defaultMode": 0o400}


def test_image_ref_fails_loud_without_a_build(tmp_path):
    out = subprocess.run(["bash", "-c", f". {LIB}; e2e_incluster_image"],
                         env={"PATH": "/usr/bin:/bin", "E2E_IMAGE_REF_FILE": str(tmp_path / "x")},
                         capture_output=True, text=True, timeout=30)
    assert out.returncode != 0 and "deploy-fast.sh --target eks e2e" in out.stderr


KUBECTL_STUB = r'''#!/bin/bash
# a one-pod Job that already finished its run with exit 3 and wrote run.tgz
printf '%s\n' "$*" >> "$STUB_LOG"
case "$*" in
  *"get pods -l job="*) printf 'pod-1' ;;
  *"get pod pod-1 -o jsonpath={.status.phase}"*) printf 'Running' ;;
  *"logs -f pod-1"*) echo "lane output" ;;
  *"exec pod-1 -c runner -- cat /work/out/rc"*) echo 3 ;;
  *"exec pod-1 -c runner -- cat /work/out/run.tgz"*) cat "$STUB_TGZ" ;;
  *"exec pod-1 -c runner -- touch /work/out/collected"*) ;;
  *) exit 1 ;;
esac
'''


def test_shared_job_helpers_follow_copy_and_collect(tmp_path):
    """#1580: ONE launch/stream/collect path (scripts/lib/eks-job.sh), exercised offline."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "kubectl").write_text(KUBECTL_STUB)
    (bin_dir / "kubectl").chmod(0o755)
    run = tmp_path / "src" / "20261030-1"
    run.mkdir(parents=True)
    (run / "golden2.log").write_text("ok")
    tgz = tmp_path / "run.tgz"
    subprocess.run(["tar", "-czf", str(tgz), "-C", str(tmp_path / "src"), "20261030-1"], check=True)
    log = tmp_path / "calls.log"
    out = subprocess.run(
        ["bash", "-c", f". {JOBLIB}; sleep() {{ :; }}; "
         "eks_job_wait_pod ctx agentos job-1 3 && eks_job_follow ctx agentos \"$EKS_JOB_POD\" runner 1 "
         f"&& eks_job_copy ctx agentos pod-1 runner /work/out/run.tgz {tmp_path}/got.tgz "
         "&& eks_job_mark_collected ctx agentos pod-1 runner && echo \"RC=$EKS_JOB_RC\""],
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "STUB_LOG": str(log), "STUB_TGZ": str(tgz)},
        capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert "RC=3" in out.stdout
    assert (tmp_path / "got.tgz").read_bytes() == tgz.read_bytes()
    calls = log.read_text()
    assert "--context ctx -n agentos exec pod-1 -c runner -- touch /work/out/collected" in calls


def test_both_job_launchers_use_the_shared_path():
    for lib in (LIB, TESTLIB):
        text = lib.read_text()
        assert "eks-job.sh" in text and "eks_job_follow" in text and "eks_job_copy" in text
        # no private copy of the stream/poll loop or the write-retry left behind
        assert "logs -f" not in text and "_eic_write" not in text


def test_scripts_parse():
    for path in (LIB, ENTRY, JOBLIB):
        subprocess.run(["bash", "-n", str(path)], check=True, timeout=30)
