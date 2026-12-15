"""Write the contract files whose OWNER is Python code, not a hand-edited document.

Some published schemas are a dump of a runtime module (the module is what the
server validates against; the file is what every non-Python client reads). A dump
run by hand goes stale the first time the owner changes without it — that is how
``chat-card.schema.json`` lost the run-form ``file`` type and ``value_hints``
(#1608). ``gen.sh`` runs this FIRST, so ``make contracts-check`` fails on any
owner change that was not re-published.

Each owner is loaded by FILE PATH with the stdlib only (no ``services`` import
closure — this runs in the contracts toolchain venv). An owner that grows a
non-stdlib import fails here loudly instead of being skipped.

Usage: python scripts/contracts/dump-owned.py [--list]   (gen.sh writes; check.sh lists)
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: (owner module file, callable returning the document, published contract file)
OWNED: tuple[tuple[str, str, str], ...] = (
    ("services/runtime/ai/chat_card_schema.py", "chat_card_schema",
     "contracts/schemas/chat-card.schema.json"),
    ("services/runtime/work_intake/story_schema.py", "story_schema",
     "contracts/schemas/work-intake-story.schema.json"),
)


def _load(rel: str):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(f"_owned_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"[contracts/dump-owned] ERROR — cannot load {rel}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def render(doc: dict) -> str:
    """The one serialisation every owned file uses (stable, reviewable diffs)."""
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str]) -> int:
    if argv == ["--list"]:  # check.sh: which published files are dumps (drift-checked)
        print(" ".join(target for _, _, target in OWNED))
        return 0
    if argv:
        raise SystemExit(f"[contracts/dump-owned] usage: dump-owned.py [--list] (got {argv})")
    for owner, func, target in OWNED:
        doc = getattr(_load(owner), func)()
        (ROOT / target).write_text(render(doc), encoding="utf-8")
        print(f"[contracts/dump-owned] {owner}::{func} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
