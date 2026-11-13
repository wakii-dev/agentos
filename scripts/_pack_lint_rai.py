"""Signed Responsible AI records of ``scripts/pack_lint.py`` (factory T-14/T-22, OQ-L1).

ONE canonical location: ``docs/governance/rai/<pack_id>.json`` — one record per worker
pack, signed by the Approver (A) for ONE ``pack_version``. The 10 checklist items are the
``items`` object, judged by the ONE validator ``responsible_ai_check.validate_checklist``
(AIMS-RAI-001); the record adds what the bare checklist cannot carry: which pack + version
it covers, who signed and when, the delegation level signed for, and per item the evidence
and — when an item is accepted on a condition, not on evidence — that condition.

A record covers a pack only when every rule below holds; otherwise the lint keeps its
``rai`` finding (fail loud — a stale or partial signature never passes silently):

* ``pack_id`` and ``pack_version`` equal the pack's (a new pack version needs a new
  signature);
* ``signed_by.sub`` and ``signed_at`` (``YYYY-MM-DD``) are set;
* ``effective_level`` (``"L<n>"``) is at least the level the lint computes (a pack that
  gained a higher-level write tool needs a new signature);
* ``validate_checklist(items)`` passes;
* every item has ``evidence[item].status`` ∈ {``pass``, ``conditional``}; a ``conditional``
  item lists ≥ 1 condition (an unevidenced item is a stated condition, never a silent pass).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from services.runtime.ai.responsible_ai_check import REQUIRED_ITEMS, validate_checklist

ROOT = Path(__file__).resolve().parent.parent
#: The canonical store of signed RAI records (OQ-L1, decided 2026-10-25).
RAI_DIR = ROOT / "docs" / "governance" / "rai"

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LEVEL = re.compile(r"^L([0-5])$")
_STATUSES = ("pass", "conditional")


def load_rai_records(directory: Path = RAI_DIR) -> dict[str, dict]:
    """``pack_id`` → record, from every ``*.json`` in ``directory``. An unreadable file or
    two records for one pack raise (a broken governance store must not lint green)."""
    records: dict[str, dict] = {}
    if not Path(directory).is_dir():
        return records
    for path in sorted(Path(directory).glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        pack_id = record.get("pack_id") if isinstance(record, dict) else None
        if not isinstance(pack_id, str) or not pack_id:
            raise ValueError(f"RAI record {path.name}: no pack_id")
        if pack_id in records:
            raise ValueError(f"RAI record {path.name}: second record for {pack_id!r}")
        records[pack_id] = record
    return records


def record_problems(record: dict, pack: dict, level: int) -> list[str]:
    """Why ``record`` does not cover ``pack`` at effective ``level`` (empty = it does)."""
    out: list[str] = []
    pack_id, version = pack.get("pack_id"), pack.get("pack_version")
    if record.get("pack_id") != pack_id:
        out.append(f"RAI record is for {record.get('pack_id')!r}, not {pack_id!r}")
    if record.get("pack_version") != version:
        out.append(f"RAI record signed for pack_version {record.get('pack_version')!r}, "
                   f"pack is {version!r} — A must sign this version")
    signer = record.get("signed_by") if isinstance(record.get("signed_by"), dict) else {}
    if not str(signer.get("sub") or "").strip():
        out.append("RAI record has no signer (signed_by.sub)")
    if not _DATE.match(str(record.get("signed_at") or "")):
        out.append("RAI record has no signing date (signed_at YYYY-MM-DD)")
    signed = _LEVEL.match(str(record.get("effective_level") or ""))
    if signed is None or int(signed.group(1)) < level:
        out.append(f"RAI record signed for {record.get('effective_level')!r}, "
                   f"pack is effective L{level}")
    items = record.get("items") if isinstance(record.get("items"), dict) else {}
    passed, errors = validate_checklist(items)
    out += errors
    evidence = record.get("evidence") if isinstance(record.get("evidence"), dict) else {}
    for item in REQUIRED_ITEMS:
        entry: Any = evidence.get(item)
        status = entry.get("status") if isinstance(entry, dict) else None
        if status not in _STATUSES:
            out.append(f"RAI record item {item}: evidence.status must be pass|conditional")
        elif status == "conditional" and not entry.get("conditions"):
            out.append(f"RAI record item {item}: conditional without a stated condition")
    return out


__all__ = ["RAI_DIR", "load_rai_records", "record_problems"]
