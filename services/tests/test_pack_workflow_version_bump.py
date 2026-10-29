"""A shipped workflow whose definition changed carries a new version (fail at test time).

The seed loader refuses a pack whose workflow keeps an already-published version with a
DIFFERENT definition ("already published with a DIFFERENT definition") — but only at
boot, on a cluster that already holds the old one. This catches it on the branch: for
every finished pack (``workforce_seed/packs/*.json``), a workflow present in the branch's
base (``git merge-base HEAD origin/ci``, read with ``git show``) whose ``definition``
differs must declare a different ``version``. Generic over every pack (a change that is
not the author's own — e.g. a platform default stamped into every finished definition —
is exactly the case this exists for). Skipped when git or the base is unavailable
(shallow CI clone, tarball).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
BASE_REF = "origin/ci"


def _git(*args: str) -> str | None:
    try:
        res = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True,
                             text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 else None


def _base() -> str:
    base = (_git("merge-base", "HEAD", BASE_REF) or "").strip()
    if not base:
        pytest.skip(f"git or {BASE_REF} unavailable — nothing to compare with")
    return base


def _workflows(text: str) -> dict[str, dict]:
    data = json.loads(text)
    flows = data.get("workflows") if isinstance(data, dict) else None
    if not isinstance(flows, list):
        return {}
    return {str(w["id"]): w for w in flows if isinstance(w, dict) and w.get("id")}


def test_a_changed_workflow_definition_comes_with_a_new_version():
    base = _base()
    stale = []
    for path in sorted(PACKS.glob("*.json")):
        old_text = _git("show", f"{base}:{path.relative_to(ROOT).as_posix()}")
        if old_text is None:  # a pack new on this branch: nothing published before
            continue
        old = _workflows(old_text)
        for wf_id, wf in _workflows(path.read_text(encoding="utf-8")).items():
            before = old.get(wf_id)
            if before is None or before.get("definition") == wf.get("definition"):
                continue
            if before.get("version") == wf.get("version"):
                stale.append(f"{path.name}:{wf_id}@{wf.get('version')}")
    assert stale == [], ("definition changed but version kept (bump it in the authoring "
                         f"overlay, then --finish): {stale}")
