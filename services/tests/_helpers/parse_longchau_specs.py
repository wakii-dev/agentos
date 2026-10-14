"""Parse 5 Long Châu AF .docx specs into normalized intake markdown.

Usage: python -m services.tests._helpers.parse_longchau_specs
"""
from __future__ import annotations

import re
from pathlib import Path
from docx import Document

SPEC_DIR = Path(__file__).resolve().parents[3] / "docs" / "requirements" / "af" / "long-chau"
OUTPUT = Path(__file__).resolve().parents[3] / "docs" / "_overnight" / "long-chau-intake-normalized.md"

SPECS = [
    ("F-NhungMTH5-AI_Ready_DoiSoatThue.docx", "tax", "Đối soát thuế (Tax Reconciliation)"),
    ("F-TranBTH-AI_Ready_DoiSoatViDienTu.docx", "ewallet", "Đối soát ví điện tử (E-wallet Reconciliation)"),
    ("F-Vantt19-AI_Ready_DoiSoatDoanhThuGiaVon.docx", "revenue_cogs", "Đối soát doanh thu giá vốn (Revenue/COGS Reconciliation)"),
    ("AI_Ready_DoiSoatCOD-(XANHSM).docx", "cod_gsm", "Đối soát COD Xanh SM (COD GSM Reconciliation)"),
    ("NhungHC-BRV-BCQ.docx", "cash", "Đối soát tiền mặt BRV/BCQ (Cash Reconciliation)"),
]


def extract_tables(doc: Document) -> list[list[list[str]]]:
    """Extract all tables as list of rows of cells."""
    tables = []
    for table in doc.tables:
        rows = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            rows.append(cells)
        tables.append(rows)
    return tables


def extract_paragraphs(doc: Document) -> list[str]:
    """Extract non-empty paragraphs."""
    return [p.text.strip() for p in doc.paragraphs if p.text.strip()]


def categorize_content(paragraphs: list[str], tables: list[list[list[str]]]) -> dict:
    """Categorize extracted content into structured sections."""
    result = {
        "input_columns": [],
        "output_columns": [],
        "validation_rules": [],
        "report_names": [],
        "approval_points": [],
        "owner_contact": [],
        "raw_paragraphs": [],
        "raw_tables": tables,
    }

    input_kw = re.compile(r"(input|đầu vào|nguồn dữ liệu|dữ liệu đầu vào|file.*nhập|source)", re.IGNORECASE)
    output_kw = re.compile(r"(output|đầu ra|kết quả|báo cáo|report|file.*xuất)", re.IGNORECASE)
    rule_kw = re.compile(r"(rule|quy tắc|logic|điều kiện|validate|kiểm tra|so sánh|đối chiếu|matching)", re.IGNORECASE)
    report_kw = re.compile(r"(report|báo cáo|file.*xuất|output.*file|tên file)", re.IGNORECASE)
    approval_kw = re.compile(r"(approve|phê duyệt|xác nhận|confirm|ký duyệt)", re.IGNORECASE)
    owner_kw = re.compile(r"(owner|người.*phụ trách|liên hệ|email|contact|BU)", re.IGNORECASE)

    for p in paragraphs:
        result["raw_paragraphs"].append(p)
        if input_kw.search(p):
            result["input_columns"].append(p)
        if output_kw.search(p):
            result["output_columns"].append(p)
        if rule_kw.search(p):
            result["validation_rules"].append(p)
        if report_kw.search(p):
            result["report_names"].append(p)
        if approval_kw.search(p):
            result["approval_points"].append(p)
        if owner_kw.search(p):
            result["owner_contact"].append(p)

    # Also scan table headers for column info
    for table in tables:
        if not table:
            continue
        header = table[0]
        header_text = " | ".join(header)
        if input_kw.search(header_text):
            result["input_columns"].append(f"[TABLE HEADER] {header_text}")
        if output_kw.search(header_text):
            result["output_columns"].append(f"[TABLE HEADER] {header_text}")

    return result


def format_table_md(table: list[list[str]], max_rows: int = 20) -> str:
    """Format a table as markdown (truncated)."""
    if not table:
        return ""
    lines = []
    for i, row in enumerate(table[:max_rows]):
        lines.append("| " + " | ".join(row) + " |")
        if i == 0:
            lines.append("|" + "|".join(["---"] * len(row)) + "|")
    if len(table) > max_rows:
        lines.append(f"| ... ({len(table) - max_rows} more rows) |")
    return "\n".join(lines)


def write_normalized(specs_data: list[tuple[str, str, str, dict]]) -> None:
    """Write normalized intake markdown."""
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Long Châu AF — Normalized Intake from BU Specs",
        "",
        "Generated: 2026-05-17T22:55+07:00",
        "Source: `docs/requirements/af/long-chau/`",
        "",
        "---",
        "",
    ]

    for filename, slug, title, data in specs_data:
        lines.append(f"## {title}")
        lines.append(f"**File**: `{filename}`")
        lines.append(f"**Slug**: `longchau_{slug}`")
        lines.append("")

        # Input columns
        lines.append("### Source / Input Columns")
        if data["input_columns"]:
            for item in data["input_columns"]:
                lines.append(f"- {item}")
        else:
            lines.append("- TBD: BU confirm — no explicit input column list found in docx")
        lines.append("")

        # Output columns
        lines.append("### Output Columns / Reports")
        if data["output_columns"]:
            for item in data["output_columns"]:
                lines.append(f"- {item}")
        else:
            lines.append("- TBD: BU confirm — no explicit output column list found in docx")
        if data["report_names"]:
            lines.append("")
            lines.append("**Report references:**")
            for item in data["report_names"]:
                lines.append(f"- {item}")
        lines.append("")

        # Business rules
        lines.append("### Business Rules (verbatim)")
        if data["validation_rules"]:
            for item in data["validation_rules"]:
                lines.append(f'- "{item}"')
        else:
            lines.append("- TBD: BU confirm — no explicit validation rules found in docx")
        lines.append("")

        # Approval points
        lines.append("### Approval Points")
        if data["approval_points"]:
            for item in data["approval_points"]:
                lines.append(f"- {item}")
        else:
            lines.append("- TBD: BU confirm — approval workflow not specified")
        lines.append("")

        # Owner
        lines.append("### Owner / Contact")
        if data["owner_contact"]:
            for item in data["owner_contact"]:
                lines.append(f"- {item}")
        else:
            lines.append("- TBD: BU confirm")
        lines.append("")

        # Tables (key data)
        lines.append("### Key Tables Extracted")
        if data["raw_tables"]:
            for i, table in enumerate(data["raw_tables"][:5]):
                lines.append(f"\n**Table {i+1}:**")
                lines.append(format_table_md(table))
                lines.append("")
        else:
            lines.append("- No tables found")
        lines.append("")

        # Unknowns
        lines.append("### Unknowns / TBD")
        lines.append("- TBD: BU confirm — exact output filename conventions")
        lines.append("- TBD: BU confirm — tolerance thresholds for matching")
        lines.append("- TBD: BU confirm — column ordering in output reports")
        lines.append("")
        lines.append("---")
        lines.append("")

    OUTPUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Written: {OUTPUT}")


def main() -> None:
    specs_data = []
    for filename, slug, title in SPECS:
        path = SPEC_DIR / filename
        if not path.exists():
            print(f"WARNING: {path} not found, skipping")
            continue
        doc = Document(str(path))
        paragraphs = extract_paragraphs(doc)
        tables = extract_tables(doc)
        data = categorize_content(paragraphs, tables)
        specs_data.append((filename, slug, title, data))
        print(f"Parsed: {filename} — {len(paragraphs)} paragraphs, {len(tables)} tables")

    write_normalized(specs_data)


if __name__ == "__main__":
    main()
