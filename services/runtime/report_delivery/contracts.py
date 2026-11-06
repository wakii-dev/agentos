"""Internal canonical report and rendered delivery contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class ReportField:
    name: str
    label: str
    type: str | None = None


@dataclass(frozen=True)
class CanonicalReport:
    kind: str
    fields: tuple[ReportField, ...]
    data: Any
    validation: dict[str, Any]
    frame: pd.DataFrame
    #: Columns declared quantities (``column_map`` ``number``), never inferred from the values.
    number_columns: frozenset[str] = frozenset()


@dataclass(frozen=True)
class RenderedDelivery:
    channel: str
    format: str
    filename: str | None
    media_type: str
    text: str | None = None
    content: bytes | None = None
    #: ``minio://<bucket>/<key>`` once stored, for a format that hands its file on.
    ref: str | None = None

    def public_dict(self) -> dict[str, Any]:
        public = {
            "channel": self.channel,
            "format": self.format,
            "filename": self.filename,
            "media_type": self.media_type,
            "text": self.text,
        }
        return {**public, "ref": self.ref} if self.ref else public


@dataclass(frozen=True)
class AttachmentDelivery:
    """A binary download that already exists in object storage.

    Unlike :class:`RenderedDelivery`, this contract never carries bytes.  The
    executor registers the referenced object as a run artifact at the
    materialization boundary.
    """

    channel: str
    format: str
    filename: str
    media_type: str
    source_ref: dict[str, Any]

    def public_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "format": self.format,
            "filename": self.filename,
            "media_type": self.media_type,
        }
