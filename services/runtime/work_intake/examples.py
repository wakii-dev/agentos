"""The seed example stories of the form (spec work-intake AD-17), the ONE reader.

:data:`SEED_PATH` (``seed_examples.json``) is the ONE copy of the 10 examples of the approved
prototype (``docs/prototypes/work-intake.html``, ``EX``), generated together with its
test-only sidecar by ``services/tests/fixtures/work_intake/gen_prototype_examples.js``.
Never edit it by hand. ``GET /work-intake/examples`` serves it verbatim (the Portal shows
the text as is, no translation), filtered by workplace mode and kept in seed order.

The seed is loaded once and validated before the first item is served: exact keys, a
``version`` bound to the prototype sha, indices ``0..n-1`` in order, a known mode, and a
story that passes ``story.validate_story``. A bad seed fails LOUD, never with a half list.
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import WORKPLACE_MODES, WorkIntakeValidationError
from . import story as _story

SEED_PATH = Path(__file__).with_name("seed_examples.json")

_DOC_KEYS = frozenset({"version", "source", "sha256", "generator", "note", "examples"})
_ITEM_KEYS = frozenset({"index", "mode", "dept", "out", "title", "story", "files"})
_FILE_KEYS = frozenset({"file_name", "role", "step_key"})


def _check(doc: Any) -> dict[str, Any]:
    if not isinstance(doc, dict) or set(doc) != _DOC_KEYS:
        raise ValueError(f"{SEED_PATH.name}: top-level keys must be {sorted(_DOC_KEYS)}")
    if doc["version"] != f"prototype-{doc['sha256'][:12]}":
        raise ValueError(f"{SEED_PATH.name}: version {doc['version']!r} is not bound to sha256")
    for i, item in enumerate(doc["examples"]):
        where = f"{SEED_PATH.name}: examples[{i}]"
        if not isinstance(item, dict) or set(item) != _ITEM_KEYS:
            raise ValueError(f"{where}: keys must be {sorted(_ITEM_KEYS)}")
        if item["index"] != i or item["mode"] not in WORKPLACE_MODES:
            raise ValueError(f"{where}: index must be {i} and mode one of {WORKPLACE_MODES}")
        if not all(isinstance(item[k], str) and item[k] for k in ("dept", "title")):
            raise ValueError(f"{where}: dept and title must be non-empty text")
        if any(not isinstance(f, dict) or set(f) != _FILE_KEYS for f in item["files"]):
            raise ValueError(f"{where}: every file must have keys {sorted(_FILE_KEYS)}")
        _story.validate_story(item["story"])
    return doc


@lru_cache(maxsize=1)
def load() -> dict[str, Any]:
    """The validated seed document (cached; callers get copies through :func:`list_examples`)."""
    return _check(json.loads(SEED_PATH.read_text(encoding="utf-8")))


def list_examples(mode: str) -> dict[str, Any]:
    """Contract ``WorkIntakeExamples``: the seed items of ``mode``, in seed order."""
    if mode not in WORKPLACE_MODES:
        raise WorkIntakeValidationError(
            f"mode không hợp lệ: {mode!r} (cho phép: {WORKPLACE_MODES})")
    doc = load()
    return {"version": doc["version"], "mode": mode,
            "items": [copy.deepcopy(e) for e in doc["examples"] if e["mode"] == mode]}


__all__ = ["SEED_PATH", "list_examples", "load"]
