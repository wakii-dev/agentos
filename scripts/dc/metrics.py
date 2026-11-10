#!/usr/bin/env python3
"""Measure dc runs on this repo (spec dc-pilot R-10): one record per run, and the project baseline.

    python3 scripts/dc/metrics.py run <run dir> --repo <clone> [--ledger <file.jsonl>] [--operator <file.json>] [--glab <cmd>]
    python3 scripts/dc/metrics.py baseline --repo <clone> --since YYYY-MM-DD [--glab <cmd>]

`run` reads the kit's own files (`<run dir>/report.json`, `status.json`), then the merge request on the
forge and the diff in git, and prints one JSON record: velocity (outcome), speed (secs, phases, hours to
merge), return rate (rounds, reasons, commits created after the MR was opened, closed without merge),
quality (review findings by severity, diff size, files the issue did not name, human notes), cost (usd,
agent calls), autonomy (decisions, waiting). With --ledger the record replaces the line of the same run
in that file, so running it again later (after the merge) updates the record instead of adding one.
A value that cannot be read is null (not measured). What no file or API holds — how often a person had
to step in, whether a gate block was a false one, the pytest lists from the cluster — comes from the
operator's own JSON (--operator, shape in OPERATOR_KEYS) and is null when it was not recorded.

`baseline` reads merged / closed merge requests and issues since a date and prints the same kind of
numbers for the whole project.

All forge reads go through `glab api` with cwd = the clone (the operator's own login; no token is read
or printed). --glab is the test seam.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

PROJECT = "projects/:id"
SEVERITY_RE = re.compile(r"^- \[(P[0-3])\]", re.M)          # dc/review.py::line — "- [P2] file:line: …"
FOLLOW_UP_RE = re.compile(r"^Follow-up: #(\d+)", re.M)
MR_IID_RE = re.compile(r"/merge_requests/(\d+)")
PATH_RE = re.compile(r"(?<![\w/.-])((?:services|scripts|apps|contracts|infra|tools)/[\w./-]+\.\w{1,5})")
TEST_RE = re.compile(r"(^|/)(tests?|e2e|__tests__)/|\.test\.|\.spec\.|(^|/)test_[^/]+\.py$")
PUSH_GRACE_S = 120   # commits created within this window after the MR are part of opening it
SESSION_NOTE = "[dc-pilot]"   # prefix of the notes the operating session writes on the MR (spec R-6): not review
POST_MERGE_DAYS = 7
REWORK_RE = re.compile(r"^(revert|fix)\b", re.I)
#: The operator's own record of one run (spec R-10: what no file or API holds). Shape is fixed; a key that is
#: absent stays null in the record ("not measured"), an unknown key is an error.
OPERATOR_KEYS = {"interventions": list,   # [{"kind": "issue_edit|eks_run|check_fix|other", "note": "…"}]
                 "gate_blocks": list,     # [{"gate": "…", "false_block": true|false, "note": "…"}]
                 "eks": dict}             # {"command": "…", "secs": n, "base_red": […], "branch_red": […]}


class MetricsError(RuntimeError):
    pass


def _ts(text: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def _run(argv: list[str], cwd: Path) -> str:
    p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise MetricsError(f"{' '.join(argv[:4])} … failed: {(p.stderr or p.stdout).strip()[-300:]}")
    return p.stdout


class Forge:
    def __init__(self, glab: str, repo: Path):
        self.glab, self.repo = glab, repo

    def get(self, path: str):
        return json.loads(_run([self.glab, "api", path], self.repo))

    def pages(self, path: str) -> list:
        out, page = [], 1
        while True:
            rows = self.get(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
            if not isinstance(rows, list):
                raise MetricsError(f"{path}: expected a list, got {type(rows).__name__}")
            if not rows:
                return out
            out += rows
            page += 1


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise MetricsError(f"{path}: {e}") from e


def task_stats(results: dict) -> dict:
    rows = [r for r in results.values() if isinstance(r, dict)]
    rounds = [int(r.get("rounds") or 0) for r in rows]
    return {"n": len(rows),
            "by_status": dict(sorted(collections.Counter(r.get("status", "?") for r in rows).items())),
            "rounds_total": sum(rounds), "rounds_max": max(rounds, default=0),
            "reasons": [str(r["reason"])[:300] for r in rows if r.get("reason")],
            "decisions": sum(len(r.get("decisions") or []) for r in rows)}


def diff_stats(numstat: str, issue_text: str) -> dict:
    """`git … --numstat` text -> size, plus changed non-test files the issue text does not name."""
    files, ins, dels = [], 0, 0
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        files.append(parts[2])
        ins += int(parts[0]) if parts[0].isdigit() else 0
        dels += int(parts[1]) if parts[1].isdigit() else 0
    named = set(PATH_RE.findall(issue_text))
    code = [f for f in files if not TEST_RE.search(f)]
    return {"files": len(files), "insertions": ins, "deletions": dels,
            "test_files": len(files) - len(code),
            "outside_issue_files": sorted(f for f in code if f not in named) if named else None}


def mr_record(forge: Forge, iid: int, repo: Path, issue_text: str) -> dict:
    mr = forge.get(f"{PROJECT}/merge_requests/{iid}")
    created, merged = _ts(mr["created_at"]), _ts(mr.get("merged_at"))
    commits = forge.pages(f"{PROJECT}/merge_requests/{iid}/commits")
    late = [c for c in commits if (_ts(c["created_at"]) - created).total_seconds() > PUSH_GRACE_S]
    notes = [n for n in forge.pages(f"{PROJECT}/merge_requests/{iid}/notes")
             if not n.get("system") and not (n.get("body") or "").startswith(SESSION_NOTE)]
    desc = mr.get("description") or ""
    follow = FOLLOW_UP_RE.search(desc)
    sha = mr.get("squash_commit_sha") or mr.get("merge_commit_sha")
    # Plain paths only: a rename is a deletion + an addition ("old => new" is no path), a non-ASCII name is not quoted.
    git = ["git", "-c", "core.quotePath=false"]
    if sha and mr.get("squash_commit_sha"):
        numstat = _run([*git, "show", "--numstat", "--no-renames", "--format=", sha], repo)
    elif sha:
        numstat = _run([*git, "diff", "--numstat", "--no-renames", f"{sha}^1", sha], repo)
    else:
        base = mr["diff_refs"]["base_sha"]
        numstat = _run([*git, "diff", "--numstat", "--no-renames", base, mr["sha"]], repo)
    return {"iid": iid, "url": mr["web_url"], "state": mr["state"],
            "created_at": mr["created_at"], "merged_at": mr.get("merged_at"), "closed_at": mr.get("closed_at"),
            "hours_to_merge": round((merged - created).total_seconds() / 3600, 2) if merged else None,
            "commits": len(commits), "commits_after_open": len(late), "human_notes": len(notes),
            "review_findings": dict(sorted(collections.Counter(SEVERITY_RE.findall(desc)).items())),
            "follow_up_issue": int(follow.group(1)) if follow else None,
            "diff": diff_stats(numstat, issue_text),
            "post_merge": post_merge(repo, sha, merged, mr["target_branch"], numstat) if merged and sha else None}


def post_merge(repo: Path, sha: str, merged: dt.datetime, target: str, numstat: str) -> dict:
    """Commits on the target branch that revert or fix one of the files this MR changed, created (committer
    date) after the merge and inside the window — a fix written on another branch before the merge and merged
    later is not rework of this MR. Read from the clone's `origin/<target>` as it is: fetch first.
    `complete` is false until the window has passed (the number can still grow)."""
    files = [line.split("\t")[2] for line in numstat.splitlines() if line.count("\t") == 2]
    until = merged + dt.timedelta(days=POST_MERGE_DAYS)
    log = _run(["git", "log", "--no-merges", "--format=%H%x09%s", f"--since={merged.isoformat()}",
                f"--until={until.isoformat()}", f"{sha}..origin/{target}", "--", *files], repo) if files else ""
    rework = [line.split("\t", 1) for line in log.splitlines() if "\t" in line]
    rework = [f"{h[:8]} {subject}" for h, subject in rework if REWORK_RE.match(subject)]
    return {"window_days": POST_MERGE_DAYS, "complete": dt.datetime.now(dt.timezone.utc) >= until,
            "rework_commits": rework}


def operator_record(path: Path | None) -> dict:
    """The --operator file, validated; every key the operator did not record is None (not measured)."""
    data = _json(path) if path else {}
    if not isinstance(data, dict):
        raise MetricsError(f"{path}: expected a JSON object with the keys {sorted(OPERATOR_KEYS)}")
    unknown = sorted(set(data) - set(OPERATOR_KEYS))
    if unknown:
        raise MetricsError(f"{path}: unknown key(s) {unknown} — allowed: {sorted(OPERATOR_KEYS)}")
    for key, kind in OPERATOR_KEYS.items():
        if key in data and not isinstance(data[key], kind):
            raise MetricsError(f"{path}: `{key}` must be a {kind.__name__}")
    eks = data.get("eks")
    if eks is not None:
        if not all(isinstance(eks.get(k), list) for k in ("base_red", "branch_red")):
            raise MetricsError(f"{path}: `eks` needs the lists base_red and branch_red")
        eks = {**eks, "new_red": sorted(set(eks["branch_red"]) - set(eks["base_red"]))}
    return {"interventions": data.get("interventions"), "gate_blocks": data.get("gate_blocks"), "eks": eks}


def run_record(run_dir: Path, repo: Path, forge: Forge, operator: Path | None = None) -> dict:
    report, status = _json(run_dir / "report.json"), _json(run_dir / "status.json")
    issue = status.get("issue")
    issue_text = ""
    if issue is not None:
        row = forge.get(f"{PROJECT}/issues/{issue}")
        issue_text = f"{row.get('title') or ''}\n{row.get('description') or ''}"
    found = MR_IID_RE.search(report.get("mr_url") or "")
    mr = mr_record(forge, int(found.group(1)), repo, issue_text) if found else None
    outcome = "no_mr" if mr is None else {"merged": "merged", "closed": "mr_closed"}.get(mr["state"], "mr_open")
    return {"run": report["run"], "issue": issue, "backend": status.get("backend"), "started": status.get("started"),
            "outcome": outcome, "impact": bool(report.get("impact")), "secs": report.get("secs"),
            "phases": report.get("phases"), "usd": report.get("usd"), "credits": report.get("credits"),
            "agent_calls": report.get("agent_calls"), "tasks": task_stats(report.get("results") or {}),
            "waiting": report.get("waiting") or [], "publish_error": report.get("publish_error"),
            "fix_notes": len(report.get("fix_notes") or []), "mr": mr, "operator": operator_record(operator)}


def write_ledger(path: Path, record: dict) -> None:
    rows = []
    if path.exists():
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [r for r in rows if r.get("run") != record["run"]] + [record]
    tmp = path.with_name(path.name + ".tmp")   # whole file, then one rename: a crash never leaves half a ledger
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                           for r in sorted(rows, key=lambda r: str(r.get("run")))), encoding="utf-8")
    tmp.replace(path)


def baseline(forge: Forge, since: str, target: str) -> dict:
    merged = [m for m in forge.pages(f"{PROJECT}/merge_requests?state=merged&target_branch={target}"
                                     f"&updated_after={since}T00:00:00Z")
              if (m.get("merged_at") or "") >= since]
    closed = [m for m in forge.pages(f"{PROJECT}/merge_requests?state=closed&target_branch={target}"
                                     f"&updated_after={since}T00:00:00Z")
              if (m.get("closed_at") or "") >= since]
    if not merged:
        raise MetricsError(f"no merge request merged into {target} since {since}")
    hours = sorted((_ts(m["merged_at"]) - _ts(m["created_at"])).total_seconds() / 3600 for m in merged)
    weeks = collections.Counter(_ts(m["merged_at"]).strftime("%G-W%V") for m in merged)
    kinds = collections.Counter()
    for state, key in (("opened", "created_at"), ("closed", "closed_at")):
        scope = "all" if state == "opened" else "closed"
        after = "created_after" if state == "opened" else "updated_after"
        for i in forge.pages(f"{PROJECT}/issues?state={scope}&{after}={since}T00:00:00Z"):
            if (i.get(key) or "") < since:
                continue
            kind = next((x[6:] for x in i.get("labels") or [] if x.startswith("kind::")), "none")
            kinds[(kind, state)] += 1
    return {"since": since, "target": target, "mrs_merged": len(merged), "mrs_merged_by_week": dict(sorted(weeks.items())),
            "hours_to_merge": {"median": round(statistics.median(hours), 2),
                               "p75": round(hours[int(len(hours) * 0.75)], 2),
                               "p90": round(hours[int(len(hours) * 0.9)], 2)},
            "mrs_with_human_notes": sum(1 for m in merged if m.get("user_notes_count")),
            "mrs_closed_unmerged": len(closed),
            "mrs_revert": sum(1 for m in merged if m["title"].lower().startswith("revert")),
            "mrs_fix": sum(1 for m in merged if m["title"].lower().startswith("fix")),
            "issues": {k: {"opened": kinds[(k, "opened")], "closed": kinds[(k, "closed")]}
                       for k in sorted({k for k, _s in kinds})}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("run")
    one.add_argument("run_dir", type=Path)
    one.add_argument("--ledger", type=Path)
    one.add_argument("--operator", type=Path, help="JSON the operator keeps for this run (OPERATOR_KEYS)")
    base = sub.add_parser("baseline")
    base.add_argument("--since", required=True)
    base.add_argument("--target", default="ci")
    for p in (one, base):
        p.add_argument("--repo", type=Path, required=True)
        p.add_argument("--glab", default="glab")
    a = ap.parse_args(argv)
    forge = Forge(a.glab, a.repo.resolve())
    try:
        if a.cmd == "run":
            record = run_record(a.run_dir, a.repo.resolve(), forge, a.operator)
            if a.ledger:
                write_ledger(a.ledger, record)
        else:
            record = baseline(forge, a.since, a.target)
    except (MetricsError, subprocess.SubprocessError, KeyError) as e:
        sys.stderr.write(f"[dc-metrics] {type(e).__name__}: {e}\n")
        return 1
    print(json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
