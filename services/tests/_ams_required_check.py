"""Execute the shipped required-check pipeline in offline tests."""
import asyncio
import json
from pathlib import Path

import pandas as pd

from services.runtime.skills.contract_trial import bind_usage
from services.runtime.specs.interpreter import Interpreter

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"


def required_check(rows):
    lib = json.loads((PACKS / "library-ams-intake.json").read_text())
    entry = next(e for e in lib["skills"] if e["skill_id"] == "ams_ticket_required_check")
    result = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(entry, {}), {"rows": pd.DataFrame(rows)}))
    return result.outputs["rows_derived"].to_dict("records")
