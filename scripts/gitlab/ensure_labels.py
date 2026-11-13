#!/usr/bin/env python3
"""Ensure the GitLab label + milestone set from labels.json exists (idempotent).

Spec: docs/specs/rules-global-gitlab-tracker.html (T-2, R-2). Vocabulary: global rules G10.

All HTTP goes through ``glab api`` (the developer's own authenticated session — this
script never reads, prints or forwards a token) and is pinned to ONE project:
``frt-public-projects/aix-bo/agentos``. Transient failures (429 / 5xx / network)
are retried with exponential backoff + full jitter.

Usage:
  scripts/gitlab/ensure_labels.py            # create missing, update drifted, report
  scripts/gitlab/ensure_labels.py --check    # read-only: exit 1 if anything is missing/drifted
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

PROJECT = "frt-public-projects/aix-bo/agentos"
LABELS_FILE = Path(__file__).with_name("labels.json")
_TRANSIENT = (
    "HTTP 429", "HTTP 500", "HTTP 502", "HTTP 503", "HTTP 504", "timeout", "timed out",
    "connection reset", "connection refused", "EOF", "no such host", "TLS handshake",
    "broken pipe", "network is unreachable", "temporary failure",
)
# A write (POST/PUT) is retried ONLY when the request provably never took effect — a timeout,
# reset, EOF or 5xx may have created the issue already, and a blind retry would duplicate it.
_TRANSIENT_WRITE = (
    "HTTP 429", "connection refused", "no such host", "TLS handshake",
    "network is unreachable", "temporary failure",
)


class GitLabError(RuntimeError):
    """A non-transient GitLab API failure (or retries exhausted)."""


class GitLab:
    """Minimal ``glab api`` client pinned to one project."""

    def __init__(self, project: str = PROJECT, retries: int = 6, base_delay: float = 1.0,
                 write_pause: float = 0.3) -> None:
        self.project = project
        self.prefix = f"projects/{quote(project, safe='')}"
        self.retries = retries
        self.base_delay = base_delay
        self.write_pause = write_pause

    def _path(self, sub: str) -> str:
        if sub.startswith("projects/") or "://" in sub:
            raise GitLabError(f"refusing a path outside {self.project}: {sub}")
        return f"{self.prefix}/{sub}" if sub else self.prefix

    def call(self, method: str, sub: str, body: dict | None = None):
        cmd = ["glab", "api", "-X", method, self._path(sub)]
        tmp = None
        if body is not None:
            tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
            json.dump(body, tmp, ensure_ascii=False)
            tmp.close()
            cmd += ["-H", "Content-Type: application/json", "--input", tmp.name]
        try:
            return self._run(cmd, write=method != "GET")
        finally:
            if tmp is not None:
                Path(tmp.name).unlink(missing_ok=True)

    def _run(self, cmd: list[str], write: bool):
        last = ""
        for attempt in range(self.retries + 1):
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                out, err, code = proc.stdout, proc.stderr, proc.returncode
            except subprocess.TimeoutExpired:
                out, err, code = "", "timeout", 1
            if code == 0:
                if write and self.write_pause:
                    time.sleep(self.write_pause)
                return json.loads(out) if out.strip() else None
            last = (err or out).strip()[:300]
            retryable = _TRANSIENT_WRITE if write else _TRANSIENT
            if not any(t.lower() in last.lower() for t in retryable) or attempt == self.retries:
                break
            time.sleep(random.uniform(0, self.base_delay * (2 ** attempt)))  # full jitter
        raise GitLabError(f"{cmd[2]} {cmd[3]} failed: {last}")

    def list_all(self, sub: str, params: str = "") -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            sep = "&" if params else ""
            chunk = self.call("GET", f"{sub}?per_page=100&page={page}{sep}{params}") or []
            items.extend(chunk)
            if len(chunk) < 100:
                return items
            page += 1


def load_spec(path: Path = LABELS_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def plan_labels(wanted: list[dict], existing: list[dict]) -> tuple[list[dict], list[tuple]]:
    """Return (to_create, to_update[(existing_id, wanted)]) — pure, unit-tested."""
    by_name = {e["name"]: e for e in existing}
    create, update = [], []
    for w in wanted:
        cur = by_name.get(w["name"])
        if cur is None:
            create.append(w)
        elif (cur.get("color", "").lower() != w["color"].lower()
              or (cur.get("description") or "") != w["description"]):
            update.append((cur["id"], w))
    return create, update


def ensure(gl: GitLab, spec: dict, check_only: bool) -> int:
    create, update = plan_labels(spec["labels"], gl.list_all("labels"))
    have_ms = {m["title"] for m in gl.list_all("milestones", "state=all")}
    ms_create = [m for m in spec["milestones"] if m["title"] not in have_ms]
    print(f"labels wanted={len(spec['labels'])} create={len(create)} update={len(update)}; "
          f"milestones wanted={len(spec['milestones'])} create={len(ms_create)}")
    if check_only:
        return 1 if (create or update or ms_create) else 0
    for w in create:
        gl.call("POST", "labels", w)
    for label_id, w in update:
        gl.call("PUT", f"labels/{label_id}", {"color": w["color"], "description": w["description"]})
    for m in ms_create:
        gl.call("POST", "milestones", m)
    names = {e["name"] for e in gl.list_all("labels")}
    missing = [w["name"] for w in spec["labels"] if w["name"] not in names]
    print(f"project labels now={len(names)} missing={missing or 0}")
    return 1 if missing else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="read-only drift check")
    args = ap.parse_args(argv)
    try:
        return ensure(GitLab(), load_spec(), args.check)
    except GitLabError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
