"""Every library pack entry trials green offline (GitLab #1789).

pack_sync fails a WHOLE pack when one entry's contract trial fails (CI hit this with
comment_staleness@1.0.1, which had no contract case and fell back to rule_trial). This runs
the same ``contract_trial.trial`` pack_sync uses over every entry, with the MCP mock.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import tools.mcp_mock as mock
from services.runtime.skills.contract_trial import trial

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
_ENTRIES = [
    pytest.param(entry, id=f"{path.stem}:{entry['skill_id']}@{entry['version']}")
    for path in sorted(PACKS.glob("library-*.json"))
    for entry in json.loads(path.read_text(encoding="utf-8")).get("skills") or []
]


@pytest.mark.parametrize("entry", _ENTRIES)
def test_library_entry_trials_green(entry: dict) -> None:
    assert trial(mock, entry)
