"""Object attachments — the ONE module for files a person attaches to a record
(spec work-intake S0 / AD-1, extracted from ``runtime/feedback`` — spec platform-feedback).

A caller (feedback today, work intake next) declares WHAT its files are; this package
owns HOW they are checked, keyed, stored, read back and expired:

* :mod:`.types` — :class:`~.types.TypePolicy`: extension → canonical type, the declared
  type must agree, the BYTES must agree (magic bytes / strict UTF-8 / Office container).
* :mod:`.files` — :class:`~.files.AttachmentArea`: safe names, server-minted ids, keys
  ``tenants/<t>/<area>/<owner_id>/<attachment_id>-<name>`` through the ONE upload door
  (``routes_uploads._store_upload_to_object_store``), scoped re-check before every read,
  orphan accounting, bounded multipart reading.
* :mod:`.retention` — :class:`~.retention.SweepSpec`: the row sweep (delete object → mark
  row ``expired`` → audit) and the orphan sweep (objects with no row, past the age bound),
  both called from ``artifact_retention.expire_all`` through the caller's module.

Each area raises ITS OWN typed errors (:class:`AreaErrors`) so a caller's routes keep
their status codes and machine codes; the classes below are the defaults. Harness:
**Security** (type + scope checks, data minimisation) · **Validation** (fail loud) ·
**Observability** (orphan / expiry counters).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class AttachmentError(Exception):
    """Base class of the default errors; ``code`` = stable machine code."""

    code = "ATTACHMENT_INVALID"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class AttachmentInvalid(AttachmentError):
    """A file name / type / content failed validation (422)."""

    code = "ATTACHMENT_INVALID"


class AttachmentNotFound(AttachmentError):
    """The attachment is unknown or out of the row's scope (404)."""

    code = "ATTACHMENT_NOT_FOUND"


class AttachmentStorageUnavailable(AttachmentError):
    """The object store is not configured or did not keep / return a file (502)."""

    code = "OBJECT_STORE_UNAVAILABLE"


class AttachmentTooLarge(AttachmentError):
    """Files over the byte budget (413)."""

    code = "ATTACHMENT_TOO_LARGE"


#: An exception class constructed as ``cls(message, *, code=None)``.
ErrorFactory = type[Exception]


@dataclass(frozen=True)
class AreaErrors:
    """The exception classes one area raises (each accepts ``(message, *, code=None)``)."""

    invalid: ErrorFactory = AttachmentInvalid
    not_found: ErrorFactory = AttachmentNotFound
    unavailable: ErrorFactory = AttachmentStorageUnavailable
    too_large: ErrorFactory = AttachmentTooLarge


_METRICS: dict[str, Any] = {}


def count(name: str, documentation: str, **labels: str) -> None:
    """Increment a counter; never load-bearing, never raises.

    The ONE lazy counter of every attachment area (``runtime/feedback.count`` delegates
    here): importing this package needs no ``prometheus_client``, and one cache means a
    family is registered once. A name another module already registered is looked up in
    the registry instead of being dropped, so a metric never silently stops moving."""
    try:
        from prometheus_client import REGISTRY, Counter
        metric = _METRICS.get(name)
        if metric is None:
            try:
                metric = Counter(name, documentation, list(labels)) if labels else \
                    Counter(name, documentation)
            except ValueError:  # already registered elsewhere — reuse that collector
                metric = REGISTRY._names_to_collectors[name]  # noqa: SLF001
            _METRICS[name] = metric
        (metric.labels(**labels) if labels else metric).inc()
    except Exception:  # noqa: BLE001 — metrics are observability, not behaviour
        pass


__all__ = [
    "AreaErrors", "AttachmentError", "AttachmentInvalid", "AttachmentNotFound",
    "AttachmentStorageUnavailable", "AttachmentTooLarge", "ErrorFactory", "count",
]
