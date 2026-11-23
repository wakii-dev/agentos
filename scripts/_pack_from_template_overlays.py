"""The authoring overlays of a ``--finish`` run (``packs/authoring/*.json``, ``_*`` skipped).

Split out of ``_pack_from_template_finish`` (size budget, #2367); ``finish`` re-exports it.
"""
from __future__ import annotations

import json
from pathlib import Path


def load_overlays(directory: Path) -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(directory.glob("[!_]*.json"))}


__all__ = ["load_overlays"]
