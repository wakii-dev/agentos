"""kb-faq-admin-restore R-12 / T-15 — verdicts of ``scripts/kb-uat-ready.sh``.

Pins the rule that NOT_CHECKABLE is never a pass, and each check's verdict:
image ⊇ merge commit (real temp git repo), release summary (faq-golden must PASS,
right host), kb_document status distribution (reuses the ETL reconcile; an empty
migration is a FAIL, not "equal"). No database, no cluster.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from services.runtime.ai.eval import kb_uat_ready as r


# ── worst / exit ────────────────────────────────────────────────────────────

def test_not_checkable_is_never_a_pass():
    assert r.worst([r.PASS, r.NOT_CHECKABLE]) == r.NOT_CHECKABLE
    assert r.worst([r.NOT_CHECKABLE, r.FAIL, r.PASS]) == r.FAIL
    assert r.worst([]) == r.NOT_CHECKABLE
    assert r.EXIT[r.NOT_CHECKABLE] != 0 and r.EXIT[r.FAIL] != 0 and r.EXIT[r.PASS] == 0


# ── 1. image ⊇ commit ───────────────────────────────────────────────────────

def test_commit_tokens_read_tag_and_label_not_digest_or_path():
    ref = "harbor.example/abc1234/agentos-api:1.2.0-deadbee@sha256:" + "f" * 64
    assert r.commit_tokens(ref) == ["deadbee"]
    assert r.commit_tokens("agentos-api:dev") == []
    assert r.commit_tokens("agentos-api:dev", "a" * 40) == ["a" * 40]
    assert r.commit_tokens("registry:5000/agentos-api") == []


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], check=True,
                              capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    shas = []
    for i in range(3):
        (tmp_path / "f").write_text(str(i))
        git("add", "f")
        git("commit", "-qm", f"c{i}")
        shas.append(git("rev-parse", "HEAD"))
    return tmp_path, shas


def test_image_verdicts_against_real_git(repo):
    path, (c0, c1, c2) = repo
    git = r._git(str(path))
    assert r.image_verdict("api", f"x/agentos-api:v-{c2[:9]}", "", c1, git).status == r.PASS
    assert r.image_verdict("api", f"x/agentos-api:v-{c0[:9]}", "", c1, git).status == r.FAIL
    assert r.image_verdict("api", "agentos-api:dev", c2, c1, git).status == r.PASS
    # tag without commit: cannot prove the build ⇒ NOT_CHECKABLE (kind `:dev`)
    assert r.image_verdict("api", "agentos-api:dev", "", c1, git).status == r.NOT_CHECKABLE
    # commit unknown locally ⇒ NOT_CHECKABLE, not FAIL and not PASS
    assert r.image_verdict("api", "x/agentos-api:0badc0de1", "", c1, git).status \
        == r.NOT_CHECKABLE
    assert r.image_verdict("api", "", "", c1, git).status == r.NOT_CHECKABLE
    assert r.image_verdict("api", f"a:{c2[:9]}", "", c1, git,
                           rollout_ok=False).status == r.FAIL


def test_images_cli_exit_codes(repo, monkeypatch, capsys):
    path, (c0, c1, c2) = repo
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO(
        f"api\tx/agentos-api:{c2[:9]}\t\t1\nbff\tagentos-bff:dev\t\t1\n"))
    assert r.main(["images", "--commit", c1, "--repo", str(path)]) == 3
    monkeypatch.setattr("sys.stdin", io.StringIO(f"api\tx/agentos-api:{c0[:9]}\t\t1\n"))
    assert r.main(["images", "--commit", c1, "--repo", str(path)]) == 1
    assert r.main(["images", "--commit", "f" * 40, "--repo", str(path)]) == 2
    assert r.parse_image_lines("api\timg\t\t0\n\n") == [("api", "img", "", False)]


# ── 3. release summary ──────────────────────────────────────────────────────

def _summary(tmp_path: Path, *, faq="PASS", verdict="READY", host="ci-agentos.frt.vn",
             run="runs/faq"):
    steps = [{"name": "health", "status": "PASS", "reason": ""}]
    if faq is not None:
        steps.append({"name": "faq-golden", "status": faq, "reason": "x",
                      "details": {"run": str(tmp_path / run)}})
    p = tmp_path / "summary.json"
    p.write_text(json.dumps({"verdict": verdict, "failed_steps": [] if verdict == "READY"
                             else ["golden"], "base_url": f"https://{host}/api",
                             "steps": steps}))
    return p


def test_release_verdicts(tmp_path):
    host = "ci-agentos.frt.vn"
    assert r.release_verdict(_summary(tmp_path), host).status == r.PASS
    assert r.release_verdict(_summary(tmp_path), host,
                             str(tmp_path / "runs/faq")).status == r.PASS
    assert r.release_verdict(_summary(tmp_path), host,
                             str(tmp_path / "other")).status == r.FAIL
    # a SKIPPED faq-golden step makes the release READY but the UAT gate FAIL
    assert r.release_verdict(_summary(tmp_path, faq="SKIP"), host).status == r.FAIL
    assert r.release_verdict(_summary(tmp_path, faq=None), host).status == r.FAIL
    assert r.release_verdict(_summary(tmp_path, verdict="NOT READY"), host).status == r.FAIL
    assert r.release_verdict(_summary(tmp_path, host="agentos.test"), host).status == r.FAIL
    assert r.release_verdict(tmp_path / "nope.json", host).status == r.NOT_CHECKABLE


# ── 2. status distribution (reuses the ETL reconcile) ───────────────────────

class _Conn:
    def __init__(self, count):
        self.count = count

    def execute(self, sql, params=None):
        assert "etl_id_map" in sql and params == ("kb_document",)
        return self

    def fetchone(self):
        return (self.count,)


def test_distribution_reuses_reconcile(monkeypatch):
    import services.runtime.etl_v2.reconcile as rec
    seen = []
    monkeypatch.setattr(rec, "status_distribution",
                        lambda s, d, spec: seen.append(spec.entity) or [])
    assert r.distribution_verdict(object(), _Conn(308)).status == r.PASS
    assert seen == ["kb_document"]
    monkeypatch.setattr(rec, "status_distribution",
                        lambda s, d, spec: ["kb_document.status differs: ocr_review (14, 0)"])
    v = r.distribution_verdict(object(), _Conn(308))
    assert v.status == r.FAIL and "ocr_review" in v.detail


def test_empty_migration_is_fail_not_equal(monkeypatch):
    import services.runtime.etl_v2.reconcile as rec
    monkeypatch.setattr(rec, "status_distribution", lambda s, d, spec: [])
    assert r.distribution_verdict(object(), _Conn(0)).status == r.FAIL


def test_distribution_without_dsn_is_not_checkable(monkeypatch):
    monkeypatch.delenv("AGENTOS_ETL_SOURCE_DB_URL", raising=False)
    monkeypatch.delenv("AGENTOS_DB_URL", raising=False)
    assert r._distribution_from_env().status == r.NOT_CHECKABLE
