#!/usr/bin/env python3
"""Generate the worker-pack v2 DRAFTS (one per digital worker) from the use-case templates.

    .venv/bin/python scripts/pack_from_template.py \
        --template <team>=<workbook.xlsx> [--template <team>=<workbook.xlsx> …]   # write
    .venv/bin/python scripts/pack_from_template.py --template … --finish    # + finished packs
    .venv/bin/python scripts/pack_from_template.py --template … --check     # exit 1 on drift

``<team>`` is a ``templates[].team`` of ``scripts/_pack_from_template_config.json`` —
the DATA that says which sheet/column holds tenants and triggers and the English slug
of each worker (rules §3.2: nothing template-specific in this code). Every configured
team must be given.

Factory spec T-2 / R-21. The xlsx stay read-only and local (gitignored); this script
writes only what a pack needs. One template row = one step, or consecutive steps when it
needs several capabilities (one MCP op per skill); each is mapped to an EXISTING library
definition first (``packs/library-*.json``), a ``notify`` row becomes the platform
``notify_send`` step, the rest is reported as "cần skill mới". No LLM, no DB,
deterministic (re-run ⇒ byte-identical files).

Output: ``services/runtime/workforce_seed/packs/drafts/<team>-<code>-<slug>.json`` (NOT
seeded: the loader discovers ``packs/*.json`` only) + the mapping report
``docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md``.

``--finish`` (factory S1d) also writes every FINISHED pack ``packs/<stem>.json`` = its
draft + the authoring overlay ``packs/authoring/<stem>.json`` (authored values only,
``_pack_from_template_finish``) — a finished pack is never hand-edited. ``--check``
compares drafts, the report AND the finished packs.

Exit codes: 0 ok · 1 ``--check`` found drift · 2 template/library/overlay cannot be mapped.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

from _pack_from_template_build import (  # noqa: E402
    BuildError, _level, build_all, dump, load_library,
)
from _pack_from_template_finish import (  # noqa: E402
    FinishError, check_markers, derive_dispatch, finish, load_overlays, widen_contracts,
)
from _pack_from_template_report import render  # noqa: E402
from _pack_from_template_source import (  # noqa: E402
    CONFIG, TemplateError, load_config, read_templates,
)

PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"
DRAFT_DIR = PACK_DIR / "drafts"
AUTHORING_DIR = PACK_DIR / "authoring"
REPORT = ROOT / "docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md"


def generate(templates: dict[str, Path], library_dir: Path = PACK_DIR,
             config: Path = CONFIG, finish_packs: bool = False,
             authoring_dir: Path = AUTHORING_DIR) -> dict[Path, str]:
    """``{output path: content}`` — everything the script would write (``finish_packs``:
    the finished packs too)."""
    cfg = load_config(config)
    data = read_templates(templates, cfg)
    library = load_library(library_dir)
    packs, records = build_all(data, library, cfg)
    files = {DRAFT_DIR / f"{stem}.json": dump(pack) for stem, pack in sorted(packs.items())}
    files[REPORT] = render(packs, records, library,
                           {team: path.name for team, path in templates.items()})
    if finish_packs:
        files.update(finished(packs, library, authoring_dir))
    return files


def finished(packs: dict, library: list, authoring_dir: Path = AUTHORING_DIR) -> dict:
    """``{packs/<stem>.json: content}`` for every overlay (module doc)."""
    from _pack_from_template_source import CATALOG

    overlays = load_overlays(authoring_dir)
    unknown = sorted(set(overlays) - set(packs))
    if unknown:
        raise FinishError(f"overlay(s) {unknown} have no generated draft")
    done = {stem: finish(packs[stem], overlays[stem], library,
                         lambda srv, tool: _level(CATALOG.TOOL_LEVEL[(srv, tool)]), stem)
            for stem in sorted(overlays)}
    derive_dispatch(done)
    widen_contracts(done)
    check_markers(done)
    return {PACK_DIR / f"{stem}.json": dump(pack) for stem, pack in done.items()}


def _templates(items: list[str]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for item in items:
        team, sep, path = item.partition("=")
        if not sep or not team or not path or team in out:
            raise TemplateError(f"--template {item!r}: expected a unique <team>=<path>")
        out[team] = Path(path)
    return out


def _drift(files: dict[Path, str]) -> list[str]:
    out = [str(p.relative_to(ROOT)) for p, text in files.items()
           if not p.is_file() or p.read_text(encoding="utf-8") != text]
    stale = sorted(set(DRAFT_DIR.glob("[!_]*.json")) - set(files))
    return out + [f"{p.relative_to(ROOT)} (stale)" for p in stale]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--template", action="append", required=True, metavar="TEAM=XLSX")
    ap.add_argument("--library-dir", type=Path, default=PACK_DIR,
                    help="directory holding library-*.json (default: the seed packs dir)")
    ap.add_argument("--finish", action="store_true",
                    help="also write the finished packs (draft + packs/authoring overlay)")
    ap.add_argument("--check", action="store_true",
                    help="compare drafts, report and finished packs; write nothing")
    a = ap.parse_args(argv)
    try:
        files = generate(_templates(a.template), a.library_dir,
                         finish_packs=a.finish or a.check)
    except (TemplateError, BuildError, FinishError) as exc:
        print(f"[pack_from_template] {exc}", file=sys.stderr)
        return 2
    if a.check:
        drift = _drift(files)
        for d in drift:
            print(f"[pack_from_template] drift: {d}", file=sys.stderr)
        return 1 if drift else 0
    DRAFT_DIR.mkdir(parents=True, exist_ok=True)
    for stale in sorted(set(DRAFT_DIR.glob("[!_]*.json")) - set(files)):
        stale.unlink()
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")
    n = sum(1 for p in files if p.parent == DRAFT_DIR)
    m = sum(1 for p in files if p.parent == PACK_DIR)
    print(f"[pack_from_template] wrote {n} drafts + {REPORT.relative_to(ROOT)}"
          + (f" + {m} finished packs" if m else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
