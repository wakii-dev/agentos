"""Spec dev-env-eks T-10 (GitLab #1568): image builds + the pytest suite run INSIDE dev EKS.

``scripts/lib/eks-builder.sh`` (in-cluster BuildKit + registry auth) and
``scripts/lib/test-eks.sh`` (pytest Job) are rendered offline here, with stub binaries on PATH:
the ECR token never reaches argv/stdout/stderr and lands only in a 0600 file of a 0700 dir; a
build always goes to the in-cluster builder (no local daemon); the pytest Job never retries a
red run, runs non-root without a service-account token, and gets its PG password only through a
secretKeyRef; the test image installs exactly the api image's dependencies.
"""
from __future__ import annotations

import base64
import json
import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
BUILDER = ROOT / "scripts" / "lib" / "eks-builder.sh"
TESTLIB = ROOT / "scripts" / "lib" / "test-eks.sh"
TOKEN = "eyFAKE-ecr-token-0123456789abcdef"   # a stub value, not a credential


def _stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)


@pytest.fixture()
def stubs(tmp_path: Path) -> Path:
    """PATH with a fake aws (prints the token), a python3 shim that records its argv, a fake
    docker (records argv) and the docker-buildx plugin dir the config must point at."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir, "aws", f'echo "{TOKEN}"\n')
    _stub(bin_dir, "python3", f'printf "%s\\n" "$*" >> "{tmp_path}/python-argv.log"\n'
                              f'exec "{sys.executable}" "$@"\n')
    _stub(bin_dir, "docker", f'printf "%s\\n" "$*" >> "{tmp_path}/docker-argv.log"\n')
    plug = tmp_path / "plugins"
    plug.mkdir()
    _stub(plug, "docker-buildx", "exit 0\n")
    return bin_dir


def _bash(script: str, tmp_path: Path, bin_dir: Path | None = None,
          **env: str) -> subprocess.CompletedProcess:
    # the interpreter's dir: python3 lives in /usr/local/bin in the pytest image (EKS run)
    sys_path = f"{os.path.dirname(sys.executable)}:/usr/bin:/bin"
    path = f"{bin_dir}:{sys_path}" if bin_dir else sys_path
    base = {"PATH": path, "HOME": str(tmp_path), "TMPDIR": str(tmp_path),
            "DOCKER_CLI_PLUGIN_DIR": str(tmp_path / "plugins"),
            "DEV_EKS_AWS_PROFILE": "p", "DEV_EKS_AWS_REGION": "r"}
    return subprocess.run(["bash", "-c", f". {BUILDER}; . {TESTLIB}; {script}"],
                          env={**base, **env}, capture_output=True, text=True, timeout=60)


def test_docker_config_holds_the_token_only_in_a_private_file(tmp_path, stubs):
    res = _bash('eks_docker_config registry.example.test; echo "DIR=$DOCKER_CONFIG"',
                tmp_path, stubs)
    assert res.returncode == 0, res.stderr
    assert TOKEN not in res.stdout + res.stderr
    cfg_dir = Path(res.stdout.split("DIR=")[1].strip())
    cfg = cfg_dir / "config.json"
    assert stat.S_IMODE(cfg_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(cfg.stat().st_mode) == 0o600
    data = json.loads(cfg.read_text())
    auth = base64.b64decode(data["auths"]["registry.example.test"]["auth"]).decode()
    assert auth == f"AWS:{TOKEN}"
    assert data["cliPluginsExtraDirs"] == [str(tmp_path / "plugins")]
    # the token went aws → pipe → python stdin: never an argument of any process we spawn
    assert TOKEN not in (tmp_path / "python-argv.log").read_text()


def test_docker_config_cleanup_removes_the_dir(tmp_path, stubs):
    res = _bash('eks_docker_config reg.example.test; d="$DOCKER_CONFIG"; '
                'eks_docker_config_cleanup; [ ! -e "$d" ] && echo gone', tmp_path, stubs)
    assert res.stdout.strip().endswith("gone"), res.stderr


def test_build_goes_to_the_in_cluster_builder_only(tmp_path, stubs):
    res = _bash('eks_docker_config reg.example.test; '
                f'eks_build_push df ctx reg.example.test/frt/agentos/x:t "{tmp_path}/b.log" '
                '--build-arg A=1', tmp_path, stubs)
    assert res.returncode == 0, res.stderr
    argv = (tmp_path / "docker-argv.log").read_text().split()
    assert argv[:2] == ["buildx", "build"]
    assert argv[argv.index("--builder") + 1] == "agentos-eks"
    assert argv[argv.index("--platform") + 1] == "linux/amd64"
    assert "--push" in argv and "--load" not in argv
    assert "BASE_REGISTRY=docker.io/library" in argv and "A=1" in argv
    assert argv[-2:] == ["ctx", "--progress=plain"]


def test_build_without_registry_auth_fails_loud(tmp_path, stubs):
    res = _bash(f'eks_build_push df ctx ref "{tmp_path}/b.log"', tmp_path, stubs)
    assert res.returncode != 0 and "registry auth not set up" in res.stderr
    assert not (tmp_path / "docker-argv.log").exists()


def test_builder_is_rootless_on_the_app_pool_with_a_gp2_cache(tmp_path):
    res = _bash(f'eks_builder_driver_opts; eks_builder_manifests "{tmp_path}/m.yaml"; '
                f'eks_builder_owner_job "{tmp_path}/j.yaml"', tmp_path)
    assert res.returncode == 0, res.stderr
    opts = res.stdout
    assert "rootless=true" in opts and "namespace=agentos-build" in opts
    assert "image=moby/buildkit:v0.34.1-rootless" in opts
    assert "karpenter.sh/nodepool=eks-agentos" in opts
    assert "key=dedicated,operator=Equal,value=agentos,effect=NoSchedule" in opts
    docs = list(yaml.safe_load_all((tmp_path / "m.yaml").read_text()))
    pvc = next(d for d in docs if d["kind"] == "PersistentVolumeClaim")
    assert pvc["metadata"]["name"] == "buildkitd-agentos-eks0-0"   # = the StatefulSet's claim
    assert pvc["spec"]["storageClassName"] == "gp2"
    job = yaml.safe_load((tmp_path / "j.yaml").read_text())
    (c,) = job["spec"]["template"]["spec"]["containers"]
    assert c["securityContext"]["capabilities"] == {"drop": ["ALL"], "add": ["CHOWN", "FOWNER"]}
    assert c["securityContext"]["allowPrivilegeEscalation"] is False


def test_builder_reserves_one_cpu_and_bursts_without_a_cpu_limit(tmp_path):
    """#1582: measured ~0 CPU idle / ≤3.7 CPU building — reserve 1, never cap CPU."""
    opts = _bash("eks_builder_driver_opts", tmp_path).stdout.splitlines()[0].split(",")
    assert "requests.cpu=1" in opts
    assert not [o for o in opts if o.startswith("limits.cpu")]
    assert "requests.memory=6Gi" in opts and "limits.memory=12Gi" in opts


def _inspect(opts_line: str, kubeconfig: str) -> str:
    """`docker buildx inspect` as it prints a kubernetes-driver node (key="value" options)."""
    kv = " ".join('%s="%s"' % tuple(o.split("=", 1)) for o in opts_line.split(","))
    return (f"Endpoint: kubernetes:///agentos-eks?kubeconfig={kubeconfig.replace('/', '%2F')}\n"
            f"Driver Options: {kv}\n")


def test_a_builder_with_other_driver_options_is_stale(tmp_path):
    """#1582: a request change must recreate the builder (the old check only looked at the
    kubeconfig + image, so a right-sized request would never reach the StatefulSet)."""
    kcfg = str(tmp_path / "kubeconfig")
    opts = _bash("eks_builder_driver_opts", tmp_path).stdout.splitlines()[0]
    current, old = _inspect(opts, kcfg), _inspect(opts.replace("requests.cpu=1", "requests.cpu=3"), kcfg)
    for have, want_rc in ((current, 0), (old, 1), (_inspect(opts, "/other"), 1), ("", 1)):
        res = _bash('eks_builder_matches "$HAVE"', tmp_path, KUBECONFIG=kcfg, HAVE=have)
        assert res.returncode == want_rc, (have, res.stderr)


def _job(tmp_path: Path, *args: str) -> dict:
    target = tmp_path / "job.json"
    res = _bash(f'test_eks_job "{target}" agentos-test-x reg/test:t reg/pg:17 6 900 '
                + " ".join(args), tmp_path)
    assert res.returncode == 0, res.stderr
    return json.loads(target.read_text())


def test_pytest_job_never_retries_and_gets_the_password_only_by_reference(tmp_path):
    job = _job(tmp_path, "services", "-n", "6", "-ra")
    spec = job["spec"]
    assert spec["backoffLimit"] == 0 and spec["activeDeadlineSeconds"] == 900
    pod = spec["template"]["spec"]
    assert pod["restartPolicy"] == "Never"
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert pod["nodeSelector"]["karpenter.sh/nodepool"] == "eks-agentos"
    assert pod["tolerations"][0]["value"] == "agentos"
    (pg,) = pod["initContainers"]
    (tester,) = pod["containers"]
    assert pg["restartPolicy"] == "Always" and pg["image"] == "reg/pg:17"
    assert pg["securityContext"]["readOnlyRootFilesystem"] is True   # = the env's Bitnami PG pod
    assert tester["args"] == ["services", "-n", "6", "-ra"]
    assert tester["resources"]["requests"]["cpu"] == "6"
    for c in (pg, tester):
        for e in c["env"]:
            if "PASSWORD" in e["name"]:
                assert "value" not in e
                assert e["valueFrom"]["secretKeyRef"] == {"name": "agentos-test-x", "key": "password"}
        assert c["securityContext"]["allowPrivilegeEscalation"] is False


@pytest.mark.parametrize("given, expected", [
    ([], ["services", "-n", "8", "-ra"]),
    (["-k", "kb or auth"], ["-k", "kb or auth", "services", "-n", "8", "-ra"]),
    (["services/tests/test_x.py", "-n", "2"], ["services/tests/test_x.py", "-n", "2", "-ra"]),
    (["-n4", "services/tests"], ["-n4", "services/tests", "-ra"]),
])
def test_default_pytest_args(tmp_path, given, expected):
    quoted = " ".join("'" + a + "'" for a in given)
    res = _bash(f"test_eks_default_args 8 {quoted}", tmp_path)
    assert res.stdout.splitlines() == expected


def test_pg_image_tag_is_the_env_pg_tag(tmp_path):
    res = _bash(f"test_eks_pg_tag {ROOT}", tmp_path)
    values = yaml.safe_load((ROOT / "infra/helm/bootstrap/values/postgres.values.eks.yaml").read_text())
    assert res.stdout.strip() == values["image"]["tag"]


def _block(dockerfile: str) -> list[str]:
    """Base + apt + requirements: from `FROM` to the `pip install -r` line (comments dropped)."""
    lines = [ln for ln in (ROOT / "infra/docker" / dockerfile).read_text().splitlines()
             if ln.strip() and not ln.lstrip().startswith("#")]
    start = next(i for i, ln in enumerate(lines) if ln.startswith("FROM"))
    end = next(i for i, ln in enumerate(lines) if "pip install -r /app/services/requirements.txt" in ln)
    return lines[start:end + 1]


def test_test_image_installs_exactly_the_api_dependencies():
    assert _block("test.Dockerfile") == _block("api.Dockerfile")


def _embedding_bake(dockerfile: str) -> list[str]:
    """The KB embedding-model bake: from ``ARG EMBEDDING_MODEL=`` through the ENV that
    exports the pinned revision (comments dropped)."""
    lines = [ln for ln in (ROOT / "infra/docker" / dockerfile).read_text().splitlines()
             if ln.strip() and not ln.lstrip().startswith("#")]
    start = next(i for i, ln in enumerate(lines) if ln.startswith("ARG EMBEDDING_MODEL="))
    end = next(i for i, ln in enumerate(lines)
               if "AGENTOS_EMBEDDING_MODEL_REVISION=$EMBEDDING_MODEL_REVISION" in ln)
    return lines[start:end + 1]


def test_test_image_bakes_the_api_embedding_model():
    """#1611: the real-model gates (@requires_embedding_model) need the model production
    serves, offline (the Job has no egress) — the same bake as the api image, byte for byte."""
    assert _embedding_bake("test.Dockerfile") == _embedding_bake("api.Dockerfile")


def test_context_is_the_git_visible_tree_only(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text("secret.yaml\n")
    (repo / "a.py").write_text("x = 1\n")
    (repo / "secret.yaml").write_text("password: nope\n")
    (repo / "qa-lab").mkdir()
    (repo / "qa-lab" / "big.bin").write_text("0")
    subprocess.run(["git", "-C", str(repo), "add", "a.py", ".gitignore"], check=True)
    (repo / "new_untracked.py").write_text("y = 2\n")
    dest = tmp_path / "ctx"
    (dest / "stale").mkdir(parents=True)
    (dest / "stale" / "old.py").write_text("old\n")
    res = _bash(f'test_eks_sync_context "{repo}" "{dest}"', tmp_path)
    assert res.returncode == 0, res.stderr
    got = sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file())
    assert got == [".gitignore", "a.py", "new_untracked.py"]


def test_context_cleanup_accepts_windows_relative_paths(tmp_path, stubs):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    tracked = Path("infra/nested/build.txt")
    (repo / tracked).parent.mkdir(parents=True)
    (repo / tracked).write_text("tracked content")
    subprocess.run(["git", "-C", str(repo), "add", tracked.as_posix()], check=True)

    dest = tmp_path / "ctx"
    stale = dest / "infra/nested/stale.txt"
    stale.parent.mkdir(parents=True)
    stale.write_text("stale")
    windows_relpath = """
import os, sys
relpath = os.path.relpath
os.sep = chr(92)
os.path.relpath = lambda *args: relpath(*args).replace("/", os.sep)
source = sys.argv[1]
sys.argv = ["-c", *sys.argv[2:]]
exec(source)
"""
    # Keep real filesystem operations, but give the cleanup loop Windows separators.
    _stub(stubs, "python3",
          f'exec "{sys.executable}" -I -c {shlex.quote(windows_relpath)} "$3" "$4" "$5"\n')
    res = _bash(f'test_eks_sync_context "{repo}" "{dest}"', tmp_path, stubs)

    assert res.returncode == 0, res.stderr
    assert (dest / tracked).read_text() == "tracked content"
    assert not stale.exists()


def test_test_eks_scripts_keep_lf_with_git_autocrlf(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    files = {
        "scripts/test-eks.sh": b"#!/usr/bin/env bash\necho launcher\n",
        "scripts/test-eks/incluster-entrypoint.sh": b"#!/usr/bin/env bash\necho entrypoint\n",
        "control.txt": b"checkout control\n",
    }
    (tmp_path / ".gitattributes").write_bytes((ROOT / ".gitattributes").read_bytes())
    for name, contents in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    subprocess.run(["git", "-C", str(tmp_path), "add", ".gitattributes", *files], check=True)
    for name in files:
        (tmp_path / name).unlink()
    subprocess.run([
        "git", "-C", str(tmp_path), "-c", "core.autocrlf=true", "checkout-index", "--all",
    ], check=True)

    for name in files:
        if name.endswith(".sh"):
            assert (tmp_path / name).read_bytes() == files[name]
    assert (tmp_path / "control.txt").read_bytes() == b"checkout control\r\n"


@pytest.mark.parametrize("script", [
    "scripts/lib/eks-builder.sh", "scripts/lib/test-eks.sh", "scripts/test-eks.sh",
    "scripts/test-eks/incluster-entrypoint.sh",
])
def test_scripts_parse(script):
    subprocess.run(["bash", "-n", str(ROOT / script)], check=True)


def test_no_secret_reaches_the_job_manifest_on_disk(tmp_path):
    job = _job(tmp_path)
    blob = json.dumps(job)
    assert "PGPASSWORD" in blob and "secretKeyRef" in blob
    assert not os.environ.get("PGPASSWORD") or os.environ["PGPASSWORD"] not in blob


@pytest.mark.parametrize("first_error, calls, rc", [
    ("ERROR: failed to receive status: rpc error: code = Unavailable desc = error reading from server: EOF", 2, 0),
    ("ERROR: failed to solve: process did not complete successfully: exit code: 1", 1, 1),
])
def test_build_retries_only_a_dropped_transport(tmp_path, stubs, first_error, calls, rc):
    # docker fails once with <first_error>, then succeeds; a real build error is never retried
    _stub(stubs, "docker", f'printf "%s\\n" "$*" >> "{tmp_path}/docker-argv.log"\n'
                           f'if [ ! -f "{tmp_path}/once" ]; then touch "{tmp_path}/once"; '
                           f'echo "{first_error}"; exit 1; fi\n')
    res = _bash('eks_docker_config reg.example.test; RANDOM=0; sleep() { :; }; '
                f'eks_build_push df ctx ref "{tmp_path}/b.log"', tmp_path, stubs)
    assert res.returncode == rc, res.stderr
    assert len((tmp_path / "docker-argv.log").read_text().splitlines()) == calls
