"""install-all.sh step 10b points the Cowork update feed where the ci release job writes (#1960).

Runs the real step 10b with a stub kubectl that records the manifest it would apply.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
INSTALL = (REPO / "infra/helm/bootstrap/install-all.sh").read_text()
JENKINS = (REPO / "infra/jenkins/cowork-release-ci.Jenkinsfile").read_text()
MINIO = "proxy_pass http://minio.agentos-infra.svc.cluster.local:9000/cowork-releases/updates/;"


def apply_step(tmp_path: Path, env: dict[str, str]) -> tuple[int, str]:
    start, end = INSTALL.index("# 10b. RAI Cowork"), INSTALL.index('COWORK_DEPLOY="$(kc get')
    applied = tmp_path / "applied.yaml"
    script = ("set -euo pipefail\nsay() { :; }\ndie() { echo \"$*\" >&2; exit 1; }\n"
              f'kc() {{ cat > "{applied}"; }}\nDEV_EKS_HOST=feed.test APP_NS=agentos REPO_ROOT="{REPO}"\n'
              + INSTALL[start:end])
    r = subprocess.run(["bash", "-c", script], env={"PATH": "/usr/bin:/bin", **env},
                       capture_output=True, text=True)
    return r.returncode, applied.read_text() if applied.exists() else r.stderr


def jenkins_value(name: str) -> str:
    return re.search(rf"{name} = '([^']+)'", JENKINS).group(1)


def test_default_reads_the_bucket_the_ci_job_writes(tmp_path: Path) -> None:
    rc, manifest = apply_step(tmp_path, {})
    endpoint, bucket = jenkins_value("COWORK_FEED_S3_ENDPOINT_CI"), jenkins_value("COWORK_RELEASE_BUCKET")
    assert rc == 0, manifest
    assert f"proxy_pass {endpoint}/{bucket}/updates/;" in manifest
    assert f'proxy_set_header Host "{endpoint.removeprefix("https://")}";' in manifest
    assert MINIO not in manifest


def test_empty_host_keeps_the_in_cluster_minio(tmp_path: Path) -> None:
    rc, manifest = apply_step(tmp_path, {"COWORK_FEED_HOST": ""})
    assert rc == 0 and MINIO in manifest


def test_another_host_keeps_the_default_bucket_name(tmp_path: Path) -> None:
    rc, manifest = apply_step(tmp_path, {"COWORK_FEED_HOST": "s3.other.test", "COWORK_FEED_SCHEME": "https"})
    assert rc == 0 and "proxy_pass https://s3.other.test/cowork-releases/updates/;" in manifest


@pytest.mark.parametrize("env", [{"COWORK_FEED_BUCKET": "b-only"}, {"COWORK_FEED_SCHEME": "https"},
                                 {"COWORK_FEED_HOST": "h.test", "COWORK_FEED_BUCKET": "Bad/Name"}])
def test_incomplete_or_invalid_upstream_applies_nothing(tmp_path: Path, env: dict[str, str]) -> None:
    rc, message = apply_step(tmp_path, env)
    assert rc != 0 and "COWORK_FEED" in message
