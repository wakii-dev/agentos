"""The ONE finish of the checked-in drafts + overlays, as ``pack_from_template --finish`` does
it (factory S3i-gen): every overlay finished, then the cross-pack rules — the dispatcher's
derived targets (``derive_dispatch``) and the widened hand-off contracts
(``widen_contracts``) — then the marker check. A worker test compares its shipped pack with
this, so a per-pack finish can never disagree with the cross-pack one."""
from __future__ import annotations

import functools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


@functools.lru_cache(maxsize=1)
def _finished() -> dict[str, str]:
    from _pack_from_template_build import _level, dump, load_library
    from _pack_from_template_finish import (
        check_markers, derive_dispatch, finish, load_overlays, widen_contracts,
    )
    from _pack_from_template_source import CATALOG

    library = load_library(PACKS)
    done = {stem: finish(json.loads((PACKS / "drafts" / f"{stem}.json").read_text("utf-8")),
                         overlay, library, lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]),
                         stem)
            for stem, overlay in sorted(load_overlays(PACKS / "authoring").items())}
    derive_dispatch(done)
    widen_contracts(done)
    check_markers(done)
    return {stem: dump(pack) for stem, pack in done.items()}


#: Suffix of the approval ``--finish`` inserts before a personal-data notice (TD-2035).
NOTICE_GATE_SUFFIX = "_notice_approval"


def without_notice_gates(steps: list[dict]) -> list[dict]:
    """``steps`` minus the generated personal-data notice approvals, each write re-pointed
    at the approval's own parents — i.e. the draft's structure (for draft-shape tests)."""
    gates = {s["id"]: s for s in steps if s["id"].endswith(NOTICE_GATE_SUFFIX)}
    out = []
    for s in steps:
        if s["id"] in gates:
            continue
        deps = s.get("depends_on")
        if deps and any(d in gates for d in deps):
            s = {**s, "depends_on": [p for d in deps
                                     for p in (gates[d].get("depends_on") or [] if d in gates
                                               else [d])]}
        out.append(s)
    return out


def omitted_steps(stem: str) -> dict[str, set[str]]:
    """``{workflow id: step ids}`` the overlay of ``stem`` drops (``"omit": true``) — the
    draft steps a finished pack deliberately no longer carries."""
    overlay = json.loads((PACKS / "authoring" / f"{stem}.json").read_text("utf-8"))
    return {wf: {sid for sid, v in (body.get("steps") or {}).items() if v.get("omit")}
            for wf, body in (overlay.get("workflows") or {}).items()}


def finished_text(stem: str) -> str:
    """The finished pack ``stem`` as ``--finish`` writes it (checked-in drafts + overlays)."""
    return _finished()[stem]


__all__ = ["NOTICE_GATE_SUFFIX", "finished_text", "omitted_steps", "without_notice_gates"]


def block_step_ids(name: str) -> list[str]:
    """The step ids of an authoring block ``packs/authoring/blocks/<name>.json`` (#2275)."""
    path = PACKS / "authoring" / "blocks" / f"{name}.json"
    return [s["id"] for s in json.loads(path.read_text(encoding="utf-8"))["steps"]]


def without_block_steps(steps: list[dict]) -> list[dict]:
    """``steps`` minus an ``include_blocks`` block (``ib_*``, not generated) and the host's
    edge to its exit step (#2275, spec ams-w1-intake-skills T-4)."""
    return [{**s, "depends_on": [d for d in s.get("depends_on") or [] if d[:3] != "ib_"]}
            if "depends_on" in s else s for s in steps if str(s.get("id"))[:3] != "ib_"]
