"""release_external_skills — the archive chain teams install (issue #3320)."""
from __future__ import annotations

import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "release_external_skills", ROOT / "scripts/ci/release_external_skills.py")
res = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(res)


def test_version_is_the_commit_day_and_short_sha():
    assert res.version("2026-12-18T04:00:00+07:00", "49e2c8cc") == "2026.12.18-49e2c8cc"
    with pytest.raises(ValueError):
        res.version("", "49e2c8cc")


def test_the_archive_holds_both_skills_side_by_side_without_tests(tmp_path):
    archive = res.build(ROOT, tmp_path, "2026.12.18-abc", "abc")
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        note = z.read("VERSION").decode()
    assert archive.name == "agentos-skills-2026.12.18-abc.zip"
    for must in ("agentos-api/SKILL.md", "agentos-api/scripts/agentos_api.py",
                 "agentos-api/routes.json", "agentos-api/env.example",
                 "agentos-workflow-design/SKILL.md", "agentos-workflow-design/brief.schema.json",
                 "agentos-workflow-design/scripts/collect.py",
                 "agentos-workflow-design/templates/plan.html"):
        assert must in names, must
    assert {n.split("/")[0] for n in names} == {*res.SKILLS, "VERSION"}
    assert not [n for n in names if "/tests/" in n or "__pycache__" in n or n.endswith(".pyc")]
    assert "version: 2026.12.18-abc" in note and "commit: abc" in note


def test_the_same_commit_gives_the_same_archive(tmp_path):
    one = res.build(ROOT, tmp_path / "a", "v", "abc").read_bytes()
    two = res.build(ROOT, tmp_path / "b", "v", "abc").read_bytes()
    assert one == two


def test_a_missing_skill_folder_stops_the_release(tmp_path):
    (tmp_path / ".claude/skills/agentos-api").mkdir(parents=True)
    (tmp_path / ".claude/skills/agentos-api/SKILL.md").write_text("x", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        res.files(tmp_path)


def test_local_and_secret_looking_files_are_left_out(tmp_path):
    for skill in res.SKILLS:
        root = tmp_path / ".claude/skills" / skill
        root.mkdir(parents=True)
        (root / "SKILL.md").write_text("x", encoding="utf-8")
        (root / "ci.env").write_text("AGENTOS_PASSWORD=x", encoding="utf-8")
        (root / ".env.ci").write_text("AGENTOS_PASSWORD=x", encoding="utf-8")
        (root / ".env.ci.token.json").write_text("{}", encoding="utf-8")
        (root / "env.example").write_text("AGENTOS_URL=", encoding="utf-8")
    names = {name for _, name in res.files(tmp_path)}
    assert "agentos-api/env.example" in names and not [n for n in names if n.endswith("ci.env")]
    assert not [n for n in names if "/.env" in n]


def test_publish_uploads_the_archive_then_creates_the_release_on_the_commit(tmp_path, monkeypatch):
    archive = res.build(ROOT, tmp_path, "2026.12.18-abc", "abcdef")
    calls = []

    def send(method, url, token, data, content_type):
        calls.append((method, url, token, content_type, data))
        return {}

    monkeypatch.setattr(res, "_send", send)
    env = {"CI_API_V4_URL": "https://git.example.test/api/v4", "CI_PROJECT_ID": "7",
           "CI_JOB_TOKEN": "job-token", "CI_COMMIT_SHA": "abcdef"}
    assert res.publish(archive, "2026.12.18-abc", env) == "skills-2026.12.18-abc"
    (put, asset, token, kind, _), (post, url, _, _, body) = calls
    assert (put, token, kind) == ("PUT", "job-token", "application/zip")
    assert asset.endswith("/projects/7/packages/generic/agentos-skills/2026.12.18-abc/" + archive.name)
    release = json.loads(body)
    assert (post, url) == ("POST", "https://git.example.test/api/v4/projects/7/releases")
    assert (release["tag_name"], release["ref"]) == ("skills-2026.12.18-abc", "abcdef")
    assert release["assets"]["links"][0]["url"] == asset
