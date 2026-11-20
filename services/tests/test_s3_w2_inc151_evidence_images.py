"""INC-15.1 evidence images as a reader sees them (GitLab #2047, spec ams-inc-15-1-aegis).

The golden (``wf_ams_inc_15_1.jsonl``) pins the rows of both images; this file reads the PDF each
PNG is rasterized from, over the same 13 synthetic cases through the offline fake engine, for
what a frame pin cannot see: the voucher image states its source ONCE, the ledger image has no
UTC time and no "chưa có" in a cell that simply has nothing, and every ledger window is one page.
"""
from __future__ import annotations

import pymupdf
import pytest

from services.runtime.report_delivery import renderers
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests.test_ams_2275_intake_block import install_view, intake_model
from services.tests.test_s3_w2_golden import GOLDEN, PACK_FILE


@pytest.fixture(scope="module")
def images(tmp_path_factory) -> dict[str, list[tuple[int, str]]]:
    """``{"voucher" | "points": [(pages, text), …]}`` of every image the golden draws."""
    drawn: dict[str, list[tuple[int, str]]] = {"voucher": [], "points": []}
    real = renderers._pdf_bytes

    def spy(report, language, *, image=None, header=None):
        pdf = real(report, language, image=image, header=header)
        if image is not None:
            with pymupdf.open(stream=pdf, filetype="pdf") as document:
                text = "\n".join(page.get_text() for page in document)
                drawn[image.filename.split("-")[0]].append((document.page_count, text))
        return pdf

    patch = pytest.MonkeyPatch()
    patch.setattr(renderers, "_pdf_bytes", spy)
    try:
        # #2275: the intake block binds W1 tables by name and asks the use-case detector
        run_golden(GOLDEN / "wf_ams_inc_15_1.jsonl", tmp_path_factory.mktemp("g"),
                   compile_workflows(install_view(load_pack_file(PACK_FILE)), "long_chau"),
                   tenant="long_chau", model=intake_model)
    finally:
        patch.undo()
    assert len(drawn["voucher"]) >= 10 and len(drawn["points"]) >= 9
    return drawn


def test_the_voucher_image_states_its_source_once(images):
    for _, text in images["voucher"]:
        assert " ".join(text.split()).count("Đọc từ") == 1


def test_ledger_times_are_local_and_empty_cells_are_not_called_missing(images):
    for _, text in images["points"]:
        assert "UTC" not in text
        lines = [line.strip() for line in text.splitlines()]
        lines = lines[lines.index("STT"):]  # the table (an info line may say "chưa có": no name)
        cells = lines + [a + " " + b for a, b in zip(lines, lines[1:])]  # a cell may wrap
        assert "chưa có" not in cells
    flat = " ".join(" ".join(t.split()) for _, t in images["points"])
    assert "10:00" in flat and "03:00" not in flat  # the fixture's 03:00Z rows, in Asia/Ho_Chi_Minh


def test_every_ledger_window_is_one_page(images):
    assert max(pages for pages, _ in images["points"]) == 1
    assert any(text.count("Tích điểm") >= 11 for _, text in images["points"])
