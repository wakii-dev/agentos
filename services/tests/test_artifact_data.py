"""Tests for the download→DataFrame bridge (T2a).

The S3/MinIO read is monkeypatched to return synthetic bytes — NO real MinIO or
network. We assert the parsed DataFrame's rows + columns per type, and that an
unknown/unparseable type fails closed (raises ``OperationError``, never an empty
frame).
"""

from __future__ import annotations

import io
import json

import pandas as pd
import pytest

from services.runtime.operations.base import OperationError
from services.runtime.specs import artifact_data


def test_load_download_blob_returns_metadata_only_and_guesses_mime():
    ref = artifact_data.load_download_blob(
        None,
        minio_key="runs/r1/downloads/song.mp3",
        filename="song.mp3",
        size_bytes=123,
        content_type="application/octet-stream",
    )
    assert artifact_data.is_binary_ref(ref)
    assert ref == {
        "content_kind": "binary",
        "artifact_id": None,
        "uri": "runs/r1/downloads/song.mp3",
        "minio_key": "runs/r1/downloads/song.mp3",
        "filename": "song.mp3",
        "content_type": "audio/mpeg",
        "size_bytes": 123,
    }


def test_load_download_blob_rejects_size_over_configured_cap():
    from services.api.config import settings

    with pytest.raises(OperationError, match="maximum"):
        artifact_data.load_download_blob(
            None,
            minio_key="runs/r1/downloads/blob.bin",
            filename="blob.bin",
            size_bytes=settings.doc_limit_binary_bytes + 1,
        )


def test_load_download_blob_rejects_hidden_or_dot_filename():
    # RED-when-removed guard: the resolver must reject a hidden/dot filename before
    # building a BinaryRef (drop the startswith('.') / {'.','..'} check → this passes
    # a dotfile through). Path-traversal segments are stripped to basename by
    # PurePosixPath(...).name; a dot-prefixed basename is the residual unsafe case.
    with pytest.raises(OperationError, match="unsafe binary download filename"):
        artifact_data.load_download_blob(
            None, minio_key="runs/r1/.secret", filename=".secret", size_bytes=10,
        )


def test_shared_download_resolver_keeps_known_table_path(monkeypatch):
    sentinel = object()
    monkeypatch.setattr(artifact_data, "load_download_frame", lambda store, **kw: sentinel)
    assert artifact_data.resolve_download_data(
        None, {"minio_key": "runs/r1/x.csv", "filename": "x.csv"}
    ) is sentinel


def test_shared_download_resolver_routes_unknown_to_binary():
    ref = artifact_data.resolve_download_data(
        None,
        {
            "minio_key": "runs/r1/x.png",
            "filename": "x.png",
            "content_type": "image/png",
            "size_bytes": 7,
        },
    )
    assert ref["content_kind"] == "binary"
    assert ref["content_type"] == "image/png"


# ── Synthetic payloads ──────────────────────────────────────────────────────

_CSV_BYTES = b"invoice_no,amount,vendor\nINV-1,100,Acme\nINV-2,250,Globex\n"
_TSV_BYTES = b"invoice_no\tamount\tvendor\nINV-1\t100\tAcme\nINV-2\t250\tGlobex\n"
_JSON_LIST_BYTES = json.dumps(
    [
        {"invoice_no": "INV-1", "amount": 100, "vendor": "Acme"},
        {"invoice_no": "INV-2", "amount": 250, "vendor": "Globex"},
    ]
).encode("utf-8")
_JSON_COLUMNS_BYTES = json.dumps(
    {
        "invoice_no": {"0": "INV-1", "1": "INV-2"},
        "amount": {"0": 100, "1": 250},
    }
).encode("utf-8")


def _xlsx_bytes() -> bytes:
    df = pd.DataFrame(
        {"invoice_no": ["INV-1", "INV-2"], "amount": [100, 250], "vendor": ["Acme", "Globex"]}
    )
    buf = io.BytesIO()
    df.to_excel(buf, index=False)  # engine=openpyxl (default for .xlsx)
    return buf.getvalue()


class _FakeStore:
    """Minimal store stub: maps artifact_id → row (mirrors get_artifact)."""

    def __init__(self, rows: dict[int, dict]):
        self._rows = rows

    def get_artifact(self, artifact_id: int):
        return self._rows.get(artifact_id)


def _patch_read(monkeypatch, body: bytes, content_type: str | None = None):
    """Stub resolve_artifact_bytes so no S3 client / bucket is ever touched."""

    def fake_resolve(store, key):  # noqa: ARG001 - signature parity
        return body, content_type

    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", fake_resolve)


# ── CSV ─────────────────────────────────────────────────────────────────────

def test_csv_by_key(monkeypatch):
    _patch_read(monkeypatch, _CSV_BYTES)
    df = artifact_data.load_download_frame(None, minio_key="runs/r1/dl/x.csv")
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2
    assert df.iloc[0]["invoice_no"] == "INV-1"
    assert df.iloc[1]["amount"] == 250


def test_tsv_by_key(monkeypatch):
    _patch_read(monkeypatch, _TSV_BYTES)
    df = artifact_data.load_download_frame(None, minio_key="runs/r1/dl/x.tsv")
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2
    assert df.iloc[1]["vendor"] == "Globex"


# ── XLSX ────────────────────────────────────────────────────────────────────

def test_xlsx_by_key(monkeypatch):
    _patch_read(monkeypatch, _xlsx_bytes())
    df = artifact_data.load_download_frame(None, minio_key="runs/r1/dl/x.xlsx")
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2
    assert df.iloc[0]["amount"] == 100


# ── JSON ────────────────────────────────────────────────────────────────────

def test_json_list_of_objects(monkeypatch):
    _patch_read(monkeypatch, _JSON_LIST_BYTES)
    df = artifact_data.load_download_frame(None, minio_key="runs/r1/dl/x.json")
    assert set(df.columns) == {"invoice_no", "amount", "vendor"}
    assert len(df) == 2
    assert df.iloc[0]["invoice_no"] == "INV-1"


def test_json_columns_shape(monkeypatch):
    _patch_read(monkeypatch, _JSON_COLUMNS_BYTES)
    df = artifact_data.load_download_frame(None, minio_key="runs/r1/dl/x.json")
    assert set(df.columns) == {"invoice_no", "amount"}
    assert len(df) == 2


# ── Locator resolution: artifact_id via store ───────────────────────────────

def test_resolve_by_artifact_id(monkeypatch):
    store = _FakeStore({7: {"path": "tenants/t1/runs/r1/dl/abc-data.csv", "content_type": "text/csv"}})
    _patch_read(monkeypatch, _CSV_BYTES)
    df = artifact_data.load_download_frame(store, artifact_id=7)
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2


def test_artifact_id_not_found_raises(monkeypatch):
    store = _FakeStore({})
    _patch_read(monkeypatch, _CSV_BYTES)
    with pytest.raises(OperationError) as ei:
        artifact_data.load_download_frame(store, artifact_id=999)
    assert "not found" in str(ei.value)


# ── content-type dispatch when the key is opaque (no suffix) ─────────────────

def test_dispatch_by_content_type_when_key_opaque(monkeypatch):
    # Object key has no parseable suffix; the store row's content-type drives it.
    store = _FakeStore({3: {"path": "tenants/t1/runs/r1/dl/opaque-object", "content_type": "text/csv"}})
    _patch_read(monkeypatch, _CSV_BYTES, content_type="text/csv")
    df = artifact_data.load_download_frame(store, artifact_id=3)
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2


def test_filename_hint_dispatches_when_key_opaque(monkeypatch):
    # minio_key is opaque but the caller-supplied filename carries the suffix.
    _patch_read(monkeypatch, _CSV_BYTES)
    df = artifact_data.load_download_frame(
        None, minio_key="runs/r1/dl/opaque-blob", filename="export.csv"
    )
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]


# ── Fail-closed: unknown / unparseable types ────────────────────────────────

def test_unknown_extension_raises(monkeypatch):
    _patch_read(monkeypatch, b"\x00\x01binary")
    with pytest.raises(OperationError) as ei:
        artifact_data.load_download_frame(None, minio_key="runs/r1/dl/x.pdf")
    assert "unknown" in str(ei.value).lower() or "unsupported" in str(ei.value).lower()


def test_no_suffix_no_content_type_raises(monkeypatch):
    _patch_read(monkeypatch, _CSV_BYTES, content_type=None)
    with pytest.raises(OperationError):
        artifact_data.load_download_frame(None, minio_key="runs/r1/dl/no-suffix-blob")


def test_no_locator_raises():
    with pytest.raises(OperationError) as ei:
        artifact_data.load_download_frame(None)
    assert "locator" in str(ei.value).lower()


def test_malformed_json_raises(monkeypatch):
    _patch_read(monkeypatch, b"{not valid json")
    with pytest.raises(OperationError):
        artifact_data.load_download_frame(None, minio_key="runs/r1/dl/x.json")


def test_unknown_type_does_not_return_empty_frame(monkeypatch):
    # Guard the fail-CLOSED contract explicitly: an unknown type must RAISE, not
    # quietly yield an empty DataFrame.
    _patch_read(monkeypatch, b"whatever")
    raised = False
    try:
        artifact_data.load_download_frame(None, minio_key="runs/r1/dl/mystery.bin")
    except OperationError:
        raised = True
    assert raised, "unknown type must raise OperationError, not return a frame"


# ── .zip portal export: unwrap the single tabular member ─────────────────────
# A taught portal/recording fetch routinely downloads its export as a single CSV wrapped
# in a ``.zip`` (the live FAF001 case: ``BaoCaoBHCT_FAF001.zip`` → one ~600 MB CSV). The
# Mode-B trial fallback + the run path both parse it through ``load_download_frame``; before
# the unwrap fix ``_kind_for`` rejected ``.zip`` and the fetch fell back to "simulated".

import zipfile  # noqa: E402 - test-local, grouped with the .zip cases it supports


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_zip_single_member_unwraps_and_parses(monkeypatch):
    _patch_read(monkeypatch, _zip_bytes({"BaoCaoBHCT_FAF001.csv": _CSV_BYTES}))
    df = artifact_data.load_download_frame(None, minio_key="runs/r1/dl/export.zip")
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2
    assert df.iloc[1]["vendor"] == "Globex"


def test_zip_filename_hint_unwraps_when_key_opaque(monkeypatch):
    # Mirrors the live case: minio_key carries a hash prefix, the .zip suffix is on the
    # caller-supplied filename only.
    _patch_read(monkeypatch, _zip_bytes({"BaoCaoBHCT_FAF001.csv": _CSV_BYTES}))
    df = artifact_data.load_download_frame(
        None, minio_key="tenants/t1/test-runs/rec_x/9f3c-BaoCaoBHCT.zip",
        filename="BaoCaoBHCT_FAF001.zip",
    )
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2


def test_zip_unwrap_then_max_rows_samples(monkeypatch):
    many = b"a,b\n" + b"".join(f"{i},{i*2}\n".encode() for i in range(20))
    _patch_read(monkeypatch, _zip_bytes({"big.csv": many}))
    df = artifact_data.load_download_frame(
        None, minio_key="runs/r1/dl/big.zip", max_rows=5
    )
    assert list(df.columns) == ["a", "b"]
    assert len(df) == 5  # capped, not all 20 rows


def test_zip_multiple_members_fails_closed(monkeypatch):
    # >1 tabular member: the picker must choose one — fail closed, never silently pick.
    _patch_read(monkeypatch, _zip_bytes({"jan.csv": _CSV_BYTES, "feb.csv": _CSV_BYTES}))
    with pytest.raises(OperationError) as ei:
        artifact_data.load_download_frame(None, minio_key="runs/r1/dl/two.zip")
    assert "zip" in str(ei.value).lower()


def test_zip_no_tabular_member_fails_closed(monkeypatch):
    # A zip with no usable tabular file is an honest error, never a silent empty frame.
    _patch_read(monkeypatch, _zip_bytes({"readme.pdf": b"%PDF-1.4 not a table"}))
    with pytest.raises(OperationError):
        artifact_data.load_download_frame(None, minio_key="runs/r1/dl/junk.zip")


# ── .txt tabular export (direct + zipped) ────────────────────────────────────
# A portal routinely names a delimited export ``.txt``. The intake picker / dry-run and
# ``runtime.preview`` already treat ``.txt`` as a delimited table (one robust reader detects
# the delimiter); the zip extractor also accepts ``.txt`` (it's in SAMPLE_ALLOWED_EXTENSIONS).
# So a ``.txt`` — direct OR as the single member of a ``.zip`` — must parse, not fail-close as
# "unknown type" (which would silently fall the fetch back to "simulated").

_TXT_TAB_BYTES = b"invoice_no\tamount\tvendor\nINV-1\t100\tAcme\nINV-2\t250\tGlobex\n"


def test_txt_direct_parses_as_delimited_table(monkeypatch):
    _patch_read(monkeypatch, _TXT_TAB_BYTES)
    df = artifact_data.load_download_frame(None, minio_key="runs/r1/dl/export.txt")
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2
    assert df.iloc[1]["vendor"] == "Globex"


def test_zip_single_txt_member_unwraps_and_parses(monkeypatch):
    # The .txt member is extracted by the zip path, then re-dispatched + parsed (not rejected).
    _patch_read(monkeypatch, _zip_bytes({"BaoCaoBHCT_FAF001.txt": _TXT_TAB_BYTES}))
    df = artifact_data.load_download_frame(None, minio_key="runs/r1/dl/export.zip")
    assert list(df.columns) == ["invoice_no", "amount", "vendor"]
    assert len(df) == 2
