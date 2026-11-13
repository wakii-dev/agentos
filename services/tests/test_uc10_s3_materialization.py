"""UC10 R2 — S3 source-materialization tests (hermetic, in-memory fake S3).

Proves uploaded source files are worker-agnostic: a file persisted once under
``runs/{run_id}/sources/{name}`` is materializable on ANY replica (a fresh
workspace with NO local copy), the same-pod fast-path is a no-op, and a
genuinely-absent source FAILS LOUD (never a silent empty run).

Hermetic: no live MinIO. A small in-memory fake S3 (supporting
``upload_file`` / ``put_object`` / ``get_object`` / ``download_file`` /
``head_object``) is monkeypatched in at ``services.infra.s3_client.get_s3_client``
— the single seam every ``_s3`` helper routes through (``_client()``). ``moto`` is
deliberately NOT used (not a dependency; the in-memory fake avoids adding one).

PG-only harness: the conftest binds a per-test Postgres DB, but these tests touch
no DB — only the fake S3 + the local filesystem.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.activities import _s3 as s3mod
from services.runtime.activities._s3 import (
    SourcePersistError,
    download_from_s3,
    materialize_run_source,
    persist_uploaded_sources,
)


# ── In-memory fake S3 ────────────────────────────────────────────────────────


def _not_found(key: str) -> Exception:
    """A 404 that looks like boto3's, so the not-found path is exercised faithfully."""
    try:
        from botocore.exceptions import ClientError
        return ClientError(
            {"Error": {"Code": "404", "Message": "Not Found"}}, "GetObject"
        )
    except Exception:  # noqa: BLE001 — botocore guaranteed present (boto3 dep); fallback only
        return FileNotFoundError(key)


class FakeS3:
    """Minimal in-memory S3 stand-in. Keys are (bucket, key) → bytes."""

    def __init__(self) -> None:
        self.store: dict[tuple[str, str], bytes] = {}
        self.download_calls = 0
        self.upload_calls = 0

    # boto3 calls these POSITIONALLY (Filename, Bucket, Key) / (Bucket, Key, Filename).
    def upload_file(self, filename, bucket, key) -> None:
        self.upload_calls += 1
        with open(filename, "rb") as f:
            self.store[(bucket, key)] = f.read()

    def download_file(self, bucket, key, filename) -> None:
        self.download_calls += 1
        try:
            data = self.store[(bucket, key)]
        except KeyError:
            raise _not_found(key)
        dest = Path(filename)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    # boto3 calls these by KEYWORD.
    def put_object(self, *, Bucket, Key, Body) -> dict:
        data = Body.read() if hasattr(Body, "read") else Body
        if isinstance(data, str):
            data = data.encode()
        self.store[(Bucket, Key)] = bytes(data)
        return {}

    def get_object(self, *, Bucket, Key) -> dict:
        try:
            data = self.store[(Bucket, Key)]
        except KeyError:
            raise _not_found(Key)
        return {"Body": io.BytesIO(data)}

    def head_object(self, *, Bucket, Key) -> dict:
        if (Bucket, Key) not in self.store:
            raise _not_found(Key)
        return {"ContentLength": len(self.store[(Bucket, Key)])}


@pytest.fixture
def fake_s3(monkeypatch):
    fake = FakeS3()
    monkeypatch.setattr(
        "services.infra.s3_client.get_s3_client", lambda: fake
    )
    return fake


# ── materialize_run_source ───────────────────────────────────────────────────


def test_materialize_fast_path_returns_local_unchanged(fake_s3, tmp_path):
    """A local, non-empty source is returned unchanged with NO S3 round-trip."""
    local = tmp_path / "api_pod" / "cqt_hddt.xlsx"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"real-bytes")

    out = materialize_run_source("run-fast", str(tmp_path / "ws"), str(local))

    assert out == str(local)
    assert fake_s3.download_calls == 0  # fast path: no download


def test_materialize_cross_replica_download(fake_s3, tmp_path):
    """A file persisted to runs/{rid}/sources/{name} is materialized on a FRESH
    workspace that has NO local copy — byte-identical."""
    rid = "run-xrep"
    name = "cqt_mtt_0.xlsx"
    payload = b"\x50\x4b\x03\x04 fake-xlsx-bytes \x00\x01\x02"
    # Producer side (any replica / the API pod): persist by basename key.
    s3mod.upload_to_s3(f"runs/{rid}/sources/{name}", payload)

    # Consumer side: a DIFFERENT replica, fresh workspace, no local file. The path
    # it was handed is the (now non-existent) API-pod-local path.
    fresh_ws = tmp_path / "worker-replica-2" / "ws"
    api_local = f"/nonexistent/api-pod/uploads/{name}"

    out = materialize_run_source(rid, str(fresh_ws), api_local)

    assert out == str(fresh_ws / "sources" / name)
    assert Path(out).exists()
    assert Path(out).read_bytes() == payload  # byte-identical
    assert fake_s3.download_calls == 1


def test_materialize_fail_loud_when_absent(fake_s3, tmp_path):
    """A source that is neither local NOR in S3 raises (fail loud — no silent green)."""
    with pytest.raises(FileNotFoundError) as ei:
        materialize_run_source(
            "run-missing", str(tmp_path / "ws"), "/nonexistent/path/ghost.xlsx"
        )
    msg = str(ei.value)
    assert "ghost.xlsx" in msg
    assert "run-missing" in msg


def test_materialize_reuses_already_materialized(fake_s3, tmp_path):
    """If a prior step already materialized the source on THIS replica, reuse it
    (no second download)."""
    rid = "run-reuse"
    name = "bi.csv"
    ws = tmp_path / "ws"
    dest = ws / "sources" / name
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"already-here")

    out = materialize_run_source(rid, str(ws), f"/nonexistent/api/{name}")

    assert out == str(dest)
    assert fake_s3.download_calls == 0


def test_download_from_s3_raises_on_missing_key(fake_s3, tmp_path):
    """The download primitive itself fails loud on a missing key (read path)."""
    with pytest.raises(Exception):  # botocore ClientError(404) propagates
        download_from_s3("runs/nope/sources/x.xlsx", str(tmp_path / "x.xlsx"))


# ── transform_cqt / transform_bi: materialize-then-read end to end ───────────


@pytest.mark.asyncio
async def test_transform_cqt_materializes_then_reads(fake_s3, tmp_path, monkeypatch):
    """transform_cqt materializes the uploaded CQT source from S3 (fresh worker ws,
    no local copy) and then the pandas read runs against the materialized file."""
    rid = "run-cqt"
    name = "cqt_hddt_0.xlsx"
    # A REAL, tiny pandas-readable xlsx, persisted as bytes under the run prefix.
    buf = io.BytesIO()
    pd.DataFrame({"Số hóa đơn": [1, 2, 3]}).to_excel(buf, index=False)
    s3mod.upload_to_s3(f"runs/{rid}/sources/{name}", buf.getvalue())

    captured: dict = {}

    def _stub_transform_cqt_files(files, column_map=None):
        # Prove the materialized file is real + pandas-readable (genuine read).
        captured["files"] = list(files)
        frames = [pd.read_excel(f) for f in files]
        return pd.concat(frames, ignore_index=True)

    monkeypatch.setattr(
        "services.runtime.preview.transform_cqt_files", _stub_transform_cqt_files
    )

    from services.runtime.activities.tax import transform_cqt

    ws = tmp_path / "worker" / "ws"
    ctx = {"run_id": rid, "workspace": str(ws)}
    result = await transform_cqt(ctx, files=[f"/nonexistent/api/{name}"])

    assert result["df_cqt"]["row_count"] == 3
    # The read ran against the MATERIALIZED path under the worker workspace.
    assert captured["files"] == [str(ws / "sources" / name)]
    assert fake_s3.download_calls == 1


@pytest.mark.asyncio
async def test_transform_bi_materializes_then_reads(fake_s3, tmp_path, monkeypatch):
    """transform_bi materializes the uploaded BI source from S3 and reads it."""
    rid = "run-bi"
    name = "bi_faf001.csv"
    s3mod.upload_to_s3(
        f"runs/{rid}/sources/{name}", b"col1,col2\n1,2\n3,4\n5,6\n"
    )

    captured: dict = {}

    def _stub_transform_bi_file(file, column_map=None):
        captured["file"] = file
        return pd.read_csv(file)

    monkeypatch.setattr(
        "services.runtime.preview.transform_bi_file", _stub_transform_bi_file
    )

    from services.runtime.activities.tax import transform_bi

    ws = tmp_path / "worker" / "ws"
    ctx = {"run_id": rid, "workspace": str(ws)}
    result = await transform_bi(ctx, file=f"/nonexistent/api/{name}")

    assert result["df_bi"]["row_count"] == 3
    assert captured["file"] == str(ws / "sources" / name)
    assert fake_s3.download_calls == 1


# ── persist_uploaded_sources (run-start, API side) ───────────────────────────


def _configure_s3_env(monkeypatch):
    monkeypatch.setenv("AGENTOS_S3_ENDPOINT", "http://fake-minio:9000")
    monkeypatch.setenv("AGENTOS_S3_BUCKET", "agentos-artifacts")


def test_persist_uploads_local_sources_and_verifies(fake_s3, tmp_path, monkeypatch):
    """A local uploaded source is pushed to runs/{rid}/sources/{name} and verified."""
    _configure_s3_env(monkeypatch)
    rid = "run-persist"
    cqt = tmp_path / "uploads" / "cqt.xlsx"
    cqt.parent.mkdir(parents=True)
    cqt.write_bytes(b"cqt-bytes")
    bi = tmp_path / "uploads" / "bi.csv"
    bi.write_bytes(b"bi-bytes")

    persist_uploaded_sources(rid, {"cqt_files": [str(cqt)], "bi_file": str(bi)})

    assert ("agentos-artifacts", f"runs/{rid}/sources/cqt.xlsx") in fake_s3.store
    assert ("agentos-artifacts", f"runs/{rid}/sources/bi.csv") in fake_s3.store
    # And it is materializable on a fresh replica afterwards.
    out = materialize_run_source(rid, str(tmp_path / "ws2"), "/nope/cqt.xlsx")
    assert Path(out).read_bytes() == b"cqt-bytes"


def test_persist_tolerates_aliases(fake_s3, tmp_path, monkeypatch):
    """The files_cqt / file_bi aliases (resolve_tax_inputs accepts them) persist too."""
    _configure_s3_env(monkeypatch)
    rid = "run-alias"
    f = tmp_path / "u" / "alias.xlsx"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"x")

    persist_uploaded_sources(rid, {"files_cqt": [str(f)], "file_bi": None})

    assert ("agentos-artifacts", f"runs/{rid}/sources/alias.xlsx") in fake_s3.store


def test_persist_fail_loud_when_source_unavailable(fake_s3, tmp_path, monkeypatch):
    """A provided source neither local nor in S3 → SourcePersistError (do not dispatch)."""
    _configure_s3_env(monkeypatch)
    with pytest.raises(SourcePersistError) as ei:
        persist_uploaded_sources(
            "run-bad", {"cqt_files": ["/nonexistent/api/ghost.xlsx"]}
        )
    assert "ghost.xlsx" in str(ei.value)


def test_persist_noop_when_s3_unconfigured(fake_s3, tmp_path, monkeypatch):
    """With no S3 endpoint configured, persist is a no-op even for a bogus path
    (in-process/dev reads the API-local path on the same host)."""
    monkeypatch.delenv("AGENTOS_S3_ENDPOINT", raising=False)
    monkeypatch.delenv("AGENTOS_S3_BUCKET", raising=False)
    # Must NOT raise and must NOT touch S3.
    persist_uploaded_sources("run-noop", {"cqt_files": ["/nonexistent/x.xlsx"]})
    assert fake_s3.upload_calls == 0


# ── TD-0271: download_bytes_from_s3 is bounded and fails loud ────────────────


class _TrackingBody(io.BytesIO):
    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.read_sizes: list[int] = []

    def read(self, size=-1):
        self.read_sizes.append(size)
        return super().read(size)


def test_download_bytes_refuses_a_declared_oversized_object_before_reading(monkeypatch):
    body = _TrackingBody(b"x" * 64)
    client = type("C", (), {"get_object": lambda self, **_kw: {"Body": body, "ContentLength": 64}})()
    monkeypatch.setattr(s3mod, "_client", lambda: client)
    with pytest.raises(s3mod.ObjectTooLargeError, match="over the 10-byte read limit"):
        s3mod.download_bytes_from_s3("kb/t/u/a.pdf", max_bytes=10)
    assert body.read_sizes == []  # refused on the header, nothing pulled into memory


def test_download_bytes_bounds_the_read_when_the_header_is_missing(fake_s3):
    s3mod.upload_to_s3("kb/t/u/big.pdf", b"y" * 11)
    with pytest.raises(s3mod.ObjectTooLargeError):
        s3mod.download_bytes_from_s3("kb/t/u/big.pdf", max_bytes=10)
    s3mod.upload_to_s3("kb/t/u/ok.pdf", b"y" * 10)
    assert s3mod.download_bytes_from_s3("kb/t/u/ok.pdf", max_bytes=10) == b"y" * 10
