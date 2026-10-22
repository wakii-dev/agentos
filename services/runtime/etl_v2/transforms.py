"""Named per-column transforms the plan may reference (``EntitySpec.transforms``).

ONE registry, applied by ``translate.translate_row`` — the single place the writer, the
reconciliation, verify and succession translate through, so a transformed value can
never differ between them.

* the v2-workflow transforms (TD-1206) live in :mod:`workflow_scope`;
* ``v3_persona_display_name`` (this module): a v2 worker's display name must satisfy
  v3's persona naming rule — the REGISTRY's own check,
  ``workers.registry._validate_display_name`` ("An " + 1..3 capitalised words, banned
  names refused). The registry SKIPS a row that fails it, so a carried v2 name such as
  "Report Frt" made 11 migrated workers invisible at boot (v3 CI 2026-10-22).
"""
from __future__ import annotations

import re

from services.runtime.etl_v2.workflow_scope import TRANSFORMS as _WORKFLOW_TRANSFORMS

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _capitalised(word: str) -> str:
    return word[:1].upper() + word[1:]


def persona_display_name(value, row):
    """v2 display name → a v3 persona name, deterministically and losslessly.

    A name the registry already accepts is kept as is. Otherwise: ``"An "`` + the words
    of the v2 name (letters/digits only; the worker id's words when the name has none),
    each capitalised, where every word after the second is joined CamelCase into the
    third — the rule allows at most three words after "An", and joining (not dropping)
    keeps two different v2 names different. The result goes through the registry check
    again and fails loud if it still does not pass (never a silently skipped row).
    """
    from services.runtime.workers.registry import _validate_display_name

    name = str(value or "").strip()
    try:
        return _validate_display_name(name)
    except ValueError:
        pass
    words = [_capitalised(w) for w in _WORD.findall(name)]
    if words and words[0].lower() == "an":  # the persona prefix, in any case
        words = words[1:]
    if not words:
        words = [_capitalised(w) for w in _WORD.findall(str(row.get("agent_id") or ""))]
    if len(words) > 3:
        words = words[:2] + ["".join(words[2:])]
    candidate = "An " + " ".join(words)
    try:
        return _validate_display_name(candidate)
    except ValueError as exc:
        from services.runtime.etl_v2.translate import TranslateError

        raise TranslateError(
            f"display name of v2 worker {row.get('agent_id')!r} cannot be made a v3 persona "
            f"name ({exc}); fix it in v2 or in the naming rule — the ETL will not carry a "
            "name the registry skips") from exc


TRANSFORMS = {**_WORKFLOW_TRANSFORMS, "v3_persona_display_name": persona_display_name}

__all__ = ["TRANSFORMS", "persona_display_name"]
