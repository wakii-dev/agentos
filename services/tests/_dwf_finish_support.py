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


def finished_text(stem: str) -> str:
    """The finished pack ``stem`` as ``--finish`` writes it (checked-in drafts + overlays)."""
    return _finished()[stem]


__all__ = ["finished_text"]
