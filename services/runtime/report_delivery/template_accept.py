"""A stored-template input accepts only the file type it is USED for (GitLab #1931, spec
``hr-16-work-assignment-decision`` AD-11): a ``.docx`` into an input declared ``accept: ".xlsx"``
(and the reverse) is refused at upload, in Vietnamese, instead of failing at the first run.

Kept beside ``template_store`` (which owns the global ``.xlsx`` / ``.docx`` rule and the error
type) and called by the upload route right after ``template_store.safe_filename``.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .template_store import StoredTemplateError


def accepted_suffixes(accept: Any) -> list[str]:
    """The lower-case suffixes of an input's ``accept`` (``".docx"``, ``".xlsx, .docx"``);
    empty when the input declares none (then ``safe_filename``'s global rule is all there is)."""
    return [t for t in re.split(r"[\s,;]+", str(accept or "").lower()) if t.startswith(".")]


def check_accepted(filename: str, accept: Any) -> str:
    """``filename`` unchanged when its suffix is one the input accepts, else
    :class:`StoredTemplateError`."""
    wanted = accepted_suffixes(accept)
    suffix = Path(filename).suffix.lower()
    if wanted and suffix not in wanted:
        raise StoredTemplateError(
            f"ô này chỉ nhận tệp mẫu {' hoặc '.join(wanted)}, tệp '{filename}' là {suffix}")
    return filename
