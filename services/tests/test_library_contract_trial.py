"""Every shipped library skill passes the contract trial pack sync runs at load time (#1982).

After #1978 the library pack was REFUSED on CI: ``mcp_jira_jira_get_user_access@1.0.2``
declared ``last_login`` and the mock's ``output_schema`` had it, but the mock's ANSWERS
(``fixtures`` / ``fixture_overrides``) did not — ``skills.contract_trial`` checks that every
declared output is in the answer. Every offline test was green because none ran the trial.
This one runs exactly ``contract_trial.trial`` on ``tools.mcp_mock`` for every library entry
(the same call ``pack_sync`` makes) — no database needed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
if str(ROOT) not in sys.path:  # ``tools.mcp_mock`` lives at the repo root
    sys.path.insert(0, str(ROOT))


def _entries() -> list[tuple[str, dict]]:
    out = []
    for f in sorted(PACKS.glob("library-*.json")):
        for sk in json.loads(f.read_text(encoding="utf-8")).get("skills", []):
            out.append((f"{f.stem}:{sk['skill_id']}@{sk['version']}", sk))
    return out


@pytest.mark.parametrize("entry", [e for _, e in _entries()], ids=[i for i, _ in _entries()])
def test_library_entry_passes_the_load_time_contract_trial(entry):
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial

    trial(mock, entry)  # raises ContractTrialError exactly as pack sync would


def test_jira_user_access_mock_answers_last_login_both_ways():
    """R-28: the mock offers a signed-in user and one never signed in (``last_login`` "")."""
    data = json.loads((ROOT / "tools/mcp_mock/fixtures/jira.json").read_text(encoding="utf-8"))
    tool = next(t for t in data["tools"] if t["name"] == "jira_get_user_access")
    assert tool["fixtures"]["default"]["last_login"]
    assert tool["fixture_overrides"]["90008"]["last_login"] == ""
