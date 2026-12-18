"""Release the AI skills other teams install, as one archive on a GitLab release (issue #3320).

Chain teams (FPTShop, Long Châu …) build workflows on AgentOS with two skills of this repo,
`.claude/skills/agentos-workflow-design` and `.claude/skills/agentos-api`. They do not check
the repo out: the MANUAL job `release-external-skills` (a Play button on a pipeline of `ci`)
runs this script, which

  1. packs the two skill folders into `agentos-skills-<version>.zip` (the folders side by
     side, as they are installed; tests, caches and local files left out; a `VERSION` file
     says the version and the commit);
  2. uploads the archive to the project's generic package registry;
  3. creates the release `skills-<version>` on the commit, with the archive as its asset.

`<version>` is `<YYYY.MM.DD>-<short sha>` of the released commit: one release per commit, and
running the job again for the same commit fails at the release (it exists) instead of
replacing what teams already downloaded.

    release_external_skills.py --out <dir> [--build-only]

`--build-only` stops after step 1 (no network): what the tests and a local check use.
Any API error exits non-zero. Env (GitLab CI): CI_API_V4_URL, CI_PROJECT_ID, CI_COMMIT_SHA,
CI_COMMIT_SHORT_SHA, CI_COMMIT_TIMESTAMP, CI_JOB_TOKEN. No secret of this repo is read; a
profile kept in a skill folder (.env.<profile> and its token cache) is never shipped.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKILLS_DIR = Path(".claude/skills")
#: the skills other teams install, always released together (they call each other)
SKILLS = ("agentos-api", "agentos-workflow-design")
PACKAGE = "agentos-skills"
#: never shipped: the tests (they need the repo), caches, anything local or secret-looking
SKIP_DIRS = {"tests", "__pycache__", ".pytest_cache", ".ruff_cache"}
SKIP_SUFFIXES = (".pyc", ".pyo", ".env", ".log")
SKIP_NAMES = {".DS_Store"}
#: a fixed time for every entry, so the same commit always gives the same archive
ZIP_TIME = (2020, 1, 1, 0, 0, 0)


def version(timestamp: str, short_sha: str) -> str:
    """`2026.12.18-49e2c8cc` from the commit's ISO timestamp and short sha."""
    day = timestamp[:10].replace("-", ".")
    if len(day) != 10 or not short_sha:
        raise ValueError(f"cannot build a version from {timestamp!r} and {short_sha!r}")
    return f"{day}-{short_sha}"


def files(repo: Path) -> list[tuple[Path, str]]:
    """`(file, path in the archive)` of every shipped file, sorted; a missing skill folder
    is an error (a half release would install a skill without the one it calls)."""
    out: list[tuple[Path, str]] = []
    for skill in SKILLS:
        root = repo / SKILLS_DIR / skill
        if not (root / "SKILL.md").is_file():
            raise FileNotFoundError(f"{root}: not a skill folder (no SKILL.md)")
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if not path.is_file() or path.is_symlink():
                continue
            if SKIP_DIRS & set(rel.parts[:-1]) or path.name in SKIP_NAMES:
                continue
            if path.name.endswith(SKIP_SUFFIXES) and path.name != "env.example":
                continue
            if path.name.startswith(".env"):   # the profile and its token cache (#3388)
                continue
            out.append((path, f"{skill}/{rel.as_posix()}"))
    return out


def build(repo: Path, out_dir: Path, ver: str, sha: str) -> Path:
    """The archive; returns its path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{PACKAGE}-{ver}.zip"
    note = f"version: {ver}\ncommit: {sha}\nskills: {', '.join(SKILLS)}\n"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for path, name in files(repo):
            info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if os.access(path, os.X_OK) else 0o644) << 16
            z.writestr(info, path.read_bytes())
        z.writestr(zipfile.ZipInfo("VERSION", date_time=ZIP_TIME), note)
    return target


def _send(method: str, url: str, token: str, data: bytes, content_type: str) -> dict:
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("JOB-TOKEN", token)
    req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310 - CI_API_V4_URL
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"{method} {url}: HTTP {exc.code} {detail}") from None
    return json.loads(body) if body.strip() else {}


def publish(archive: Path, ver: str, env: dict) -> str:
    """Upload the archive and create the release; returns the release's tag."""
    api, project, token = env["CI_API_V4_URL"], env["CI_PROJECT_ID"], env["CI_JOB_TOKEN"]
    asset = f"{api}/projects/{project}/packages/generic/{PACKAGE}/{ver}/{archive.name}"
    _send("PUT", asset, token, archive.read_bytes(), "application/zip")
    tag = f"skills-{ver}"
    release = {
        "name": f"AgentOS skills {ver}",
        "tag_name": tag,
        "ref": env["CI_COMMIT_SHA"],
        "description": (
            "Hai skill cho team chuỗi dựng quy trình trên AgentOS: "
            + ", ".join(SKILLS)
            + f".\n\nCài: tải `{archive.name}`, giải nén vào thư mục skill "
            "(ví dụ `~/.claude/skills/`), hai thư mục nằm cạnh nhau; rồi làm theo mục "
            "Install trong `agentos-workflow-design/SKILL.md`."
        ),
        "assets": {"links": [{"name": archive.name, "url": asset, "link_type": "package"}]},
    }
    body = json.dumps(release, ensure_ascii=False).encode("utf-8")
    _send("POST", f"{api}/projects/{project}/releases", token, body, "application/json")
    return tag


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True, help="folder for the archive")
    ap.add_argument("--build-only", action="store_true", help="no upload, no release")
    a = ap.parse_args(argv)
    env = os.environ
    try:
        ver = version(env.get("CI_COMMIT_TIMESTAMP", ""), env.get("CI_COMMIT_SHORT_SHA", ""))
        archive = build(REPO, a.out, ver, env.get("CI_COMMIT_SHA", ""))
        print(f"built {archive} ({archive.stat().st_size} bytes)")
        if a.build_only:
            return 0
        tag = publish(archive, ver, env)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print(f"release_external_skills: {exc}", file=sys.stderr)
        return 1
    print(f"released {tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
