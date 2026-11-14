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
from pathlib import Path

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


def stale_table_reads(old: dict, new: dict) -> list[str]:
    """Workflows that read (``${table.<name>}``) a pack table whose content changed while the
    workflow version did not (#2066). The loader binds the table rows INTO the workflow
    version at install (``pack_tables.pinned_versions``): a re-install of the same version
    keeps the OLD rows, so the new rows never run — silently, no load error."""
    before = {str(t.get("name")): t for t in old.get("tables") or [] if isinstance(t, dict)}
    changed = {str(t.get("name")) for t in new.get("tables") or [] if isinstance(t, dict)
               and str(t.get("name")) in before and before[str(t.get("name"))] != t}
    prev = {str(w.get("id")): w for w in old.get("workflows") or [] if isinstance(w, dict)}
    found = []
    for wf in new.get("workflows") or []:
        was = prev.get(str(wf.get("id"))) if isinstance(wf, dict) else None
        if not was or was.get("version") != wf.get("version"):
            continue
        text = json.dumps(wf, ensure_ascii=False)
        for name in sorted(n for n in changed if "${table.%s}" % n in text):
            found.append(f"workflow {wf['id']} v{wf.get('version')} đọc bảng {name} đã đổi — "
                         "tăng version workflow (bản đã publish giữ dòng bảng cũ, #2066)")
    return found


def contract_breaks(old: dict, new: dict) -> list[str]:
    """Library skills whose input/output contract changed under the SAME ``skill_id`` (#2020).

    The loader refuses a MAJOR move from the newest installed version (``skill_library`` —
    R-20: a breaking change is a NEW skill_id), and the whole library pack then stops
    loading after deploy. Same check at commit time, against the base file."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from services.runtime.skills.versioning import infer_bump

    from services.runtime.skills.versioning import parse_semver

    base: dict[str, dict[str, dict]] = {}
    for sk in old.get("skills") or []:
        if isinstance(sk, dict) and sk.get("skill_id"):
            base.setdefault(str(sk["skill_id"]), {})[str(sk.get("version"))] = sk
    found = []
    for sk in new.get("skills") or []:
        if not isinstance(sk, dict) or not sk.get("skill_id"):
            continue
        shipped = base.get(str(sk["skill_id"])) or {}
        if not shipped or str(sk.get("version")) in shipped:
            continue  # a new skill, or a version already shipped (``unbumped`` owns it)
        newest = max(shipped, key=parse_semver)
        if infer_bump(shipped[newest].get("spec") or {}, sk.get("spec") or {}) == "major":
            found.append(f"skill {sk['skill_id']} {newest} → {sk.get('version')} "
                         "đổi hợp đồng vào/ra — phải là skill_id MỚI (R-20)")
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
        old_doc, new_doc = json.loads(old_text), json.loads(new_text)
        bad += [f"{path}: {u}" for u in unbumped(old_doc, new_doc) + contract_breaks(old_doc, new_doc)
                + stale_table_reads(old_doc, new_doc)]
    if bad:
        print("Pack đổi định nghĩa mà KHÔNG tăng version, hoặc đổi hợp đồng kỹ năng dưới cùng skill_id:")
        print("\n".join(f"  - {b}" for b in bad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
