"""Spec work-intake S0 / T-1 (AD-1) — the generic ``object_attachments`` package (pure).

TypePolicy (extension → type, declared type agrees, BYTES agree — incl. PDF and the
Office containers the work-intake area will accept), AttachmentArea (names, ids, keys,
orphans, store write, scoped reads, bounded multipart). The feedback suite
(``test_feedback_*.py``) is the regression of the feedback area built on top of it.
"""
from __future__ import annotations

import asyncio
import io
import zipfile
from unittest.mock import patch

import pytest

from services.infra.object_key_scope import ObjectKeyScopeError
from services.runtime import office_container
from services.runtime.object_attachments import (
    AreaErrors, AttachmentInvalid, AttachmentNotFound, AttachmentStorageUnavailable,
    AttachmentTooLarge,
)
from services.runtime.object_attachments import types as t
from services.runtime.object_attachments.files import (
    AttachmentArea, IncomingFile, content_disposition,
)
from services.tests.test_2763_file_protection import ENCRYPTED, LEGACY_XLS

TENANT = "fptshop"
PNG = b"\x89PNG\r\n\x1a\nxx"


def _zip(members: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, text in members.items():
            archive.writestr(name, text)
    return buf.getvalue()


XLSX = _zip({"[Content_Types].xml": "<Types/>", "xl/workbook.xml": "<workbook/>"})
XLSM = _zip({"[Content_Types].xml": "<Types/>", "xl/vbaProject.bin": "macro"})
DOCX = _zip({"[Content_Types].xml": "<Types/>", "word/document.xml": "<w:document/>"})
PDF = b"%PDF-1.7\n%%EOF\n"

POLICY = t.TypePolicy(
    types={t.PNG: (".png",), t.PDF: (".pdf",), t.XLSX: (".xlsx",), t.DOCX: (".docx",),
           t.XLS: (".xls",), t.CSV: (".csv",), t.TEXT: (".txt",), t.JSON: (".json",)},
    kind_of=lambda ctype: "image" if ctype.startswith("image/") else "file",
    declared_aliases={t.CSV: frozenset({"application/vnd.ms-excel"})},
)


class _Collect:
    """A ``count`` double: records ``(name, labels)``."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, name: str, _doc: str, **labels: str) -> None:
        self.calls.append((name, labels))


def _area(**kw) -> AttachmentArea:
    base = dict(area="work-intake", owner_field="intake_id", id_prefix="wia_", types=POLICY,
                file_type_code="X_FILE_TYPE", too_large_code="X_TOO_LARGE",
                orphan_metric="agentos_x_orphan_objects_total", orphan_metric_doc="x",
                max_file_name=50, count=_Collect())
    base.update(kw)
    return AttachmentArea(**base)


# ── TypePolicy ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,declared,content,ctype", [
    ("a.PNG", "image/png", PNG, t.PNG),
    ("a.pdf", "application/pdf", PDF, t.PDF),
    ("a.xlsx", "", XLSX, t.XLSX),
    ("a.docx", "application/octet-stream", DOCX, t.DOCX),
    ("a.xls", "application/vnd.ms-excel", LEGACY_XLS, t.XLS),
    ("a.csv", "text/csv", "mã,tên\n1,a\n".encode(), t.CSV),
    ("a.csv", "application/vnd.ms-excel", b"a,b\n", t.CSV),  # Windows browsers send this
    ("a.txt", "text/x-log", "lỗi".encode(), t.TEXT),
    ("a.json", "application/json; charset=utf-8", b'{"a": 1}', t.JSON),
])
def test_accepted_files_get_the_canonical_type(name, declared, content, ctype):
    assert POLICY.classify(name, declared, content) == (
        ctype, "image" if ctype == t.PNG else "file")


@pytest.mark.parametrize("name,declared,content,needle", [
    ("a.svg", "image/svg+xml", b"<svg/>", "không được nhận"),
    ("a.html", "text/html", b"<html>", "không được nhận"),
    ("a.xlsm", "", XLSX, "không được nhận"),
    ("a.png", "image/jpeg", PNG, "không khớp đuôi"),
    ("a.png", "image/png", b"GIF89a", "không khớp loại image/png"),
    ("a.pdf", "application/pdf", PNG, "không khớp loại application/pdf"),
    ("a.xlsx", "", XLSM, "macro"),
    ("a.docx", "", _zip({"word/vbaProject.bin": "m"}), "macro"),
    ("a.xlsx", "", ENCRYPTED, "mật khẩu"),
    ("a.xls", "", ENCRYPTED, "mật khẩu"),
    ("a.xlsx", "", LEGACY_XLS, "không khớp loại"),
    ("a.xls", "", XLSX, "không khớp loại"),
    ("a.xlsx", "", b"PK\x03\x04not-a-zip", "hỏng"),
    ("a.csv", "text/csv", b"a\x00b", "không khớp loại"),
    ("a.txt", "text/plain", b"\xff\xfe", "không khớp loại"),
    ("a.png", "image/png", b"", "tệp rỗng"),
])
def test_refused_files_name_the_reason(name, declared, content, needle):
    with pytest.raises(AttachmentInvalid, match=needle):
        POLICY.classify(name, declared, content)


def test_a_zip_over_the_member_cap_is_refused(monkeypatch):
    monkeypatch.setattr(office_container, "MAX_ZIP_MEMBERS", 1)
    with pytest.raises(AttachmentInvalid, match="quá nhiều mục"):
        POLICY.classify("a.xlsx", "", XLSX)


def test_the_type_refusal_carries_the_areas_code_and_error_class():
    class Mine(Exception):
        def __init__(self, message, *, code=None):
            super().__init__(message)
            self.code = code

    with pytest.raises(Mine) as err:
        POLICY.classify("a.svg", "", b"<svg/>", invalid=Mine, code="MINE_FILE_TYPE")
    assert err.value.code == "MINE_FILE_TYPE"
    with pytest.raises(Mine) as err:
        POLICY.classify("a.png", "", b"", invalid=Mine, code="MINE_FILE_TYPE")
    assert err.value.code is None  # empty file = a plain 422, not a type refusal


def test_a_policy_with_a_type_nobody_can_check_fails_at_import():
    with pytest.raises(ValueError, match="no content checker"):
        t.TypePolicy(types={"image/svg+xml": (".svg",)}, kind_of=str)
    with pytest.raises(ValueError, match="maps to"):
        t.TypePolicy(types={t.TEXT: (".txt",), t.CSV: (".txt",)}, kind_of=str)
    with pytest.raises(ValueError, match="lower"):
        t.TypePolicy(types={t.PNG: (".PNG",)}, kind_of=str)


def test_an_unknown_type_never_matches():
    assert t.bytes_match("image/svg+xml", b"<svg/>") is False


# ── AttachmentArea: names, ids, keys ─────────────────────────────────────────

def test_the_area_declaration_is_checked():
    for bad in ({"area": "../x"}, {"owner_field": "id; drop"}, {"id_prefix": "wia"}):
        with pytest.raises(ValueError):
            _area(**bad)


@pytest.mark.parametrize("raw", ["", "..", ".env", "a\\b.png", "x\n.png", "a" * 51])
def test_bad_names_are_refused(raw):
    with pytest.raises(AttachmentInvalid):
        _area().safe_file_name(raw)


def test_prepare_mints_area_ids_and_hashes():
    [one] = _area().prepare([IncomingFile("../s.png", "image/png", PNG)])
    assert one.attachment_id.startswith("wia_") and len(one.attachment_id) == 20
    assert (one.file_name, one.content_type, one.kind, one.size) == (
        "s.png", t.PNG, "image", len(PNG))


def test_keys_live_under_the_area_and_are_rechecked_against_the_row():
    area = _area()
    prefix = area.key_prefix(TENANT, "wi_1")
    assert prefix == f"tenants/{TENANT}/work-intake/wi_1/"
    row = {"object_key": f"{prefix}wia_1-a.png", "tenant_id": TENANT, "intake_id": "wi_1",
           "attachment_id": "wia_1", "content_type": t.PNG, "file_name": "a.png"}
    assert area.scoped_key(row) == row["object_key"]
    for other in ({"tenant_id": "long_chau"}, {"intake_id": "wi_2"},
                  {"object_key": f"tenants/{TENANT}/feedback/wi_1/a.png"}):
        with pytest.raises(ObjectKeyScopeError):
            area.scoped_key({**row, **other})


def test_an_out_of_scope_read_is_a_not_found_of_the_area():
    area = _area()
    row = {"object_key": "tenants/long_chau/work-intake/wi_1/a.png", "tenant_id": TENANT,
           "intake_id": "wi_1", "attachment_id": "wia_1", "content_type": t.PNG,
           "file_name": "a.png"}
    with patch("services.api.config_infra.get_s3_bucket_if_set", lambda: "b"), \
            pytest.raises(AttachmentNotFound):
        area.read_object(row)


def test_no_bucket_is_storage_unavailable():
    with patch("services.api.config_infra.get_s3_bucket_if_set", lambda: None), \
            pytest.raises(AttachmentStorageUnavailable):
        _area().bucket()


def test_content_disposition_never_injects_a_header():
    value = content_disposition('bảng "x"\r\n.xlsx')
    assert "\r" not in value and "\n" not in value and value.startswith("attachment;")


# ── store write + orphans ───────────────────────────────────────────────────

def test_a_partial_store_failure_counts_what_was_written_as_orphans():
    from services.api.routes_uploads import ObjectStoreWriteError

    area = _area()
    files = area.prepare([IncomingFile(f"s{i}.png", "image/png", PNG) for i in range(3)])
    written: list[str] = []

    def store_upload(*, key_prefix, safe_name, content, content_type):
        if len(written) == 2:
            raise ObjectStoreWriteError("minio down")
        written.append(f"{key_prefix}{safe_name}")
        return written[-1]

    with patch("services.api.routes_uploads._store_upload_to_object_store", store_upload), \
            pytest.raises(AttachmentStorageUnavailable):
        area.put_all(TENANT, "wi_1", files)
    assert [n for n, _ in area.count.calls] == ["agentos_x_orphan_objects_total"] * 2
    assert all(k.startswith(f"tenants/{TENANT}/work-intake/wi_1/wia_") for k in written)


def test_an_unconfigured_store_writes_nothing():
    area = _area()
    files = area.prepare([IncomingFile("s.png", "image/png", PNG)])
    with patch("services.api.routes_uploads._store_upload_to_object_store",
               lambda **_kw: None), pytest.raises(AttachmentStorageUnavailable):
        area.put_all(TENANT, "wi_1", files)
    assert area.count.calls == []


def test_put_all_returns_one_key_per_file():
    area = _area()
    files = area.prepare([IncomingFile("s.png", "image/png", PNG)])
    with patch("services.api.routes_uploads._store_upload_to_object_store",
               lambda *, key_prefix, safe_name, **_kw: key_prefix + safe_name):
        keys = area.put_all(TENANT, "wi_1", files)
    assert keys == {files[0].attachment_id:
                    f"tenants/{TENANT}/work-intake/wi_1/{files[0].attachment_id}-s.png"}


# ── bounded multipart ───────────────────────────────────────────────────────

class _Part:
    def __init__(self, name: str, body: bytes, ctype: str = "image/png") -> None:
        self.filename, self.body, self.content_type, self.size = name, body, ctype, len(body)


class _Http413(Exception):
    status_code = 413


async def _read(part: _Part, limit: int) -> bytes:
    if len(part.body) > limit:
        raise _Http413()
    return part.body


def _read_parts(parts, **kw):
    return asyncio.run(_area().read_parts(parts, read=_read, **kw))


def test_parts_are_read_within_the_budget():
    out = _read_parts([_Part("a.png", b"x" * 4), None, _Part("", b"")], max_files=2,
                      max_total=8)
    assert [(f.name, f.declared_type, f.content) for f in out] == [
        ("a.png", "image/png", b"x" * 4)]


def test_too_many_parts_is_refused_before_reading():
    with pytest.raises(AttachmentInvalid, match="tối đa 1 tệp"):
        _read_parts([_Part("a.png", b"x"), _Part("b.png", b"x")], max_files=1, max_total=8)


@pytest.mark.parametrize("sizes,max_file,code", [
    ((9,), None, "FILE_TOO_LARGE"),        # alone over the whole budget
    ((4, 5), None, "X_TOO_LARGE"),         # together over it
    ((1, 4), 3, "FILE_TOO_LARGE"),         # one file over its own cap
    ((3, 3, 3), 5, "X_TOO_LARGE"),         # the budget left is below the file cap
])
def test_over_budget_names_alone_or_together(sizes, max_file, code):
    parts = [_Part(f"{i}.png", b"x" * n) for i, n in enumerate(sizes)]
    with pytest.raises(AttachmentTooLarge) as err:
        _read_parts(parts, max_files=5, max_total=8, max_file=max_file)
    assert err.value.code == code


def test_a_reader_error_that_is_not_a_413_is_not_swallowed():
    async def boom(_part, _limit):
        raise RuntimeError("disk")

    with pytest.raises(RuntimeError, match="disk"):
        asyncio.run(_area().read_parts([_Part("a.png", b"x")], read=boom, max_files=1,
                                       max_total=8))


def test_the_area_raises_its_own_error_classes():
    class Invalid(Exception):
        def __init__(self, message, *, code=None):
            super().__init__(message)
            self.code = code

    area = _area(errors=AreaErrors(invalid=Invalid))
    with pytest.raises(Invalid):
        area.safe_file_name("..")
    with pytest.raises(Invalid) as err:
        area.classify("a.svg", "", b"<svg/>")
    assert err.value.code == "X_FILE_TYPE"


# ── One lazy counter: ``feedback.count`` delegates to ``object_attachments.count`` ──

def test_feedback_count_delegates_to_the_one_shared_counter():
    from services.runtime import feedback as fb
    from services.runtime import object_attachments as oa

    with patch.object(oa, "count") as shared:
        fb.count("agentos_feedback_rejected_total", "Feedback requests refused",
                 reason="X")
    shared.assert_called_once_with("agentos_feedback_rejected_total",
                                   "Feedback requests refused", reason="X")


def test_a_family_counted_from_both_doors_is_registered_once_and_moves_twice():
    from prometheus_client import REGISTRY

    from services.runtime import feedback as fb
    from services.runtime import object_attachments as oa

    name = "agentos_test_s0_shared_counter_total"
    before = REGISTRY.get_sample_value(name) or 0
    oa.count(name, "S0 shared counter")
    fb.count(name, "S0 shared counter")  # a second cache would hit "duplicate" and drop it
    assert REGISTRY.get_sample_value(name) == before + 2
    assert oa._METRICS[name] is REGISTRY._names_to_collectors[name]  # noqa: SLF001
    assert not hasattr(fb, "_METRICS")
