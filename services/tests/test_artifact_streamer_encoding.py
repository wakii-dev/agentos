"""Report-output encoding/format tests — Vietnamese must survive to Excel.

The bug: report artifacts named ``*.xlsx`` were actually CSV text (the
materialize loop always called ``stream_frame_to_csv`` + ``content_type=text/csv``
regardless of filename) AND that CSV had no BOM, so Excel double-click decoded it
with the system/ANSI codepage → Vietnamese mojibake. The fix writes a REAL xlsx
for ``.xlsx`` outputs, utf-8-sig (BOM) for ``.csv``, and dispatches by the
filename extension with the matching ``content_type``.

Hermetic — no live MinIO. A tiny in-memory fake S3 is monkeypatched in at
``services.infra.s3_client.get_s3_client`` (the single seam the streamer routes
through) and CAPTURES the uploaded bytes + the ``ExtraArgs.ContentType``, so we
assert on the EXACT bytes that would land in object storage. ``moto`` is
deliberately not used (not a dependency).

PG-only harness: the conftest binds a per-test Postgres DB, but these tests touch
no DB — the dispatch test uses a recording fake store.
"""
from __future__ import annotations

import io
import zipfile

import pandas as pd
import pytest

# A frame whose HEADERS and VALUES are Vietnamese with diacritics — exactly the
# content that mojibaked. 'Cửa hàng Đà Nẵng' exercises combining marks + Đ/ă.
VN_HEADERS = ["Mã shop", "sum_Lãi gộp", "Tên cửa hàng"]
VN_VALUE = "Cửa hàng Đà Nẵng"


def _vn_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Mã shop": ["10108", "20210"],
            "sum_Lãi gộp": [1234567, 7654321],
            "Tên cửa hàng": [VN_VALUE, "Cửa hàng Hà Nội"],
        }
    )


# ── In-memory fake S3 (captures bytes + content_type) ────────────────────────


class _FakeS3:
    """Minimal S3 stand-in. ``upload_file`` reads the temp file the streamer wrote
    (still present during the call — unlinked only in the streamer's ``finally``)
    and records ``key -> (bytes, content_type)`` so a test can assert on the exact
    object bytes + the declared content_type."""

    def __init__(self) -> None:
        self.store: dict[str, tuple[bytes, str | None]] = {}
        self.uploads: list[tuple[str, str, bytes, str | None]] = []

    # boto3 signature: upload_file(Filename, Bucket, Key, ExtraArgs=None, ...).
    def upload_file(self, filename, bucket, key, ExtraArgs=None, **_kw) -> None:
        with open(filename, "rb") as f:
            data = f.read()
        ct = (ExtraArgs or {}).get("ContentType")
        self.store[key] = (data, ct)
        self.uploads.append((bucket, key, data, ct))


@pytest.fixture
def fake_s3(monkeypatch):
    """Configure S3 env (so the streamer's endpoint+bucket gate passes) and route
    ``get_s3_client`` to the in-memory fake."""
    monkeypatch.setenv("AGENTOS_S3_ENDPOINT", "http://fake-minio:9000")
    monkeypatch.setenv("AGENTOS_S3_BUCKET", "agentos-artifacts")
    fake = _FakeS3()
    monkeypatch.setattr("services.infra.s3_client.get_s3_client", lambda: fake)
    return fake


# ── D1: real xlsx writer ─────────────────────────────────────────────────────


def test_stream_frame_to_xlsx_is_real_zip_and_roundtrips_vietnamese(fake_s3):
    """stream_frame_to_xlsx writes a REAL xlsx (zip magic 'PK'), declares the xlsx
    content_type, and openpyxl/pandas reads back the Vietnamese headers+values
    EXACTLY (no mojibake)."""
    from services.runtime.perf.artifact_streamer import stream_frame_to_xlsx

    size = stream_frame_to_xlsx(_vn_frame(), key="runs/r1/s1/bao_cao.xlsx")

    assert size is not None and size > 0
    data, ct = fake_s3.store["runs/r1/s1/bao_cao.xlsx"]
    assert size == len(data)
    # Real .xlsx is a zip → magic bytes 'PK', and a valid zip container.
    assert data[:2] == b"PK"
    assert zipfile.is_zipfile(io.BytesIO(data))
    # content_type is the xlsx MIME, NOT text/csv.
    assert ct == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    # Round-trip: columns + the Vietnamese value survive byte-exact.
    back = pd.read_excel(io.BytesIO(data), engine="openpyxl")
    assert list(back.columns) == VN_HEADERS
    assert back["Tên cửa hàng"].iloc[0] == VN_VALUE
    assert back["Mã shop"].iloc[0] in ("10108", 10108)  # str/int tolerant


# ── D2: csv writer now emits a UTF-8 BOM ─────────────────────────────────────


def test_stream_frame_to_csv_has_utf8_bom_and_decodes_vietnamese(fake_s3):
    """stream_frame_to_csv writes utf-8-sig (leading BOM b'\\xef\\xbb\\xbf') so Excel
    auto-detects UTF-8, declares 'text/csv; charset=utf-8', and the bytes decode
    back to the exact Vietnamese."""
    from services.runtime.perf.artifact_streamer import stream_frame_to_csv

    size = stream_frame_to_csv(_vn_frame(), key="runs/r1/s1/bao_cao.csv")

    assert size is not None and size > 0
    data, ct = fake_s3.store["runs/r1/s1/bao_cao.csv"]
    assert size == len(data)
    # UTF-8 BOM is the first three bytes.
    assert data[:3] == b"\xef\xbb\xbf"
    assert ct == "text/csv; charset=utf-8"
    # utf-8-sig strips the BOM and yields the exact Vietnamese header + value.
    text = data.decode("utf-8-sig")
    assert "Mã shop" in text
    assert "sum_Lãi gộp" in text
    assert VN_VALUE in text
    # Sanity: it is NOT an xlsx zip.
    assert data[:2] != b"PK"


# ── no-S3 → None (both writers) ──────────────────────────────────────────────


def test_writers_return_none_when_no_s3(monkeypatch):
    """With no object store configured both writers skip and return None (the prior
    behaviour), and never touch the S3 client."""
    monkeypatch.delenv("AGENTOS_S3_ENDPOINT", raising=False)
    monkeypatch.delenv("AGENTOS_S3_BUCKET", raising=False)

    def _boom():  # pragma: no cover - must never be called
        raise AssertionError("get_s3_client must not be called when S3 is unset")

    monkeypatch.setattr("services.infra.s3_client.get_s3_client", _boom)

    from services.runtime.perf.artifact_streamer import (
        stream_frame_to_csv,
        stream_frame_to_xlsx,
    )

    assert stream_frame_to_csv(_vn_frame(), key="k.csv") is None
    assert stream_frame_to_xlsx(_vn_frame(), key="k.xlsx") is None


# ── D3: dispatch by filename extension (E2E through the materialize loop) ────


class _RecordingStore:
    """Records add_artifact kwargs so the dispatch test can assert the content_type
    the loop chose for each filename."""

    def __init__(self) -> None:
        self.artifacts: list[dict] = []

    def add_artifact(self, run_id, filename, key, *, content_type, size_bytes) -> None:
        self.artifacts.append(
            {
                "run_id": run_id,
                "filename": filename,
                "key": key,
                "content_type": content_type,
                "size_bytes": size_bytes,
            }
        )


def _report_artifact(filename: str):
    from services.runtime.operations.base import ReportArtifact

    frame = _vn_frame()
    return ReportArtifact(
        format="xlsx" if filename.endswith((".xlsx", ".xls")) else "csv",
        filename=filename,
        columns=list(frame.columns),
        row_count=int(len(frame)),
        frame=frame,
    )


def test_dispatch_xlsx_filename_routes_to_xlsx_writer(fake_s3):
    """A ``.xlsx`` output routes to the xlsx writer (real zip bytes) and records the
    xlsx content_type on the artifact."""
    from services.runtime.specs.run_skill_spec_exec import _materialize_report_artifacts

    store = _RecordingStore()
    outputs = {"out": _report_artifact("bao_cao_loi_nhuan.xlsx")}

    written = _materialize_report_artifacts(
        outputs, run_id="run-xlsx", step_id="step-1", store=store
    )

    assert written == ["bao_cao_loi_nhuan.xlsx"]
    assert len(store.artifacts) == 1
    rec = store.artifacts[0]
    assert rec["filename"] == "bao_cao_loi_nhuan.xlsx"
    assert rec["content_type"] == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    # Trace the bytes across the boundary: the object at that key is a REAL xlsx.
    data, ct = fake_s3.store[rec["key"]]
    assert data[:2] == b"PK"
    assert zipfile.is_zipfile(io.BytesIO(data))
    assert ct == rec["content_type"]
    assert rec["size_bytes"] == len(data)
    # And the Vietnamese round-trips out of the stored object.
    back = pd.read_excel(io.BytesIO(data), engine="openpyxl")
    assert back["Tên cửa hàng"].iloc[0] == VN_VALUE


def test_dispatch_csv_filename_routes_to_csv_writer(fake_s3):
    """A ``.csv`` output routes to the csv writer (utf-8-sig BOM) and records
    'text/csv; charset=utf-8'."""
    from services.runtime.specs.run_skill_spec_exec import _materialize_report_artifacts

    store = _RecordingStore()
    outputs = {"out": _report_artifact("bao_cao.csv")}

    written = _materialize_report_artifacts(
        outputs, run_id="run-csv", step_id="step-1", store=store
    )

    assert written == ["bao_cao.csv"]
    assert len(store.artifacts) == 1
    rec = store.artifacts[0]
    assert rec["content_type"] == "text/csv; charset=utf-8"
    data, ct = fake_s3.store[rec["key"]]
    assert data[:3] == b"\xef\xbb\xbf"  # BOM
    assert ct == rec["content_type"]
    assert rec["size_bytes"] == len(data)
    assert VN_VALUE in data.decode("utf-8-sig")


def test_dispatch_default_filename_is_csv(fake_s3):
    """A ReportArtifact with NO filename defaults to ``{name}.csv`` → csv writer +
    csv content_type (the legacy default stays CSV, now with a BOM)."""
    from services.runtime.operations.base import ReportArtifact
    from services.runtime.specs.run_skill_spec_exec import _materialize_report_artifacts

    frame = _vn_frame()
    art = ReportArtifact(
        format="csv", filename=None, columns=list(frame.columns),
        row_count=int(len(frame)), frame=frame,
    )
    store = _RecordingStore()

    written = _materialize_report_artifacts(
        {"ket_qua": art}, run_id="run-def", step_id="step-1", store=store
    )

    assert written == ["ket_qua.csv"]
    assert store.artifacts[0]["content_type"] == "text/csv; charset=utf-8"
    data, _ = fake_s3.store[store.artifacts[0]["key"]]
    assert data[:3] == b"\xef\xbb\xbf"


# ── TD-0172: OWASP CSV / formula injection on the materialized artifact ──────

_HOSTILE = '=HYPERLINK("http://evil","x")'


def _hostile_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "Tên": [_HOSTILE, "@SUM(1)", "Cửa hàng"],
        "A": [10, 8, 5], "B": [3, 2, 1], "CL": [7, 6, 4],
    })


def test_csv_writer_neutralizes_formula_trigger_string_cells(fake_s3):
    from services.runtime.perf.artifact_streamer import stream_frame_to_csv

    stream_frame_to_csv(_hostile_frame(), key="runs/r1/s1/bao_cao.csv")
    back = pd.read_csv(io.BytesIO(fake_s3.store["runs/r1/s1/bao_cao.csv"][0]), encoding="utf-8-sig")
    assert list(back["Tên"]) == [f"'{_HOSTILE}", "'@SUM(1)", "Cửa hàng"]
    assert list(back["A"]) == [10, 8, 5]  # numbers untouched


def test_xlsx_writer_neutralizes_strings_but_keeps_lineage_formulas(fake_s3):
    from openpyxl import load_workbook

    from services.runtime.perf.artifact_streamer import stream_frame_to_xlsx_result
    from services.runtime.specs.formula_lineage import ColumnLineage, FormulaSpec

    lineage = ColumnLineage({"CL": FormulaSpec(kind="arith", op="-", operands=("A", "B"))})
    result = stream_frame_to_xlsx_result(
        _hostile_frame(), key="runs/r1/s1/bao_cao.xlsx", column_lineage=lineage,
    )
    assert result is not None and result.formula_mode is True
    sheet = load_workbook(io.BytesIO(fake_s3.store["runs/r1/s1/bao_cao.xlsx"][0])).active
    # The hostile string is a literal TEXT cell, never a live formula.
    assert sheet["A2"].value == f"'{_HOSTILE}" and sheet["A2"].data_type == "s"
    assert sheet["A3"].value == "'@SUM(1)"
    # The authorized lineage formula is still written as a formula.
    assert sheet["D2"].value == "=B2-C2" and sheet["D2"].data_type == "f"
