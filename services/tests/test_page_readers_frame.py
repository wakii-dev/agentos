"""Captured ``.html`` page ⇒ 1-row table (spec cowork-sheet-row-enrich H4).

Drives the canonical reader ``specs.artifact_data.load_download_frame`` with
``page_reader=<profile id>``; the MinIO read is monkeypatched to return SYNTHETIC
fixture bytes (``fixtures/page_readers``) — no MinIO, no network.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations.base import OperationError
from services.runtime.page_readers import frame as page_frame
from services.runtime.specs import artifact_data

_FIX = Path(__file__).resolve().parent / "fixtures" / "page_readers"
_FB = "facebook-public-post"
_COLUMNS = [
    "__row_key", "__url",
    "reactions", "reactions__approx", "reactions__reason",
    "comments", "comments__approx", "comments__reason",
    "shares", "shares__approx", "shares__reason",
    "__read_status", "__read_reason", "__final_url",
]


def _patch_read(monkeypatch, body: bytes) -> list:
    calls: list = []

    def fake_resolve(store, key, **kw):
        calls.append((key, kw))
        return body, "text/html"

    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", fake_resolve)
    return calls


def _load(monkeypatch, fixture: str, url: str, *, row_key: str = "r5", **kw) -> pd.DataFrame:
    _patch_read(monkeypatch, (_FIX / fixture).read_bytes())
    map_row = {"row_key": row_key, "values": {"url": url}}
    return artifact_data.load_download_frame(
        None, minio_key="runs/r1/dl/page.html", page_reader=kw.pop("page_reader", _FB),
        map_row=map_row, **kw)


def _row(frame: pd.DataFrame) -> dict:
    assert len(frame) == 1
    out = {}
    for col in frame.columns:
        v = frame[col].iloc[0]
        out[col] = None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)
    return out


def _assert_dtypes(frame: pd.DataFrame, fields=("reactions", "comments", "shares")) -> None:
    for name in fields:
        assert str(frame[name].dtype) == "Int64"
        assert frame[f"{name}__approx"].dtype == bool
        assert frame[f"{name}__reason"].map(type).eq(str).all()
    for col in ("__row_key", "__url", "__read_status", "__read_reason", "__final_url"):
        assert frame[col].map(type).eq(str).all()


def test_ok_row_shape_and_dtypes(monkeypatch):
    calls = _patch_read(monkeypatch, (_FIX / "reel.html").read_bytes())
    frame = artifact_data.load_download_frame(
        None, minio_key="runs/r1/dl/page.html", page_reader=_FB,
        map_row={"row_key": "r2", "values": {"url": "https://www.facebook.com/reel/111"}})
    assert list(frame.columns) == _COLUMNS
    _assert_dtypes(frame)
    assert _row(frame) == {
        "__row_key": "r2", "__url": "https://www.facebook.com/reel/111",
        "reactions": 2346, "reactions__approx": False, "reactions__reason": "",
        "comments": 4, "comments__approx": False, "comments__reason": "",
        "shares": 19, "shares__approx": False, "shares__reason": "",
        "__read_status": "ok", "__read_reason": "", "__final_url": "",
    }
    # the read is bounded to the capture cap (H1 MAX_CAPTURE_BYTES)
    assert calls == [("runs/r1/dl/page.html", {"max_bytes": 12 * 1024 * 1024})]


def test_partial_row_keeps_per_field_reason(monkeypatch):
    frame = _load(monkeypatch, "post_restricted.html",
                  "https://www.facebook.com/pagename/posts/555")
    _assert_dtypes(frame)
    row = _row(frame)
    assert row["__read_status"] == "partial" and row["__read_reason"] == ""
    assert row["comments"] is None and row["comments__reason"] == "comments_restricted"
    assert (row["reactions"], row["shares"], row["shares__reason"]) == (4718, 171, "")


def test_approx_flag_carried(monkeypatch):
    row = _row(_load(monkeypatch, "post_feed.html", "https://www.facebook.com/pagename/posts/444"))
    assert (row["shares"], row["shares__approx"], row["__read_status"]) == (1300, True, "ok")


def test_failed_row_on_page_level_error(monkeypatch):
    frame = _load(monkeypatch, "id_mismatch.html", "https://www.facebook.com/pagename/posts/444",
                  row_key="r9")
    assert list(frame.columns) == _COLUMNS
    _assert_dtypes(frame)
    row = _row(frame)
    assert (row["__row_key"], row["__read_status"], row["__read_reason"]) == (
        "r9", "failed", "id_mismatch")
    for name in ("reactions", "comments", "shares"):
        assert row[name] is None and row[f"{name}__approx"] is False
        assert row[f"{name}__reason"] == "id_mismatch"


def test_login_wall_row(monkeypatch):
    row = _row(_load(monkeypatch, "reel.html", "https://www.facebook.com/login/?next=x"))
    assert (row["__read_status"], row["__read_reason"]) == ("failed", "login_wall")


def test_without_map_row_identity_is_empty(monkeypatch):
    _patch_read(monkeypatch, (_FIX / "post_feed.html").read_bytes())
    frame = artifact_data.load_download_frame(
        None, minio_key="k/page.html", page_reader=_FB)
    row = _row(frame)
    assert (row["__row_key"], row["__url"]) == ("", "")
    assert row["__read_status"] == "ok"  # target bound via og:url


def test_generic_profile_columns_follow_profile_fields(monkeypatch):
    frame = _load(monkeypatch, "sample_item.html", "https://posts.example.test/p/42",
                  page_reader="sample-post")
    assert list(frame.columns) == [
        "__row_key", "__url", "likes", "likes__approx", "likes__reason",
        "replies", "replies__approx", "replies__reason", "__read_status", "__read_reason",
        "__final_url"]
    _assert_dtypes(frame, ("likes", "replies"))
    assert _row(frame)["replies"] == 2_400_000


def test_captured_final_url_reads_a_share_link_and_is_carried(monkeypatch):
    final = "https://www.facebook.com/reel/5550001"
    body = f"<!--cowork:captured-url {final} -->\n".encode() + (
        _FIX / "reel_loggedin.html").read_bytes()
    _patch_read(monkeypatch, body)
    frame = artifact_data.load_download_frame(
        None, minio_key="runs/r1/dl/page.html", page_reader=_FB,
        map_row={"row_key": "r3", "values": {"url": "https://www.facebook.com/share/v/AbC1/"}})
    assert list(frame.columns) == _COLUMNS
    _assert_dtypes(frame)
    row = _row(frame)
    assert (row["__url"], row["__final_url"]) == ("https://www.facebook.com/share/v/AbC1/", final)
    assert (row["reactions"], row["comments"], row["shares"], row["__read_status"]) == (
        8765, 43, 1600, "ok")


def test_final_url_carried_on_a_failed_row(monkeypatch):
    final = "https://www.facebook.com/login/?next=x"
    body = f"<!--cowork:captured-url {final} -->\n".encode() + (
        _FIX / "reel_loggedin.html").read_bytes()
    _patch_read(monkeypatch, body)
    row = _row(artifact_data.load_download_frame(
        None, minio_key="k/page.html", page_reader=_FB,
        map_row={"row_key": "r4", "values": {"url": "https://www.facebook.com/share/v/AbC1/"}}))
    assert (row["__read_status"], row["__read_reason"], row["__final_url"]) == (
        "failed", "login_wall", final)


def test_filename_hint_when_key_is_opaque(monkeypatch):
    _patch_read(monkeypatch, (_FIX / "reel.html").read_bytes())
    frame = artifact_data.load_download_frame(
        None, minio_key="runs/r1/dl/obj-123", filename="page.html", page_reader=_FB,
        map_row={"row_key": "r2", "values": {"url": "https://www.facebook.com/reel/111"}})
    assert _row(frame)["reactions"] == 2346


# ── fail-loud boundaries ─────────────────────────────────────────────────────
def test_non_html_file_fails_loud_before_read(monkeypatch):
    calls = _patch_read(monkeypatch, b"a,b\n1,2\n")
    with pytest.raises(OperationError, match="needs a captured .html page"):
        artifact_data.load_download_frame(None, minio_key="k/data.csv", page_reader=_FB)
    assert calls == []


@pytest.mark.parametrize("pid", ["no-such-profile", "Bad Id!"])
def test_unknown_or_bad_profile_fails_loud_before_read(monkeypatch, pid):
    calls = _patch_read(monkeypatch, b"<html></html>")
    with pytest.raises(OperationError, match="page_reader"):
        artifact_data.load_download_frame(None, minio_key="k/page.html", page_reader=pid)
    assert calls == []


def test_oversize_page_fails_loud(monkeypatch):
    _patch_read(monkeypatch, b" " * (page_frame.MAX_PAGE_BYTES + 1))
    with pytest.raises(OperationError, match="exceeds"):
        artifact_data.load_download_frame(None, minio_key="k/page.html", page_reader=_FB)


def test_non_utf8_page_fails_loud(monkeypatch):
    _patch_read(monkeypatch, b"<html>\xff\xfe\xfa</html>")
    with pytest.raises(OperationError, match="not UTF-8"):
        artifact_data.load_download_frame(None, minio_key="k/page.html", page_reader=_FB)


def test_html_without_page_reader_still_fails_closed(monkeypatch):
    _patch_read(monkeypatch, (_FIX / "reel.html").read_bytes())
    with pytest.raises(OperationError, match="unknown/unsupported type"):
        artifact_data.load_download_frame(None, minio_key="k/page.html")


def test_resolve_artifact_bytes_bounded_read(monkeypatch):
    import services.api.config_infra as config_infra
    import services.infra.s3_client as s3_client

    reads: list = []

    class _Body(io.BytesIO):
        def read(self, n=-1):  # noqa: D401 - records the bound the caller asked for
            reads.append(n)
            return super().read(n)

    class _Client:
        def __init__(self, data: bytes) -> None:
            self.data = data

        def get_object(self, Bucket, Key):  # noqa: N803 - boto signature
            return {"Body": _Body(self.data), "ContentType": "text/html"}

    monkeypatch.setattr(config_infra, "get_s3_bucket_if_set", lambda: "bucket")
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: _Client(b"x" * 11))
    with pytest.raises(OperationError, match="10-byte limit"):
        artifact_data.resolve_artifact_bytes(None, "k/page.html", max_bytes=10)
    assert reads == [11]  # never more than limit + 1 bytes pulled into memory
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: _Client(b"x" * 10))
    assert artifact_data.resolve_artifact_bytes(None, "k", max_bytes=10) == (b"x" * 10,
                                                                             "text/html")


def test_map_row_identity_tolerates_shapes():
    assert page_frame.map_row_identity(None) == ("", "")
    assert page_frame.map_row_identity({"row_key": "r3"}) == ("r3", "")
    assert page_frame.map_row_identity({"row_key": 3, "values": {"url": 5}}) == ("", "")
    assert page_frame.map_row_identity(
        {"row_key": "r4", "values": {"url": "https://x.test/"}}) == ("r4", "https://x.test/")


# ── text fields + rounded-at-source numbers (contract H11 §4) ───────────────
def _text_profile() -> dict:
    import json

    from services.runtime import page_readers

    prof = json.loads((Path(page_readers.__file__).resolve().parent / "profiles"
                       / "sample-post.json").read_text(encoding="utf-8"))
    prof["fields"].append({"name": "caption", "label": "Mô tả", "aliases": ["mô tả"],
                           "kind": "text"})
    prof["anchors"][0]["values"]["caption"] = {"path": "text.caption", "max_chars": 8}
    prof["anchors"][0]["values"]["likes"]["rounded_from"] = 100
    page_readers._validate("sample-post", prof)  # the frame is fed a valid profile
    return prof


def _text_frame(caption: object, likes: int = 19) -> pd.DataFrame:
    import json

    item = {"item": {"id": 42}, "stats": {"likes": likes, "replies_label": "3"},
            "text": {"caption": caption}}
    html = f'<script type="application/json">{json.dumps([item])}</script>'
    return page_frame.page_read_frame(
        _text_profile(), html,
        {"row_key": "r1", "values": {"url": "https://posts.example.test/p/42"}})


def test_text_field_column_is_object_str_and_not_approx():
    frame = _text_frame("Một  dòng\nmô tả dài")
    assert list(frame.columns)[-6:-3] == ["caption", "caption__approx", "caption__reason"]
    assert frame["caption"].dtype == object
    _assert_dtypes(frame, ("likes", "replies"))  # number columns stay Int64
    row = _row(frame)
    assert (row["caption"], row["caption__approx"], row["caption__reason"]) == (
        "Một dòn…", False, "")
    assert type(frame["caption"].iloc[0]) is str
    assert row["__read_status"] == "ok"


@pytest.mark.parametrize("caption,reason", [("  ", "missing"), (7, "unparsed")])
def test_null_text_field_makes_row_partial_with_reason(caption, reason):
    frame = _text_frame(caption)
    assert frame["caption"].dtype == object and frame["caption"].iloc[0] is None
    row = _row(frame)
    assert (row["caption__reason"], row["caption__approx"]) == (reason, False)
    assert (row["__read_status"], row["__read_reason"]) == ("partial", "")


def test_text_field_on_failed_row_is_none_with_page_code():
    frame = page_frame.page_read_frame(_text_profile(), "<html>no data</html>",
                                       {"row_key": "r1",
                                        "values": {"url": "https://posts.example.test/p/42"}})
    assert frame["caption"].dtype == object and frame["caption"].iloc[0] is None
    row = _row(frame)
    assert (row["caption__reason"], row["__read_status"]) == ("page_no_data", "failed")


def test_rounded_from_carries_approx_into_frame():
    assert _row(_text_frame("x", likes=100))["likes__approx"] is True
    assert _row(_text_frame("x", likes=99))["likes__approx"] is False
