"""The ``sheet_page_read`` plan kind — read a web page for every row of an attached
sheet (spec ``cowork-sheet-row-enrich`` R-1/R-2/R-5, ADR-0064).

Harness components: **Context** (the plan is grounded on the person's own file and a
platform proposal — ``ai/page_read_plan.propose``, H1) + **Governance** (the run starts
only behind a ``plan_hash`` confirmation, and page reads need the person's Q1 site
grant, H9) + **Orchestration** (it is an ordinary Intent Gateway plan: S0 guard, S5
gate, S7 audit — no separate attachment branch).

How a turn reaches this kind
----------------------------
The attachment turn hands the gateway a :class:`~.gateway.TurnContext` whose
``propose`` is a :class:`Proposer`. The gateway calls it after S0, unless the
person's own words ask something else about the file. Applicability is
deterministic: ``propose(...)`` returned a proposal (a link column whose hosts match
a page-reader profile). The label is ``sheet_read:<proposal_id>``; the plan params
are ``attachment_id`` + ``proposal_hash`` (the proposal's own hash), so the
confirmation's ``plan_hash`` binds exactly the previewed work.

What the turn shows (:func:`reply_for_plan`): ``sheet_preview`` → ``work_plan``
(carrying the plan_hash) → ``confirm`` (the existing park mechanism — the Run click is
a normal ``confirm`` message) → ``permission_request`` when the person has no read
grant on the origin yet. Copy is platform-templated, never model output.

"Thử lại các dòng lỗi" (R-9)
----------------------------
The run-end ``error_recovery`` card offers ``retry_failed`` with id
:func:`retry_label` = ``sheet_read:retry:<run_id>``; the client posts that id back as a
``chip`` (the chip id IS the action id). :func:`retry_chip` hands it to the planner
(``ai/page_read_plan_retry.retry``): the run must be the caller's own sheet run, and the
new run re-reads only that run's failed rows on its result copy. The label never enters
the allowed set, so a retry chip that reached the gateway instead would be blocked
(``target_not_allowed``) — fail-closed.
"""
from __future__ import annotations

import importlib
import logging
import secrets
from typing import Any, Mapping

from .labels import is_valid_label, ref_of
from .plan import PlanError, TargetSchema

logger = logging.getLogger("agentos.runtime.intent.sheet_page_read")

KIND = "sheet_page_read"
LABEL_PREFIX = "sheet_read"
TITLE = "Đọc trang theo từng dòng của bảng tính"
INPUT_ATTACHMENT = "attachment_id"
INPUT_PROPOSAL = "proposal_hash"
TARGET_SCHEMA = TargetSchema(required=(INPUT_ATTACHMENT, INPUT_PROPOSAL),
                             source="context", title=TITLE)
#: The module that owns proposals and starting their run (H1).
PLANNER_MODULE = "services.runtime.ai.page_read_plan"


def planner() -> Any:
    """``ai/page_read_plan`` (imported late: the intent package stays below ``ai``)."""
    return importlib.import_module(PLANNER_MODULE)


def label_for(proposal_id: str) -> str:
    label = f"{LABEL_PREFIX}:{proposal_id}"
    if not is_valid_label(label):
        raise PlanError(f"proposal id {proposal_id!r} cannot form an intent label")
    return label


def proposal_id_of(target: str) -> str:
    return ref_of(target)


#: Ref head of a retry chip: ``sheet_read:retry:<run_id>``.
RETRY_REF = "retry"


def retry_label(run_id: str) -> str:
    """The ``retry_failed`` action id / chip label of ``run_id`` (fail-loud when the run
    id cannot form a label)."""
    label = f"{LABEL_PREFIX}:{RETRY_REF}:{run_id}"
    if not run_id or not is_valid_label(label):
        raise PlanError(f"run id {run_id!r} cannot form a retry label")
    return label


def retry_run_of(label: str | None) -> str | None:
    """The run a retry chip names, else ``None`` (a proposal label, anything else)."""
    head = f"{LABEL_PREFIX}:{RETRY_REF}:"
    if not isinstance(label, str) or not label.startswith(head) or not is_valid_label(label):
        return None
    return label[len(head):] or None


async def retry_chip(conn: Any, *, principal: Any, tenant_id: str, label: str,
                     turn_id: str | None = None) -> dict[str, str]:
    """Start the retry a ``retry_failed`` chip asks for → ``{run_id, workflow_id}``.

    Ownership (the run is the caller's own sheet run) and "is there anything to retry"
    are the planner's checks (``RetryNotFound`` / ``RetryUnavailable``); a missing read
    grant is ``PermissionRequired`` exactly as for the first run. Idempotent per source
    run: the same chip twice returns the run the first click started."""
    run_id = retry_run_of(label)
    if run_id is None:
        raise PlanError(f"{label!r} is not a retry chip")
    return await planner().retry(conn, principal=principal, tenant_id=tenant_id,
                                 run_id=run_id, turn_id=turn_id)


class Proposer:
    """``TurnContext.propose`` for an attached sheet; remembers what it proposed.

    A file the reader cannot open (``ValueError`` — e.g. ``workbook_unsupported``)
    is not an error of the TURN: nothing is proposed and :attr:`unreadable` keeps the
    reason so the reply can say it in plain words.
    """

    def __init__(self, conn: Any, *, tenant_id: str, user_sub: str,
                 attachment: Mapping[str, Any], text: str | None) -> None:
        self._conn, self._tenant, self._sub = conn, tenant_id, user_sub
        self.attachment = dict(attachment)
        self._text = text
        self.proposal: Any = None
        self.unreadable: ValueError | None = None
        self.called = False

    def __call__(self) -> Any:
        from .gateway import ContextCandidate

        self.called = True
        try:
            self.proposal = planner().propose(
                self._conn, tenant_id=self._tenant, user_sub=self._sub,
                attachment=self.attachment, text=self._text)
        except ValueError as exc:
            self.unreadable = exc
            return None
        if self.proposal is None:
            return None
        return ContextCandidate(
            label=label_for(str(self.proposal.proposal_id)), title=TITLE,
            inputs={INPUT_ATTACHMENT: str(self.attachment.get("attachment_id") or ""),
                    INPUT_PROPOSAL: str(self.proposal.plan_hash or "")})


def _conn_door() -> Any:
    """The Store's three SQL helpers (``?`` placeholders) on the caller's own
    connection, so the device-site rules in ``devices/`` are reused, not re-written
    (they take ``(store, connection)``; constructing a Store would re-apply schema)."""
    from services.runtime.store import PgStore

    door = type("_ConnDoor", (), {"_exec": PgStore._exec, "_fetchone": PgStore._fetchone,
                                  "_fetchall": PgStore._fetchall})
    return door()


def needs_read_grant(conn: Any, *, tenant_id: str, user_sub: str, origin: str) -> bool:
    """``True`` when the person's machines may not read ``origin`` yet: it is neither
    in the tenant catalog nor in their live read grants (the same two sources the
    signed policy pack carries — ``devices/enrolment.read_grant_origins``)."""
    from services.runtime.devices import site_grants
    from services.runtime.devices.enrolment import tenant_origins

    door = _conn_door()
    clean = site_grants.normalise_origin(origin)
    allowed = set(tenant_origins(door, conn, tenant_id=tenant_id))
    allowed |= set(site_grants.read_origins_for(door, conn, tenant_id=tenant_id,
                                                user_sub=user_sub))
    return clean not in allowed


def _host(origin: str) -> str:
    return origin.split("://", 1)[-1]


def permission_card(origin: str) -> dict[str, Any]:
    """The Q1 ask for ``origin`` (read-only, per person × site)."""
    from services.runtime.ai import chat_cards as cards
    from services.runtime.devices.site_grants import normalise_origin

    clean = normalise_origin(origin)
    return cards.permission_request(
        request_id="perm_" + secrets.token_hex(6), origin=clean,
        reason=(f"Em cần mở và đọc các trang {_host(clean)} trên Chrome của anh chị — "
                "chỉ đọc, không đăng, không bình luận, không gửi gì."))


def _targets(proposal: Any) -> list[str]:
    return [str(t.get("label") or t.get("header") or t.get("field") or "")
            for t in getattr(proposal, "targets", None) or [] if isinstance(t, Mapping)]


def reply_for_plan(conn: Any, *, plan: Any, proposal: Any, principal: Any,
                   tenant_id: str, filename: str) -> Any:
    """The applicable-attachment reply: text + the four cards (see module docstring).

    Parks the confirmation here (``chat_confirm.create_confirmation`` — the shared
    consume side then starts the run through ``_chat_dispatch``)."""
    from services.runtime.ai import chat_cards as cards
    from services.runtime.ai import chat_confirm

    from .chat_kinds import KindReply

    sub = str(getattr(principal, "username", "") or "")
    origin = str(proposal.origin)
    host = _host(origin)
    fields = ", ".join(t for t in _targets(proposal) if t) or "các số cần đọc"
    rows = int(proposal.row_count or 0)
    chat_confirm.create_confirmation(
        conn, tenant_id=tenant_id, plan=plan, principal_sub=sub,
        title=f"Xác nhận: {TITLE.lower()} — {filename}"[:200])
    confirm = cards.confirm_from_plan(
        plan, title="Chạy việc này cho cả file?", confirm_label="Chạy", cancel_label="Thôi",
        rows=[{"label": "Tệp", "value": filename},
              {"label": "Số dòng", "value": str(rows)},
              {"label": "Cột link", "value": str(proposal.link_column or "")},
              {"label": "Trang sẽ đọc", "value": host},
              {"label": "Số cần đọc", "value": fields}])
    out = [cards.validate_card({**dict(proposal.sheet_preview), "card": "sheet_preview"}),
           cards.work_plan(proposal.work_plan, turn_id=plan.turn_id,
                           plan_hash=plan.plan_hash), confirm]
    text = (f"Dạ, em đã đọc file {filename}: {rows} dòng, cột link «{proposal.link_column}». "
            f"Em sẽ mở từng link trên Chrome của anh chị, đọc {fields}, kiểm tra số rồi ghi "
            "vào một bản sao của file. Anh chị xem kế hoạch bên dưới rồi bấm Chạy nhé.")
    if needs_read_grant(conn, tenant_id=tenant_id, user_sub=sub, origin=origin):
        out.append(permission_card(origin))
        text += f" Trước khi chạy, anh chị cho phép em đọc trang {host} giúp em."
    return KindReply(text, tuple(out))


__all__ = [
    "INPUT_ATTACHMENT", "INPUT_PROPOSAL", "KIND", "LABEL_PREFIX", "PLANNER_MODULE",
    "RETRY_REF", "TARGET_SCHEMA", "TITLE", "Proposer", "label_for", "needs_read_grant",
    "permission_card", "planner", "proposal_id_of", "reply_for_plan", "retry_chip",
    "retry_label", "retry_run_of",
]
