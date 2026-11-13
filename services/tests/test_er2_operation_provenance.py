import asyncio

import pandas as pd

from services.runtime.operations.base import OpContext
from services.runtime.reconciliation.provenance import (
    ATTR_KEY, REF_KEY, attach_ref_rows, attach_ref_source, attach_source_rows,
    compact_source_seed, lineage_rows, strip_lineage,
)
from services.runtime.specs.expr_engine import ExprEngine


def _ctx():
    return OpContext(expr=ExprEngine())


def _run(executor, params, data):
    return asyncio.run(executor(params, data, _ctx()))


def test_transform_filter_and_derive_column_preserve_selected_row_lineage():
    from services.runtime.operations.derive_column import execute as derive
    from services.runtime.operations.transform import execute as transform

    source = attach_source_rows(
        pd.DataFrame({"id": [1, 2], "amount": [3, 4]}), source_id="upload-a"
    )
    filtered = _run(transform, {"rules": [{"type": "keep_rows", "predicate": "id == 2"}]}, source)
    derived = _run(
        derive,
        {"derivations": [{"as": "double", "expr": "amount * 2"}]},
        filtered,
    )
    assert derived["id"].tolist() == [2]
    assert lineage_rows(derived)[0].sources[0].row_number == 2
    assert ATTR_KEY not in strip_lineage(derived).attrs
    assert ATTR_KEY not in derived.to_dict(orient="records")[0]


def test_concat_join_and_reconcile_union_all_contributing_sources():
    from services.runtime.operations.merge import execute as merge
    from services.runtime.operations.reconcile import execute as reconcile

    left = attach_source_rows(pd.DataFrame({"id": [1], "amount": [10]}), source_id="left")
    right = attach_source_rows(pd.DataFrame({"id": [1], "amount": [11]}), source_id="right")
    concatenated = _run(merge, {"mode": "concat"}, [left, right])
    assert [row.sources[0].source_id for row in lineage_rows(concatenated)] == ["left", "right"]

    joined = _run(merge, {"mode": "join", "join_key": "id"}, [left, right])
    assert {source.source_id for source in lineage_rows(joined)[0].sources} == {"left", "right"}

    reconciled = _run(
        reconcile,
        {"key": ["id"], "compare_fields": ["amount"]},
        {"left": left, "right": right},
    )
    assert reconciled["_match"].tolist() == ["mismatch"]
    assert {source.source_id for source in lineage_rows(reconciled)[0].sources} == {"left", "right"}


def test_merge_union_and_dedupe_keep_selected_row_lineage_without_mutating_inputs():
    from services.runtime.operations.merge import execute as merge

    left = attach_source_rows(pd.DataFrame({"k": ["a", None, "b"]}), source_id="left")
    right = attach_source_rows(pd.DataFrame({"code": ["b", "c"]}), source_id="right")
    spine = _run(merge, {"mode": "union", "union_columns": ["k", "code"], "as": "key"},
                 [left, right])
    assert spine["key"].tolist() == ["a", "b", "c"]
    assert [(r.sources[0].source_id, r.sources[0].row_number)
            for r in lineage_rows(spine)] == [("left", 1), ("left", 3), ("right", 2)]

    joined = _run(merge, {"mode": "join", "join_key": "id", "join_how": "left",
                          "mark_unmatched": True, "dedupe_key": ["id"],
                          "dedupe_strategy": "keep_first"},
                  [attach_source_rows(pd.DataFrame({"id": [1, 2]}), source_id="l"),
                   attach_source_rows(pd.DataFrame({"id": [1], "v": [9]}), source_id="r")])
    assert [{s.source_id for s in r.sources} for r in lineage_rows(joined)] == [{"l", "r"}, {"l"}]
    assert not any(str(c).startswith("__agentos_lineage_") for c in joined.columns)
    assert list(left.columns) == ["k"]  # the caller's frame is never marked in place


def test_aggregate_records_bounded_contributors_for_each_group():
    from services.runtime.operations.aggregate import execute as aggregate

    source = attach_source_rows(
        pd.DataFrame({"group": ["a"] * 20, "amount": list(range(20))}),
        source_id="upload-a",
    )
    result = _run(
        aggregate,
        {"group_by": ["group"], "aggregations": [{"field": "amount", "func": "sum", "as": "total"}]},
        source,
    )
    row = lineage_rows(result)[0]
    assert row.matched_count == 20
    assert len(row.sources) == 16
    assert row.truncated is True


def test_compact_tableref_seed_expands_with_global_batch_offset():
    ref = attach_ref_source(
        {"__kind__": "agentos.table_ref/v1", "rows": 5},
        source_id="opaque", source_file="../private/source.csv", first_row_number=2,
    )
    assert ref[REF_KEY]["source_file"] == "source.csv"
    batch = attach_ref_rows(ref, pd.DataFrame({"id": [3, 4]}), row_offset=2)
    assert [row.sources[0].row_number for row in lineage_rows(batch)] == [4, 5]
    assert compact_source_seed(batch)["first_row_number"] == 4


def test_non_sequential_or_union_lineage_is_not_falsely_compacted():
    source = attach_source_rows(pd.DataFrame({"id": [1, 2]}), source_id="one")
    selected = source.iloc[[1, 0]].copy()
    selected.attrs[ATTR_KEY] = tuple(reversed(lineage_rows(source)))
    assert compact_source_seed(selected) is None


def test_multiple_uploaded_frames_keep_each_source_lineage(monkeypatch):
    from services.runtime.specs import upload_data

    frames = {
        "first.csv": attach_source_rows(pd.DataFrame({"id": [1]}), source_id="first"),
        "second.csv": attach_source_rows(pd.DataFrame({"id": [2]}), source_id="second"),
    }
    monkeypatch.setattr(
        upload_data,
        "_read_one_ref",
        lambda ref, **_kwargs: frames[ref],
    )
    result = upload_data.materialize_upload_inputs(
        {"inputs": [{"name": "files", "source": "upload", "type": "table"}]},
        {"files": ["first.csv", "second.csv"]},
        store=object(),
    )
    assert [row.sources[0].source_id for row in lineage_rows(result["files"])] == [
        "first", "second",
    ]
