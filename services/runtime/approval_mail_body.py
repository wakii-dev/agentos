"""The body of the mail a mail-approval card asks the approver to send (spec
approval-mail-row-reject-note R-9 / R-10, #3314).

Harness component: **Governance** (the approver reads the very text the send step will send)
behind **Security** (default DENY). The text is the object ``mail.body_ref`` of the card's OWN
run inputs, the value the ``send`` step uses; a ref is never taken from a request and never put
on the card. The read is the send's door: a run of the approval's chain wrote it, tenant +
bucket + size cap (``mcp_file_input._require_own_file`` + ``object_refs.read_ref_bytes``).

Anything that cannot be read (not a mail card, no ref, a file no run of the chain wrote,
another tenant's, too big, gone, not UTF-8) raises one :class:`MailBodyUnavailable` with no key
and no reason in it: the route answers a plain 404.
"""
from __future__ import annotations

from typing import Any

#: Largest mail body served to the approver (1 MiB: a text mail is a few KB; a bigger file is not
#: a body the approver can read on the card, and the read is capped before it is held in memory).
MAIL_BODY_MAX_BYTES = 1024 * 1024
#: Card payload key the mail card carries (``mail-worker.json``, step ``approve_send``).
MAIL_VIEW_KEY = "mail_view"
_KIND = "approval_mail_body"


class MailBodyUnavailable(LookupError):
    """The approval has no mail body that can be read (the route's 404). Carries no detail."""


def _body_ref(run: dict[str, Any]) -> str:
    from .activities.handoff import _inputs_of

    mail = _inputs_of(run.get("inputs_json")).get("mail")
    ref = mail.get("body_ref") if isinstance(mail, dict) else None
    return ref.strip() if isinstance(ref, str) else ""


def read_mail_body(store: Any, approval: dict[str, Any]) -> str:
    """The UTF-8 text of the mail ``approval`` asks to send, or :class:`MailBodyUnavailable`."""
    from .object_refs import RefError, read_ref_bytes
    from .tools.mcp_file_input import _require_own_file

    payload = approval.get("payload")
    run_id = str(approval.get("run_id") or "")
    if not isinstance(payload, dict) or not isinstance(payload.get(MAIL_VIEW_KEY), dict) \
            or not run_id:
        raise MailBodyUnavailable
    run = store.get_run(run_id) or {}
    tenant_id = str(run.get("tenant_id") or "")
    ref = _body_ref(run)
    if not ref or not tenant_id:
        raise MailBodyUnavailable
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            _require_own_file(conn, ref, run_id=run_id, tenant_id=tenant_id)
        body = read_ref_bytes(ref, max_bytes=MAIL_BODY_MAX_BYTES,
                              extra={"tenant_id": tenant_id}, kind=_KIND)
        return body.decode("utf-8")  # strict: a corrupt file is "unreadable", never half shown
    except (RefError, UnicodeDecodeError) as exc:
        raise MailBodyUnavailable from exc


__all__ = ["MAIL_BODY_MAX_BYTES", "MAIL_VIEW_KEY", "MailBodyUnavailable", "read_mail_body"]
