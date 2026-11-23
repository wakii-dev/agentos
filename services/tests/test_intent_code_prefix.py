"""#2367 T-2 — the use-case code at the head of a name (spec ams-workflow-name-prefix R-7, D-5).

(a) ``near_duplicate`` ignores the code (it is no word of the work), while a turn that SAYS the
code still names that workflow; (b) ``CODE_RE`` reads ``WF-W1-01`` like ``INC-15.1``.
Pure: reads the shipped pack names, no database.
"""
from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import pytest

from services.runtime.intent.examples import CODE_RE, workflow_example_texts
from services.runtime.intent.grounding import named_workflow, near_duplicate, strip_code

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"


def _ams_names() -> dict[str, str]:
    out = {}
    for path in sorted(PACKS.glob("ams-*.json")):
        for wf in json.loads(path.read_text(encoding="utf-8")).get("workflows") or []:
            out[wf["id"]] = wf["name"]
    return out


@pytest.mark.parametrize(("name", "code"), [
    ("WF-W1-01 - Tiếp nhận & phân loại ticket", "WF-W1-01"),
    ("INC-15.1 - Đơn hàng hủy", "INC-15.1"),
    ("SR-22.3 - Hỗ trợ kiểm tra", "SR-22.3"),
    ("SR-24.01 - Hỗ trợ kiểm tra MSP", "SR-24.01"),
    ("ABC- tên", None), ("tên thường", None), ("inc tên", None), ("WF-W1 - tên", None),
])
def test_code_re_reads_the_three_families(name, code) -> None:
    m = CODE_RE.match(name)
    assert (m.group(1) if m else None) == code


def test_strip_code_drops_code_and_separator_only() -> None:
    assert strip_code("INC-03.1 - Đơn hàng TTOL") == "Đơn hàng TTOL"
    assert strip_code("WF-W1-02 - Gắn monitor") == "Gắn monitor"
    assert strip_code("Đơn hàng TTOL") == "Đơn hàng TTOL"


#: Test-local inverse of the naming rule (independent of ``strip_code``): the name before #2367.
_BARE = re.compile(r"^(?:INC|SR|WF)-[A-Za-z0-9.-]+ - ")


def test_near_duplicate_is_the_same_with_and_without_the_code() -> None:
    names = list(_ams_names().values())
    assert sum(bool(_BARE.match(n)) for n in names) >= 61
    differ = [(a, b) for a, b in itertools.combinations(names, 2)
              if near_duplicate(a, b) != near_duplicate(_BARE.sub("", a), _BARE.sub("", b))]
    assert not differ, f"{len(differ)} pair(s): {differ[:3]}"


def test_two_different_works_sharing_a_code_family_are_not_near_duplicates() -> None:
    assert not near_duplicate("SR-05.1 - Tạo kho và shop", "SR-05.2 - Phân quyền IAM")


def test_a_turn_that_says_the_code_names_that_workflow() -> None:
    names = _ams_names()
    assert named_workflow("chạy INC-03.1 cho ticket TADS-1", names) == "wf_ams_inc_03_1"


def test_every_coded_ams_name_gets_code_examples() -> None:
    names = _ams_names()
    coded = {wid: n for wid, n in names.items() if CODE_RE.match(n)}
    assert len(coded) >= 61  # 63 workflows − 2 without a code (R-2)
    for wid, name in coded.items():
        code = CODE_RE.match(name).group(1).lower()
        assert f"chạy quy trình {code}" in workflow_example_texts(name)["workflow"], wid
    w1 = workflow_example_texts(names["wf_ams_w1_01"])["workflow"]
    assert "chạy quy trình wf-w1-01" in w1
