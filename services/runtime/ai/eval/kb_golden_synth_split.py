"""Which case file a pack run reads — the SPLIT (T-1 / R-22 held-out lane).

A pack directory holds one world (``scopes.yaml`` + ``documents.yaml``) and one
or more **case files**: ``cases.yaml`` is the development split, ``heldout.yaml``
is a split written by an independent author who never saw the first one. Sharing
the world is the point: a held-out set that brought its own corpus would measure
a different system instead of generalisation (rules.md §7.3).

Lives in its own module for two reasons:

* ``--split`` is **user input that becomes a path**, so it is validated here once
  (``[a-z0-9_-]`` only) instead of at each caller. Without that,
  ``--split ../../../etc/passwd`` would read outside the pack directory
  (rules.md §6.5 "user input → file path").
* :mod:`.kb_golden_synth_pack` and :mod:`.kb_golden_synth` both need it, and both
  sit at the 500-LOC guardrail (rules.md §6.2).
"""
from __future__ import annotations

import re

#: The split every pack has, and the file it lives in.
DEFAULT_SPLIT = "cases"
_SPLIT_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")

SPLIT_CLI_HELP = (
    f"case file to run, without the .yaml (default: {DEFAULT_SPLIT}; "
    "'heldout' runs the independently-written held-out split against the same corpus)"
)


def cases_filename(split: str = "") -> str:
    """``"heldout"`` → ``"heldout.yaml"``; empty → ``"cases.yaml"``.

    Raises ``ValueError`` on anything that is not a bare lowercase split name, so
    a typo (or a traversal attempt) fails loud here rather than resolving to some
    other file.
    """
    name = (split or DEFAULT_SPLIT).strip()
    name = name[:-5] if name.endswith(".yaml") else name
    if not _SPLIT_RE.fullmatch(name):
        raise ValueError(
            f"invalid pack split {split!r}: expected a bare name like 'cases' or "
            "'heldout' (lowercase letters, digits, '_' or '-')")
    return f"{name}.yaml"


__all__ = ["DEFAULT_SPLIT", "SPLIT_CLI_HELP", "cases_filename"]
