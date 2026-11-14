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

    msg = ("workflow wf_a đọc bảng fields đã đổi mà version không tăng — "
           "bản đã publish giữ dòng bảng cũ (#2066)")
    old = pack([{"a": 1}], "1.0.0")
    # sole reader did not bump → BLOCK (the #2066 bug)
    assert stale_table_reads(old, pack([{"a": 1}, {"a": 2}], "1.0.0")) == ([msg], [])
    # reader bumped → clean
    assert stale_table_reads(old, pack([{"a": 1}, {"a": 2}], "1.0.1")) == ([], [])
    # table unchanged → clean
    assert stale_table_reads(old, pack([{"a": 1}], "1.0.0")) == ([], [])
    # workflow does not read this table → clean
    assert stale_table_reads(old, pack([{"a": 2}], "1.0.0", reads="${table.other}")) == ([], [])


def test_shared_table_warns_siblings_when_one_reader_bumped_2068():
    """#2068 — ams_w2_conclusions changed for INC-15.1 (its reader bumped); the other readers
    of the SAME shared table did not bump but their own rows are unchanged ⇒ WARN, not block."""
    from check_pack_versions import stale_table_reads

    def two_readers(rows: list, va: str, vb: str) -> dict:
        read = {"inputs": {"ref": "${table.concl}"}}
        return {"tables": [{"name": "concl", "version": "1", "rows": rows}],
                "workflows": [{"id": "wf_a", "version": va, "definition": {"steps": [read]}},
                              {"id": "wf_b", "version": vb, "definition": {"steps": [read]}}]}

    old = two_readers([{"uc": "A"}], "1.0.0", "2.0.0")
    block, warn = stale_table_reads(old, two_readers([{"uc": "A"}, {"uc": "A2"}], "1.0.1", "2.0.0"))
    assert block == [] and warn == [
        "workflow wf_b đọc bảng concl đã đổi mà version không tăng — "
        "bản đã publish giữ dòng bảng cũ (#2066)"]
    # neither bumped → both block
    block2, warn2 = stale_table_reads(old, two_readers([{"uc": "A"}, {"uc": "A2"}], "1.0.0", "2.0.0"))
    assert warn2 == [] and len(block2) == 2


def test_a_new_workflow_reading_a_changed_shared_table_counts_as_bumped_2077():
    """#2077 — wf_ams_sr_22_3 is NEW and adds its rows to ams_w2_conclusions: nothing of it is
    published, so its first install binds the new rows (never stale). It is the reader that
    bumped; the existing readers that kept their version only WARN (#2068 rule)."""
    from check_pack_versions import stale_table_reads

    read = {"inputs": {"ref": "${table.concl}"}}

    def readers(rows: list, wfs: list[tuple[str, str]]) -> dict:
        return {"tables": [{"name": "concl", "version": "1", "rows": rows}],
                "workflows": [{"id": i, "version": v, "definition": {"steps": [read]}}
                              for i, v in wfs]}

    old = readers([{"uc": "A"}], [("wf_a", "1.0.0")])
    block, warn = stale_table_reads(old, readers([{"uc": "A"}, {"uc": "N"}],
                                                 [("wf_a", "1.0.0"), ("wf_new", "1.0.0")]))
    assert block == [] and warn == [
        "workflow wf_a đọc bảng concl đã đổi mà version không tăng — "
        "bản đã publish giữ dòng bảng cũ (#2066)"]
