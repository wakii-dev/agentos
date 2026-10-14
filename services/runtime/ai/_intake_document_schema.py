"""Schema fragment for the optional source content-kind discriminator."""

DOCUMENT_CONTENT_KIND_SCHEMA = {
    "type": "string",
    "enum": ["table", "document"],
    "description": "Use document for PDF/DOCX/HTML/Markdown prose; table for CSV/Excel row data.",
}
