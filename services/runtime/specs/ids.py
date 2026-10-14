"""Canonical agent-id slugging — the SINGLE source of truth for the dual-id
convention.

The system deliberately keeps human/raw ids on graph nodes and proposal cards
(``"An Khoa"``, ``"agent-01"``) for display, while an ``agent_spec``'s
``agent_id`` must match the schema pattern ``^[a-z][a-z0-9_]*$``. The spec
generator MINTS the spec id by slugging the raw id; every place that later binds
a graph node / proposal id to a spec must reproduce the EXACT same slug, or the
binding silently drops the spec (a scheduled workflow that runs but does nothing —
the silent-green this architecture forbids).

Previously each module (spec_generator, dag_validator, spec_workflow, the teams
api) carried its own ``_slug`` copy, and the fallback-less variants diverged on a
digit-leading id (``"01-fetch"`` → ``"01_fetch"`` instead of the generator's
``"agent_01_fetch"``), so such an agent would fail to bind even though its spec
existed. Importing this one helper keeps every join point byte-identical.
"""

from __future__ import annotations

import re

from services.runtime.text_utils import strip_accents_vi


def slug_agent_id(value: str, fallback: str = "agent") -> str:
    """Normalise ``value`` to a schema-valid agent_id (``^[a-z][a-z0-9_]*$``).

    Transliterate Vietnamese accents → ASCII (BUG #1: ``"An Tài Xuất"`` →
    ``"an_tai_xuat"``, not ``"an_t_i_xu_t"`` with letters dropped), then lowercase,
    non-``[a-z0-9_]`` → ``_``, collapse repeats, trim. If the result is empty or
    does not start with a letter, prefix ``fallback`` so the id is always
    schema-valid (``"01-fetch"`` → ``"agent_01_fetch"``). Idempotent: an
    already-slugged id (``"agent_01"``) is returned unchanged.
    """
    s = re.sub(r"[^a-z0-9_]", "_", strip_accents_vi(value).lower()).strip("_")
    s = re.sub(r"_+", "_", s)
    if not s or not s[0].isalpha():
        s = f"{fallback}_{s}" if s else fallback
    return s


__all__ = ["slug_agent_id"]
