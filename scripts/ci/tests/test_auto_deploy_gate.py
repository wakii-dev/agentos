"""auto_deploy_gate — scheduled dev-eks deploy decides build / skip / error (spec auto-deploy-eks, #2679)."""
from __future__ import annotations

import importlib.util
import io
import json
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("auto_deploy_gate", ROOT / "scripts/ci/auto_deploy_gate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

HEAD, OLD, OLDER = "h" * 40, "o" * 40, "p" * 40


NOW = datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc)
FRESH = "2026-12-03T02:55:00.000Z"
OLD_TS = "2026-12-03T01:00:00.000Z"


def dep(i, sha, status, job=None, at=FRESH):
    job = job or {"blocked": "manual", "created": "pending"}.get(status, status)
    return {"id": i, "sha": sha, "status": status, "deployable": {"status": job}, "created_at": at}


@pytest.mark.parametrize("deps, verdict, why", [
    ([dep(3, HEAD, "success"), dep(2, OLD, "success")], "skip", "already deployed"),
    ([dep(3, OLD, "running"), dep(2, OLDER, "success")], "skip", "in flight (job running)"),
    ([dep(3, OLD, "created", "waiting_for_resource")], "skip", "waiting_for_resource"),
    ([dep(3, OLD, "created", "pending")], "skip", "job pending"),
    ([dep(3, HEAD, "failed"), dep(2, OLD, "success")], "skip", "failed"),
    ([dep(3, HEAD, "canceled"), dep(2, OLD, "success")], "skip", "canceled"),
    ([dep(3, OLD, "success"), dep(2, OLDER, "success")], "build", "deployed oooo"),
    ([dep(3, OLD, "failed"), dep(2, OLDER, "success")], "build", "deployed pppp"),  # older fail ≠ HEAD
    ([], "build", "no successful deploy"),
    # HEAD failed once, then a manual Play of HEAD succeeded: newest HEAD record wins → skip
    ([dep(4, HEAD, "success"), dep(3, HEAD, "failed")], "skip", "already deployed"),
    # Live shape 2026-12-03 (#2679 review P0): each merge leaves `deploy-eks` manual = `blocked`.
    ([dep(5, HEAD, "blocked"), dep(4, OLD, "success"), dep(3, OLD, "failed"),
      dep(2, OLDER, "blocked")], "build", "deployed oooo"),
    # HEAD's own manual job unplayed, an older HEAD attempt failed → still the failed rule
    ([dep(5, HEAD, "blocked"), dep(4, HEAD, "failed"), dep(3, OLD, "success")], "skip", "failed"),
    # stuck job older than the cap stops blocking
    ([dep(3, OLD, "running", at=OLD_TS), dep(2, OLDER, "success")], "build", "deployed pppp"),
])
def test_decide(deps, verdict, why):
    got, reason = gate.decide(HEAD, deps, now=NOW)
    assert got == verdict
    assert why in reason


ENV = {"CI_API_V4_URL": "https://git.example.test/api/v4", "CI_PROJECT_ID": "7",
       "CI_COMMIT_SHA": HEAD, "GITLAB_ISSUE_TOKEN": "t"}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_main_build_prints_verdict(monkeypatch, capsys):
    seen = {}

    def fake_open(req, timeout):
        seen["url"], seen["tok"] = req.full_url, req.get_header("Private-token")
        return _Resp(json.dumps([dep(1, OLD, "success")]).encode())

    monkeypatch.setattr(gate.urllib.request, "urlopen", fake_open)
    assert gate.main(ENV) == 0
    assert capsys.readouterr().out.strip() == "build"
    assert "environment=dev-eks" in seen["url"] and "/projects/7/deployments" in seen["url"]
    assert seen["tok"] == "t"


@pytest.mark.parametrize("missing", ["GITLAB_ISSUE_TOKEN", "CI_COMMIT_SHA"])
def test_main_missing_env_fails_loud(missing, capsys):
    env = dict(ENV, **{missing: ""})
    assert gate.main(env) == 2
    out = capsys.readouterr()
    assert out.out == "" and missing in out.err


@pytest.mark.parametrize("boom", [
    urllib.error.HTTPError("u", 503, "Service Unavailable", {}, None),
    urllib.error.URLError("timed out"),
])
def test_main_api_error_fails_loud(monkeypatch, capsys, boom):
    def fake_open(req, timeout):
        raise boom

    monkeypatch.setattr(gate.urllib.request, "urlopen", fake_open)
    assert gate.main(ENV) == 2
    out = capsys.readouterr()
    assert out.out == "" and "cannot read dev-eks deployments" in out.err


def test_main_non_list_payload_fails_loud(monkeypatch, capsys):
    monkeypatch.setattr(gate.urllib.request, "urlopen",
                        lambda req, timeout: _Resp(b'{"message":"403 Forbidden"}'))
    assert gate.main(ENV) == 2
    assert "expected a list" in capsys.readouterr().err


def test_child_deploy_job_matches_manual_deploy_eks():
    """The scheduled deploy (.deploy-eks-base, included by the child pipeline) must stay the
    manual `deploy-eks` job minus its rules — two deploy paths may not drift."""
    yaml = pytest.importorskip("yaml")
    manual = dict(yaml.safe_load((ROOT / ".gitlab-ci.yml").read_text())["deploy-eks"])
    base = yaml.safe_load((ROOT / ".gitlab/ci/deploy-eks-base.yml").read_text())[".deploy-eks-base"]
    manual.pop("rules")
    assert base == manual


def test_plan_writes_a_valid_child_for_each_verdict(tmp_path):
    import subprocess
    yaml = pytest.importorskip("yaml")
    src = (ROOT / "scripts/ci/auto-deploy-plan.sh").read_text()
    for verdict, want in (("build", {"auto-deploy-eks"}), ("skip", {"auto-deploy-skip"})):
        fake = tmp_path / f"gate-{verdict}"
        fake.write_text(f"#!/bin/sh\necho {verdict}\n")
        script = tmp_path / "plan.sh"
        script.write_text(src.replace('python3 "$REPO_ROOT/scripts/ci/auto_deploy_gate.py"', f"sh {fake}"))
        out = tmp_path / f"child-{verdict}.yml"
        subprocess.run(["bash", str(script), str(out)], check=True, capture_output=True)
        doc = yaml.safe_load(out.read_text())
        jobs = {k for k in doc if k not in ("include", "stages")}
        assert jobs == want
        if verdict == "skip":
            assert "environment" not in doc["auto-deploy-skip"]  # a skip records no deployment
        else:
            assert doc["include"] == [{"local": ".gitlab/ci/deploy-eks-base.yml"}]
    fake = tmp_path / "gate-err"
    fake.write_text("#!/bin/sh\nexit 2\n")
    script.write_text(src.replace('python3 "$REPO_ROOT/scripts/ci/auto_deploy_gate.py"', f"sh {fake}"))
    r = subprocess.run(["bash", str(script), str(tmp_path / "x.yml")], capture_output=True, text=True)
    assert r.returncode != 0 and not (tmp_path / "x.yml").exists()
