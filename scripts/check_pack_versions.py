#!/usr/bin/env python3
"""Published workflow / library-skill versions are immutable (#1939).

A pack sync refuses a workflow or library skill whose definition changed while its
``version`` did not ("already published with a DIFFERENT definition") — and it only
finds out after deploy, when the whole pack stops loading. This gate catches it at
commit time: for every staged shipped pack (``services/runtime/workforce_seed/packs/*.json``)
it compares each workflow (by ``id``) and library skill (by ``skill_id``) with the same
file at ``--base`` (default ``HEAD``); same version + different content ⇒ exit 1 with
the list. Generic: no pack or workflow names here.

Usage:  python scripts/check_pack_versions.py [--base REV] [files…]   (default: staged packs)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

PACK_DIR = "services/runtime/workforce_seed/packs/"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, check=False,
                          encoding="utf-8").stdout


def _staged_packs() -> list[str]:
    out = _git("diff", "--cached", "--name-only", "--diff-filter=M")
    return [p for p in out.splitlines()
            if p.startswith(PACK_DIR) and p.count("/") == PACK_DIR.count("/") and p.endswith(".json")]


def _index(doc: dict) -> dict[tuple[str, str], dict]:
    """(kind, id) → entry for every versioned unit of a pack."""
    units: dict[tuple[str, str], dict] = {}
    for wf in doc.get("workflows") or []:
        if isinstance(wf, dict) and wf.get("id"):
            units[("workflow", str(wf["id"]))] = wf
    for sk in doc.get("skills") or []:
        if isinstance(sk, dict) and sk.get("skill_id"):
            units[(f"skill@{sk.get('version')}", str(sk["skill_id"]))] = sk
    return units


def unbumped(old: dict, new: dict) -> list[str]:
    """Units whose content changed while their version stayed the same."""
    before, after = _index(old), _index(new)
    found = []
    for key, unit in after.items():
        prev = before.get(key)
        if prev is not None and prev != unit and prev.get("version") == unit.get("version"):
            found.append(f"{key[0].split('@')[0]} {key[1]} v{unit.get('version')}")
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("files", nargs="*")
    args = ap.parse_args(argv)
    bad = []
    for path in args.files or _staged_packs():
        old_text = _git("show", f"{args.base}:{path}")
        if not old_text.strip():
            continue  # new pack: nothing published under its versions yet
        new_text = (_git("show", f":{path}") if not args.files
                    else open(path, encoding="utf-8").read())
        bad += [f"{path}: {u}" for u in unbumped(json.loads(old_text), json.loads(new_text))]
    if bad:
        print("Pack đổi định nghĩa mà KHÔNG tăng version (bản đã phát hành là bất biến):")
        print("\n".join(f"  - {b}" for b in bad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
