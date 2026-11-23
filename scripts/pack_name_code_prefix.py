"""One-off: use-case code at the head of every AMS workflow name (spec ams-workflow-name-prefix D-4).

The finished ``packs/ams-*.json`` cannot be regenerated (``--finish`` needs a gitignored
workbook; OQ-1), so this edits them in place with the ONE naming rule
(``_pack_from_template_names``) and writes the same version back where the author keeps it
(overlay ``workflows.<id>.version`` or the fragment), plus ``pack.name_code_prefix: true`` in
each ``ams-w*`` overlay so the next ``finish()`` yields the same names.

    python scripts/pack_name_code_prefix.py --dry-run   # list id: old → new, version old → new
    python scripts/pack_name_code_prefix.py             # write; a second run changes nothing

Only the name and version values change (files keep their ``indent=2``/UTF-8 layout).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _pack_from_template_names as NAMES  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
AUTHORING = PACKS / "authoring"
FRAGMENTS = AUTHORING / "fragments"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                    newline="\n")


def plan() -> tuple[dict[Path, dict], list[str]]:
    """``{path: new content}`` for every file that changes + the report lines."""
    changed: dict[Path, dict] = {}
    report: list[str] = []
    for pack_path in sorted(PACKS.glob("ams-*.json")):
        pack = _load(pack_path)
        overlay_path = AUTHORING / pack_path.name
        overlay = _load(overlay_path) if overlay_path.exists() else None
        dirty = False
        for wf in pack.get("workflows") or []:
            old_name, old_version = wf.get("name"), wf.get("version")
            if not NAMES.apply_to_workflow(wf):
                continue
            wf["version"] = NAMES.bump_patch(old_version)
            dirty = True
            report.append(f"{wf['id']}: {old_name} → {wf['name']}, "
                          f"{old_version} → {wf['version']}")
            _author_version(wf, overlay, overlay_path, changed, report)
        if dirty:
            changed[pack_path] = pack
        if overlay is not None and overlay_path.name.startswith("ams-w"):
            top = overlay.setdefault("pack", {})
            if top.get("name_code_prefix") is not True:
                top["name_code_prefix"] = True
                changed[overlay_path] = overlay
    return changed, report


def _author_version(wf: dict, overlay: dict | None, overlay_path: Path, changed: dict,
                    report: list) -> None:
    """Write the bumped version (and the prefixed name, if authored) where the author keeps it."""
    frag_path = FRAGMENTS / f"{wf['id']}.json"
    if frag_path.exists():
        frag = changed.get(frag_path) or _load(frag_path)
        fwf = frag["workflow"]
        NAMES.apply_to_workflow(fwf)
        fwf["version"] = wf["version"]
        changed[frag_path] = frag
        return
    entry = ((overlay or {}).get("workflows") or {}).get(wf["id"])
    if entry is None or "version" not in entry:
        report.append(f"  ! {wf['id']}: no authored version (overlay/fragment) — pack only")
        return
    entry["version"] = wf["version"]
    if isinstance(entry.get("name"), str):
        entry["name"] = NAMES.code_prefixed(entry["name"], NAMES.code_of(wf.get("source_ref")))
    changed[overlay_path] = overlay


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    args = ap.parse_args(argv)
    try:
        changed, report = plan()
    except NAMES.NameCodeError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2
    for line in report:
        print(line)
    renamed = sum(1 for line in report if not line.startswith("  !"))
    print(f"{renamed} workflow(s) renamed, {len(changed)} file(s) "
          f"{'would change' if args.dry_run else 'written'}")
    if not args.dry_run:
        for path, data in changed.items():
            _dump(path, data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
