"""Lane-found (T-11, ``teach_recorded``): the T-0 rule tables must be saveable as skills.

Each rule of ``fixtures/teach_recorded/**/rules.md`` is what the person confirms in the
teach chat (R-9); it reaches the draft through the spec form (``PATCH …/skills/{id}/spec``),
which validates with ``validate_skill_spec``. The generator used runtime-only aliases
(``strip``) that the operation schema does not accept, so the lane could not save the rules
it is graded on. One vocabulary: every rule op must pass the same validator the form uses.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.specs.validator import validate_skill_spec

FIXTURES = Path(__file__).parent / "fixtures" / "teach_recorded"
_RULE = re.compile(r"### ([A-Z]\d) · `(\w+)`\s+```json\s+(.*?)```", re.S)


def _rules(path: Path) -> list[tuple[str, str, dict]]:
    return [(m.group(1), m.group(2), json.loads(m.group(3)))
            for m in _RULE.finditer(path.read_text(encoding="utf-8"))]


@pytest.mark.parametrize("table", [FIXTURES / "rules.md",
                                   FIXTURES / "generic_warehouse" / "rules.md"],
                         ids=["einvoice", "warehouse"])
def test_every_rule_op_passes_the_spec_validator(table):
    rules = _rules(table)
    assert len(rules) >= 6
    for rule_id, kind, params in rules:
        if kind == "merge":
            continue  # the map's merge is composer structure, not a taught rule
        if kind == "reconcile":
            params = {**params, "left_ref": "a_out", "right_ref": "b_out"}
        spec = {"skill_id": "rule_check", "name": "Kiểm quy tắc",
                "skill_type": "reconcile" if kind == "reconcile" else "transform",
                "version": 1, "mission": rule_id,
                "inputs": [{"name": "a_out", "type": "table", "source": "skill"},
                           {"name": "b_out", "type": "table", "source": "skill"}],
                "outputs": [{"name": "rule_check_out", "type": "table"}],
                "operations": [{"id": "op_1", "kind": kind, "params": params,
                                **({} if kind == "reconcile" else {"input_ref": "a_out"})}],
                "acceptance_criteria": []}
        result = validate_skill_spec(spec)
        assert result.ok, (rule_id, [str(e) for e in getattr(result, "errors", [])][:3])
