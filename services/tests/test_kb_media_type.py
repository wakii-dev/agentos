"""#2777 — the KB original's media type is decided server-side, in ONE place.

Pure tests (no DB): ``knowledge.media_type`` decides the stored type from the file
name + leading bytes (never the uploader's header) and the type/disposition every
presigned link is served with. Each test is RED without the fix: before #2777 the
stored type was ``file.content_type`` verbatim and ``presign_source_url`` signed the
stored value with whatever disposition the caller asked for, so an octet-stream PDF
was a download and an HTML upload rendered inline.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import media_type

PDF = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"
HTML = b"<!doctype html><html><script>alert(1)</script></html>"


@pytest.mark.parametrize(("name", "prefix", "want"), [
    ("chinh-sach.pdf", PDF, "application/pdf"),
    ("chinh-sach.PDF", b"", "application/pdf"),
    ("quy-dinh.docx", b"PK\x03\x04", "application/vnd.openxmlformats-officedocument."
                                      "wordprocessingml.document"),
    ("bang.xlsx", b"PK\x03\x04", "application/vnd.openxmlformats-officedocument."
                                 "spreadsheetml.sheet"),
    ("ghi-chu.txt", b"hello", "text/plain"),
    ("huong-dan.md", b"# x", "text/markdown"),
    ("trang.html", HTML, "text/html"),
    ("khong-duoi", PDF, "application/pdf"),       # sniff when the name says nothing
    ("khong-duoi", b"\x00\x01", "application/octet-stream"),
])
def test_detect_uses_name_then_bytes(name, prefix, want):
    assert media_type.detect(name, prefix) == want


def test_stored_ignores_the_client_header_when_the_name_decides():
    # The browser's claim never wins over the allowlisted extension.
    assert media_type.stored("a.pdf", PDF, "text/html") == "application/pdf"
    assert media_type.stored("a.pdf", PDF, "application/octet-stream") == "application/pdf"
    # Mismatched content: the name decides, and a .pdf is never served as HTML.
    assert media_type.stored("a.pdf", HTML, "text/html") == "application/pdf"
    assert media_type.stored("a.html", PDF, "application/pdf") == "text/html"


def test_stored_keeps_a_server_hint_only_when_name_and_bytes_say_nothing():
    assert media_type.stored("blob", b"\x00", "Application/PDF; x=1") == "application/pdf"
    assert media_type.stored("blob", b"\x00", None) == "application/octet-stream"


@pytest.mark.parametrize(("key", "stored", "want"), [
    ("kb/frt/u1/a.pdf", "application/octet-stream", ("application/pdf", True)),
    ("kb/frt/u1/a.pdf", "text/html", ("application/pdf", True)),
    ("kb/frt/u1/a.txt", None, ("text/plain", True)),
    ("kb/frt/u1/a.html", "text/html", ("text/html", False)),
    ("kb/frt/u1/a.htm", "application/pdf", ("text/html", False)),
    ("kb/frt/u1/a.docx", None, (media_type.detect("a.docx"), False)),
    ("kb/frt/u1/a.md", "text/markdown", ("text/markdown", False)),
    ("kb/frt/u1/blob", "image/svg+xml", ("image/svg+xml", False)),
    ("kb/frt/u1/blob", "image/png", ("image/png", True)),
    ("kb/frt/u1/blob", None, ("application/octet-stream", False)),
])
def test_serving_derives_from_the_key_and_inlines_only_the_safe_set(key, stored, want):
    assert media_type.serving(key, stored) == want


class _Presigner:
    def __init__(self) -> None:
        self.params: dict = {}

    def generate_presigned_url(self, operation, Params=None, ExpiresIn=None):  # noqa: N803
        self.params = dict(Params or {})
        return "https://minio.example/x"


@pytest.fixture()
def presigner(monkeypatch):
    fake = _Presigner()
    monkeypatch.setattr("services.infra.s3_client.get_s3_presign_client", lambda: fake)
    return fake


def test_presign_serves_an_octet_stream_pdf_inline_as_pdf(presigner):
    from services.api._kb_upload import presign_source_url

    presign_source_url("kb/frt/u1/phu-cap.pdf", disposition="inline",
                       content_type="application/octet-stream", filename="phu-cap.pdf")

    assert presigner.params["ResponseContentType"] == "application/pdf"
    assert presigner.params["ResponseContentDisposition"].startswith("inline;")


def test_presign_never_serves_html_inline(presigner):
    from services.api._kb_upload import presign_source_url

    presign_source_url("kb/frt/u1/trang.html", disposition="inline",
                       content_type="text/html", filename="trang.html")

    assert presigner.params["ResponseContentDisposition"].startswith("attachment;")
    assert presigner.params["ResponseContentType"] == "text/html"


def test_presign_gives_plain_text_a_charset(presigner):
    from services.api._kb_upload import presign_source_url

    presign_source_url("kb/frt/u1/a.txt", disposition="inline", filename="a.txt")

    assert presigner.params["ResponseContentType"] == "text/plain; charset=utf-8"
    assert presigner.params["ResponseContentDisposition"].startswith("inline;")
