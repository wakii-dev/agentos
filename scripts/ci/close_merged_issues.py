"""Close the issues a merged MR names with `Closes #n`, when it lands on `ci` (issue #1572).

GitLab auto-closes only on merges into the DEFAULT branch (`main`); this repo integrates on
`ci`, so `Closes #n` never fired (rules G10, P8.2). The `close-merged-issues` job runs this on
every push to `ci`:

  1. MRs that brought CI_COMMIT_SHA:  GET /projects/:id/repository/commits/:sha/merge_requests
  2. keep state=merged, target_branch=ci;
  3. issues each would close, parsed by GitLab itself:  GET .../merge_requests/:iid/closes_issues
  4. each still-open issue of THIS project: note + close + drop `status::*` labels.

Idempotent (closed issues are skipped). Any API error exits non-zero — never a silent half-close.
Env: CI_API_V4_URL, CI_PROJECT_ID, CI_COMMIT_SHA, CI_COMMIT_BRANCH (GitLab), GITLAB_ISSUE_TOKEN
(project access token, scope api, role reporter — masked + protected CI variable).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request

TARGET_BRANCH = "ci"
STATUS_LABELS = ("status::todo", "status::doing", "status::review", "status::blocked")


class GitLab:
    def __init__(self, api: str, project_id: str, token: str) -> None:
        self.base = "%s/projects/%s" % (api.rstrip("/"), urllib.parse.quote(project_id, safe=""))
        self.token = token

    def call(self, method: str, path: str, data: dict | None = None):
        body = urllib.parse.urlencode(data or {}, doseq=True).encode() if data else None
        req = urllib.request.Request(self.base + path, data=body, method=method,
                                     headers={"PRIVATE-TOKEN": self.token})
        with urllib.request.urlopen(req, timeout=20) as r:  # HTTPError propagates: fail loud
            return json.loads(r.read() or b"null")


def close_for_commit(gl: GitLab, project_id: int, sha: str) -> list[tuple[int, int]]:
    """Return (mr_iid, issue_iid) pairs closed now."""
    closed: list[tuple[int, int]] = []
    for mr in gl.call("GET", "/repository/commits/%s/merge_requests" % sha) or []:
        if mr.get("state") != "merged" or mr.get("target_branch") != TARGET_BRANCH:
            continue
        for issue in gl.call("GET", "/merge_requests/%d/closes_issues" % mr["iid"]) or []:
            if issue.get("project_id") != project_id or issue.get("state") != "opened":
                continue
            iid = issue["iid"]
            gl.call("POST", "/issues/%d/notes" % iid, {
                "body": "Closed by !%d merged into `%s` (%s) — `Closes #%d` "
                        "(job close-merged-issues, rules G10)." % (mr["iid"], TARGET_BRANCH, sha[:12], iid)})
            gl.call("PUT", "/issues/%d" % iid, {
                "state_event": "close", "remove_labels": ",".join(STATUS_LABELS)})
            closed.append((mr["iid"], iid))
    return closed


def main() -> int:
    env = os.environ
    if env.get("CI_COMMIT_BRANCH") != TARGET_BRANCH:
        print("not a push to %s — nothing to do" % TARGET_BRANCH)
        return 0
    token = env.get("GITLAB_ISSUE_TOKEN", "")
    if not token:
        print("GITLAB_ISSUE_TOKEN is not set (protected variable; only protected branches)", file=sys.stderr)
        return 1
    gl = GitLab(env["CI_API_V4_URL"], env["CI_PROJECT_ID"], token)
    closed = close_for_commit(gl, int(env["CI_PROJECT_ID"]), env["CI_COMMIT_SHA"])
    for mr_iid, iid in closed:
        print("closed #%d (from !%d)" % (iid, mr_iid))
    if not closed:
        print("no open issue named by `Closes #n` in the MR(s) of %s" % env["CI_COMMIT_SHA"][:12])
    return 0


if __name__ == "__main__":
    sys.exit(main())
