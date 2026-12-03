#!/usr/bin/env python3
"""auto_deploy_gate — decide whether the scheduled `auto-deploy-eks` job builds (spec auto-deploy-eks, #2679).

A pipeline schedule on `ci` runs every 10 minutes. `ci` is linear, so deploying its HEAD carries
every MR merged since the last deploy. This gate reads the deployments of the protected
environment `dev-eks` and prints ONE word on stdout:

  build   HEAD differs from what dev-eks runs and nothing blocks it;
  skip    (reason on stderr) — HEAD is already deployed, a deploy is in flight, or HEAD's own
          latest deploy failed / was canceled (no retry loop every 10 min: a new commit or a
          manual `deploy-eks` Play is needed).

Any API / config error exits 2 with the cause on stderr: never a silent build or a silent skip.

Env: CI_API_V4_URL, CI_PROJECT_ID, CI_COMMIT_SHA, GITLAB_ISSUE_TOKEN (project access token,
scope api, role reporter — masked + protected CI variable, same one close-merged-issues uses).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ENVIRONMENT = "dev-eks"
# A deploy is in flight when its JOB is running or queued. The deployment status alone is not
# enough: every merge leaves the manual `deploy-eks` job waiting for Play, and GitLab shows that
# deployment as `blocked` (job `manual`) forever — counting it would skip every round (#2679).
IN_FLIGHT_JOB = ("created", "pending", "preparing", "waiting_for_resource", "running")
# A job stuck in one of those states longer than this (deleted runner, orphaned pipeline) stops
# blocking the schedule; a real dev EKS deploy takes ~3-6 min.
IN_FLIGHT_MAX_AGE = timedelta(hours=1)
FAILED = ("failed", "canceled")
PAGE = 50


def _age(d: dict, now: datetime) -> timedelta:
    ts = d.get("created_at") or ""
    try:
        return now - datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return timedelta(0)  # unknown age: treat as fresh (fail toward not double-deploying)


def decide(head: str, deployments: list[dict], now: datetime | None = None) -> tuple[str, str]:
    """(verdict, reason) from dev-eks deployments, newest first."""
    now = now or datetime.now(timezone.utc)
    for d in deployments:
        job = (d.get("deployable") or {}).get("status")
        if job in IN_FLIGHT_JOB and _age(d, now) < IN_FLIGHT_MAX_AGE:
            return "skip", "deploy %s of %s is in flight (job %s)" % (
                d.get("id"), str(d.get("sha"))[:12], job)
    for d in deployments:
        if (d.get("deployable") or {}).get("status") == "manual":
            continue  # a manual job never pressed: says nothing about what dev-eks runs
        if d.get("sha") == head:
            if d.get("status") == "success":
                return "skip", "HEAD %s is already deployed" % head[:12]
            if d.get("status") in FAILED:
                return "skip", "HEAD %s last deploy %s — waiting for a new commit or a manual Play" % (
                    head[:12], d["status"])
    last_ok = next((d for d in deployments if d.get("status") == "success"), None)
    since = str(last_ok.get("sha"))[:12] if last_ok else "— (no successful deploy in window)"
    return "build", "HEAD %s ≠ deployed %s" % (head[:12], since)


def fetch_deployments(api: str, project_id: str, token: str) -> list[dict]:
    q = urllib.parse.urlencode({"environment": ENVIRONMENT, "order_by": "id", "sort": "desc",
                                "per_page": PAGE})
    url = "%s/projects/%s/deployments?%s" % (api.rstrip("/"), urllib.parse.quote(project_id, safe=""), q)
    req = urllib.request.Request(url, headers={"PRIVATE-TOKEN": token})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read() or b"null")
    if not isinstance(data, list):
        raise ValueError("deployments API returned %s, expected a list" % type(data).__name__)
    return data


def main(env=os.environ) -> int:
    missing = [k for k in ("CI_API_V4_URL", "CI_PROJECT_ID", "CI_COMMIT_SHA", "GITLAB_ISSUE_TOKEN")
               if not env.get(k)]
    if missing:
        print("auto-deploy gate: missing %s (GITLAB_ISSUE_TOKEN is protected: protected branches only)"
              % ", ".join(missing), file=sys.stderr)
        return 2
    try:
        deps = fetch_deployments(env["CI_API_V4_URL"], env["CI_PROJECT_ID"], env["GITLAB_ISSUE_TOKEN"])
    except (urllib.error.URLError, ValueError, OSError) as exc:  # HTTPError is a URLError
        print("auto-deploy gate: cannot read %s deployments: %s" % (ENVIRONMENT, exc), file=sys.stderr)
        return 2
    verdict, reason = decide(env["CI_COMMIT_SHA"], deps)
    print("auto-deploy gate: %s — %s" % (verdict, reason), file=sys.stderr)
    print(verdict)
    return 0


if __name__ == "__main__":
    sys.exit(main())
