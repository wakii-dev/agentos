"""#1939 — a changed published workflow / library skill must bump its version (pure)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from check_pack_versions import unbumped  # noqa: E402


def _wf(version: str, inputs: list) -> dict:
    return {"workflows": [{"id": "wf_a", "version": version, "definition": {"inputs": inputs}}]}


def test_changed_workflow_without_bump_is_flagged():
    assert unbumped(_wf("1.0.0", []), _wf("1.0.0", [{"name": "x"}])) == ["workflow wf_a v1.0.0"]


def test_bumped_or_unchanged_workflow_passes():
    assert unbumped(_wf("1.0.0", []), _wf("1.0.1", [{"name": "x"}])) == []
    assert unbumped(_wf("1.0.0", []), _wf("1.0.0", [])) == []


def test_library_skill_edited_in_place_is_flagged_but_a_new_version_passes():
    old = {"skills": [{"skill_id": "s", "version": "1.0.1", "outputs": ["a"]}]}
    edited = {"skills": [{"skill_id": "s", "version": "1.0.1", "outputs": ["a", "b"]}]}
    bumped = {"skills": [{"skill_id": "s", "version": "1.0.2", "outputs": ["a", "b"]}]}
    assert unbumped(old, edited) == ["skill s v1.0.1"]
    assert unbumped(old, bumped) == []


def _sk(version: str, inp: str, skill_id: str = "lib_find") -> dict:
    return {"skill_id": skill_id, "version": version,
            "spec": {"skill_id": skill_id, "skill_type": "fetch",
                     "inputs": [{"name": inp, "type": "string", "required": True}],
                     "outputs": [{"name": "size", "type": "integer"}], "operations": []}}


def test_new_version_that_changes_the_contract_is_flagged_r20():
    """#2020 — 1.0.0 took `username`, 1.0.1 took `cql`: the loader refused the whole library
    after deploy (R-20). The gate flags it at commit time; a new skill_id passes."""
    from check_pack_versions import contract_breaks

    old = {"skills": [_sk("1.0.0", "username")]}
    assert contract_breaks(old, {"skills": [_sk("1.0.1", "cql")]}) == [
        "skill lib_find 1.0.0 → 1.0.1 đổi hợp đồng vào/ra — phải là skill_id MỚI (R-20)"]
    assert contract_breaks(old, {"skills": [_sk("1.0.0", "cql", "lib_find_by_cql")]}) == []
    assert contract_breaks(old, {"skills": [_sk("1.0.0", "username"),
                                            _sk("1.0.1", "username")]}) == []


def test_a_changed_table_read_by_an_unbumped_workflow_is_flagged_2066():
    """#2066 — ams_use_case_fields 1.3.0 → 1.4.0 got a row, wf_ams_w1_01 stayed 1.31.0: the
    loader kept the rows bound into 1.31.0, the new row never ran (no load error)."""
    from check_pack_versions import stale_table_reads

    def pack(rows: list, wf_version: str, reads: str = "${table.fields}") -> dict:
        return {"tables": [{"name": "fields", "version": "1", "rows": rows}],
                "workflows": [{"id": "wf_a", "version": wf_version,
                               "definition": {"steps": [{"inputs": {"cfg": reads}}]}}]}

    old = pack([{"a": 1}], "1.0.0")
    assert stale_table_reads(old, pack([{"a": 1}, {"a": 2}], "1.0.0")) == [
        "workflow wf_a v1.0.0 đọc bảng fields đã đổi — tăng version workflow "
        "(bản đã publish giữ dòng bảng cũ, #2066)"]
    assert stale_table_reads(old, pack([{"a": 1}, {"a": 2}], "1.0.1")) == []
    assert stale_table_reads(old, pack([{"a": 1}], "1.0.0")) == []
    assert stale_table_reads(old, pack([{"a": 2}], "1.0.0", reads="${table.other}")) == []
