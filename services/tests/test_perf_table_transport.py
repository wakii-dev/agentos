"""perf.table_transport — pass-by-reference table transport (the 516MB OOM fix).

Validates: TableRef detection, Parquet round-trip FIDELITY (dtype-preserving),
spill threshold + S3-absent fallback to inline, and that jsonsafe_outputs spills a
large frame to a TableRef (run-path) but keeps small frames inline (parity).
S3 is mocked with an in-memory object store so the test needs no MinIO.
"""
import io

import pandas as pd
import pytest

from services.runtime.perf import table_transport as tt
from services.runtime.specs import run_skill_spec_exec as rx
from services.runtime.specs import interpreter as interp


@pytest.fixture
def fake_s3(monkeypatch):
    """In-memory S3: upload_to_s3/download_from_s3/_s3_object_exists + presence."""
    store: dict[str, bytes] = {}

    def _upload(key, data):
        if isinstance(data, str):
            with open(data, "rb") as f:
                store[key] = f.read()
        else:
            store[key] = bytes(data)

    def _download(key, dest):
        if key not in store:
            raise FileNotFoundError(key)  # fail-loud read, like download_from_s3
        with open(dest, "wb") as f:
            f.write(store[key])
        return dest

    import services.runtime.activities._s3 as _s3
    monkeypatch.setattr(_s3, "upload_to_s3", _upload, raising=True)
    monkeypatch.setattr(_s3, "download_from_s3", _download, raising=True)
    monkeypatch.setattr(_s3, "_s3_object_exists", lambda k: k in store, raising=True)
    monkeypatch.setattr(tt, "_s3_available", lambda: True, raising=True)
    return store


def _frame():
    return pd.DataFrame({
        "id": [1, 2, 3],
        "amount": [1.5, 2.5, 3.5],
        "name": ["a", "b", "c"],
        "ts": pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"]),
    })


def test_is_table_ref():
    assert tt.is_table_ref({"__kind__": tt.TABLE_REF_KIND, "uri": "x"})
    assert not tt.is_table_ref({})
    assert not tt.is_table_ref(_frame())
    assert not tt.is_table_ref(None)


def test_spill_resolve_roundtrip_preserves_dtypes(fake_s3):
    df = _frame()
    ref = tt.spill_frame(df, run_id="run_1", step_id="step_1", name="out")
    assert tt.is_table_ref(ref)
    assert ref["rows"] == 3
    assert ref["columns"] == ["id", "amount", "name", "ts"]
    assert ref["uri"].startswith("runs/run_1/spill/step_1/")
    back = tt.resolve_ref(ref)
    pd.testing.assert_frame_equal(back, df)  # dtype-faithful Parquet round-trip


def test_row_provenance_compact_seed_survives_spill_resolve(fake_s3):
    from services.runtime.reconciliation.provenance import (
        REF_KEY, attach_source_rows, lineage_rows,
    )

    df = attach_source_rows(_frame(), source_id="opaque-source", source_file="source.csv")
    ref = tt.spill_frame(df, run_id="run_p", step_id="step_p", name="out")
    assert ref[REF_KEY]["source_id"] == "opaque-source"
    back = tt.resolve_ref(ref)
    assert [row.sources[0].row_number for row in lineage_rows(back)] == [1, 2, 3]


def test_resolve_column_projection(fake_s3):
    ref = tt.spill_frame(_frame(), run_id="r", step_id="s")
    back = tt.resolve_ref(ref, columns=["id", "amount"])
    assert list(back.columns) == ["id", "amount"]


def test_resolve_missing_ref_fails_loud(fake_s3):
    with pytest.raises(Exception):
        tt.resolve_ref({"__kind__": tt.TABLE_REF_KIND, "uri": "runs/x/spill/nope.parquet"})


def test_spill_if_large_below_threshold_stays_inline(fake_s3, monkeypatch):
    # Tiny frame is below the default 1MB threshold → returned unchanged (records path).
    out = tt.spill_if_large({"out": _frame()}, run_id="r", step_id="s")
    assert isinstance(out["out"], pd.DataFrame)


def test_spill_if_large_above_threshold_spills(fake_s3, monkeypatch):
    monkeypatch.setattr(tt, "_spill_threshold_bytes", lambda: 1)  # force spill
    out = tt.spill_if_large({"out": _frame(), "_warnings": []}, run_id="r", step_id="s")
    assert tt.is_table_ref(out["out"])
    assert out["_warnings"] == []  # non-frame leaves pass through


def test_spill_if_large_no_s3_falls_back_inline(monkeypatch):
    monkeypatch.setattr(tt, "_s3_available", lambda: False)
    monkeypatch.setattr(tt, "_spill_threshold_bytes", lambda: 1)
    out = tt.spill_if_large({"out": _frame()}, run_id="r", step_id="s")
    assert isinstance(out["out"], pd.DataFrame)  # no MinIO → never raise, stay inline


# ── jsonsafe_outputs parity + spill ───────────────────────────────────────────

def test_jsonsafe_no_runid_is_records_legacy():
    out = rx.jsonsafe_outputs({"out": _frame()})
    assert isinstance(out["out"], list) and out["out"][0]["id"] == 1  # records, unchanged


def test_jsonsafe_runpath_spills_large_frame(fake_s3, monkeypatch):
    monkeypatch.setattr(tt, "_spill_threshold_bytes", lambda: 1)
    out = rx.jsonsafe_outputs({"out": _frame()}, run_id="r", step_id="s")
    assert tt.is_table_ref(out["out"])  # large frame crossed the boundary as a ref


def test_jsonsafe_runpath_small_frame_stays_records(fake_s3):
    out = rx.jsonsafe_outputs({"out": _frame()}, run_id="r", step_id="s")  # 1MB default
    assert isinstance(out["out"], list)  # small → records (parity, no spill)


def test_interpreter_records_to_frame_resolves_ref(fake_s3):
    ref = tt.spill_frame(_frame(), run_id="r", step_id="s")
    resolved = interp._records_to_frame(ref)
    pd.testing.assert_frame_equal(resolved, _frame())  # consumer seam resolves the ref


# ── "where else could a TableRef leak unresolved" regressions ──────────────────
# A spilled upstream output lands in vars_ as a TableRef. EVERY consumer seam must
# resolve it; an unresolved ref is either a crash (merge _as_frames) or — worse —
# silent corruption (a list of TableRefs mis-read as a records frame of ref keys).

def test_merge_input_list_with_spilled_leaf_resolves(fake_s3):
    """A merge/join input list whose leaves are SPILLED upstream outputs must arrive
    as frames (else merge._as_frames raises 'not a DataFrame')."""
    ref = tt.spill_frame(_frame(), run_id="r", step_id="s")
    ns = {"src": [ref, _frame()]}
    d = interp.Interpreter()._resolve_data(
        {"id": "o", "kind": "merge", "input_ref": "src"}, ns)
    assert isinstance(d, list) and all(isinstance(x, pd.DataFrame) for x in d)
    assert [len(x) for x in d] == [3, 3]


def test_merge_single_spilled_ref_resolves(fake_s3):
    """A single TableRef as a merge input must resolve to a frame (not silently
    yield [] via _as_frames' dict-branch)."""
    ref = tt.spill_frame(_frame(), run_id="r", step_id="s")
    d = interp.Interpreter()._resolve_data(
        {"id": "o", "kind": "merge", "input_ref": "src"}, {"src": ref})
    assert isinstance(d, pd.DataFrame) and len(d) == 3


def test_coerce_table_inputs_file_list_of_refs_no_corruption(fake_s3):
    """A file[]-declared input that is a list of SPILLED TableRefs must coerce to a
    list[DataFrame] — NOT one frame whose COLUMNS are ref metadata (__kind__/uri/…),
    the silent-corruption bug this guards."""
    ref = tt.spill_frame(_frame(), run_id="r", step_id="s")
    spec = {"inputs": [{"name": "files", "type": "file[]"}]}
    out = interp._coerce_table_inputs(spec, {"files": [ref, ref]})
    assert isinstance(out["files"], list) and len(out["files"]) == 2
    for f in out["files"]:
        assert isinstance(f, pd.DataFrame)
        assert list(f.columns) == ["id", "amount", "name", "ts"]  # real data, not ref keys


def test_report_artifact_frame_spills_not_explodes(fake_s3, monkeypatch):
    """The TERMINAL ReportArtifact.frame is the OTHER 516MB path: jsonsafe must spill
    its large frame to a ref (not expand vars(artifact)['frame'] to records), and the
    LIVE artifact must stay un-mutated (dev parity)."""
    from services.runtime.operations.base import ReportArtifact
    monkeypatch.setattr(tt, "_spill_threshold_bytes", lambda: 1)
    ra = ReportArtifact(format="csv", filename="r.csv",
                        columns=list(_frame().columns), row_count=3, frame=_frame())
    out = rx.jsonsafe_outputs({"report": ra}, run_id="r", step_id="s")
    assert tt.is_table_ref(out["report"]["frame"])  # spilled, not a records list
    assert isinstance(ra.frame, pd.DataFrame)  # live object NOT mutated (parity)
    pd.testing.assert_frame_equal(interp._records_to_frame(out["report"]["frame"]), _frame())


def test_resolve_ref_rejects_out_of_scope_uri(fake_s3):
    """Defense-in-depth: a forged/malformed ref uri outside runs/<run>/spill/ is
    refused fail-loud, never read."""
    with pytest.raises(ValueError):
        tt.resolve_ref({"__kind__": tt.TABLE_REF_KIND, "uri": "runs/x/sources/secret.csv"})
    with pytest.raises(ValueError):
        tt.resolve_ref({"__kind__": tt.TABLE_REF_KIND, "uri": "runs/x/spill/../../etc/passwd"})
    with pytest.raises(ValueError):
        tt.resolve_ref({"__kind__": tt.TABLE_REF_KIND})  # no uri


# ── Fix A: empty (0-row) frame column-schema preservation across the inline seam ──
# A SMALL frame crosses the activity boundary as inline records (no spill). For a
# 0-ROW frame ``df.to_dict('records')`` is ``[]`` → ``pd.DataFrame([])`` rebuilds 0
# COLUMNS, so a downstream op raises "column X not found". The fix carries the column
# schema in an inline frame-envelope ``{columns, records:[]}`` so every records→frame
# seam rebuilds the empty frame WITH its columns. Generic — keyed only on (rows==0 &
# columns present), no per-usecase / column-name logic.

def test_frame_to_inline_preserves_empty_schema():
    """frame_to_inline: 0-row WITH cols → envelope; non-empty → plain records;
    0-row 0-col → bare ``[]`` (no schema to preserve)."""
    env = tt.frame_to_inline(pd.DataFrame(columns=["a", "b", "c"]))
    assert tt.is_frame_envelope(env)
    assert env["columns"] == ["a", "b", "c"]
    assert env["records"] == []

    recs = tt.frame_to_inline(_frame())  # 3 rows
    assert isinstance(recs, list) and not tt.is_frame_envelope(recs)
    assert recs[0]["id"] == 1

    bare = tt.frame_to_inline(pd.DataFrame())  # 0 rows, 0 cols
    assert bare == []  # nothing to preserve, stays legacy records


def test_frame_from_envelope_rebuilds_columns():
    env = tt.frame_to_inline(pd.DataFrame(columns=["a", "b", "c"]))
    back = tt.frame_from_envelope(env)
    assert isinstance(back, pd.DataFrame)
    assert list(back.columns) == ["a", "b", "c"]
    assert len(back) == 0
    assert not tt.is_table_ref(env)  # distinct kind from a TableRef


def test_jsonsafe_runpath_empty_frame_preserves_columns(fake_s3):
    """Core round-trip on the production (S3-available) path: a 0-row frame WITH
    columns goes producer→boundary→consumer and arrives as a frame WITH the SAME
    columns (rows=0). BOTH consumer seams (run_skill_spec_exec + interpreter)
    converge on a frame WITH columns."""
    empty = pd.DataFrame(columns=["a", "b", "c"])
    assert len(empty) == 0 and list(empty.columns) == ["a", "b", "c"]

    wire = rx.jsonsafe_outputs({"out": empty}, run_id="r", step_id="s")
    assert tt.is_frame_envelope(wire["out"])  # crossed as a column-carrying envelope

    for back in (rx.records_to_frame(wire["out"]), interp._records_to_frame(wire["out"])):
        assert isinstance(back, pd.DataFrame)
        assert list(back.columns) == ["a", "b", "c"]
        assert len(back) == 0


def test_jsonsafe_runpath_empty_frame_no_s3_preserves_columns(monkeypatch):
    """The envelope is S3-INDEPENDENT: with no MinIO the run-path spill is skipped,
    but the empty frame's column schema still survives the inline seam (dev/no-S3
    path must not break — and here it strictly preserves columns too)."""
    monkeypatch.setattr(tt, "_s3_available", lambda: False)
    empty = pd.DataFrame(columns=["a", "b", "c"])
    wire = rx.jsonsafe_outputs({"out": empty}, run_id="r", step_id="s")
    assert tt.is_frame_envelope(wire["out"])
    back = interp._records_to_frame(wire["out"])
    assert list(back.columns) == ["a", "b", "c"]
    assert len(back) == 0


def test_empty_frame_downstream_filter_no_column_error(fake_s3):
    """A downstream filter referencing column 'b' on the REBUILT empty frame must NOT
    raise 'column not found' — it yields an empty result (the exact failure the fix
    targets: a 0-column frame would KeyError on ``frame['b']``)."""
    empty = pd.DataFrame(columns=["a", "b", "c"])
    wire = rx.jsonsafe_outputs({"out": empty}, run_id="r", step_id="s")
    back = interp._records_to_frame(wire["out"])

    result = back[back["b"] == 1]  # would KeyError on a 0-column frame
    assert len(result) == 0
    assert list(result.columns) == ["a", "b", "c"]


def test_jsonsafe_nonempty_frame_stays_plain_records(fake_s3):
    """Parity guard: the non-empty path is UNCHANGED — a frame WITH rows still
    crosses as plain records (never an envelope), so existing consumers are
    untouched."""
    wire = rx.jsonsafe_outputs({"out": _frame()}, run_id="r", step_id="s")
    assert isinstance(wire["out"], list)
    assert not tt.is_frame_envelope(wire["out"])
    assert wire["out"][0]["id"] == 1


def test_maybe_resolve_resolves_envelope():
    """The single consumer door (used by the merge/join leaf resolve) rebuilds an
    enveloped empty frame WITH columns."""
    env = tt.frame_to_inline(pd.DataFrame(columns=["a", "b", "c"]))
    out = tt.maybe_resolve(env)
    assert isinstance(out, pd.DataFrame)
    assert list(out.columns) == ["a", "b", "c"] and len(out) == 0


def test_collapse_to_frame_resolves_envelope():
    """Single-frame ops (transform/detect/report/filter/…) collapse an enveloped
    empty input to a frame WITH columns, not a 0-column frame."""
    env = tt.frame_to_inline(pd.DataFrame(columns=["a", "b", "c"]))
    out = interp._collapse_to_frame(env)
    assert isinstance(out, pd.DataFrame)
    assert list(out.columns) == ["a", "b", "c"] and len(out) == 0


def test_coerce_table_inputs_envelope_no_corruption():
    """A file[]-declared input that is a list of enveloped empty frames must coerce
    to a list[DataFrame] WITH the real columns — NOT one frame whose COLUMNS are the
    envelope metadata keys (__kind__/columns/records): the silent-corruption class
    this guards (twin of the TableRef-leaf guard above)."""
    env = tt.frame_to_inline(pd.DataFrame(columns=["id", "amount", "name"]))
    spec = {"inputs": [{"name": "files", "type": "file[]"}]}
    out = interp._coerce_table_inputs(spec, {"files": [env, env]})
    assert isinstance(out["files"], list) and len(out["files"]) == 2
    for f in out["files"]:
        assert isinstance(f, pd.DataFrame)
        assert list(f.columns) == ["id", "amount", "name"]  # real cols, not ref keys
        assert len(f) == 0

    # A single envelope as a ``table`` input also rebuilds WITH columns.
    spec_t = {"inputs": [{"name": "t", "type": "table"}]}
    out_t = interp._coerce_table_inputs(spec_t, {"t": env})
    assert isinstance(out_t["t"], pd.DataFrame)
    assert list(out_t["t"].columns) == ["id", "amount", "name"]


def test_jsonsafe_empty_report_artifact_frame_preserves_columns():
    """Producer-contract boundary: a 0-row ReportArtifact (a reconciliation that found
    nothing) serialized via ``jsonsafe_outputs`` keeps its ``frame`` column schema as a
    frame-envelope (the dataclass has no custom serializer → coerced via ``vars()`` →
    its ``frame`` DataFrame flows through ``frame_to_inline``). The RunDetail FinalReport
    consumer resolves that envelope back to an empty row array (FinalReportSection.tsx
    ``frameRows``) so an empty report still renders its empty-state instead of nothing.
    A NON-empty artifact frame stays a plain records list (the unchanged display shape)."""
    from services.runtime.operations.base import ReportArtifact

    empty = ReportArtifact(
        format="csv", filename="r.csv", columns=["a", "b"], row_count=0,
        frame=pd.DataFrame(columns=["a", "b"]),
    )
    out = rx.jsonsafe_outputs({"report": empty})
    frame = out["report"]["frame"]
    assert tt.is_frame_envelope(frame)
    assert frame["columns"] == ["a", "b"] and frame["records"] == []
    # The artifact's own top-level columns/row_count are untouched.
    assert out["report"]["columns"] == ["a", "b"] and out["report"]["row_count"] == 0

    nonempty = ReportArtifact(
        format="csv", filename="r.csv", columns=["a", "b"], row_count=2,
        frame=pd.DataFrame({"a": [1, 3], "b": [2, 4]}),
    )
    out2 = rx.jsonsafe_outputs({"report": nonempty})
    # Parity guard: a frame WITH rows stays plain records (NOT an envelope).
    assert isinstance(out2["report"]["frame"], list)
    assert out2["report"]["frame"] == [{"a": 1, "b": 2}, {"a": 3, "b": 4}]


# ── chunked read/write transport: spill_table_file, iter_ref_batches, writer ──
# The INPUT-read tier (perf.table_io) reuses table_transport's columnar Parquet spill +
# run/step key convention + S3 gateway. These pin the pass-by-reference twin used by the
# chunked filter/derive/aggregate ops (large-file-read-architecture).

def _big_frame(n: int = 250) -> pd.DataFrame:
    return pd.DataFrame({
        "id": list(range(n)),
        "amount": [float(i) + 0.5 for i in range(n)],
        "name": [f"r{i % 7}" for i in range(n)],
    })


def test_spill_table_file_roundtrip(fake_s3):
    """An already-written Parquet FILE (the chunked/streaming output) spills to a
    TableRef whose resolve equals the original — the twin of spill_frame."""
    import os
    import tempfile

    df = _big_frame(30)
    fd, tmp = tempfile.mkstemp(suffix=".parquet")
    os.close(fd)
    try:
        df.to_parquet(tmp, engine="pyarrow", index=False)
        ref = tt.spill_table_file(
            tmp, run_id="r", step_id="s", name="chunked", rows=len(df),
            columns=list(df.columns))
    finally:
        os.unlink(tmp)
    assert tt.is_table_ref(ref) and ref["format"] == "parquet"
    assert ref["rows"] == 30 and ref["uri"].startswith("runs/r/spill/s/")
    pd.testing.assert_frame_equal(tt.resolve_ref(ref), df)


def test_is_chunkable_ref_threshold_gated(fake_s3, monkeypatch):
    from services.runtime.perf import table_io

    ref = tt.spill_frame(_big_frame(), run_id="r", step_id="s")  # a parquet ref
    # Below the chunk threshold → NOT chunkable (resolves inline, parity).
    monkeypatch.setattr(table_io, "chunk_threshold_bytes", lambda: 10 ** 12)
    assert table_io.is_chunkable_ref(ref) is False
    # At/above → chunkable.
    monkeypatch.setattr(table_io, "chunk_threshold_bytes", lambda: 1)
    assert table_io.is_chunkable_ref(ref) is True
    # A non-ref / a pickle-format ref is never chunkable (pickle is not row-group seekable).
    assert table_io.is_chunkable_ref(_big_frame()) is False
    assert table_io.is_chunkable_ref({**ref, "format": "pickle"}) is False


def test_iter_ref_batches_row_group_streaming(fake_s3):
    from services.runtime.perf import table_io

    df = _big_frame(250)
    ref = tt.spill_frame(df, run_id="r", step_id="s")
    batches = list(table_io.iter_ref_batches(ref, batch_rows=50))
    assert len(batches) >= 5                      # 250 / 50
    assert all(len(b) <= 50 for b in batches)     # peak bounded to the batch size
    rebuilt = pd.concat(batches, ignore_index=True)
    pd.testing.assert_frame_equal(rebuilt, df)    # all rows, in order


def test_iter_ref_batches_expands_provenance_with_global_offsets(fake_s3):
    from services.runtime.perf import table_io
    from services.runtime.reconciliation.provenance import attach_source_rows, lineage_rows

    df = attach_source_rows(pd.DataFrame({"id": range(5)}), source_id="opaque")
    ref = tt.spill_frame(df, run_id="r_prov", step_id="s_prov")
    batches = list(table_io.iter_ref_batches(ref, batch_rows=2))
    assert [
        row.sources[0].row_number for batch in batches for row in lineage_rows(batch)
    ] == [1, 2, 3, 4, 5]


def test_iter_ref_batches_column_projection(fake_s3):
    from services.runtime.perf import table_io

    ref = tt.spill_frame(_big_frame(60), run_id="r", step_id="s")
    batches = list(table_io.iter_ref_batches(ref, columns=["id", "amount"], batch_rows=25))
    assert all(list(b.columns) == ["id", "amount"] for b in batches)
    assert sum(len(b) for b in batches) == 60


def test_parquet_stream_writer_roundtrip(fake_s3):
    from services.runtime.perf import table_io

    df = _big_frame(120)
    schema = table_io.arrow_schema_of(df.head(0))
    writer = table_io.ParquetStreamWriter(run_id="r", step_id="s", name="w", schema=schema)
    for start in range(0, len(df), 40):          # stream in 40-row batches
        writer.write(df.iloc[start:start + 40])
    ref = writer.finalize()
    assert tt.is_table_ref(ref) and ref["rows"] == 120
    pd.testing.assert_frame_equal(tt.resolve_ref(ref), df)


def test_parquet_stream_writer_empty_preserves_columns(fake_s3):
    """A writer that received only 0-row batches (e.g. a filter that dropped everything)
    still spills a valid 0-row Parquet carrying the locked column schema."""
    from services.runtime.perf import table_io

    df = _big_frame(10)
    schema = table_io.arrow_schema_of(df.head(0))
    writer = table_io.ParquetStreamWriter(run_id="r", step_id="s", name="w", schema=schema)
    writer.write(df.head(0))                      # only empty
    ref = writer.finalize()
    out = tt.resolve_ref(ref)
    assert len(out) == 0 and list(out.columns) == ["id", "amount", "name"]


def test_spill_decision_uses_serialized_size(fake_s3):
    """Regression for [TMPRL1103] (run_6a19141aba3147a1): the spill decision now uses
    the SERIALIZED (JSON records) size — the true wire cost Temporal enforces — so a
    string-heavy frame that serializes over the threshold spills to a TableRef
    instead of crossing inline and exceeding 2 MiB."""
    rows = 4000
    df = pd.DataFrame({
        f"col_{c}": [f"value-{c}-{r:06d}-xyzabc" for r in range(rows)]
        for c in range(12)
    })
    threshold = tt._spill_threshold_bytes()
    assert tt._estimated_serialized_bytes(df) >= threshold, "serialized size over threshold"
    out = tt.spill_if_large({"out": df}, run_id="run_x", step_id="step_x")
    assert tt.is_table_ref(out["out"]), "frame over the serialized threshold must spill"


def test_estimated_serialized_reflects_json_not_deep_false():
    """The estimator must track the JSON-records WIRE byte size (ensure_ascii=True, as
    Temporal serializes), NOT the deep=False pointer footprint. Uses Vietnamese text
    so the ascii-escape expansion (\\uXXXX) is exercised — under-counting it was the
    bug class. Validate accuracy against a real Temporal-matching json.dumps."""
    import json
    df = pd.DataFrame({f"c{i}": ["Nguyễn Văn Á — mã đối soát 2026"] * 2000 for i in range(10)})
    actual_json = len(json.dumps(
        df.to_dict("records"), default=str, ensure_ascii=True, separators=(",", ":")).encode("utf-8"))
    est = tt._estimated_serialized_bytes(df)
    assert 0.75 * actual_json <= est <= 1.25 * actual_json, (
        f"estimate {est} should track actual wire JSON {actual_json} within ~25%")


def test_small_frame_stays_inline_after_fix(fake_s3):
    """Parity: a genuinely small frame is NOT spilled (no needless S3 round-trip)."""
    df = pd.DataFrame({"id": list(range(10)), "name": ["a"] * 10})
    out = tt.spill_if_large({"out": df}, run_id="r", step_id="s")
    assert isinstance(out["out"], pd.DataFrame), "small frame stays inline (parity)"


def test_estimated_serialized_bytes_empty_and_fallback():
    assert tt._estimated_serialized_bytes(pd.DataFrame()) == 0
    assert tt._estimated_serialized_bytes(_frame()) > 0
