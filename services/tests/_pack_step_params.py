"""Test helper: a pack step's EFFECTIVE ``params`` — what the runtime actually executes.

A step that binds a library definition with no inline ``params`` (``skill_ref`` only —
e.g. W1-01 ``s02_detect`` / ``s07a_project_key`` / ``s07d_fields`` / ``s05a_ask_text``
since #2275) carries its op params in the LIBRARY spec, not in the pack. Tests that read
``step["params"]`` (to run ``derive_column`` on it, read its derivations / fields) go
through this door instead of pinning where the value is authored: the definition is
looked up in the library on disk (pack_lint's ``library_index``) and filled through the
library's own ``apply_params`` — the same path ``_golden_fake_engine`` compiles with
(``resolve_usages``). A step with inline ``params`` is returned unchanged. No DB.
"""
from __future__ import annotations

import copy
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _library() -> dict[tuple[str, str], dict]:
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from _pack_lint_context import default_library_paths, library_index

    return library_index(default_library_paths())


def effective_step(step: dict) -> dict:
    """``step`` with ``params`` = the op params of its bound library definition after
    ``apply_params``. Fail loud: an unknown ``skill_ref`` or a definition whose spec has
    not exactly one parametrised op (no single "the step's params") raises."""
    if not isinstance(step, dict) or "skill_ref" not in step or "params" in step:
        return step
    from services.runtime.workforce_seed.skill_library import apply_params

    ref = step["skill_ref"] or {}
    key = (str(ref.get("skill_id")), str(ref.get("version")))
    entry = _library().get(key)
    if entry is None:
        raise KeyError(f"step {step.get('id')!r}: {key[0]}@{key[1]} is in no library pack")
    spec = apply_params(entry.get("spec") or {}, None, f"step {step.get('id')!r}")
    ops = [op for op in spec.get("operations") or []
           if isinstance(op, dict) and isinstance(op.get("params"), dict)]
    if len(ops) != 1:
        raise ValueError(f"step {step.get('id')!r}: {key[0]}@{key[1]} has {len(ops)} "
                         "parametrised operations — no single effective params")
    return {**step, "params": copy.deepcopy(ops[0]["params"])}


def effective_steps(steps: list[dict]) -> list[dict]:
    """Every step of a workflow through :func:`effective_step` (order kept)."""
    return [effective_step(s) for s in steps]


def resolved_spec(step: dict) -> dict:
    """The bound library definition's spec after ``apply_params`` (the step's inline
    ``params``, if any) — what the runtime executes for a ``skill_ref`` step."""
    from services.runtime.workforce_seed.skill_library import apply_params

    ref = step["skill_ref"]
    entry = _library()[(str(ref.get("skill_id")), str(ref.get("version")))]
    return apply_params(entry.get("spec") or {}, step.get("params"),
                        f"step {step.get('id')!r}")
