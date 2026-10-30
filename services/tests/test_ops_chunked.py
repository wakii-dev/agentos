"""Chunked (row-group) op processing + large-file read — parity + memory-bound guards.

The 516MB-report fix (``docs/design/large-file-read-architecture.html``): a
fetch->filter->derive->aggregate pipeline over a large CSV must run WITHOUT materializing
the full frame at any step. These tests pin:

  1. PARITY — for a synthetic CSV run through filter/derive/aggregate via the CHUNKED
     path (a large Parquet TableRef), the result equals the materialized full-frame path
     byte-for-byte (rows, dtypes, column order). Op-level + end-to-end interpreter.
  2. CHUNKED PATH TAKEN — a large ref is processed in row-group batches (≥2 batches) and
     peak per-batch rows stay <= the chunk size (never the whole frame).
  3. FALLBACK — non-chunkable shapes (dedupe, per-row derive, nunique/first/last,
     genuinely non-numeric agg) fall back to the materialized path with no regression.
  4. READ GATEWAY — ``read_large_table`` streams a CSV/TSV (utf-8 AND utf-16) to a Parquet
     TableRef whose values match the pandas ``read_csv_robust`` read.

S3 is an in-memory fake — no MinIO needed.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pytest

import services.runtime.activities._s3 as _s3mod
from services.runtime.csv_io import read_csv_robust
from services.runtime.operations import aggregate, derive_column, transform
from services.runtime.operations.base import OpContext
from services.runtime.perf import table_io
from services.runtime.perf import table_transport as tt
from services.runtime.specs import artifact_data
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.interpreter import Interpreter


# ── in-memory S3 + forced chunking ───────────────────────────────────────────

@pytest.fixture
def fake_s3(monkeypatch):
    store: dict[str, bytes] = {}

    def _upload(key, data):
        if isinstance(data, str):
            with open(data, "rb") as f:
                store[key] = f.read()
        else:
            store[key] = bytes(data)

    def _download(key, dest):
        if key not in store:
            raise FileNotFoundError(key)
        with open(dest, "wb") as f:
            f.write(store[key])
        return dest

    monkeypatch.setattr(_s3mod, "upload_to_s3", _upload, raising=True)
    monkeypatch.setattr(_s3mod, "download_from_s3", _download, raising=True)
    monkeypatch.setattr(_s3mod, "_s3_object_exists", lambda k: k in store, raising=True)
    monkeypatch.setattr(tt, "_s3_available", lambda: True, raising=True)
    return store


@pytest.fixture
def force_chunk(monkeypatch):
    """Lower the thresholds so a small synthetic ref is treated as chunkable and a few
    hundred rows split into MANY row-group batches (exercises the streaming path)."""
    monkeypatch.setattr(table_io, "chunk_threshold_bytes", lambda: 1, raising=True)
    monkeypatch.setattr(table_io, "chunk_rows", lambda: 50, raising=True)


@pytest.fixture
def batch_spy(monkeypatch):
    """Spy on the DRY row-group iterator to prove the chunked path actually streamed in
    batches and never held the whole frame (max batch rows <= chunk size)."""
    rec = {"invocations": 0, "batches": 0, "max_rows": 0}
    orig = table_io.iter_ref_batches

    def spy(ref, **kw):
        rec["invocations"] += 1
        for b in orig(ref, **kw):
            rec["batches"] += 1
            rec["max_rows"] = max(rec["max_rows"], len(b))
            yield b

    monkeypatch.setattr(table_io, "iter_ref_batches", spy, raising=True)
    return rec


def _ctx() -> OpContext:
    return OpContext(expr=ExprEngine(),
                     extra={"run_id": "r", "step_id": "s", "_current_op_id": "op"})


def _sample(n: int = 300) -> pd.DataFrame:
    """Generic columns; exact-representable floats so float sums are bit-exact (parity)."""
    shops = [80006, 83999, 81000]
    regions = ["north", "south"]
    return pd.DataFrame([
        {
            "shop": shops[i % 3],
            "amount": float(100 + (i % 50)),
            "cost": float(40 + (i % 30)),
            "region": regions[i % 2],
        }
        for i in range(n)
    ])


def _locale_sample(n: int = 240) -> pd.DataFrame:
    """A column of THOUSAND-SEPARATED string numbers (the real-export shape) + a null
    group key — exercises locale coercion + dropna=False in the chunked aggregate."""
    shops = ["80006", "83999", None]
    return pd.DataFrame([
        {"shop": shops[i % 3], "rev": f"{1000 + i:,}", "qty": i % 7}
        for i in range(n)
    ])


def _spill(df: pd.DataFrame, name: str = "in") -> dict:
    return tt.spill_frame(df, run_id="r", step_id="s", name=name)


def _run(coro):
    return asyncio.run(coro)


# ── op-level parity: filter / derive / aggregate ──────────────────────────────

def test_chunked_filter_parity(fake_s3, force_chunk):
    df = _sample()
    ref = _spill(df)
    params = {"rules": [{"type": "keep_rows", "match": "all",
                         "conditions": [{"column": "amount", "op": ">=", "value": "120"}]}]}
    full = _run(transform.execute(params, tt.resolve_ref(ref), _ctx()))
    chunked_ref = _run(transform.execute(params, ref, _ctx()))
    assert tt.is_table_ref(chunked_ref)  # filter streamed to a NEW ref, not a frame
    chunked = tt.resolve_ref(chunked_ref)
    pd.testing.assert_frame_equal(
        chunked.reset_index(drop=True), full.reset_index(drop=True))


def test_chunked_derive_parity(fake_s3, force_chunk):
    df = _sample()
    ref = _spill(df)
    params = {"derivations": [
        {"as": "margin", "expr": "amount - cost", "_vec": {"op": "-", "left": "amount", "right": "cost"}}
    ]}
    full = _run(derive_column.execute(params, tt.resolve_ref(ref), _ctx()))
    chunked_ref = _run(derive_column.execute(params, ref, _ctx()))
    assert tt.is_table_ref(chunked_ref)
    chunked = tt.resolve_ref(chunked_ref)
    pd.testing.assert_frame_equal(
        chunked.reset_index(drop=True), full.reset_index(drop=True))


def test_chunked_literal_lookup_inferred_from_legacy_map(fake_s3, force_chunk):
    """An old saved LLM `.map()` spec is upgraded before the chunkability gate."""
    df = pd.DataFrame({"Ca": (["Ca 1", "Ca 2", "Off"] * 100)})
    ref = _spill(df)
    params = {"derivations": [{
        "as": "Mã ca",
        "expr": "col['Ca'].map({'Ca 1':'BO_0815','Ca 2':'CA29'})",
    }]}
    full = _run(derive_column.execute(params, tt.resolve_ref(ref), _ctx()))
    chunked_ref = _run(derive_column.execute(params, ref, _ctx()))
    assert tt.is_table_ref(chunked_ref)
    chunked = tt.resolve_ref(chunked_ref)
    pd.testing.assert_frame_equal(
        chunked.reset_index(drop=True), full.reset_index(drop=True), check_dtype=False)


def test_chunked_derive_string_source_int_then_decimal_is_float64(fake_s3, force_chunk):
    """``read_large_table`` yields all-STRING columns; the ``_vec`` derive num()-coerces
    them. A 0-row probe of all-string columns infers the derived column as int64, so the
    output Parquet schema locked int64 — then a LATER chunk's decimal (e.g. 110.81) raised
    'Float value … truncated converting to int64' (the live 516MB run's transform_3_derive
    crash). The derived column must be float64 across every batch (materialized parity).
    The prior fixture used ``float(...)`` source columns, so this drift never reproduced."""
    rows = [
        {"shop": str(80006 + i % 3),
         "amount": (f"{100 + i}" if i < 60 else f"{100 + i}.81"),  # whole, then decimals
         "cost": "40"}
        for i in range(150)  # >2 batches at chunk_rows=50; decimals land in a LATER batch
    ]
    df = pd.DataFrame(rows)
    assert pd.api.types.is_string_dtype(df["amount"])  # all-string source, like read_large_table
    ref = _spill(df)
    params = {"derivations": [
        {"as": "margin", "expr": "num(amount) - num(cost)",
         "_vec": {"op": "-", "left": "amount", "right": "cost"}}
    ]}
    full = _run(derive_column.execute(params, tt.resolve_ref(ref), _ctx()))
    chunked_ref = _run(derive_column.execute(params, ref, _ctx()))  # must NOT truncate-crash
    assert tt.is_table_ref(chunked_ref)
    chunked = tt.resolve_ref(chunked_ref)
    assert str(chunked["margin"].dtype) == "float64"  # not int64 → no truncation
    # Compare VALUES, not dtype: the chunked Parquet round-trip yields numpy float64 while
    # the materialized num() on a StringDtype source yields nullable Float64 — same numbers
    # (the downstream aggregate sums them identically); only the representation differs.
    pd.testing.assert_frame_equal(
        chunked.reset_index(drop=True), full.reset_index(drop=True), check_dtype=False)


_AGG_PARAMS = {
    "group_by": ["shop"],
    "aggregations": [
        {"field": "amount", "func": "sum", "as": "amt_sum"},
        {"field": "cost", "func": "sum", "as": "cost_sum"},
        {"field": "amount", "func": "count", "as": "n"},
        {"field": "amount", "func": "mean", "as": "amt_mean"},
        {"field": "cost", "func": "min", "as": "cost_min"},
        {"field": "cost", "func": "max", "as": "cost_max"},
    ],
}


def test_chunked_aggregate_parity(fake_s3, force_chunk):
    df = _sample()
    ref = _spill(df)
    full = _run(aggregate.execute(_AGG_PARAMS, tt.resolve_ref(ref), _ctx()))
    chunked = _run(aggregate.execute(_AGG_PARAMS, ref, _ctx()))
    assert isinstance(chunked, pd.DataFrame)  # aggregate output is small → a frame
    pd.testing.assert_frame_equal(
        chunked.reset_index(drop=True), full.reset_index(drop=True))


def test_chunked_aggregate_locale_numbers_and_null_key_parity(fake_s3, force_chunk):
    # rev is thousand-separated strings (needs locale coercion); a None shop key must be
    # KEPT (dropna=False) and combined into ONE group across batches.
    df = _locale_sample()
    ref = _spill(df)
    params = {"group_by": ["shop"], "aggregations": [
        {"field": "rev", "func": "sum", "as": "rev_sum"},
        {"field": "rev", "func": "mean", "as": "rev_mean"},
        {"field": "qty", "func": "max", "as": "qty_max"},
    ]}
    full = _run(aggregate.execute(params, tt.resolve_ref(ref), _ctx()))
    chunked = _run(aggregate.execute(params, ref, _ctx()))
    pd.testing.assert_frame_equal(
        chunked.reset_index(drop=True), full.reset_index(drop=True))
    # the null-key group survived (3 distinct keys incl. NaN)
    assert len(chunked) == 3


def test_chunked_global_aggregate_parity(fake_s3, force_chunk):
    df = _sample()
    ref = _spill(df)
    params = {"group_by": [], "aggregations": [
        {"field": "amount", "func": "sum", "as": "grand"},
        {"field": "amount", "func": "count", "as": "rows"},
        {"field": "amount", "func": "mean", "as": "avg"},
    ]}
    full = _run(aggregate.execute(params, tt.resolve_ref(ref), _ctx()))
    chunked = _run(aggregate.execute(params, ref, _ctx()))
    pd.testing.assert_frame_equal(
        chunked.reset_index(drop=True), full.reset_index(drop=True))


# ── chunked path is genuinely taken + peak is bounded ─────────────────────────

def test_chunked_path_is_taken_and_bounded(fake_s3, force_chunk, batch_spy):
    df = _sample(300)
    ref = _spill(df)
    _run(aggregate.execute(_AGG_PARAMS, ref, _ctx()))
    # multiple row-group batches were iterated, and no batch held the whole frame.
    assert batch_spy["batches"] >= 2, batch_spy
    assert 0 < batch_spy["max_rows"] <= 50, batch_spy  # <= chunk_rows, never 300


def test_chunked_filter_uses_row_groups(fake_s3, force_chunk, batch_spy):
    df = _sample(300)
    ref = _spill(df)
    _run(transform.execute(
        {"rules": [{"type": "keep_rows", "conditions": [{"column": "amount", "op": ">=", "value": "120"}]}]},
        ref, _ctx()))
    assert batch_spy["batches"] >= 2
    assert 0 < batch_spy["max_rows"] <= 50


def test_resolve_ref_not_called_in_chunked_aggregate(fake_s3, force_chunk, monkeypatch):
    """The chunked path must NOT materialize the whole frame via resolve_ref."""
    ref = _spill(_sample())
    calls = {"n": 0}
    orig = tt.resolve_ref
    monkeypatch.setattr(tt, "resolve_ref",
                        lambda *a, **k: (calls.__setitem__("n", calls["n"] + 1), orig(*a, **k))[1])
    _run(aggregate.execute(_AGG_PARAMS, ref, _ctx()))
    assert calls["n"] == 0  # streamed via iter_ref_batches, never whole-frame resolve


# ── empty-result + empty-input edges keep columns / parity ────────────────────

def test_chunked_filter_all_dropped_preserves_columns(fake_s3, force_chunk):
    df = _sample()
    ref = _spill(df)
    # condition matches NOTHING → 0 rows, but columns must survive (empty-frame invariant)
    params = {"rules": [{"type": "keep_rows",
                         "conditions": [{"column": "amount", "op": ">", "value": "100000"}]}]}
    chunked_ref = _run(transform.execute(params, ref, _ctx()))
    out = tt.resolve_ref(chunked_ref)
    assert len(out) == 0
    assert list(out.columns) == ["shop", "amount", "cost", "region"]


def test_chunked_aggregate_empty_input_falls_back(fake_s3, force_chunk):
    empty = pd.DataFrame({"shop": pd.Series([], dtype="int64"),
                          "amount": pd.Series([], dtype="float64")})
    ref = _spill(empty)
    params = {"group_by": [], "aggregations": [{"field": "amount", "func": "sum", "as": "s"}]}
    # 0-row ref → chunked returns None → op materializes → exact parity with full path
    out = _run(aggregate.execute(params, ref, _ctx()))
    assert len(out) == 1 and out.loc[0, "s"] == 0.0


# ── fallback: non-chunkable shapes keep the materialized path (no regression) ──

def test_dedupe_rule_falls_back_to_materialized(fake_s3, force_chunk):
    df = pd.DataFrame({"k": [1, 1, 2, 2, 3], "v": [1.0, 1.0, 2.0, 2.0, 3.0]})
    ref = _spill(df)
    params = {"rules": [{"type": "dedupe", "key": ["k"]}]}
    # dedupe needs the whole frame → not chunkable → materialized → returns a FRAME
    out = _run(transform.execute(params, ref, _ctx()))
    assert isinstance(out, pd.DataFrame)
    assert out["k"].tolist() == [1, 2, 3]


def test_perrow_derive_falls_back_to_materialized(fake_s3, force_chunk):
    df = _sample(120)
    ref = _spill(df)
    # no ``_vec`` → per-row expr derive → not chunkable → materialized FRAME
    params = {"derivations": [{"as": "margin", "expr": "amount - cost"}]}
    out = _run(derive_column.execute(params, ref, _ctx()))
    assert isinstance(out, pd.DataFrame)
    assert "margin" in out.columns
    assert out["margin"].tolist() == (df["amount"] - df["cost"]).tolist()


def test_nunique_aggregate_falls_back_parity(fake_s3, force_chunk):
    df = _sample()
    ref = _spill(df)
    params = {"group_by": ["shop"], "aggregations": [
        {"field": "region", "func": "nunique", "as": "regions"},
    ]}
    full = _run(aggregate.execute(params, tt.resolve_ref(ref), _ctx()))
    out = _run(aggregate.execute(params, ref, _ctx()))  # nunique → materialized fallback
    pd.testing.assert_frame_equal(out.reset_index(drop=True), full.reset_index(drop=True))


# ── end-to-end interpreter: fetch->filter->derive->aggregate (chunked == full) ─

def _report_spec() -> dict:
    return {
        "skill_id": "an_report", "name": "An Báo Cáo", "skill_type": "transform",
        "mission": "Lọc → tính biên lợi nhuận → tổng hợp theo shop.",
        "inputs": [{"name": "rows", "type": "table", "source": "skill"}],
        "outputs": [{"name": "report", "type": "table"}],
        "operations": [
            {"id": "op_filter", "kind": "transform", "input_ref": "rows",
             "params": {"rules": [{"type": "keep_rows", "match": "all",
                        "conditions": [{"column": "amount", "op": ">=", "value": "120"}]}]}},
            {"id": "op_derive", "kind": "derive_column", "input_ref": "op_filter",
             "params": {"derivations": [{"as": "margin", "expr": "amount - cost",
                        "_vec": {"op": "-", "left": "amount", "right": "cost"}}]}},
            {"id": "op_agg", "kind": "aggregate", "input_ref": "op_derive",
             "params": {"group_by": ["shop"], "aggregations": [
                 {"field": "margin", "func": "sum", "as": "margin_total"},
                 {"field": "amount", "func": "count", "as": "n"},
                 {"field": "margin", "func": "mean", "as": "margin_avg"},
             ]}},
        ],
        "acceptance_criteria": [{"id": "AC-1", "kind": "output_schema", "expect": "report"}],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "test", "confidence": 1.0},
        "version": 1,
    }


def test_interpreter_e2e_chunked_equals_materialized(fake_s3, force_chunk):
    df = _sample(300)
    spec = _report_spec()
    extra = {"run_id": "r", "step_id": "an_report"}

    # Materialized oracle: a small FRAME input → every op runs the full-frame path.
    full = _run(Interpreter().run_skill_spec(
        spec, {"rows": df.copy()}, extra=dict(extra), validate=False))
    full_report = full.outputs["report"]

    # Chunked: a LARGE Parquet ref input → filter+derive stream to refs, aggregate streams.
    ref = _spill(df, name="rows")
    chunked = _run(Interpreter().run_skill_spec(
        spec, {"rows": ref}, extra=dict(extra), validate=False))
    chunked_report = chunked.outputs["report"]

    # Intermediate ops streamed to refs (proves no full materialization mid-pipeline);
    # the terminal aggregate is a small frame.
    assert tt.is_table_ref(chunked.op_outputs["op_filter"])
    assert tt.is_table_ref(chunked.op_outputs["op_derive"])
    assert isinstance(chunked_report, pd.DataFrame)

    pd.testing.assert_frame_equal(
        chunked_report.reset_index(drop=True), full_report.reset_index(drop=True))


# ── read_large_table gateway: CSV/TSV → Parquet TableRef, value-parity ─────────

def _write(path: str, text: str, encoding: str) -> None:
    with open(path, "w", encoding=encoding, newline="") as f:
        f.write(text)


def test_read_large_table_utf8_value_parity(fake_s3):
    d = tempfile.mkdtemp()
    src = os.path.join(d, "in.csv")
    text = "shop,amount,cost\n" + "".join(
        f"{80006 + (i % 3)},{100 + i},{40 + i}\n" for i in range(200))
    _write(src, text, "utf-8")

    ref = table_io.read_large_table(src, kind="csv", run_id="r", step_id="s", name="fetch")
    assert tt.is_table_ref(ref) and ref["format"] == "parquet"
    got = tt.resolve_ref(ref)
    want = read_csv_robust(src)
    assert list(got.columns) == list(want.columns)
    assert len(got) == len(want) == 200
    # value parity (stringified to sidestep int64/Int64 nuance through Parquet)
    pd.testing.assert_frame_equal(
        got.astype(str).reset_index(drop=True), want.astype(str).reset_index(drop=True))


def test_read_large_table_utf16_tab_value_parity(fake_s3):
    d = tempfile.mkdtemp()
    src = os.path.join(d, "in_u16.tsv")
    text = "shop\tamount\tnote\n" + "".join(
        f"{80006 + (i % 2)}\t{1000 + i}\tx{i % 4}\n" for i in range(150))
    _write(src, text, "utf-16")  # BOM + utf-16-LE — the tax BI export shape

    ref = table_io.read_large_table(src, kind="tsv", run_id="r", step_id="s", name="fetch")
    got = tt.resolve_ref(ref)
    want = read_csv_robust(src)  # the pandas detector reads utf-16/TAB
    assert list(got.columns) == list(want.columns) == ["shop", "amount", "note"]
    assert len(got) == len(want) == 150
    pd.testing.assert_frame_equal(
        got.astype(str).reset_index(drop=True), want.astype(str).reset_index(drop=True))


# ── load_download_frame run-path: large → ref, small → frame ──────────────────

def test_load_download_frame_large_csv_returns_ref(fake_s3, monkeypatch):
    text = "shop,amount\n" + "".join(f"{80006 + (i % 3)},{100 + i}\n" for i in range(300))

    def _fake_stream(store, key, dest):
        with open(dest, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return len(text)

    monkeypatch.setattr(artifact_data, "_stream_object_to_file", _fake_stream, raising=True)
    monkeypatch.setattr(table_io, "read_large_threshold_bytes", lambda: 1, raising=True)

    out = artifact_data.load_download_frame(
        None, minio_key="runs/r/dl/big.csv", run_id="r", step_id="op1")
    assert tt.is_table_ref(out)  # large CSV streamed to a TableRef (never a full frame)
    got = tt.resolve_ref(out)
    assert list(got.columns) == ["shop", "amount"] and len(got) == 300


def test_load_download_frame_small_csv_returns_frame(fake_s3, monkeypatch):
    text = "shop,amount\n80006,100\n83999,200\n"

    def _fake_stream(store, key, dest):
        with open(dest, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return len(text)

    monkeypatch.setattr(artifact_data, "_stream_object_to_file", _fake_stream, raising=True)
    monkeypatch.setattr(table_io, "read_large_threshold_bytes", lambda: 10_000_000, raising=True)

    out = artifact_data.load_download_frame(
        None, minio_key="runs/r/dl/small.csv", run_id="r", step_id="op1")
    assert isinstance(out, pd.DataFrame)  # below threshold → exact pandas path (parity)
    assert out["shop"].tolist() == [80006, 83999]


# ── read_large_table BOUNDED on a REAL-size file (the gap the small fixture missed) ──
# Root cause: polars ``scan_csv(infer_schema_length=None).sink_parquet`` did NOT truly
# stream at 500MB+ (whole-file schema inference + non-streaming collect) → exit137 OOM on a
# 2Gi worker loading a 516MB CSV. The reviewer's memory test used a ~hundreds-row fixture,
# so peak stayed tiny and the OOM never reproduced. These tests run a GENUINELY large file
# and assert peak RSS stays bounded to ~one chunk (delta well under the full-frame size).

# Self-contained child: converts ONE CSV in a FRESH interpreter and reports its peak RSS
# (Linux ``VmHWM``, macOS ``ru_maxrss``). A spawned child starts clean, so an in-process
# high-water mark from a prior test can't mask the result. The test runs this for a SMALL and a LARGE file and
# compares: a bounded (chunked) read's peak grows only sub-linearly with file size (the
# allocator's retained high-water creeps a little with more chunks), whereas an unbounded
# whole-file read would scale ~linearly with the data (hundreds of MB more) — the OOM.
_MEM_CHILD = r"""
import sys, json, resource
csv_path, chunk_n, parquet_out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
import pyarrow.parquet as pq  # noqa: F401
from services.runtime.perf.table_io import _csv_to_parquet_bounded

def _maxrss_mb():
    # Peak RSS of THIS process image only. On Linux ``ru_maxrss`` is NOT that: exec()
    # folds the pre-exec mm's high-water mark into ``signal->maxrss`` (fs/exec.c
    # exec_mmap → setmax_mm_hiwater_rss), and CPython spawns via vfork, whose pre-exec mm
    # IS the parent's — so the child reported the multi-GB xdist worker's peak (#1576:
    # 2646MB on EKS). ``VmHWM`` is the high-water of the mm created by exec, i.e. ours.
    try:
        with open("/proc/self/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024  # kB
    except OSError:
        pass
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS (no /proc): ru_maxrss is per-process and in bytes (Linux: kilobytes).
    return rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024

rows, cols = _csv_to_parquet_bounded(
    csv_path, parquet_out, sep=",", encoding="utf-8", chunk_n=chunk_n)
peak = _maxrss_mb()
pqrows = pq.ParquetFile(parquet_out).metadata.num_rows
print(json.dumps({"rows": rows, "ncols": len(cols), "pqrows": pqrows, "peak_mb": peak}))
"""


def _run_mem_child(csv_path, parquet_out) -> dict:
    """Run the converter in a FRESH subprocess and return its reported peak-RSS metrics."""
    proc = subprocess.run(
        [sys.executable, "-c", _MEM_CHILD, str(csv_path), "50000", str(parquet_out)],
        cwd=str(_REPO_ROOT), capture_output=True, text=True, timeout=600,
    )
    assert proc.returncode == 0, f"child failed:\nSTDOUT={proc.stdout}\nSTDERR={proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _generate_csv(path: str, header: list[str], target_bytes: int) -> int:
    """Write a clean comma-CSV of ~``target_bytes`` and return the data-row count. Values
    carry NO embedded commas (numeric cols + underscore/x-padded text), so the file is an
    unambiguous N-column table. Written in 50k-row batches → generation memory stays bounded."""
    pad = "x" * 80  # widens each row cheaply so the file reaches size with fewer rows
    written = len(",".join(header) + "\n")
    r = 0
    batch: list[str] = []
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(",".join(header) + "\n")
        while written < target_bytes:
            note = f"row_{r}_payload_{pad}_{r % 9973}"
            line = (
                f"{80006 + r % 97},{100000 + r},{r % 100000:05d},"
                f"category_{r % 50},{(r * 13) % 999999},{r % 1000}.{r % 100:02d},"
                f"2026-{(r % 12) + 1:02d}-{(r % 28) + 1:02d},{note}\n"
            )
            batch.append(line)
            written += len(line)
            r += 1
            if len(batch) >= 50_000:
                f.write("".join(batch))
                batch.clear()
        if batch:
            f.write("".join(batch))
    return r


def test_read_large_table_memory_bounded_on_large_file(tmp_path):
    header = ["shop", "txn_id", "code", "category", "amount", "ratio", "period", "note"]
    # A SMALL (~30MB) and a LARGE (~220MB) file — same shape, ~7× the data. A FULL pandas
    # read of the large one (object/string columns) would need ~1GB+ of RAM (the 2Gi OOM);
    # the chunked path must hold ~one 50k-row chunk, so its peak grows only sub-linearly.
    small = tmp_path / "small.csv"
    n_small = _generate_csv(str(small), header, 30 * 1024 * 1024)
    big = tmp_path / "large.csv"
    n_big = _generate_csv(str(big), header, 220 * 1024 * 1024)
    big_size_mb = big.stat().st_size / (1024 * 1024)
    assert big_size_mb > 180, f"fixture not large enough: {big_size_mb:.0f}MB"

    small_info = _run_mem_child(small, tmp_path / "small.parquet")
    big_info = _run_mem_child(big, tmp_path / "large.parquet")

    # 1) NO DATA LOSS — Parquet row count == CSV data-row count (both files).
    assert big_info["rows"] == n_big, big_info
    assert big_info["pqrows"] == n_big, big_info
    assert big_info["ncols"] == len(header), big_info
    assert small_info["rows"] == n_small, small_info
    assert small_info["pqrows"] == n_small, small_info

    # 2) ABSOLUTE CEILING — the large read's peak stays a few hundred MB, FAR under the 2Gi
    #    worker it used to OOM. An unbounded whole-file read would need ~1GB+ (or OOM the
    #    child → non-zero exit, also failing). 1024MB leaves margin for allocator slack.
    assert big_info["peak_mb"] < 1024, big_info

    # 3) FILE-SIZE INDEPENDENCE — a ~7× larger file raises peak by only a bounded constant
    #    (the allocator's retained high-water creeping over more chunks), NOT proportionally
    #    to the data. An unbounded read would scale ~linearly (≈ +900MB here) → far past
    #    this bound. THIS is the property the small (~hundreds-row) fixture never exercised.
    peak_growth = big_info["peak_mb"] - small_info["peak_mb"]
    assert peak_growth < 450, {"growth_mb": peak_growth, "small": small_info, "big": big_info}


def test_read_large_table_column_projected_parity(fake_s3):
    """Chunked read result == a reference full pandas read, after a column-PROJECTED
    resolve (the shape downstream ops actually read)."""
    d = tempfile.mkdtemp()
    try:
        src = os.path.join(d, "in.csv")
        text = "shop,amount,cost,note\n" + "".join(
            f"{80006 + (i % 3)},{100 + i},{40 + i},n{i % 5}\n" for i in range(500))
        _write(src, text, "utf-8")
        ref = table_io.read_large_table(src, kind="csv", run_id="r", step_id="s")
        got = tt.resolve_ref(ref, columns=["shop", "cost"])  # projection
        want = read_csv_robust(src)[["shop", "cost"]]
        assert list(got.columns) == ["shop", "cost"]
        pd.testing.assert_frame_equal(
            got.astype(str).reset_index(drop=True),
            want.astype(str).reset_index(drop=True))
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def test_read_large_table_header_only_preserves_columns(fake_s3):
    """A 0-data-row file still produces a valid 0-row Parquet TableRef carrying its column
    schema (empty-frame-columns invariant) — no crash on ``pq.ParquetFile``."""
    d = tempfile.mkdtemp()
    try:
        src = os.path.join(d, "empty.csv")
        _write(src, "shop,amount,note\n", "utf-8")
        ref = table_io.read_large_table(src, kind="csv", run_id="r", step_id="s")
        assert ref["rows"] == 0
        got = tt.resolve_ref(ref)
        assert list(got.columns) == ["shop", "amount", "note"]
        assert len(got) == 0
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def test_csv_to_parquet_bounded_rowcount_and_string_schema(tmp_path):
    """Direct (no-S3) guard: many small chunks → MANY row groups (proves the never-whole-
    frame write), exact row count (no data loss), and a locked all-``string`` schema."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    src = tmp_path / "in.csv"
    src.write_text(
        "a,b,c\n" + "".join(f"{i},{i * 2},x{i}\n" for i in range(1234)), encoding="utf-8")
    out = tmp_path / "out.parquet"
    rows, cols = table_io._csv_to_parquet_bounded(
        str(src), str(out), sep=",", encoding="utf-8", chunk_n=100)
    assert rows == 1234
    assert cols == ["a", "b", "c"]
    pf = pq.ParquetFile(str(out))
    assert pf.metadata.num_rows == 1234        # no data loss
    assert pf.num_row_groups >= 12             # 1234 / 100 → chunked write (not one frame)
    assert all(pa.types.is_string(f.type) for f in pf.schema_arrow)  # locked str schema


def test_csv_to_parquet_bounded_preserves_text_fidelity(tmp_path):
    """``dtype=str`` keeps values verbatim: a leading-zero code is NOT coerced to an int
    (the old polars ``infer_schema_length`` would drop the zeros) and a thousands-separated
    number is preserved for downstream locale-aware coercion (``to_numeric_locale``)."""
    import pyarrow.parquet as pq

    src = tmp_path / "in.tsv"
    # TAB-separated so the comma in "1,234" stays inside the value (not a delimiter).
    src.write_text("code\tamount\n00123\t1,234\n00045\t2,000\n", encoding="utf-8")
    out = tmp_path / "out.parquet"
    rows, cols = table_io._csv_to_parquet_bounded(
        str(src), str(out), sep="\t", encoding="utf-8", chunk_n=1)
    assert rows == 2 and cols == ["code", "amount"]
    back = pq.read_table(str(out)).to_pandas()
    assert back["code"].tolist() == ["00123", "00045"]    # leading zeros preserved
    assert back["amount"].tolist() == ["1,234", "2,000"]  # locale number kept verbatim
