"""Deterministic ingest content gate: a document that answers nothing is not ``ready``.

The failure this exists for (spec R-8 / N4 / E-15)
--------------------------------------------------
"Công thức lương Khối Shop" was ingested from its DECISION PAGE only — the
operative article reads *"Điều 3. Nội dung chi tiết theo phụ lục đính kèm"* and
the appendix was never uploaded. The document then looked perfectly healthy:
``status='ready'``, retrieval ranked it #1 for salary questions, and the answer
came back as an abstain (3 turns) or a verify failure (1). From the employee's
side the KB "has" the policy and refuses to say what it is; from HR's side
nothing is wrong. That is the silent-wrong rules.md §0 forbids: the gap belongs at
INGEST, where a human can still fix it, not at answer time.

The rule
--------
A document is **hollow** when it DELEGATES its substance and carries none:

* a *delegation* line names something substantive (:data:`DELEGATION_SUBJECTS`)
  and then points at an attachment (:data:`DELEGATION_CONNECTIVES` +
  :data:`ATTACHMENT_REFS`, in that order), and is short enough to be a pointer
  rather than a paragraph (:data:`DELEGATION_LINE_MAX_CHARS`). The direction is
  what makes it a delegation: *"gửi thông tin qua mail …, đính kèm thông báo"*
  names both and delegates nothing;
* *framing* lines — the decision scaffolding (``Căn cứ…``, ``Điều 3.``, the
  republic header, ``Kính gửi``) — carry no substance either and are excluded
  (:data:`FRAMING_PREFIXES`);
* what is left is the real body. Below :data:`HOLLOW_BODY_MIN_CHARS` with at least
  one delegation line, the document is held as ``incomplete`` with a machine
  reason instead of being published.

All three lists and both thresholds are DATA in this module, so a new way of
writing "see the appendix" is a data edit, not a code change (spec D-3). Excluding
framing is what keeps the rule honest in both directions (R-8 "không bị đánh dấu
oan"): the complete version of that same salary decision carries 12 824 characters
of real body after its decision page and is NOT flagged, while the decision page
on its own measures 0.

Where it runs, and why there
----------------------------
:func:`write_terminal_status` is called by :func:`..doc_ingest.mark_ready` — the
ONE writer of the terminal ingest status. In the writer, not at the call sites, for
the same reason ``doc_ingest._ACTOR_IS_LIVE`` lives in its statements: a guard at
the writer cannot be reintroduced by a future ingest path that forgets it. Nothing
new is minted — ``incomplete`` and the paired
``kb_document_incomplete_reason_chk`` (``status='incomplete'`` ⇒ ``error_code IS
NOT NULL``) came with ``migrations/kb_quality_wave2``, and because every retrieval
predicate filters ``d.status = 'ready'``, a held document is structurally incapable
of grounding an answer — exactly the mechanism ``ocr_review`` already uses. No new
retrieval filter, no second serving check.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, NamedTuple

from .text_repair import BROKEN_RATIO_MAX, broken_ratio
from .text_repair import measure as measure_broken

if TYPE_CHECKING:          # typing only — this module must stay import-light on the
    from .figures_unread import UnreadFigure
    from .table_verify import TableVerdict   # ingest path (no metric registration)

logger = logging.getLogger(__name__)

#: ``kb_document.status`` for content that arrived incomplete. NOT ``ready``, so
#: retrieval already excludes it; the admin "waiting for content" worklist is
#: ``idx_kb_document_held``.
INCOMPLETE_STATUS = "incomplete"

#: ``kb_document.error_code`` values — machine reasons, bounded vocabulary (they
#: reach the admin screen and the ingest job row, never free text).
HOLLOW_ERROR_CODE = "incomplete_attachment_missing"
BROKEN_TEXT_ERROR_CODE = "incomplete_broken_text"
#: The stored text is only the placeholder a client-rendered web page shows when it
#: is fetched without a browser (spec kb-faq-admin-restore R-7, RCA F-8).
EMPTY_TEXT_ERROR_CODE = "incomplete_empty_text"

#: ``quality_flags`` key for PDF pages a reader can see and the ingest could not read
#: — 1-based page numbers, recorded by :func:`record_parse_flags` (spec R-3).
#:
#: It is a FLAG and not a status on purpose. Those pages sit in documents whose own
#: text layer passes the whole-document gate, so the document answers questions
#: today; holding it (or OCR-ing it, which parks the whole file on ``ocr_review``)
#: would take 27 measured ``ready`` documents out of service to report a partial gap.
#: No silent loss either — the page numbers are ON THE ROW and the counters
#: ``agentos_kb_pdf_image_pages_unread_total`` / ``…docs_image_pages_unread_total``
#: (:mod:`pdf_pages`) make the corpus-wide number observable. The admin document read
#: (``services/api/_kb_docs_db.py``) counts this list into ``processing_warning``
#: (R-29 / D-24), so the document screen shows "Xử lý một phần" with the pages; the
#: figure list ``figures_unread`` (#2780) is read the same way.
IMAGE_PAGES_UNREAD_FLAG = "image_pages_unread"

#: ``quality_flags`` key for the TABLE gate's verdicts on this document (R-1 /
#: :mod:`.table_verify`), written by :func:`record_table_flags`.
#:
#: This is the half of R-1 that closes the measurement gap: doc 227 carried four annex
#: grids whose rate cells the parser had invented, and this module still reported
#: ``broken_ratio=0.0`` / ``hollow=False`` for it, because every measurement here reads
#: the document as TEXT and a filled-in table row is perfectly well-formed text. With
#: this flag the row itself says how many of its tables tripped the gate and on which
#: rules, so "the KB has the policy and refuses to say what it is" stops being
#: invisible at ingest.
#:
#: A FLAG and not a status, deliberately: 301 of 1 112 tables (27.1 %) trip the gate on
#: the rendering ingest produces TODAY, and T-1 measured that 297 of those are the
#: parser's doing rather than the document's. Holding those documents would take a
#: quarter of the corpus out of service for a defect :mod:`.table_verify` cannot yet
#: distinguish from real damage — the exact false-positive its grid-provenance gate
#: exists to prevent. The text keeps answering; the gap becomes a number. When the
#: ``fill_empty`` flip lands (T-10) the verdicts arrive with ``report_only=False`` and a
#: broken table is held as a ``quarantined`` ``kb_table`` row instead.
TABLES_FLAG = "tables"


DELEGATION_SUBJECTS = (
    "nội dung", "chi tiết", "công thức", "danh sách", "định mức", "mức ",
    "quy định", "hướng dẫn", "thông tin", "cụ thể", "biểu phí", "bảng giá",
    "tiêu chí", "quy trình", "thủ tục",
)

#: Ways of naming the attachment that holds it.
ATTACHMENT_REFS = (
    "phụ lục", "biểu mẫu", "đính kèm", "kèm theo", "file kèm", "tệp kèm",
    "bảng kèm", "tài liệu kèm", "văn bản kèm", "mẫu kèm",
)

#: What turns co-occurrence into DELEGATION: a word pointing FROM the subject AT
#: the attachment. Required because "thông tin" and "đính kèm" share a line in
#: plenty of ordinary instructions — *"gửi thông tin qua mail …, đính kèm thông
#: báo kiểm tra"* tells the user what to attach and delegates nothing. Without
#: this the rule flagged that line (observed while calibrating), which is exactly
#: the "đánh dấu oan" R-8 forbids.
DELEGATION_CONNECTIVES = (
    "theo", "tại", "xem", "trong", "ở", "nêu tại", "quy định tại", "ghi tại",
)
#: How far before the attachment the connective may sit. "Nội dung chi tiết THEO
#: phụ lục" has a gap of 1; a connective further away belongs to another clause.
CONNECTIVE_GAP_MAX = 12

#: Decision/form scaffolding: present in every Vietnamese QĐ and carrying none of
#: its substance. Matched at the START of a line, or inside its first
#: :data:`_FRAMING_HEAD_CHARS` characters (``Điều 3.`` is preceded by nothing, but
#: a page marker may share the line).
FRAMING_PREFIXES = (
    "căn cứ", "xét đề nghị", "quyết định", "nghị quyết", "điều ", "(v/v", "v/v ",
    "tổng giám đốc", "giám đốc nhân sự", "cộng hoà", "cộng hòa",
    "độc lập - tự do", "kính gửi", "nơi nhận", "ban hành kèm", "số:", "./.",
    "[trang",
)
_FRAMING_HEAD_CHARS = 24

#: A delegation is a POINTER. A long paragraph that happens to mention an appendix
#: is content and is counted as body.
DELEGATION_LINE_MAX_CHARS = 200

#: Minimum real body (non-framing, non-delegation characters) a document must carry
#: once it has delegated something. Calibrated on the live corpus: the decision page
#: of the salary policy on its own measures 0, every complete document that mentions
#: an attachment measures ≥ 596 ("Chính sách nâng hạng size shop", the smallest), so
#: 400 holds both directions of R-8 with margin.
HOLLOW_BODY_MIN_CHARS = 400

#: What a client-rendered page says INSTEAD of its content when fetched without a
#: browser (RCA F-8: v3 doc 307, ingested from a URL, stored only *"You need to
#: enable JavaScript to run this app."* — 45 characters — as ``ready`` with
#: ``hollow: False``). Matched as lower-case substrings of a short line (see
#: :data:`STUB_LINE_MAX_CHARS`); a new wording is a data edit here, never an ``if``
#: for one document.
STUB_MARKERS = (
    "enable javascript", "javascript is required", "javascript is disabled",
    "javascript must be enabled", "requires javascript", "turn on javascript",
    "javascript to run this app", "javascript to view this", "doesn't support javascript",
    "does not support javascript", "bật javascript", "kích hoạt javascript",
    "cho phép javascript",
)
#: A stub is a BANNER. A paragraph that discusses JavaScript is content.
STUB_LINE_MAX_CHARS = 200
#: Real body a document must carry once it shows a stub banner. Same calibration as
#: :data:`HOLLOW_BODY_MIN_CHARS` (smallest complete corpus document ≥ 596): a server-
#: rendered page that merely carries a ``<noscript>`` banner keeps its full body and
#: is not held, while the stub page on its own measures 0. Shortness ALONE still holds
#: nothing — the banner is the signal, the body floor is the proof.
STUB_BODY_MIN_CHARS = 400

#: Markdown/table scaffolding stripped before body characters are counted — a row
#: of pipes and dashes is not content.
_SCAFFOLD = re.compile(r"[#*>|_`\[\]()…]+|^[\s\-=+]+$|\.{3,}|-{3,}", re.MULTILINE)
_SPACES = re.compile(r"\s+")


class DocQuality(NamedTuple):
    """What the gate measured, and what it decided.

    ``status`` is the terminal status to write (``ready`` / ``ocr_review`` passed
    through, or :data:`INCOMPLETE_STATUS`); ``error_code`` is set exactly when the
    status is ``incomplete``, which is what the paired CHECK requires.
    """

    status: str
    error_code: str | None
    body_chars: int
    delegations: tuple[str, ...]
    broken_ratio: float
    flags: dict[str, Any]


def _is_framing(lowered: str) -> bool:
    head = lowered[:_FRAMING_HEAD_CHARS]
    return any(lowered.startswith(prefix) or prefix in head
               for prefix in FRAMING_PREFIXES)


def _is_delegation(line: str, lowered: str) -> bool:
    """Does this line hand the document's substance to an attachment?

    Needs all three, in order: a subject, then a connective pointing at an
    attachment that follows it. ``Điều 3. Nội dung chi tiết THEO phụ lục đính kèm``
    matches; ``gửi thông tin qua mail …, đính kèm thông báo`` does not.
    """
    if len(line) > DELEGATION_LINE_MAX_CHARS:
        return False                      # a paragraph is content, not a pointer
    subject = min((lowered.find(s) for s in DELEGATION_SUBJECTS
                   if lowered.find(s) >= 0), default=-1)
    if subject < 0:
        return False
    for ref in ATTACHMENT_REFS:
        attachment = lowered.find(ref, subject + 1)
        if attachment < 0:
            continue
        window = lowered[subject:attachment]
        if any(0 <= len(window) - (window.rfind(c) + len(c)) <= CONNECTIVE_GAP_MAX
               for c in DELEGATION_CONNECTIVES if c in window):
            return True
    return False


def _is_stub(line: str, lowered: str) -> bool:
    """Is this line a client-rendering placeholder instead of content?"""
    return (len(line) <= STUB_LINE_MAX_CHARS
            and any(marker in lowered for marker in STUB_MARKERS))


def stub_lines(text: str) -> tuple[str, ...]:
    """The placeholder banners in ``text`` (document order). Pure, like the body
    count, so the gate, the re-ingest dry-run and a test share one rule."""
    out: list[str] = []
    for raw in (text or "").split("\n"):
        line = raw.strip()
        if line and _is_stub(line, line.lower()):
            out.append(line)
    return tuple(out)


def body_and_delegations(text: str) -> tuple[int, tuple[str, ...]]:
    """Real body characters, and the delegation lines found (in document order).

    Pure and deterministic, so the same numbers come out in the ingest gate, in the
    re-ingest dry-run and in a test — no second heuristic anywhere.
    """
    body = 0
    delegations: list[str] = []
    for raw in (text or "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        lowered = line.lower()
        if _is_delegation(line, lowered):
            delegations.append(line)
            continue
        if _is_framing(lowered) or _is_stub(line, lowered):
            continue                      # scaffolding / placeholder, not substance
        body += len(_SPACES.sub(" ", _SCAFFOLD.sub(" ", line)).strip())
    return body, tuple(delegations)


def assess(text: str, *, base_status: str = "ready") -> DocQuality:
    """Decide the terminal status for ``text``. No I/O, so it is testable alone.

    ``base_status`` is what the ingest step would otherwise write. A status that is
    ALREADY not ``ready`` is passed through untouched — ``ocr_review`` text is held
    for a human anyway, and turning it into ``incomplete`` would take away the one
    door out of it (``doc_ingest.resolve_ocr_review``). The measurements are still
    recorded, so an admin sees the same evidence either way.
    """
    body, delegations = body_and_delegations(text)
    stubs = stub_lines(text)
    broken = measure_broken(text or "")
    ratio = broken_ratio(text or "")
    flags: dict[str, Any] = {
        "body_chars": body,
        "delegations": len(delegations),
        "delegation_lines": list(delegations[:5]),
        **broken,
    }
    hollow = bool(delegations) and body < HOLLOW_BODY_MIN_CHARS
    flags["hollow"] = hollow
    empty = bool(stubs) and body < STUB_BODY_MIN_CHARS
    flags["stub_lines"] = len(stubs)
    flags["empty_text"] = empty
    status, error_code = base_status, None
    if base_status == "ready":
        if empty:
            # Nothing but "enable JavaScript": the page was never read. Held loudly
            # here, the one writer of the terminal status, so no ingest path (URL,
            # upload of a saved page, re-ingest) can publish it as ``ready``.
            status, error_code = INCOMPLETE_STATUS, EMPTY_TEXT_ERROR_CODE
        elif hollow:
            status, error_code = INCOMPLETE_STATUS, HOLLOW_ERROR_CODE
        elif ratio > BROKEN_RATIO_MAX:
            # Reached only by a path that stored text WITHOUT the parse-time repair
            # (`source_parse.to_markdown` refuses such a file outright). Keeping the
            # check here too means no ingest path can publish unreadable text by
            # going around the parser — the generic tier, not one call site.
            status, error_code = INCOMPLETE_STATUS, BROKEN_TEXT_ERROR_CODE
    return DocQuality(status, error_code, body, delegations, ratio, flags)


def write_terminal_status(
    conn: Any, document_id: int, *, base_status: str, provenance: str | None,
) -> str:
    """Assess the stored content and write the terminal status row. Caller commits.

    Reads ``kb_document.content`` rather than taking the text as an argument: the
    ``processing`` row is committed before the chunk writes, so the content is
    already there, and reading it here means EVERY caller of
    :func:`..doc_ingest.mark_ready` is gated — including the re-ingest CLI and the
    benchmark pack loader, neither of which goes through the upload API.

    Writes the measurements (``quality_flags``, ``broken_space_ratio``) on every
    path, so "why was this held?" is answerable from the row itself.

    **The terminal status is a lifecycle event** (spec kb-golden-90 R-1), so the
    derived FAQ are reconciled in the SAME transaction through the one shared rule
    (:func:`~.faq_lifecycle.sync_for_document`). It matters in BOTH directions and
    on a re-ingest of a document that was already live: landing ``incomplete`` /
    ``ocr_review`` (the content gate held the new text) must retract what the old
    text derived, and landing ``ready`` again must restore what an earlier hand-back
    to ``processing`` retracted — otherwise one re-ingest silently costs a document
    every FAQ it ever had.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT content FROM kb_document WHERE id = %s", (int(document_id),))
        row = cur.fetchone()
        content = str((row or {}).get("content") or "") if isinstance(row, dict) else (
            str(row[0]) if row else "")
        quality = assess(content, base_status=base_status)
        cur.execute(
            "UPDATE kb_document SET status=%s, provenance=%s, error_code=%s, "
            "quality_flags=%s, broken_space_ratio=%s, updated_at=NOW() WHERE id=%s",
            (quality.status, provenance, quality.error_code,
             json.dumps(quality.flags, ensure_ascii=False),
             round(quality.broken_ratio, 4), int(document_id)),
        )
    from .faq_lifecycle import sync_for_document

    sync_for_document(conn, int(document_id))
    if quality.error_code:
        logger.warning(
            "kb ingest held document %s as %s (%s): body=%d chars, delegations=%s, "
            "broken_ratio=%.4f", document_id, quality.status, quality.error_code,
            quality.body_chars, list(quality.delegations[:2]), quality.broken_ratio)
    return quality.status


def record_parse_flags(
    conn: Any, document_id: int, *, image_pages_unread: Sequence[int] = (),
    figures_unread: Sequence["UnreadFigure"] = (),
) -> dict[str, Any]:
    """Merge PARSE-time quality flags onto the document row. Caller commits.

    Separate from :func:`write_terminal_status` because the two measure different
    things and only one of them can: that function reads ``kb_document.content``, so
    it can measure the stored TEXT, while "page 7 shows a picture and carries no
    text" is a fact about the original FILE that only the parser ever holds
    (``ParsedSource.image_pages_unread``). Rather than hand the parse facts down
    through every ingest path, this writer takes them where they are known and
    MERGES — ``quality_flags`` is JSONB and ``||`` keeps the content measurements the
    terminal-status writer put there moments earlier.

    Merging (not replacing) also makes the call idempotent and keeps it ordered
    correctly by construction: a re-ingest rewrites ``quality_flags`` wholesale in
    ``write_terminal_status`` first, so a page list that no longer applies is cleared
    rather than left stale, and this call re-adds only what the new parse found.

    ``figures_unread`` (#2780) — figures on pages / in a body that DO carry text — are
    located against the stored chunks first (``figures_unread.locate``: page, section,
    the line before the picture), so the document screen can say WHERE the gap is. That
    is why this must run after the chunks are written, which the ingest activity does.

    Returns the flags written (``{}`` ⇒ nothing to record and no write issued).
    """
    from .figures_unread import FIGURES_UNREAD_FLAG, locate, unplaced

    pages = [int(page) for page in (image_pages_unread or ())]
    figures = list(figures_unread or ())
    if not pages and not figures:
        return {}
    flags: dict[str, Any] = {IMAGE_PAGES_UNREAD_FLAG: pages} if pages else {}
    if figures:
        try:
            with conn.transaction():   # SAVEPOINT: a failed locate must not abort the write
                flags[FIGURES_UNREAD_FLAG] = locate(conn, int(document_id), figures)
        except Exception as exc:  # noqa: BLE001 — advisory: keep the count + pages, unplaced
            logger.warning("kb ingest: locating %d figure(s) of document %s failed (%s: %s) "
                           "— recorded unplaced", len(figures), document_id,
                           type(exc).__name__, exc)
            flags[FIGURES_UNREAD_FLAG] = unplaced(figures)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET quality_flags = "
            "COALESCE(quality_flags, '{}'::jsonb) || %s::jsonb, updated_at = NOW() "
            "WHERE id = %s",
            (json.dumps(flags, ensure_ascii=False), int(document_id)),
        )
    logger.info("kb ingest flagged document %s: %s=%s, %s=%d (kept in service — the "
                "text layer passed the content gate)", document_id, IMAGE_PAGES_UNREAD_FLAG,
                pages[:10], FIGURES_UNREAD_FLAG, len(figures))
    return flags


def record_table_flags(
    conn: Any, document_id: int, *, verdicts: Sequence["TableVerdict"] = (),
) -> dict[str, Any]:
    """Merge the TABLE gate's verdicts onto the document row. Caller commits.

    Beside :func:`record_parse_flags` and for the same reason it is separate from
    :func:`write_terminal_status`: that function measures the stored TEXT, while "this
    grid's cells are not in the source" is a fact about a table the ingest step holds
    and nothing downstream can recover. Takes the verdicts where they are known, and
    MERGES (``quality_flags`` is JSONB and ``||`` keeps the content measurements the
    terminal-status writer put there moments earlier).

    Ordering is correct by construction, like the parse flags: a re-ingest rewrites
    ``quality_flags`` wholesale in :func:`write_terminal_status` first, so verdicts
    that no longer apply are cleared rather than left stale, and this call re-adds only
    what the new parse found.

    Does NOT touch ``status`` — see :data:`TABLES_FLAG`. Returns the flags written
    (``{}`` ⇒ no tables and no write issued).
    """
    items = list(verdicts or ())
    if not items:
        return {}
    reasons: dict[str, int] = {}
    for verdict in items:
        for reason in verdict.reasons:
            reasons[reason] = reasons.get(reason, 0) + 1
    flagged = [v for v in items if not v.ok]
    summary: dict[str, Any] = {
        "total": len(items),
        "flagged": len(flagged),
        "reasons": dict(sorted(reasons.items())),
        # True while the grid source is still the ``fill_empty`` rendering, i.e. these
        # counts measure the PARSER. Carried onto the row so a reader of
        # ``quality_flags`` can never mistake them for data defects.
        "report_only": all(v.report_only for v in items),
        "findings": [f for v in flagged for f in v.flags()["findings"]][:5],
    }
    flags = {TABLES_FLAG: summary}
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET quality_flags = "
            "COALESCE(quality_flags, '{}'::jsonb) || %s::jsonb, updated_at = NOW() "
            "WHERE id = %s",
            (json.dumps(flags, ensure_ascii=False), int(document_id)),
        )
    if flagged:
        logger.warning(
            "kb ingest flagged document %s: %d/%d table(s) tripped the table gate %s "
            "(report_only=%s — kept in service, the text layer passed the content gate)",
            document_id, len(flagged), len(items), summary["reasons"],
            summary["report_only"])
    return flags


__all__ = [
    "ATTACHMENT_REFS", "BROKEN_TEXT_ERROR_CODE", "DELEGATION_LINE_MAX_CHARS",
    "DELEGATION_SUBJECTS", "DocQuality", "EMPTY_TEXT_ERROR_CODE", "STUB_BODY_MIN_CHARS",
    "STUB_LINE_MAX_CHARS", "STUB_MARKERS", "stub_lines", "FRAMING_PREFIXES", "HOLLOW_BODY_MIN_CHARS",
    "HOLLOW_ERROR_CODE", "IMAGE_PAGES_UNREAD_FLAG", "INCOMPLETE_STATUS", "TABLES_FLAG",
    "assess", "body_and_delegations", "record_parse_flags", "record_table_flags",
    "write_terminal_status",
]
