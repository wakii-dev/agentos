"""The mock's synthetic scans show the text the goldens expect (CI smoke, HR-08).

``giay-thai-san.png`` was one flat grey colour: on kind the vision tier was a double, on
CI the real VL model read "an empty grey image" and HR-08 ``h08_maternity_scan_ocr_match``
failed. Red when a sample is blank again, or its text drifts from the golden.
"""
from __future__ import annotations

import io

import pytest

from tools.mcp_mock.file_refs import FILES_DIR
from tools.mcp_mock.image_check import blank_png_reason
from tools.mcp_mock.make_scan_samples import SCAN_SAMPLES, main, render

_IMAGES = sorted(FILES_DIR.rglob("*.png"))


def _flat_png(mode: str = "RGB", colour=(215, 215, 215)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new(mode, (400, 300), colour).save(buf, format="PNG")
    return buf.getvalue()


def test_every_served_image_is_a_known_scan_sample():
    assert {str(p.relative_to(FILES_DIR)) for p in _IMAGES} == set(SCAN_SAMPLES)


@pytest.mark.parametrize("path", _IMAGES, ids=lambda p: p.name)
def test_every_served_image_shows_content(path):
    assert blank_png_reason(path.read_bytes()) is None


def test_sample_check_passes_on_the_committed_files():
    assert main(["--check"]) == 0


@pytest.mark.parametrize("mode,colour", [("RGB", (215, 215, 215)), ("L", 246),
                                         ("RGBA", (255, 255, 255, 255))])
def test_a_flat_image_is_reported_blank(mode, colour):
    assert "blank image" in blank_png_reason(_flat_png(mode, colour))


def test_a_non_png_is_reported_unreadable():
    assert blank_png_reason(b"%PDF-1.7").startswith("unreadable PNG")


def test_the_rendered_scan_carries_the_golden_ocr_text_and_stays_small():
    from services.tests.test_s2_h6_golden import SCAN_REF_FILE

    lines = SCAN_SAMPLES["ssc/" + "/".join(SCAN_REF_FILE)]
    text = "\n".join(lines)
    for field in ("Ho ten: Nhan Vien Mau Mot Le Bon", "Ly do nghi: Thai san",
                  "tu ngay 01/09/2026", "den ngay 28/02/2027", "khong phai chung tu that"):
        assert field in text
    body = render(lines)
    assert blank_png_reason(body) is None and len(body) < 32_000


def test_every_png_ref_in_the_fixtures_is_a_scan_sample():
    import re

    refs = set()
    for fixture in (FILES_DIR.parent / "fixtures").glob("*.json"):
        refs |= {f"{server}/{rest}" for server, rest in re.findall(
            r"minio://mock/tenants/\{tenant\}/mcp/([a-z0-9-]+)/([^\"]+\.png)",
            fixture.read_text("utf-8"))}
    assert refs and refs <= set(SCAN_SAMPLES)
