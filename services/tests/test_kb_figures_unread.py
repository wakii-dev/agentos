"""Figures the ingest did not read on pages that DO carry text (#2780, HR feedback 3.2).

The HR case: "4.1. Lưu đồ — Các bước thực hiện theo lưu đồ dưới đây:" followed by a
flowchart IMAGE ingested as ``ready`` with ``processing_warning = null`` — the flowchart
was dropped and nobody was told. :func:`pdf_pages.image_pages_unread` cannot see it by
design (the page has plenty of text), and DOCX drawings had no signal at all.

Groups:

A. PDF geometry — a figure on a text page is reported with its page and the line above
   it; logos, signatures, banners, page backgrounds and repeated letterheads are not;
   a picture page already reported page-wise is not reported twice.
B. DOCX — a large body drawing is reported with the paragraph before it; a small one
   or one in the header is not.
C. The flag reaches the row through the REAL ingest activity, and the admin read says
   where the gap is (page / section / line before) — the "every half is green and the
   admin still sees nothing" shape rules.md §8.5 forbids.

PDFs are built in-process with PyMuPDF (ASCII text: the built-in font has no Vietnamese
glyphs — the Vietnamese section match is covered by the DB test in group C).
"""
from __future__ import annotations

import io

import pytest

from services.runtime.knowledge import figures_unread as fu
from services.runtime.knowledge.figures_unread import UnreadFigure
from services.runtime.knowledge.source_parse import to_markdown

pymupdf = pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency")

TENANT = "fptshop"
PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LEAD_IN = "Cac buoc thuc hien theo luu do duoi day:"
#: Enough text per page to pass the whole-document gate — the "text page" the
#: page-level rule leaves alone.
BODY = [
    "Quy trinh thu nghiem ho tro sinh con ap dung cho nhan vien chinh thuc.",
    "Muc 1. Pham vi: nhan vien chinh thuc cua cong ty khi sinh con.",
    "Muc 4. Trinh tu thuc hien",
    "4.1. Luu do",
    LEAD_IN,
]
AFTER = [
    "4.2. Thoi han",
    "Ho so nop trong 30 ngay ke tu ngay sinh con, qua bo phan nhan su cua don vi.",
    "Nhan vien nop giay khai sinh ban sao va don de nghi theo mau cua cong ty.",
    "Bo phan nhan su kiem tra ho so va chuyen phong tai chinh chi tra cung ky luong.",
    "Truong hop ho so thieu, bo phan nhan su bao lai nhan vien trong 5 ngay lam viec.",
]


def _pixmap(w: int = 400, h: int = 300):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, w, h))
    pix.set_rect(pix.irect, (200, 200, 200))
    return pix


def _text_page(doc, *, image_rect=None, extra_images=(), xref: int = 0) -> int:
    """A Letter page with BODY above ``image_rect`` and AFTER below it; returns the xref
    of the image drawn in ``image_rect`` (reused when ``xref`` is given)."""
    page = doc.new_page()
    page.insert_text((56, 80), BODY, fontsize=11)
    page.insert_text((56, 580), AFTER, fontsize=11)
    drawn = 0
    if image_rect is not None:
        rect = pymupdf.Rect(*image_rect)
        # keep_proportion=False: the drawn box IS ``image_rect`` (no letterboxing).
        drawn = (page.insert_image(rect, xref=xref, keep_proportion=False) if xref
                 else page.insert_image(rect, pixmap=_pixmap(), keep_proportion=False))
    for rect in extra_images:
        page.insert_image(pymupdf.Rect(*rect), pixmap=_pixmap(60, 40))
    return drawn


def _bytes(doc) -> bytes:
    data = doc.tobytes()
    doc.close()
    return bytes(data)


#: The flowchart under the lead-in line (the #401 reproduction on ci: 27 % of the page).
FLOWCHART = (56, 160, 536, 440)


# ═══ group A — PDF ══════════════════════════════════════════════════════════


def test_a_flowchart_on_a_text_page_is_reported_with_its_page_and_the_line_before_it():
    """RED on ``origin/ci``: ``ParsedSource`` had no ``figures_unread`` and the page
    carries text, so ``image_pages_unread`` stays empty — the drop was silent."""
    doc = pymupdf.open()
    _text_page(doc, image_rect=FLOWCHART)
    parsed = to_markdown(_bytes(doc), "quy-trinh.pdf", PDF_MIME)

    assert parsed.image_pages_unread == ()          # the page-level rule is unchanged …
    assert parsed.figures_unread == (UnreadFigure(page=1, after=LEAD_IN),)   # … this sees it
    assert "4.2. Thoi han" in parsed.markdown       # and the text is still read


@pytest.mark.parametrize("rect", [
    (470, 640, 560, 700),     # signature / stamp — ~1 % of the page
    (0, 0, 612, 85),          # full-width letterhead banner — 11 % of the page, 11 % tall
    (0, 0, 612, 792),         # page background / scan behind a text layer — the page itself
])
def test_logos_banners_and_page_backgrounds_are_not_figures(rect):
    doc = pymupdf.open()
    _text_page(doc, image_rect=rect, extra_images=[(500, 20, 560, 60)])   # + a small logo
    parsed = to_markdown(_bytes(doc), "quy-trinh.pdf", PDF_MIME)
    assert parsed.figures_unread == ()


def test_an_image_on_most_pages_is_furniture_but_a_one_off_figure_is_not():
    """A watermark drawn big on every page is page furniture, not content."""
    doc = pymupdf.open()
    watermark = (150, 250, 460, 520)
    xref = _text_page(doc, image_rect=watermark)
    _text_page(doc, image_rect=watermark, xref=xref)
    _text_page(doc, image_rect=watermark, xref=xref)
    page = doc[1]
    page.insert_image(pymupdf.Rect(*FLOWCHART), pixmap=_pixmap(500, 300))   # one real figure
    parsed = to_markdown(_bytes(doc), "quy-trinh.pdf", PDF_MIME)
    assert [f.page for f in parsed.figures_unread] == [2]


@pytest.mark.parametrize("rect", [
    (40, 60, 572, 700),       # scan behind an OCR text layer, auto-cropped to 76 % of the page
    (150, 60, 460, 330),      # watermark behind body text on a one-page decision
])
def test_a_picture_with_text_layer_text_inside_it_is_not_a_figure(rect):
    """Its text was read: the picture is a scan behind its own OCR layer, or a watermark
    behind body text — not content the ingest dropped."""
    doc = pymupdf.open()
    _text_page(doc, image_rect=rect)
    parsed = to_markdown(_bytes(doc), "quyet-dinh.pdf", PDF_MIME)
    assert parsed.figures_unread == ()


def test_a_running_header_is_never_the_anchor():
    """A line on every page (header) is stripped from the stored text, so it would place
    the figure nowhere or in the wrong section: the anchor skips it."""
    doc = pymupdf.open()
    for _ in range(2):
        page = doc.new_page()
        page.insert_text((56, 40), "CONG TY CO PHAN BAN LE KY THUAT SO - QUY TRINH NOI BO",
                         fontsize=9)
        page.insert_text((56, 520), AFTER, fontsize=11)
    doc[0].insert_text((56, 80), BODY, fontsize=11)
    doc[1].insert_image(pymupdf.Rect(56, 60, 536, 400), pixmap=_pixmap(),
                        keep_proportion=False)
    parsed = to_markdown(_bytes(doc), "quy-trinh.pdf", PDF_MIME)
    assert parsed.figures_unread == (UnreadFigure(page=2, after=""),)


def test_a_failing_figure_probe_keeps_the_page_observation(monkeypatch):
    """The figure probe is advisory; the page text / image facts the scan routing reads
    must survive it (before isolation one bad image made inspection return ``()``)."""
    from services.runtime.knowledge import pdf_pages

    def boom(*_a, **_k):
        raise RuntimeError("cannot decode image")

    monkeypatch.setattr(pdf_pages, "_page_figures", boom)
    doc = pymupdf.open()
    _text_page(doc, image_rect=FLOWCHART)
    scan = doc.new_page()
    scan.insert_image(pymupdf.Rect(60, 200, 520, 545), pixmap=_pixmap())
    pages = pdf_pages.inspect_pdf_pages(_bytes(doc), "quy-trinh.pdf")
    assert [(p.number, p.has_image, p.figures) for p in pages] == [(1, True, ()), (2, True, ())]
    assert pdf_pages.image_pages_unread(pages) == (2,)


def test_a_table_of_contents_does_not_place_a_figure():
    rows = [fu._Row("muc 4. trinh tu .... 3", None, "", True),
            fu._Row("muc 4. trinh tu 4.1. luu do", None, "Mục 4", False)]
    assert fu._find(rows, "muc 4. trinh tu", 0, None) == 1
    assert fu._find(rows[:1], "muc 4. trinh tu", 0, None) == 0   # only the TOC holds it
    assert fu._is_toc("Mục 1. Phạm vi ........ 1\nMục 2. Đối tượng\t2\nMục 4. Trình tự …… 3")
    assert not fu._is_toc("Mục 4. Trình tự thực hiện\n4.1. Lưu đồ")


def test_distinct_screenshots_in_a_fixed_template_are_not_furniture():
    """A user guide with one same-size screenshot per page at the same spot: the layout
    repeats, the pictures do not — every one of them is content (pixel digest differs)."""
    doc = pymupdf.open()
    for shade in (60, 120, 180):
        _text_page(doc)
        pix = _pixmap()
        pix.set_rect(pymupdf.IRect(0, 0, 200, 150), (shade, 30, 30))
        doc[-1].insert_image(pymupdf.Rect(*FLOWCHART), pixmap=pix, keep_proportion=False)
    parsed = to_markdown(_bytes(doc), "huong-dan.pdf", PDF_MIME)
    assert [f.page for f in parsed.figures_unread] == [1, 2, 3]


def test_a_picture_page_is_reported_once_as_a_page_not_again_as_a_figure():
    doc = pymupdf.open()
    _text_page(doc)
    _text_page(doc)
    shot = doc.new_page()
    shot.insert_text((72, 60), "Hinh 1. Man hinh", fontsize=11)
    shot.insert_image(pymupdf.Rect(60, 200, 520, 545), pixmap=_pixmap())
    parsed = to_markdown(_bytes(doc), "huong-dan.pdf", PDF_MIME)
    assert parsed.image_pages_unread == (3,)
    assert parsed.figures_unread == ()


def test_the_size_rule_boundaries():
    assert fu.is_figure(30, 40, 100, 100)          # 12 %, 30 % wide, 40 % tall
    assert not fu.is_figure(100, 9, 100, 100)      # 9 % — under the area floor
    assert not fu.is_figure(100, 12, 100, 100)     # 12 % but only 12 % tall (banner)
    assert not fu.is_figure(95, 90, 100, 100)      # 85.5 % — the page itself
    assert not fu.is_figure(0, 40, 100, 100)


# ═══ group B — DOCX ═════════════════════════════════════════════════════════


def _docx(*, picture_cm: float | None = 14.0, header_picture: bool = False) -> bytes:
    docx = pytest.importorskip("docx")
    from docx.shared import Cm

    png = _pixmap().tobytes("png")
    document = docx.Document()
    document.add_paragraph("Mục 4. Trình tự thực hiện")
    document.add_paragraph("Các bước thực hiện theo lưu đồ dưới đây:")
    if picture_cm:
        document.add_picture(io.BytesIO(png), width=Cm(picture_cm))
    document.add_paragraph("4.2. Thời hạn: hồ sơ nộp trong 30 ngày.")
    if header_picture:
        run = document.sections[0].header.paragraphs[0].add_run()
        run.add_picture(io.BytesIO(png), width=Cm(16))
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def test_a_docx_flowchart_is_reported_with_the_paragraph_before_it():
    """RED on ``origin/ci``: ``doc_parser`` keeps paragraphs and tables and drops every
    drawing, with nothing recorded."""
    parsed = to_markdown(_docx(), "quy-trinh.docx", DOCX_MIME)
    assert parsed.figures_unread == (
        UnreadFigure(page=None, after="Các bước thực hiện theo lưu đồ dưới đây:"),)


@pytest.mark.parametrize("kwargs", [
    {"picture_cm": 2.0},                               # an icon in the body
    {"picture_cm": None, "header_picture": True},      # the logo in the header
])
def test_small_and_header_pictures_in_a_docx_are_not_figures(kwargs):
    assert to_markdown(_docx(**kwargs), "quy-trinh.docx", DOCX_MIME).figures_unread == ()


#: A Word-drawn flowchart: a shape with a text box, wrapped the way Word writes it — the
#: DrawingML shape in ``mc:Choice`` and a VML copy (same text box) in ``mc:Fallback``.
_SHAPE_FLOWCHART = """<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
 xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
 xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
 xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
 xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
 xmlns:v="urn:schemas-microsoft-com:vml"><mc:AlternateContent>
<mc:Choice Requires="wps"><w:drawing><wp:inline><wp:extent cx="5400000" cy="3600000"/>
<wp:docPr id="1" name="Luu do"/><a:graphic><a:graphicData
 uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp><wps:txbx>
<w:txbxContent><w:p><w:r><w:t>Bat dau</w:t></w:r></w:p><w:p><w:r><w:t>Duyet ho so</w:t></w:r>
</w:p></w:txbxContent></wps:txbx></wps:wsp></a:graphicData></a:graphic></wp:inline>
</w:drawing></mc:Choice><mc:Fallback><w:pict><v:rect style="width:425pt;height:283pt">
<v:textbox><w:txbxContent><w:p><w:r><w:t>Bat dau</w:t></w:r></w:p></w:txbxContent>
</v:textbox></v:rect></w:pict></mc:Fallback></mc:AlternateContent></w:r>"""


def test_a_shape_drawn_docx_flowchart_is_counted_once_and_anchored_on_body_text():
    """The text-box text ("Bat dau", "Duyet ho so") is not stored by ``doc_parser``: it is
    neither the anchor nor a body paragraph, and the VML fallback copy is not a second
    figure."""
    docx = pytest.importorskip("docx")
    from docx.oxml import parse_xml

    document = docx.Document()
    document.add_paragraph("Mục 4. Trình tự thực hiện")
    document.add_paragraph("Các bước thực hiện theo lưu đồ dưới đây:")
    document.add_paragraph()._p.append(parse_xml(_SHAPE_FLOWCHART))
    document.add_paragraph("4.2. Thời hạn: hồ sơ nộp trong 30 ngày.")
    out = io.BytesIO()
    document.save(out)
    assert fu.docx_figures_unread(out.getvalue()) == (
        UnreadFigure(page=None, after="Các bước thực hiện theo lưu đồ dưới đây:"),)


def test_a_docx_anchor_renders_tabs_and_breaks_like_the_stored_paragraph():
    """``doc_parser`` stores ``Paragraph.text`` (tab ⇒ ``\\t``, break ⇒ ``\\n``); an anchor
    that glued the runs together ("4.1.Lưu đồ") would never match it."""
    docx = pytest.importorskip("docx")
    from docx.shared import Cm

    document = docx.Document()
    heading = document.add_paragraph()
    heading.add_run("4.1.").add_tab()
    heading.add_run("Lưu đồ")
    lead = document.add_paragraph().add_run("Các bước")
    lead.add_break()
    lead.add_text("theo lưu đồ:")
    document.add_picture(io.BytesIO(_pixmap().tobytes("png")), width=Cm(14))
    out = io.BytesIO()
    document.save(out)
    assert fu.docx_figures_unread(out.getvalue()) == (
        UnreadFigure(page=None, after="Các bước theo lưu đồ:"),)
    assert fu._body_text(heading._p) == "4.1. Lưu đồ"


def test_an_unreadable_docx_gives_no_figures_instead_of_failing():
    assert fu.docx_figures_unread(b"not a zip") == ()


def test_a_docx_without_a_page_size_says_so_instead_of_reporting_no_figures(caplog):
    """No ``w:pgSz`` ⇒ no page to measure a drawing against. RED before the fix: the
    zero page size silently failed every drawing, logging nothing."""
    pytest.importorskip("docx")
    from docx import Document

    document = Document(io.BytesIO(_docx()))
    sect_pr = document.sections[0]._sectPr
    for pg_sz in sect_pr.findall(f"{{{fu._W}}}pgSz"):
        sect_pr.remove(pg_sz)
    out = io.BytesIO()
    document.save(out)
    with caplog.at_level("WARNING", logger="agentos.knowledge.figures_unread"):
        assert fu.docx_figures_unread(out.getvalue()) == ()
    assert any("no page size" in r.getMessage() for r in caplog.records)


# ═══ group C — through the real ingest activity to the admin read ═══════════


@pytest.fixture()
def originals(monkeypatch) -> dict[str, bytes]:
    from services.runtime.activities import _s3

    stored: dict[str, bytes] = {}
    monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: stored[key])
    return stored


def test_the_figure_reaches_the_document_screen_through_the_real_ingest_activity(originals):
    """``kb_ingest_document`` → ``_record_parse_flags`` → ``quality_flags`` → the admin
    detail read. RED on ``origin/ci`` (no flag, ``processing_warning`` null — the #401
    reproduction) and RED when ``_record_parse_flags`` still returns early for a parse
    that found figures but no picture pages."""
    import asyncio
    import uuid

    from services.api._kb_db import kb_connection
    from services.api._kb_docs_db import get_document
    from services.api.app import get_store
    from services.runtime.activities import kb_ingest

    doc = pymupdf.open()
    _text_page(doc, image_rect=FLOWCHART)
    object_key = f"kb/{TENANT}/{uuid.uuid4().hex[:12]}/quy-trinh.pdf"
    originals[object_key] = _bytes(doc)
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) "
                "VALUES (%s, NULL, %s) ON CONFLICT "
                "(coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id", (TENANT, "FPTShop"))
            scope_id = int(cur.fetchone()["id"])
        conn.commit()

    result = asyncio.run(kb_ingest.kb_ingest_document({"store": get_store()}, params={
        "tenant_id": TENANT, "object_key": object_key, "filename": "quy-trinh.pdf",
        "title": "quy-trinh.pdf", "collection_name": "policy",
        "content_type": PDF_MIME, "mime_type": PDF_MIME,
        "scope_ids": [scope_id], "audience": [{"kind": "all"}]}))

    with kb_connection() as conn:
        row = get_document(conn, TENANT, int(result["document_id"]))
    assert result["status"] == "ready" and row["status"] == "ready"   # still in service
    warning = row["processing_warning"]
    assert warning["figures_unextracted"] == 1 and warning["pages_unextracted"] == 0
    [part] = warning["unread_parts"]
    assert (part["kind"], part["page"], part["after"]) == ("figure", 1, LEAD_IN)
