"""``kb_document.status`` → ``kb_ingest_job.status`` — ONE rule, two callers.

The job row is a POINTER to the document the upload produced, not a second source
of truth, so the two places that write/read it must agree:

* :func:`services.runtime.activities.kb_ingest._job_status_for` — the WRITE, when
  the ingest activity finishes;
* :func:`services.api._kb_jobs_db.sync_ingest_job` — the READ, when the admin
  screen polls ``GET /kb/jobs/{id}``.

They used to carry the mapping each (``everything-not-ocr_review → ready`` in one,
``doc_status in (processing, ocr_review) → processing`` in the other), which is how
a HELD document came to report "nạp xong" on the upload screen (TD-0402): neither
copy knew about the statuses R-8/R-12/R-17 added. The rule lives here instead —
neither owner module has a line of budget left (``doc_ingest`` and ``doc_quality``
are both at 500/500), and a rule two layers consume is not owned by either.

**No new job status is minted.** ``INGEST_JOB_STATUSES`` (``processing``, ``ready``,
``failed``, ``duplicate``) and its CHECK are unchanged, so there is no migration:
the four-value vocabulary simply cannot express "the document exists but is held",
which is why the job response also carries ``document_status`` /
``document_error_code`` verbatim (:func:`services.api._kb_jobs_db.sync_ingest_job`)
and the screen labels the hold from those, through the vocabulary it already has
for a document row.
"""
from __future__ import annotations

#: ``kb_document.status`` values that are TERMINAL and did NOT produce content the
#: assistant may answer from. ``incomplete`` is written by the content gate
#: (:mod:`.doc_quality`, R-8/R-12) and ``link_only`` by the QMS-link branch
#: (:func:`services.api._kb_docs_db.create_link_only_document`, R-17 b). Both are
#: visible in the document store and both are held out of retrieval by the same
#: ``status = 'ready'`` predicate; NEITHER moves again without a human.
HELD_STATUSES: tuple[str, ...] = ("incomplete", "link_only")

#: The one status that means "this upload is finished and the text is in service".
READY_STATUS = "ready"

#: Not an outcome yet: the activity is still working, or an OCR document is waiting
#: for the human release (``ocr_review``, spec ``kb-ocr-scanned-pdf`` R-7) that will
#: move it to a terminal status.
PROCESSING_STATUS = "processing"

#: "This upload did not end in a usable document." Carries the crash case AND the
#: held cases: the admin's next action is the same (fix the source and upload
#: again), the precise reason is in ``error_code`` + ``document_status``, and it is
#: the only TERMINAL value in the job vocabulary that is not "nạp xong".
FAILED_STATUS = "failed"


def job_status_for(document_status: str) -> str:
    """The ``kb_ingest_job.status`` that does not lie about ``document_status``.

    ``ready`` is returned for ``ready`` and NOTHING else — that is the whole point.
    A held document (:data:`HELD_STATUSES`) is **terminal**, so it must not report
    ``processing`` either: the upload screen polls while a job is ``processing``, so
    mapping a hold there would spin a progress bar forever on a document that is
    never coming back on its own (the fix TD-0402 proposed, and the reason this
    returns :data:`FAILED_STATUS` instead).

    An unknown status is treated as still-running rather than finished: a new
    lifecycle value must not be able to announce "nạp xong" by default.
    """
    status = str(document_status or "").strip()
    if status == READY_STATUS:
        return READY_STATUS
    if status in HELD_STATUSES or status == FAILED_STATUS:
        return FAILED_STATUS
    return PROCESSING_STATUS


def is_held(document_status: str) -> bool:
    """Is this document terminal-but-unusable (held out of every answer)?"""
    return str(document_status or "").strip() in HELD_STATUSES


__all__ = [
    "FAILED_STATUS", "HELD_STATUSES", "PROCESSING_STATUS", "READY_STATUS",
    "is_held", "job_status_for",
]
