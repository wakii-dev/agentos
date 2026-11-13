#!/usr/bin/env bash
# scripts/gitlab/claim.sh <IID> [--spec <slug>] [--branch-kind feat|fix] [--slug <short>]
#                               [--no-worktree] [--dry-run]
# Rules G10 "claim before you start" / P8.2; spec rules-global-gitlab-tracker Rev 4 (#1623).
#
# ONE command to start work on an issue, so a claim cannot be half done (the #1485 case: the
# assignee was set, the milestone stayed `backlog` and the labels were never checked):
#   1. read the issue — closed ⇒ refuse; assigned to someone else ⇒ refuse ("talk to <user>");
#   2. labels — exactly one kind::*, one P1|P2|P3, one area::*, each in scripts/gitlab/labels.json;
#      otherwise stop and print the `glab issue update … --label … --unlabel …` to fix (no guessing);
#   3. milestone — --spec <slug>: docs/specs/<slug>.html must exist; the milestone <slug> is created
#      when missing and set on the issue. Without --spec the issue must already carry a valid
#      milestone: `backlog`, or a slug whose docs/specs/<slug>.html exists;
#   4. assign @me, status::doing (other status::* removed);
#   5. branch <kind>/<IID>-<slug> from origin/<integration branch> (fetched first) + a worktree
#      tmp/wt-<IID> in the main checkout (unless --no-worktree; then only the branch is created);
#   6. note "Nhận việc: nhánh `<branch>`" on the issue.
# Idempotent: re-running on your own claim changes nothing and reports the state. --dry-run reads
# only (no forge write, no fetch, no branch/worktree) and prints what it would do.
# Branch kind: --branch-kind, else `fix` for kind::bug and `feat` otherwise. Branch slug: --slug,
# else the spec slug, else the plain-ASCII words of the title (none ⇒ stop and ask for --slug;
# G4: no transliterated identifiers). An existing local branch <kind>/<IID>-* is reused.
# Env: CLAIM_GLAB (test seam, default glab) · CLAIM_INTEGRATION_BRANCH (default ci).
# All forge calls go through `glab api` (the developer's own login; no token is read or printed).
# bash 3.2 safe; JSON handled by python3.
set -u
command -v python3 >/dev/null 2>&1 || { echo "claim: python3 is required" >&2; exit 2; }
CLAIM_LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" exec python3 - "$@" <<'PY'
import argparse, json, os, re, subprocess, sys, tempfile
from urllib.parse import quote

sys.path.insert(0, os.environ["CLAIM_LIB"])
import issue_meta  # noqa: E402  (scripts/gitlab/issue_meta.py — shared with check-commit-ref.sh)

GLAB = os.environ.get("CLAIM_GLAB", "glab")
BASE = os.environ.get("CLAIM_INTEGRATION_BRANCH", "ci")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class Stop(Exception):
    """Refuse / cannot continue: message printed, exit 1."""


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def git(*argv, cwd=None, check=True):
    r = run(["git", *argv], cwd=cwd, timeout=120)
    if check and r.returncode != 0:
        raise Stop("git %s failed: %s" % (" ".join(argv), (r.stderr or r.stdout).strip()[-300:]))
    return r.stdout.strip()


def api(path, method="GET", body=None):
    cmd = [GLAB, "api", "-X", method, path]
    tmp = None
    try:
        if body is not None:
            tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
            json.dump(body, tmp); tmp.close()
            cmd += ["-H", "Content-Type: application/json", "--input", tmp.name]
        try:
            r = run(cmd, timeout=20)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Stop("cannot run glab (%s) — install it and `glab auth login`" % type(exc).__name__)
        if r.returncode != 0:
            last = ((r.stderr or r.stdout).strip().splitlines() or ["glab failed"])[-1]
            raise Stop("glab api %s %s failed: %s" % (method, path.split("?")[0], last[:200]))
        return json.loads(r.stdout) if r.stdout.strip() else {}
    finally:
        if tmp is not None:
            os.unlink(tmp.name)


def vocabulary(root):
    vocab = issue_meta.load_vocab(root)
    if vocab is None:
        raise Stop("scripts/gitlab/labels.json not found in %s — the label vocabulary is required" % root)
    return vocab


def ascii_slug(title):
    words = [w for w in re.split(r"[^0-9A-Za-zÀ-￿]+", title.lower()) if w]
    words = [w for w in words if re.fullmatch(r"[0-9a-z]+", w)]
    out = ""
    for w in words:
        nxt = (out + "-" + w) if out else w
        if len(nxt) > 40:
            break
        out = nxt
    return out


def main(argv):
    ap = argparse.ArgumentParser(prog="claim.sh", description="Claim a GitLab issue (rules G10).")
    ap.add_argument("iid")
    ap.add_argument("--spec")
    ap.add_argument("--branch-kind", choices=("feat", "fix"))
    ap.add_argument("--slug")
    ap.add_argument("--no-worktree", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not a.iid.isdigit():
        raise Stop("IID must be a number, got %r" % a.iid)
    for name, val in (("--spec", a.spec), ("--slug", a.slug)):
        if val is not None and not SLUG.match(val):
            raise Stop("%s must be lowercase kebab-case [a-z0-9-] (rules G4), got %r" % (name, val))
    dry = a.dry_run
    acts = []

    def act(msg):
        acts.append(msg)
        print(("  [dry-run] would " if dry else "  ✓ ") + msg)

    root = git("rev-parse", "--show-toplevel")
    main_root = os.path.dirname(os.path.abspath(
        os.path.join(root, git("rev-parse", "--git-common-dir"))))
    vocab = vocabulary(root)

    me = api("user")
    issue = api("projects/:id/issues/" + a.iid)
    iid = a.iid
    title = issue.get("title", "")
    print("#%s %s" % (iid, title))
    if issue.get("state") == "closed":
        raise Stop("#%s is closed — reopen it (or open a new issue) before working on it" % iid)
    owners = [x.get("username", "") for x in issue.get("assignees") or []]
    if owners and me["username"] not in owners:
        raise Stop("#%s is assigned to %s — someone else is on it; talk to %s (or B) first. "
                   "If they hand it over: glab issue update %s --assignee @me"
                   % (iid, ", ".join(owners), ", ".join(owners), iid))

    labels = list(issue.get("labels") or [])
    lp = issue_meta.label_problems(iid, labels, vocab)
    if lp:
        raise Stop("#%s labels are not valid (rules G10, P8.2):\n    %s" % (iid, "\n    ".join(lp)))

    # Milestone.
    cur = (issue.get("milestone") or {}).get("title")
    update = {}
    if a.spec:
        if not issue_meta.spec_exists(root, a.spec):
            raise Stop("docs/specs/%s.html does not exist — the milestone must be a spec slug "
                       "(write/approve the spec first, or claim without --spec on `backlog`)" % a.spec)
        if cur != a.spec:
            found = [m for m in api("projects/:id/milestones?title=" + quote(a.spec))
                     if m.get("title") == a.spec]
            if found and found[0].get("state") == "closed":
                raise Stop("milestone %s is closed — reopen it on GitLab first" % a.spec)
            if found:
                mid = found[0]["id"]
            else:
                act("create milestone %s (Spec docs/specs/%s.html)" % (a.spec, a.spec))
                mid = None if dry else api("projects/:id/milestones", "POST", {
                    "title": a.spec, "description": "Spec docs/specs/%s.html" % a.spec})["id"]
            act("set milestone %s (was %s)" % (a.spec, cur or "none"))
            update["milestone_id"] = mid
        milestone = a.spec
    else:
        if not cur:
            raise Stop("#%s has no milestone — pass --spec <slug> (the spec the work belongs to) "
                       "or set `backlog`: glab issue update %s --milestone backlog" % (iid, iid))
        if cur != issue_meta.BACKLOG and not issue_meta.spec_exists(root, cur):
            raise Stop("#%s milestone %r is neither `backlog` nor a spec slug with docs/specs/%s.html "
                       "— bash scripts/gitlab/claim.sh %s --spec <slug>" % (iid, cur, cur, iid))
        milestone = cur

    # Assignee + status.
    if me["username"] not in owners:
        act("assign @%s" % me["username"])
        update["assignee_ids"] = [me["id"]]
    other_status = [l for l in labels if l.startswith("status::") and l != "status::doing"]
    if "status::doing" not in labels or other_status:
        act("set status::doing%s" % (" (remove %s)" % ", ".join(other_status) if other_status else ""))
        update["add_labels"] = "status::doing"
        if other_status:
            update["remove_labels"] = ",".join(other_status)
    if update and not dry:
        api("projects/:id/issues/" + iid, "PUT", update)

    # Branch + worktree.
    kinds = [l for l in labels if l.startswith("kind::")]
    bkind = a.branch_kind or ("fix" if kinds == ["kind::bug"] else "feat")
    existing = [b for b in git("for-each-ref", "--format=%(refname:short)", "refs/heads/",
                                cwd=root).splitlines()
                if re.match(r"^(feat|fix)/%s-" % iid, b)]
    if existing:
        branch = existing[0]
        print("  = branch %s exists" % branch)
    else:
        slug = a.slug or a.spec or ascii_slug(title)
        if not slug:
            raise Stop("cannot derive an English branch slug from the title — pass --slug <short>")
        branch = "%s/%s-%s" % (bkind, iid, slug)
        if dry:
            act("fetch origin %s" % BASE)
        else:
            git("fetch", "origin", BASE, cwd=root)
            print("  ✓ fetched origin/%s" % BASE)
    wt = os.path.join(main_root, "tmp", "wt-" + iid)
    worktrees = git("worktree", "list", "--porcelain", cwd=root)
    checked_out = re.search(r"^branch refs/heads/%s$" % re.escape(branch), worktrees, re.M)
    if a.no_worktree:
        if not existing:
            act("create branch %s from origin/%s" % (branch, BASE))
            if not dry:
                git("branch", "--no-track", branch, "origin/" + BASE, cwd=root)
    elif checked_out:
        print("  = branch %s is checked out in a worktree" % branch)
    elif os.path.exists(wt):
        raise Stop("%s exists but does not hold %s — move it away or use --no-worktree" % (wt, branch))
    else:
        act("add worktree %s on %s%s" % (os.path.relpath(wt, main_root), branch,
                                        "" if existing else " (new, from origin/%s)" % BASE))
        if not dry:
            if existing:
                git("worktree", "add", wt, branch, cwd=main_root)
            else:
                git("worktree", "add", "--no-track", "-b", branch, wt, "origin/" + BASE, cwd=main_root)

    # Note.
    note = "Nhận việc: nhánh `%s`" % branch
    notes = api("projects/:id/issues/%s/notes?per_page=100&sort=desc" % iid)
    if any(note in (n.get("body") or "") for n in notes):
        print("  = issue already notes %s" % branch)
    else:
        act("add note: %s" % note)
        if not dry:
            api("projects/:id/issues/%s/notes" % iid, "POST", {"body": note})

    state = "dry-run, nothing written" if dry else ("claimed" if acts else "already yours — no change")
    print("#%s: %s · assignee @%s · status::doing · milestone %s · branch %s"
          % (iid, state, me["username"], milestone, branch))
    return 0


try:
    sys.exit(main(sys.argv[1:]))
except Stop as exc:
    print("✗ claim: %s" % exc, file=sys.stderr)
    sys.exit(1)
PY
