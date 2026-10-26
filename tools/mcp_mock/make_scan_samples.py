"""Regenerate the mock's synthetic SCANNED document images (``files/**/*.png``).

Synthetic and PII-free: invented names ("Nhan Vien Mau …"), a "mau tong hop, khong phai
chung tu that" banner on every page. The text is exactly what the goldens expect the
vision tier to read (HR-08 ``h08_maternity_scan_ocr_match`` →
``services/tests/test_s2_h6_golden.py``), so the extractor finds ho_ten / loai_nghi /
tu_ngay / den_ngay. The PDF samples carry a text layer and need no OCR; only images live
here.

Needs Pillow (in the services virtualenv, not in the mock image — run it on a dev box):

    .venv/bin/python -m tools.mcp_mock.make_scan_samples          # rewrite the files
    .venv/bin/python -m tools.mcp_mock.make_scan_samples --check  # exit 1 if out of date

``--check`` only proves each sample exists and is not blank (the selftest gate does the same);
it never compares bytes, which may differ between Pillow versions.
"""
from __future__ import annotations

import argparse
import io
import sys

from .file_refs import FILES_DIR

#: relative path under ``files/`` → the lines printed on the page (top to bottom)
SCAN_SAMPLES: dict[str, tuple[str, ...]] = {
    "ssc/SSC-MOCK-0104/giay-thai-san.png": (
        "GIAY CHUNG NHAN NGHI VIEC HUONG BHXH (mau tong hop, khong phai chung tu that)",
        "Ho ten: Nhan Vien Mau Mot Le Bon",
        "Ly do nghi: Thai san",
        "Nghi tu ngay 01/09/2026 den ngay 28/02/2027",
    ),
}

_WIDTH, _MARGIN, _FONT_PX, _LINE_PX = 1000, 40, 22, 40


def render(lines: tuple[str, ...]) -> bytes:
    """A grayscale "scan": off-white page, a frame, the lines in dark ink. Small PNG."""
    from PIL import Image, ImageDraw, ImageFont

    height = _MARGIN * 2 + _LINE_PX * len(lines) + 20
    page = Image.new("L", (_WIDTH, height), 246)
    draw = ImageDraw.Draw(page)
    draw.rectangle((10, 10, _WIDTH - 11, height - 11), outline=120, width=2)
    font = ImageFont.load_default(size=_FONT_PX)
    for i, line in enumerate(lines):
        draw.text((_MARGIN, _MARGIN + i * _LINE_PX), line, fill=20, font=font)
    buf = io.BytesIO()
    page.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="exit 1 when a sample is missing or blank instead of writing")
    args = parser.parse_args(argv)
    from .image_check import blank_png_reason

    bad = 0
    for rel, lines in SCAN_SAMPLES.items():
        path = FILES_DIR / rel
        if args.check:
            reason = (blank_png_reason(path.read_bytes()) if path.is_file()
                      else "missing")
            if reason:
                print(f"{rel}: {reason}", file=sys.stderr)
                bad += 1
            continue
        body = render(lines)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        print(f"wrote {rel} ({len(body)} bytes)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
