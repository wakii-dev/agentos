from pathlib import Path

from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

ROOT = Path(__file__).resolve().parent

doc = Document()
doc.add_heading("Bao cao doi soat DOC-E2E-001", level=1)
doc.add_paragraph("Phong ban: Finance Operations")
doc.add_paragraph("Nguoi phu trach: Nguyen Minh An")
table = doc.add_table(rows=1, cols=3)
for cell, value in zip(table.rows[0].cells, ("Invoice", "Amount VND", "Status")):
    cell.text = value
for row in (("INV-001", "1,250,000", "Matched"), ("INV-002", "2,000,000", "Mismatch"), ("INV-003", "3,500,000", "Matched")):
    cells = table.add_row().cells
    for cell, value in zip(cells, row):
        cell.text = value
doc.add_paragraph("Tong so ban ghi: 3. Tong tien: 6,750,000 VND.")
doc.add_paragraph("Required action: Escalate invoice INV-002.")
doc.save(ROOT / "sample-report.docx")

writer = PdfWriter()
page = writer.add_blank_page(width=595, height=842)
font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
font_ref = writer._add_object(font)
page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})})
lines = (
    "Reconciliation report DOC-E2E-001", "Department: Finance Operations", "Owner: Nguyen Minh An",
    "Invoice | Amount VND | Status", "INV-001 | 1,250,000 | Matched", "INV-002 | 2,000,000 | Mismatch",
    "INV-003 | 3,500,000 | Matched", "Total records: 3. Total amount: 6,750,000 VND.",
    "Required action: Escalate invoice INV-002.",
)
commands = ["BT /F1 12 Tf 72 790 Td"]
for index, line in enumerate(lines):
    escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    if index:
        commands.append("0 -24 Td")
    commands.append(f"({escaped}) Tj")
commands.append("ET")
stream = DecodedStreamObject()
stream.set_data("\n".join(commands).encode("ascii"))
page[NameObject("/Contents")] = writer._add_object(stream)
with (ROOT / "sample-report.pdf").open("wb") as handle:
    writer.write(handle)
