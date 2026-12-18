"""``dualInsuranceFlag`` of aegis ``lc-inside-hr.getResignedEmployees`` (spec
hr-12-bhxh-decrease-resigned R-25 / T-24)."""
from __future__ import annotations

import copy

import jsonschema
import pytest

from services.runtime.tools.mcp_arg_validate import prune_undeclared
from tools import mcp_mock


@pytest.mark.parametrize("flag", [True, False, None, "absent"])
def test_lc_inside_hr_resigned_keeps_the_dual_insurance_flag(flag):
    """R-25: the hub keeps ``dualInsuranceFlag`` (undeclared, it was dropped) and still
    accepts an answer without it."""
    tool = next(t for t in mcp_mock.load_fixture("lc-inside-hr")["tools"]
                if t["name"] == "getResignedEmployees")
    answer = copy.deepcopy(tool["fixtures"]["default"])
    if flag == "absent":
        del answer["data"][0]["dualInsuranceFlag"]
    else:
        answer["data"][0]["dualInsuranceFlag"] = flag
    pruned, dropped = prune_undeclared(answer, tool["output_schema"])
    assert (pruned, dropped) == (answer, [])
    jsonschema.validate(pruned, tool["output_schema"])
