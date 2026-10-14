"""Document-only intake decisions kept out of the legacy-sized builder."""
from __future__ import annotations

from typing import Any


def omit_redundant_document_steps(
    sources: list[Any], transforms: list[Any], outputs: list[Any],
) -> tuple[list[Any], list[Any]]:
    """Collapse the one-document normalize/text-output shape to its fetch agent."""
    document_inputs = [
        source for source in sources
        if isinstance(source, dict) and source.get("role") != "output"
        and (
            source.get("content_kind") == "document"
            or any(cue in f"{source.get('name') or ''} {source.get('description') or ''}".lower()
                   for cue in ("tài liệu", "document", "pdf", "docx", "markdown", "html", "đọc nguyên văn"))
        )
    ]
    normalize_only = all(
        isinstance(transform, dict) and transform.get("op") == "normalize"
        for transform in transforms
    )
    text_outputs_only = all(
        isinstance(output, dict)
        and str(output.get("format") or "").lower() in {"txt", "text", "md", "markdown", "document"}
        for output in outputs
    )
    return ([], []) if len(document_inputs) == 1 and normalize_only and text_outputs_only else (transforms, outputs)
