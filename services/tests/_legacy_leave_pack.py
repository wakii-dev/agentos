"""The ``hr-leave-request`` pack as shipped at 1.2.0 — a TEST fixture (synthetic data).

1.3.0 (spec leave-request-aegis) moved the shipped pack onto the aegis Inside tools.
Many loader / library / lint tests used the shipped pack only as a convenient, rich
template (three servers, a balance guard, an approval, a degrade declaration); they test
the LOADER, not leave requests. They read this frozen copy so the shipped data can change
without rewriting what those tests prove. Tests about the shipped pack itself keep
``load_pack("hr-leave-request")``.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

LEGACY_LEAVE_PACK_PATH = Path(__file__).parent / "fixtures" / "packs" / "hr-leave-request-1.2.0.json"
_DOC = json.loads(LEGACY_LEAVE_PACK_PATH.read_text(encoding="utf-8"))


def legacy_leave_pack() -> dict:
    """A fresh deep copy of the frozen 1.2.0 pack document."""
    return copy.deepcopy(_DOC)
