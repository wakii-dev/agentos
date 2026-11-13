"""Issue metadata rules shared by scripts/gitlab/claim.sh and scripts/check-commit-ref.sh.

Rules G10 / P8.2 (spec rules-global-gitlab-tracker Rev 4, issue #1623): an issue being worked on
carries exactly one ``kind::*``, one ``P1|P2|P3`` and one ``area::*`` label from
``scripts/gitlab/labels.json``, and a milestone that is ``backlog`` or the slug of an existing
``docs/specs/<slug>.html``; a commit that adds or edits ``docs/specs/<slug>.html`` belongs to the
issue whose milestone is ``<slug>``. Each check returns the reasons + ONE fix command, never a guess.
Stdlib only, no I/O beyond reading labels.json / testing spec files.
"""
from __future__ import annotations

import json
import os
import re

P_LABEL = re.compile(r"^P[0-9]+$")
BACKLOG = "backlog"
GROUPS = (("kind::", lambda name: name.startswith("kind::")),
          ("P", lambda name: bool(P_LABEL.match(name))),
          ("area::", lambda name: name.startswith("area::")))


def load_vocab(root: str) -> set[str] | None:
    """Label names from <root>/scripts/gitlab/labels.json; None when the repo has none."""
    path = os.path.join(root, "scripts", "gitlab", "labels.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return {lb["name"] for lb in json.load(fh).get("labels", [])}


def spec_exists(root: str, slug: str) -> bool:
    return bool(slug) and "/" not in slug and os.path.isfile(
        os.path.join(root, "docs", "specs", slug + ".html"))


def label_problems(iid: str, labels: list[str], vocab: set[str] | None) -> list[str]:
    """[] when the labels are valid, else reasons + the last line = the fix command.

    vocab None (repo without labels.json): only the shape is checked (one of each group)."""
    add, drop, why = [], [], []
    for name, match in GROUPS:
        have = [lb for lb in labels if match(lb)]
        good = [lb for lb in have if vocab is None or lb in vocab]
        bad = [lb for lb in have if lb not in good]
        if len(good) == 1 and not bad:
            continue
        if bad:
            why.append("%s not in labels.json: %s" % (name, ", ".join(bad)))
            drop += bad
        if len(good) > 1:
            why.append("%s %d labels (%s) — exactly one allowed" % (name, len(good), ", ".join(good)))
            drop.append("<all but one of: %s>" % ",".join(good))
        elif not good:
            if not bad:
                why.append("%s missing" % name)
            allowed = sorted(v[len(name):] if name != "P" else v
                             for v in (vocab or ()) if match(v)) or ["…"]
            add.append(("" if name == "P" else name) + "<%s>" % "|".join(allowed))
    if not why:
        return []
    cmd = "glab issue update %s" % iid
    if add:
        cmd += ' --label "%s"' % ",".join(add)
    if drop:
        cmd += ' --unlabel "%s"' % ",".join(drop)
    return why + ["fix (pick ONE value per <…>): " + cmd]


def milestone_problems(iid: str, milestone: str | None, root: str,
                       staged_specs: list[str]) -> list[str]:
    """[] when the milestone is valid for this commit, else reasons + the fix command (last line).

    staged_specs: slugs of docs/specs/<slug>.html added or modified by the commit (no `_*`)."""
    claim = "bash scripts/gitlab/claim.sh %s --spec %s"
    if staged_specs and milestone not in staged_specs:
        slugs = ", ".join(staged_specs)
        return ["the commit edits docs/specs/{%s}.html but #%s has milestone %s — the issue belongs "
                "to that spec (rules G10: milestone = spec slug)" % (slugs, iid, milestone or "none"),
                "fix: " + claim % (iid, staged_specs[0])]
    if not milestone:
        return ["#%s has no milestone" % iid,
                "fix: %s   (or, unscheduled: glab issue update %s --milestone %s)"
                % (claim % (iid, "<slug>"), iid, BACKLOG)]
    if milestone != BACKLOG and not spec_exists(root, milestone):
        return ["#%s milestone %r is neither %s nor a spec slug with docs/specs/%s.html"
                % (iid, milestone, BACKLOG, milestone),
                "fix: %s" % (claim % (iid, "<slug>"))]
    return []


def staged_spec_slugs(paths: list[str]) -> list[str]:
    """docs/specs/<slug>.html paths → slugs (templates / `_*` files excluded), order kept."""
    out = []
    for p in paths:
        m = re.fullmatch(r"docs/specs/([a-z0-9][a-z0-9-]*)\.html", p.strip())
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out
