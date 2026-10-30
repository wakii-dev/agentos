"""Close the issues a merged MR names with `Closes #n`, when it lands on `ci` (issue #1572).

GitLab auto-closes only on merges into the DEFAULT branch (`main`); this repo integrates on
`ci`, so `Closes #n` never fired (rules G10, P8.2). The `close-merged-issues` job runs this on
every push to `ci`:

  1. MRs to look at: those that brought CI_COMMIT_SHA, PLUS every MR merged into the branch
     since this job last succeeded (GET /jobs?scope=success). "Auto-cancel redundant pipelines"
     cancels pending pipelines when merges come in quick succession, so one run must also cover
     the merges whose own run never started (#1591). Issues reopened before that point are
     never touched again;
  2. keep state=merged, target_branch=ci;
  3. issues it names with a closing keyword in its title/description, parsed here with GitLab's
     default closing pattern (`Closes|Fixes|Resolves|Implements #n`, also `group/proj#n` and issue
     URLs of THIS project). GitLab's own `closes_issues` API is empty for MRs into a non-default
     branch, so it cannot be used (verified on !107);
  4. each still-open issue of THIS project: note + close + drop `status::*` labels.

Idempotent (closed issues are skipped). Any API error exits non-zero — never a silent half-close.
Env: CI_API_V4_URL, CI_PROJECT_ID, CI_PROJECT_PATH, CI_COMMIT_SHA, CI_COMMIT_BRANCH, GITLAB_ISSUE_TOKEN
(project access token, scope api, role reporter — masked + protected CI variable).
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
import urllib.request

TARGET_BRANCH = "ci"
STATUS_LABELS = ("status::todo", "status::doing", "status::review", "status::blocked")

# GitLab's default issue-closing pattern: keyword, optional ":", then one or more references
# joined by "," / "and" / spaces.
_KEYWORD = r"(?:clos(?:e[sd]?|ing)|fix(?:e[sd]|ing)?|resolv(?:e[sd]?|ing)|implement(?:s|ed|ing)?)"
_REF = r"(?:[\w.\-]+(?:/[\w.\-]+)+)?#\d+|https?://\S+?/-/(?:issues|work_items)/\d+"
_CLAUSE = re.compile(r"\b%s:? +(?:issues? +)?((?:%s)(?:(?: *,? +and +| *, *| +)(?:%s))*)"
                     % (_KEYWORD, _REF, _REF), re.IGNORECASE)
_ONE_REF = re.compile(r"(?:([\w.\-]+(?:/[\w.\-]+)+))?#(\d+)"
                     r"|https?://\S+?/([\w.\-]+(?:/[\w.\-]+)+)/-/(?:issues|work_items)/(\d+)")


def closing_refs(text: str, project_path: str) -> list[int]:
    """Issue IIDs of THIS project that `text` closes with a closing keyword (order kept, unique)."""
    out: list[int] = []
    for clause in _CLAUSE.finditer(text or ""):
        for m in _ONE_REF.finditer(clause.group(1)):
            path = m.group(1) or m.group(3)
            iid = int(m.group(2) or m.group(4))
            if (path is None or path == project_path) and iid not in out:
                out.append(iid)
    return out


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


JOB_NAME = "close-merged-issues"


def last_success_at(gl: GitLab, current_job_id: str) -> str | None:
    """started_at of the newest successful earlier run of this job on the branch, or None."""
    for job in gl.call("GET", "/jobs?scope[]=success&per_page=100") or []:
        if (job.get("name") == JOB_NAME and job.get("ref") == TARGET_BRANCH
                and str(job.get("id")) != str(current_job_id) and job.get("started_at")):
            return job["started_at"]
    return None


def mrs_to_check(gl: GitLab, sha: str, since: str | None) -> list[dict]:
    """MRs of `sha` + MRs merged into the branch at/after `since` (unique, merge order)."""
    found = {mr["iid"]: mr for mr in gl.call("GET", "/repository/commits/%s/merge_requests" % sha) or []}
    if since:
        q = urllib.parse.urlencode({"state": "merged", "target_branch": TARGET_BRANCH,
                                    "updated_after": since, "per_page": 100})
        for mr in gl.call("GET", "/merge_requests?" + q) or []:
            if (mr.get("merged_at") or "") >= since:
                found.setdefault(mr["iid"], mr)
    return sorted(found.values(), key=lambda m: m.get("merged_at") or "")


def close_for_commit(gl: GitLab, project_path: str, sha: str,
                     since: str | None = None) -> list[tuple[int, int]]:
    """Return (mr_iid, issue_iid) pairs closed now."""
    closed: list[tuple[int, int]] = []
    for mr in mrs_to_check(gl, sha, since):
        if mr.get("state") != "merged" or mr.get("target_branch") != TARGET_BRANCH:
            continue
        text = "%s\n%s" % (mr.get("title") or "", mr.get("description") or "")
        for iid in closing_refs(text, project_path):
            if (gl.call("GET", "/issues/%d" % iid) or {}).get("state") != "opened":
                continue
            gl.call("POST", "/issues/%d/notes" % iid, {
                "body": "Closed by !%d merged into `%s` (%s) — `Closes #%d` "
                        "(job close-merged-issues, rules G10)." % (mr["iid"], TARGET_BRANCH,
                                                           (mr.get("merge_commit_sha") or sha)[:12], iid)})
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
    since = last_success_at(gl, env.get("CI_JOB_ID", ""))
    print("covering MRs merged into %s since %s" % (TARGET_BRANCH, since or "— (first run: this commit only)"))
    closed = close_for_commit(gl, env["CI_PROJECT_PATH"], env["CI_COMMIT_SHA"], since)
    for mr_iid, iid in closed:
        print("closed #%d (from !%d)" % (iid, mr_iid))
    if not closed:
        print("no open issue named by `Closes #n` in the MR(s) of %s" % env["CI_COMMIT_SHA"][:12])
    return 0


if __name__ == "__main__":
    sys.exit(main())
