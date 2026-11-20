"""Pack files: resolve, read and validate a worker / library pack document (offline).

Split out of ``loader`` (size budget); ``loader`` re-exports every public name, so callers
keep importing from ``loader``. The document checks call back into ``loader`` lazily for
the per-workflow validation (one validation path).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import pack_checks, pack_tables, pack_v2
from .pack_deploy import check_deploy_refs
from .pack_portals import PORTALS_KEY, check_portals
from .skill_library import LibraryError

class PackValidationError(Exception):
    """A pack that must not be installed (malformed, or would break an invariant)."""


def pack_path(name: str) -> Path:
    """Resolve a pack name or path to a file, refusing directory traversal.

    Accepts either a bare pack id (``hr-leave-request``) or an explicit path. A
    bare id is resolved inside ``packs/`` via ``Path.name``, so ``../../secrets``
    can never become a read.
    """
    candidate = Path(name)
    if candidate.suffix == ".json" and candidate.exists():
        return candidate
    pack_dir = _loader().PACK_DIR  # loader owns PACK_DIR (tests repoint it)
    resolved = pack_dir / Path(f"{Path(name).stem}.json").name
    if not resolved.is_file():
        raise PackValidationError(f"no pack {name!r} in {pack_dir}")
    return resolved


def load_pack(name: str) -> dict[str, Any]:
    """Read + structurally validate a pack. Raises :class:`PackValidationError`."""
    path = pack_path(name)
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PackValidationError(f"pack {path} is not valid JSON: {exc}") from exc
    if not isinstance(pack, dict):
        raise PackValidationError(f"pack {path} must be a JSON object")
    _validate_document(pack, str(path))
    return pack


def _validate_document(pack: dict, source: str) -> None:
    """Every offline check of a pack, worker or library (one entry point)."""
    missing = [k for k in pack_v2.required_keys(pack) if k not in pack]
    if missing:
        raise PackValidationError(f"pack {source} is missing {missing}")
    try:
        if pack_v2.pack_kind(pack) == pack_v2.KIND_LIBRARY:
            from .skill_library import validate_library_entries

            validate_library_entries(pack)
            return
        workflows = pack_v2.pack_workflows(pack)
        pack_v2.check_intent_labels(pack, [str(w["id"]) for w in workflows])
        pack_v2.check_tenant_scoping(pack, workflows)  # R-14 trigger tenancy
        check_deploy_refs(pack)  # ${deploy.<name>} names a known parameter (#1852)
    except (pack_v2.PackShapeError, LibraryError) as exc:
        raise PackValidationError(f"pack {source}: {exc}") from exc
    _validate_worker_name(pack, source)
    try:  # S2c: a shared tool's tenant-scope input is bound per tenant
        pack_checks.check_tenant_scoped_triggers(pack, workflows, _loader()._tool_index(pack))
        check_portals(pack.get(PORTALS_KEY), "portals")  # hr-07b R-21: offline, fail loud
    except ValueError as exc:
        raise PackValidationError(f"pack {source}: {exc}") from exc
    pack_tables.assert_tables(pack, f"pack {source}", PackValidationError)  # S1c-data
    for workflow in workflows:
        _loader()._validate_workflow(pack, workflow)


def _validate_worker_name(pack: dict, source: str) -> None:
    """The pack's worker must pass the SAME naming rule the registry enforces on load.

    Otherwise the seed writes a row that ``workers.registry`` then SKIPS with only a
    WARNING — the worker exists in the DB (and in pickers) but never in the runtime
    registry. Observed: ``wk_device_sample_v1`` "Trợ lý lấy dữ liệu trên máy". Reuses
    ``registry._validate_display_name`` so the two can never disagree. ``source`` names
    the pack in the error (a file path, or that it arrived as a dict).
    """
    from services.runtime.workers.persona_name import validate_persona_name as _validate_display_name

    name = str((pack.get("worker") or {}).get("display_name") or "")
    try:
        _validate_display_name(name)
    except ValueError as exc:
        raise PackValidationError(f"pack {source}: worker {exc}") from exc


def _loader():
    from . import loader

    return loader


def available_packs() -> tuple[str, ...]:
    """Pack ids shipped in ``packs/`` (sorted, stable)."""
    return tuple(sorted(p.stem for p in _loader().PACK_DIR.glob("*.json")))
