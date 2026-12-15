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
    # #3191: only the row key (or description) changed → the bound rows are the same → clean
    keyed = pack([{"a": 1}], "1.0.0")
    keyed["tables"][0].update(row_key=["a"], description="x")
    assert stale_table_reads(old, keyed) == ([], [])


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


def _tbl(version: str, rows: list, description: str = "d") -> dict:
    return {"tables": [{"name": "fields", "version": version, "description": description,
                        "columns": [{"name": "a", "type": "string"}], "rows": rows}]}


def test_a_table_with_the_same_version_and_different_rows_is_flagged_f1():
    """#2085 F-1 — ci and the branch both bumped ams_use_case_fields 1.7.0 → 1.8.0, each added
    ONE different row; the merge kept «1.8.0 + both rows». The loader then refuses the pack
    («already installed with DIFFERENT rows — bump the table version») after deploy. Same
    version + different content_hash (columns + rows, as ``pack_tables._install``) ⇒ flagged."""
    old = _tbl("1.8.0", [{"a": "x"}])
    assert unbumped(old, _tbl("1.8.0", [{"a": "x"}, {"a": "y"}])) == ["table fields v1.8.0"]
    assert unbumped(old, _tbl("1.9.0", [{"a": "x"}, {"a": "y"}])) == []   # bumped ⇒ fine
    assert unbumped(old, _tbl("1.8.0", [{"a": "x"}])) == []                # unchanged ⇒ fine


def test_a_table_description_change_is_not_flagged_f1():
    """Certainty only: ``content_hash`` ignores the description, so the loader accepts it —
    the gate must not block on it (ROOT O-2: a gate that blocks a correct change is itself noise)."""
    assert unbumped(_tbl("1.8.0", [{"a": "x"}], "old"), _tbl("1.8.0", [{"a": "x"}], "new")) == []


def test_a_new_table_or_a_table_in_another_unit_is_not_flagged_f1():
    assert unbumped({"tables": []}, _tbl("1.0.0", [{"a": "x"}])) == []
    assert unbumped(_tbl("1.0.0", [{"a": "x"}]), {"tables": []}) == []


def _ci_ref() -> str | None:
    import subprocess

    done = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "origin/ci"],
                          capture_output=True, encoding="utf-8", check=False,
                          cwd=Path(__file__).resolve().parents[2])
    return "origin/ci" if done.returncode == 0 else None


def test_shipped_packs_never_reuse_a_published_version_with_other_content_f1():
    """#2085 F-1 — every shipped pack (workflow, skill AND table) against ``origin/ci``: the
    same version with another content is what a silent merge of ci produces. Skipped where
    the repo has no ``origin/ci`` (the EKS test Job copies no git history)."""
    ref = _ci_ref()
    if ref is None:
        import pytest

        pytest.skip("no origin/ci in this checkout")
    import json
    import subprocess

    from check_pack_versions import PACK_DIR

    root = Path(__file__).resolve().parents[2]
    found = []
    for path in sorted((root / PACK_DIR).glob("*.json")):
        rel = f"{PACK_DIR}{path.name}"
        base = subprocess.run(["git", "show", f"{ref}:{rel}"], capture_output=True,
                              encoding="utf-8", check=False, cwd=root).stdout
        if base.strip():
            found += [f"{rel}: {u}" for u in unbumped(json.loads(base),
                                                      json.loads(path.read_text("utf-8")))]
    assert found == []


def _shared(skill_id: str, tenants: list[str], params: dict, scope: list[str] | None = None,
            version: str = "1.0.0") -> dict:
    """An ``ho_shared`` pack with one workflow whose step pins ``skill_id`` (may carry
    ``${tenant.src}``)."""
    deployment = {"kind": "ho_shared", "tenants": tenants, "tenant_params": params}
    if scope:
        deployment["workflow_tenants"] = {"wf_a": scope}
    step = {"id": "s1", "type": "ai_generated", "skill_ref": {"skill_id": skill_id,
                                                              "version": "1.0.0"}}
    return {"deployment": deployment,
            "workflows": [{"id": "wf_a", "version": version, "definition": {"steps": [step]}}]}


def test_a_value_moved_into_a_tenant_parameter_publishes_nothing_new_2540():
    """hr-12-fptshop-tenant R-4: the gate compares what each INSTANCE publishes. Moving
    long_chau's literal into ``${tenant.src}`` binds to the same definition there; the new
    fptshop instance is a new unit, not an edit; a binding that changes long_chau's is."""
    lc = {"long_chau": {"src": "lc_hr"}}
    old = _shared("mcp_lc_hr_get_x", ["fptshop", "long_chau"], lc, scope=["long_chau"])
    both = {**lc, "fptshop": {"src": "ict_hr"}}
    new = _shared("mcp_${tenant.src}_get_x", ["fptshop", "long_chau"], both)
    assert unbumped(old, new) == []
    moved = _shared("mcp_${tenant.src}_get_x", ["fptshop", "long_chau"],
                    {**both, "long_chau": {"src": "lc_other"}})
    assert unbumped(old, moved) == ["workflow wf_a v1.0.0"]
    assert unbumped(old, {**moved, "workflows": [{**moved["workflows"][0],
                                                   "version": "1.0.1"}]}) == []
