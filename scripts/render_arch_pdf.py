"""Convert HTML architecture doc to PDF using Playwright (Chromium headless).

Renders Mermaid diagrams via in-page JS execution before printing to PDF.
"""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
HTML = ROOT / "docs/architecture/agentops-technical-architecture.html"
PDF = ROOT / "docs/architecture/agentops-technical-architecture.pdf"


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1280, "height": 1800})
        url = HTML.resolve().as_uri()
        print(f"Loading: {url}")
        await page.goto(url, wait_until="networkidle", timeout=60000)
        # Allow Mermaid to finish rendering all diagrams
        await page.wait_for_function(
            "Array.from(document.querySelectorAll('.mermaid')).every("
            "el => el.querySelector('svg') !== null)",
            timeout=60000,
        )
        # Extra settle time
        await page.wait_for_timeout(1500)
        await page.emulate_media(media="print")
        await page.pdf(
            path=str(PDF),
            format="A4",
            margin={"top": "18mm", "right": "15mm", "bottom": "18mm", "left": "15mm"},
            print_background=True,
            prefer_css_page_size=True,
            display_header_footer=True,
            footer_template=(
                '<div style="font-size:8pt;color:#7a8090;width:100%;'
                'text-align:center;padding:0 15mm">'
                'AgentOps Platform · Architecture v2.0 — '
                '<span class="pageNumber"></span> / <span class="totalPages"></span>'
                "</div>"
            ),
            header_template='<div></div>',
        )
        await browser.close()
        print(f"PDF written: {PDF} ({PDF.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    asyncio.run(main())
