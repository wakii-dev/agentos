"""``for_each.batch`` — one call per GROUP of items instead of one per item (spec
``cowork-folder-transfer`` R-8).

A read tool takes a list but caps it (500 codes a call). ``batch: 500`` cuts the ``over`` list
into groups of at most that many, in order; ``${item}`` is then the group (a list), and
``gather`` merges what the calls return into one list, exactly as it does for single items::

    {"over": "${s_read.files.*.code}", "batch": 500, "gather": {"people": "output.people"}}

1,100 codes ⇒ 3 calls. ``max_items`` bounds the number of CALLS. Absent ⇒ one item a run, as
before. Pure and stdlib-only: imported inside the Temporal sandbox.
"""
from __future__ import annotations

from typing import Any

#: A group is one tool argument: past this the argument, not the loop, is the problem.
MAX_BATCH = 1000


def batch_problems(cfg: dict, where: str) -> list[str]:
    """Shape problems of ``batch``. ``actor_from`` reads a field of ONE item, so the two
    cannot be used together (a group has no single acting person)."""
    if "batch" not in cfg:
        return []
    size = cfg["batch"]
    out = []
    if type(size) is not int or not 1 <= size <= MAX_BATCH:
        out.append(f"{where}.batch must be an integer 1–{MAX_BATCH}")
    if cfg.get("actor_from"):
        out.append(f"{where}.batch cannot be combined with actor_from")
    return out


def in_batches(items: list, cfg: dict) -> list[Any]:
    """``items`` as the loop runs them: themselves, or groups of ``cfg['batch']``."""
    size = cfg.get("batch")
    return [items[i:i + size] for i in range(0, len(items), size)] if size else items
