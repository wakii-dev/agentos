#!/usr/bin/env python3
"""Published workflow / library-skill / pack-table versions are immutable (#1939, #2085).

A pack sync refuses a workflow or library skill whose definition changed while its
``version`` did not ("already published with a DIFFERENT definition") — and it only
finds out after deploy, when the whole pack stops loading. This gate catches it at
commit time: for every staged shipped pack (``services/runtime/workforce_seed/packs/*.json``)
it compares each workflow (by ``id``), library skill (by ``skill_id``) and pack table (by
``name``; its rows as the installer hashes them) with the same file at ``--base`` (default
``HEAD``); same version + different content ⇒ exit 1 with the list. Run it with
``--base origin/ci`` too: a merge of ci where both sides bumped a table to the SAME version
with different rows keeps «that version + both rows» silently (#2085 F-1: the pack then
stops loading after deploy). Generic: no pack or workflow names here.

A ``--base`` that names no commit exits 2 on stderr (never a silent pass); the first stdout line is
``base=<sha7> (<rev>)``. The hooks run it through ``scripts/check-pack-versions-gate.sh`` (#2085 F-14).

Usage:  python scripts/check_pack_versions.py [--base REV] [files…]   (default: staged packs)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

PACK_DIR = "services/runtime/workforce_seed/packs/"
_ROOT = Path(__file__).resolve().parents[1]
_PACK_TABLES = _ROOT / "services/runtime/workforce_seed/pack_tables.py"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, check=False,
                          encoding="utf-8").stdout


def _resolve(base: str) -> str | None:
    """Full sha of ``base``, or None when it names no commit (a mistyped or never-fetched ref)."""
    done = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"],
                          capture_output=True, check=False, encoding="utf-8")
    return done.stdout.strip() or None if done.returncode == 0 else None


def _staged_packs() -> list[str]:
    out = _git("diff", "--cached", "--name-only", "--diff-filter=M")
    return [p for p in out.splitlines()
            if p.startswith(PACK_DIR) and p.count("/") == PACK_DIR.count("/") and p.endswith(".json")]


def _table_digest(table: dict) -> str:
    """The digest the installer compares (``pack_tables.content_hash``: columns + rows, not the
    description) — loaded from that file, so there is ONE definition of «different rows»
    (the package ``__init__`` pulls psycopg, which a commit hook may not have)."""
    spec = importlib.util.spec_from_file_location("_pack_tables_digest", _PACK_TABLES)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.content_hash({"columns": table.get("columns") or [],
                                "rows": table.get("rows") or []})


def _index(doc: dict) -> dict[tuple[str, str], dict]:
    """(kind, id) → entry for every versioned unit of a pack."""
    units: dict[tuple[str, str], dict] = {}
    for tb in doc.get("tables") or []:
        if isinstance(tb, dict) and tb.get("name"):
            units[("table", str(tb["name"]))] = tb
    for wf in doc.get("workflows") or []:
        if isinstance(wf, dict) and wf.get("id"):
            units[("workflow", str(wf["id"]))] = {**wf, _PUBLISHED: _published(doc, wf)}
    for sk in doc.get("skills") or []:
        if isinstance(sk, dict) and sk.get("skill_id"):
            units[(f"skill@{sk.get('version')}", str(sk["skill_id"]))] = sk
    return units


#: Key of the installer's view of a workflow inside its ``_index`` entry (never in a pack).
_PUBLISHED = "__published__"


def _pack_v2():
    """``workforce_seed.pack_v2`` (the ONE tenant binding). A hook interpreter without the
    runtime's I/O libraries (no ``psycopg``: the package ``__init__`` pulls the loader) loads
    the module alone — its imports are stdlib + ``runtime.intent`` — under a transient parent
    package entry that is removed again. ``None`` when even that fails."""
    if str(_ROOT) not in sys.path:
        sys.path.append(str(_ROOT))
    try:
        from services.runtime.workforce_seed import pack_v2
        return pack_v2
    except ImportError:
        pass
    import types

    pkg = "services.runtime.workforce_seed"
    name = f"{pkg}.pack_v2"
    if name in sys.modules:
        return sys.modules[name]
    stub = types.ModuleType(pkg)
    stub.__path__ = [str(_ROOT / "services/runtime/workforce_seed")]
    sys.modules[pkg] = stub
    try:
        spec = importlib.util.spec_from_file_location(name, stub.__path__[0] + "/pack_v2.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    except ImportError:
        sys.modules.pop(name, None)
        return None
    finally:
        if sys.modules.get(pkg) is stub:
            del sys.modules[pkg]


def _published(doc: dict, wf: dict) -> dict:
    """What the installer hashes for each instance of ``wf`` (``loader.definition_hash`` of
    the definition + triggers), by tenant: on an ``ho_shared`` pack one entry per tenant in
    the workflow's scope with ``${tenant.<name>}`` bound (hr-12-fptshop-tenant R-4: moving a
    per-tenant value into a tenant parameter publishes nothing new), else ``{None: the two
    fields as written}``. The binding is ``pack_v2``'s own (:func:`_pack_v2`); if it cannot
    load, the raw fields are compared — stricter, never a silent pass. Limit: only tenants
    on both sides are compared, so a tenant dropped and re-added at the same version with
    another definition passes here (the installer refuses it at deploy)."""
    raw = {None: {"definition": wf.get("definition"), "triggers": wf.get("triggers")}}
    deployment = doc.get("deployment")
    if not (isinstance(deployment, dict) and deployment.get("kind") == "ho_shared"):
        return raw
    pack_v2 = _pack_v2()
    if pack_v2 is None:
        return raw
    try:
        return {tenant: {"definition": bound.get("definition"),
                         "triggers": bound.get("triggers")}
                for tenant, bound in pack_v2.tenant_bound_workflows(doc, [wf])}
    except pack_v2.PackShapeError:
        return raw  # an unbindable pack: the loader reports it; compare what is written


def _differs(kind: str, prev: dict, unit: dict) -> bool:
    if kind == "table":  # only what ``pack_tables._install`` refuses (#2085 F-1)
        return _table_digest(prev) != _table_digest(unit)
    if kind == "workflow":  # only what the installer refuses: an instance it already
        before, after = prev[_PUBLISHED], unit[_PUBLISHED]  # published, now different (a
        common = before.keys() & after.keys()  # tenant added or dropped is no edit)
        return any(before[t] != after[t] for t in common) if common else before != after
    return prev != unit


def unbumped(old: dict, new: dict) -> list[str]:
    """Units (workflow, library skill, pack table) whose content changed while their version
    stayed the same. Against ``HEAD`` it is an edit without a bump; against ``origin/ci`` it is
    the silent merge — both sides bumped to the same version, each with different content."""
    before, after = _index(old), _index(new)
    found = []
    for key, unit in after.items():
        prev = before.get(key)
        if (prev is not None and prev.get("version") == unit.get("version")
                and _differs(key[0].split("@")[0], prev, unit)):
            found.append(f"{key[0].split('@')[0]} {key[1]} v{unit.get('version')}")
    return found


def stale_table_reads(old: dict, new: dict) -> tuple[list[str], list[str]]:
    """Workflows that read (``${table.<name>}``) a pack table whose content changed while the
    workflow version did not (#2066). The loader binds the table rows INTO the workflow
    version at install (``pack_tables.pinned_versions``): a re-install of the same version
    keeps the OLD rows, so the new rows never run — silently, no load error.

    Returns ``(blocking, warnings)``. A changed table whose readers NONE bumped is the
    forgotten-bump bug (block). When at least ONE reader bumped, the change was intentional
    for that reader; the other readers of the SAME shared table only bound different rows
    (keyed lookups self-filter), so they are a warning, not a block (#2068)."""
    before = {str(t.get("name")): t for t in old.get("tables") or [] if isinstance(t, dict)}
    # «changed» = the rows / columns a workflow binds (``_table_digest``, the installer's own
    # comparison) — a key or description change binds nothing new (#3191: ``row_key``)
    changed = {str(t.get("name")) for t in new.get("tables") or [] if isinstance(t, dict)
               and str(t.get("name")) in before
               and _table_digest(before[str(t.get("name"))]) != _table_digest(t)}
    prev = {str(w.get("id")): w for w in old.get("workflows") or [] if isinstance(w, dict)}
    # Per changed table: its readers in ``new`` and whether each bumped vs ``old``.
    readers: dict[str, list[tuple[str, bool]]] = {name: [] for name in changed}
    for wf in new.get("workflows") or []:
        if not isinstance(wf, dict):
            continue
        text = json.dumps(wf, ensure_ascii=False)
        was = prev.get(str(wf.get("id")))
        # a workflow NEW in this change has no published version holding old rows: its
        # first install binds the current rows, i.e. it counts as a bumped reader (#2077)
        bumped = not was or was.get("version") != wf.get("version")
        for name in changed:
            if "${table.%s}" % name in text:
                readers[name].append((str(wf["id"]), bumped))
    blocking, warnings = [], []
    for name, rs in readers.items():
        any_bumped = any(b for _, b in rs)
        for wf_id, bumped in rs:
            if bumped:
                continue
            msg = (f"workflow {wf_id} đọc bảng {name} đã đổi mà version không tăng — "
                   "bản đã publish giữ dòng bảng cũ (#2066)")
            (warnings if any_bumped else blocking).append(msg)
    return blocking, warnings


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
    sha = _resolve(args.base)
    if sha is None:
        # a base that resolves to nothing would make every pack look «new» and pass in silence
        # (#2085 F-15): refuse out loud instead
        print(f"check_pack_versions: --base {args.base!r} không resolve được — chưa so được với "
              "bản đã publish (chạy `git fetch origin ci`, hoặc sửa tên ref).", file=sys.stderr)
        return 2
    print(f"base={sha[:7]} ({args.base})")  # which commit the comparison used: a stale ref shows
    bad, warnings = [], []
    for path in args.files or _staged_packs():
        old_text = _git("show", f"{args.base}:{path}")
        if not old_text.strip():
            continue  # new pack: nothing published under its versions yet
        new_text = (_git("show", f":{path}") if not args.files
                    else open(path, encoding="utf-8").read())
        old_doc, new_doc = json.loads(old_text), json.loads(new_text)
        bad += [f"{path}: {u}" for u in unbumped(old_doc, new_doc) + contract_breaks(old_doc, new_doc)]
        block, warn = stale_table_reads(old_doc, new_doc)
        bad += [f"{path}: {u}" for u in block]
        warnings += [f"{path}: {u}" for u in warn]
    if warnings:
        print("Cảnh báo (bảng dùng chung đổi; reader khác không tăng version — dòng của chúng "
              "không đổi nên không chặn, #2068):")
        print("\n".join(f"  - {w}" for w in warnings))
    if bad:
        print(f"So với {args.base}: pack đổi định nghĩa / dòng bảng mà KHÔNG tăng version, hoặc đổi "
              "hợp đồng kỹ năng dưới cùng skill_id:")
        print("\n".join(f"  - {b}" for b in bad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
