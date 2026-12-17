"""Work intake — "Đăng ký Oshin số" (spec work-intake, GitLab #3210).

Anyone with a Portal account registers one repeating job they want to hand to a
digital worker: a structured story (``story.py``), closed ask-back questions
(``ai/work_intake/question_bank.py``), the Phiếu 6 RÕ projection (``six_ro.py``), a
deterministic duplicate check (``duplicates.py``) and, once the team approves it for
the teach lane, a deterministic brief for ``POST /teach/from-requirement``
(``bridge.py``). One FRT-wide register (``migrations/work_intake.py``); each row keeps
its submitter's tenant.

This module owns the lifecycle (:data:`TRANSITIONS`, the ONE table — spec §Design
"Vòng đời") and the typed errors. The vocabularies are READ from ``_status_vocab`` (the
DB CHECKs are rendered from the same tuples), so a bad value is a 422 naming the
field, never a Postgres 500, and there is no second list to drift.
"""
from __future__ import annotations

from services.runtime.migrations import _status_vocab as _vocab

#: ``work_intake.workplace_mode`` CHECK (office = khối văn phòng; FPTShop; Nhà thuốc LC;
#: Tiêm chủng LC; Lab).
WORKPLACE_MODES: tuple[str, ...] = _vocab.values("work_intake", "workplace_mode")
#: Tenant (the JWT chain slug, ``auth.tenant_of``) → the workplaces its people may pick, in
#: chip order, each a PAIR ``(mode, chain)``: ``chain`` is the tenant slug of the chain the
#: work is for (``tenants.display_name`` names it). The ``frt`` hub picks an office per
#: chain. A tenant not listed here sees every mode, chain = itself. Served by
#: ``GET /work-intake/settings`` and enforced on create / workplace change.
TENANT_WORKPLACE_OPTIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "fptshop": (("office", "fptshop"), ("fptshop", "fptshop")),
    "long_chau": (("office", "long_chau"), ("longchau", "long_chau"),
                  ("vaccine", "long_chau"), ("lab", "long_chau")),
    "frt": (("office", "fptshop"), ("office", "long_chau")),
}
if any(m not in WORKPLACE_MODES for opts in TENANT_WORKPLACE_OPTIONS.values() for m, _ in opts):
    raise RuntimeError("TENANT_WORKPLACE_OPTIONS names a mode outside the workplace_mode CHECK")


def workplace_options_for(tenant_id: str | None) -> tuple[tuple[str, str], ...]:
    """The ``(mode, chain)`` workplaces a person of ``tenant_id`` may pick (every mode,
    chain = the tenant itself, if unlisted)."""
    if tenant_id in TENANT_WORKPLACE_OPTIONS:
        return TENANT_WORKPLACE_OPTIONS[tenant_id]
    return tuple((m, tenant_id or "") for m in WORKPLACE_MODES)
#: ``work_intake.status`` CHECK.
STATUSES: tuple[str, ...] = _vocab.values("work_intake", "status")
#: ``work_intake.lane`` CHECK (NULL until approved / rejected).
LANES: tuple[str, ...] = _vocab.values("work_intake", "lane")
#: Lanes an approval may set (``not_fit`` only goes with ``rejected``).
APPROVE_LANES: tuple[str, ...] = tuple(lane for lane in LANES if lane != "not_fit")
#: ``work_intake_events`` CHECKs.
ACTOR_KINDS: tuple[str, ...] = _vocab.values("work_intake_events", "actor_kind")
EVENT_KINDS: tuple[str, ...] = _vocab.values("work_intake_events", "kind")
#: ``work_intake_attachments`` CHECKs.
ATTACHMENT_ROLES: tuple[str, ...] = _vocab.values("work_intake_attachments", "role")
ATTACHMENT_STATUSES: tuple[str, ...] = _vocab.values("work_intake_attachments", "status")

#: Legal moves (spec §Design "Vòng đời"). Who may take each move and through which door
#: (``/ask``, ``/submit``, ``/duplicate-ack``, ``/replies``, PATCH) is the store's rule;
#: WHETHER a move exists is only this table. ``asking → duplicate`` is the submitter's own
#: "merge into that ticket" answer (AD-29); a reopen (``→ triaging`` from a closed state)
#: additionally needs a ticket that was submitted once (:func:`check_transition`).
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("asking", "withdrawn"),
    "asking": ("draft", "submitted", "withdrawn", "duplicate"),
    "submitted": ("triaging", "need_info", "approved", "rejected", "duplicate"),
    "triaging": ("need_info", "approved", "rejected", "duplicate"),
    "need_info": ("triaging", "rejected", "withdrawn"),
    "approved": ("in_build", "triaging"),
    "in_build": ("live", "approved"),
    "live": (),
    "rejected": ("triaging",),
    "duplicate": ("triaging",),
    "withdrawn": ("triaging",),
}

#: Closed states a team may reopen — only when the ticket was submitted once (a draft
#: withdrawn before submit has no code and never enters the team queue).
REOPENABLE: tuple[str, ...] = ("rejected", "duplicate", "withdrawn")

#: Statuses before the first submit: the submitter still edits the story.
PRE_SUBMIT: tuple[str, ...] = ("draft", "asking")


class WorkIntakeError(Exception):
    """Base class; ``code`` is the stable machine code the route returns."""

    code = "WORK_INTAKE_INVALID"

    def __init__(self, message: str, *, code: str | None = None, detail: object = None) -> None:
        super().__init__(message)
        if code:
            self.code = code
        #: Machine-readable extra (missing checklist items, candidates, …) for the route.
        self.detail = detail


class WorkIntakeNotFound(WorkIntakeError):
    """Unknown ticket, or not readable by the caller (404 — no existence oracle)."""

    code = "WORK_INTAKE_NOT_FOUND"


class WorkIntakeValidationError(WorkIntakeError):
    """A field failed validation (422 ``WORK_INTAKE_INVALID``)."""

    code = "WORK_INTAKE_INVALID"


class WorkIntakeFileType(WorkIntakeValidationError):
    """A file whose type is not accepted or whose bytes do not match it (422)."""

    code = "WORK_INTAKE_FILE_TYPE"


class WorkIntakeIncomplete(WorkIntakeValidationError):
    """Submit with a missing checklist item / required 6 RÕ field / PII attestation (422);
    ``detail`` names what is missing."""

    code = "WORK_INTAKE_INCOMPLETE"


class WorkIntakeTooLarge(WorkIntakeError):
    """Files over a byte / count cap (413)."""

    code = "WORK_INTAKE_TOO_LARGE"


class WorkIntakeConflict(WorkIntakeError):
    """Illegal status move (409 ``WORK_INTAKE_ILLEGAL_TRANSITION``)."""

    code = "WORK_INTAKE_ILLEGAL_TRANSITION"


class WorkIntakeStaleRevision(WorkIntakeConflict):
    """``expected_revision`` is not the stored one (409)."""

    code = "WORK_INTAKE_STALE_REVISION"


class WorkIntakeDuplicateAckRequired(WorkIntakeConflict):
    """Submit while the latest duplicate check still needs an answer (409, with the
    candidates in ``detail``) — never because of the similarity itself."""

    code = "WORK_INTAKE_DUPLICATE_ACK_REQUIRED"


class WorkIntakeTenantMismatch(WorkIntakeConflict):
    """Teach bridge started from another tenant than the ticket's (409)."""

    code = "WORK_INTAKE_TENANT_MISMATCH"


class WorkIntakeStorageUnavailable(WorkIntakeError):
    """The object store did not keep a file (or is not configured) — 502, no row."""

    code = "OBJECT_STORE_UNAVAILABLE"


class WorkIntakeRedactionFailed(WorkIntakeError):
    """Redaction raised: nothing is stored (503, fail-closed)."""

    code = "WORK_INTAKE_REDACTION_FAILED"


class WorkIntakeRateLimited(WorkIntakeError):
    """Explicit duplicate checks over the per-person budget (429)."""

    code = "WORK_INTAKE_RATE_LIMITED"


def check_transition(current: str, target: str, *, submitted: bool) -> None:
    """Raise :class:`WorkIntakeConflict` unless ``current → target`` is a legal move.

    ``submitted`` = the ticket has a ``submitted_at`` (it was submitted once); a reopen
    of a closed state needs it."""
    if current not in TRANSITIONS:
        raise WorkIntakeValidationError(f"status không hợp lệ: {current!r}")
    if target not in TRANSITIONS.get(current, ()):
        raise WorkIntakeConflict(f"không chuyển được từ {current} sang {target}")
    if current in REOPENABLE and target == "triaging" and not submitted:
        raise WorkIntakeConflict(f"phiếu {current} chưa từng gửi nên không mở lại được")


# ── Attachments: the ONE declaration of what work-intake files are (R-8) ─────────────────
# HOW they are checked / keyed / stored / expired is ``object_attachments`` (S0, AD-1).
from services.runtime.object_attachments import AreaErrors as _AreaErrors  # noqa: E402
from services.runtime.object_attachments import count as _count  # noqa: E402
from services.runtime.object_attachments import types as _types  # noqa: E402
from services.runtime.object_attachments.files import AttachmentArea as _Area  # noqa: E402

#: Canonical type → extensions (spec R-8: xlsx, xls, csv, pdf, docx, png, jpg, webp, txt,
#: json). The extension decides the type, then the bytes must agree (``TypePolicy``).
ALLOWED_TYPES: dict[str, tuple[str, ...]] = {
    _types.XLSX: (".xlsx",), _types.XLS: (".xls",), _types.CSV: (".csv",),
    _types.PDF: (".pdf",), _types.DOCX: (".docx",), _types.PNG: (".png",),
    _types.JPEG: (".jpg", ".jpeg"), _types.WEBP: (".webp",), _types.TEXT: (".txt",),
    _types.JSON: (".json",),
}
#: Declared types browsers send for a csv (Windows Excel registers .csv as ms-excel).
_DECLARED_ALIASES = {_types.CSV: frozenset({"application/vnd.ms-excel", "application/csv"})}
MAX_FILE_NAME = 200
ORPHAN_METRIC = "agentos_work_intake_orphan_objects_total"

AREA = _Area(
    area="work-intake", owner_field="intake_id", id_prefix="wia_",
    types=_types.TypePolicy(types=ALLOWED_TYPES, kind_of=lambda _ctype: "file",
                            declared_aliases=_DECLARED_ALIASES),
    file_type_code=WorkIntakeFileType.code, too_large_code=WorkIntakeTooLarge.code,
    orphan_metric=ORPHAN_METRIC,
    orphan_metric_doc="Work-intake objects stored without a DB row",
    max_file_name=MAX_FILE_NAME, count=_count,
    errors=_AreaErrors(invalid=WorkIntakeValidationError, not_found=WorkIntakeNotFound,
                       unavailable=WorkIntakeStorageUnavailable, too_large=WorkIntakeTooLarge),
)


def allowed_types() -> list[str]:
    """Extensions + canonical MIME types (``GET /settings`` ``allowed_types``)."""
    exts = [e for group in ALLOWED_TYPES.values() for e in group]
    return exts + list(ALLOWED_TYPES)


__all__ = [
    "ALLOWED_TYPES", "AREA", "MAX_FILE_NAME", "ORPHAN_METRIC", "allowed_types",
    "ACTOR_KINDS", "APPROVE_LANES", "ATTACHMENT_ROLES", "ATTACHMENT_STATUSES",
    "EVENT_KINDS", "LANES", "PRE_SUBMIT", "REOPENABLE", "STATUSES", "TENANT_WORKPLACE_OPTIONS",
    "TRANSITIONS", "WORKPLACE_MODES", "workplace_options_for", "WorkIntakeConflict", "WorkIntakeDuplicateAckRequired",
    "WorkIntakeError", "WorkIntakeFileType", "WorkIntakeIncomplete", "WorkIntakeNotFound",
    "WorkIntakeRateLimited", "WorkIntakeRedactionFailed", "WorkIntakeStaleRevision",
    "WorkIntakeStorageUnavailable", "WorkIntakeTenantMismatch", "WorkIntakeTooLarge",
    "WorkIntakeValidationError", "check_transition",
]
