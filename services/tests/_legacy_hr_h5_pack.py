"""The ``hr-h5-labor-contract-review`` pack as shipped at 1.0.0 — a TEST fixture (synthetic data).

1.1.0 (spec hr-07a-econtract-import-prep, R-12) turned ``wf_hr_07`` off, deployed
``wf_hr_07a`` instead and narrowed the pack to ``long_chau``. The token-strategy tests used
the shipped pack only as a convenient vehicle (an HR pack whose ``inside`` usages declare
``skill_owner_secret``, installed into ``fptshop`` next to the leave pack); they test the
USAGE strategy, not labor contracts. They read this frozen copy so the shipped data can
change without rewriting what those tests prove. Tests about the shipped pack itself keep
``load_pack("hr-h5-labor-contract-review")``.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

LEGACY_HR_H5_PACK_PATH = (Path(__file__).parent / "fixtures" / "packs"
                          / "hr-h5-labor-contract-review-1.0.0.json")
_DOC = json.loads(LEGACY_HR_H5_PACK_PATH.read_text(encoding="utf-8"))


def legacy_hr_h5_pack() -> dict:
    """A fresh deep copy of the frozen 1.0.0 pack document."""
    return copy.deepcopy(_DOC)
