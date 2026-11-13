"""Credential expiry job (mcp-enabler R-6): expire lapsed rows, remind owners 7 days
before, through the canonical sender — the message never carries the PAT."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from services.runtime.tools.mcp_credentials import register_credential
from services.runtime.tools.mcp_credentials_jobs import run_credential_expiry_job
from services.tests import _mcp_credentials_support as sup
from services.tests._mcp_credentials_support import cred_db, vault  # noqa: F401 (fixtures)


class _Result:
    def __init__(self, outcome: str) -> None:
        self.outcome = outcome


def _register(conn, vault, days: int) -> str:  # noqa: F811
    return register_credential(
        conn, vault, tenant_id=sup.TENANT, owner_sub=sup.OWNER, server_key=sup.SERVER,
        secret=sup.PAT, expires_at=datetime.now(timezone.utc) + timedelta(days=days),
        consent_text_version=sup.CONSENT, actor=sup.OWNER, label="Tracker")["id"]


def test_job_expires_reminds_once_and_never_sends_the_pat(cred_db, vault):  # noqa: F811
    soon = _register(cred_db, vault, 3)
    lapsed = _register(cred_db, vault, 30)
    _register(cred_db, vault, 200)
    with cred_db.cursor() as cur:
        cur.execute("UPDATE mcp_credentials SET expires_at = NOW() - interval '1 hour' "
                    "WHERE id = %s", (lapsed,))
    cred_db.commit()
    sent: list[tuple[list[str], str, str]] = []

    def send(recipients, text, *, tenant_id):
        sent.append((recipients, text, tenant_id))
        return _Result("sent")

    report = run_credential_expiry_job(cred_db, send=send,
                                       email_of=lambda u: f"{u}@example.test")
    assert report == {"expired": 1, "reminded": 1, "outcomes": {"sent": 2}}
    assert all(r == [f"{sup.OWNER}@example.test"] and t == sup.TENANT for r, _, t in sent)
    assert any("đã hết hạn" in text for _, text, _ in sent)
    assert any("hết hạn ngày" in text and "/my-connections" in text for _, text, _ in sent)
    assert all(sup.PAT not in text for _, text, _ in sent)
    with cred_db.cursor() as cur:
        cur.execute("SELECT id, status FROM mcp_credentials")
        status = {r["id"]: r["status"] for r in cur.fetchall()}
    assert status[lapsed] == "expired" and status[soon] == "active"

    again = run_credential_expiry_job(cred_db, send=send, email_of=lambda u: "x@example.test")
    assert again == {"expired": 0, "reminded": 0, "outcomes": {}}


def test_owner_without_an_address_is_counted_not_skipped(cred_db, vault):  # noqa: F811
    _register(cred_db, vault, 2)
    report = run_credential_expiry_job(cred_db, send=lambda *a, **k: _Result("sent"),
                                       email_of=lambda u: None)
    assert report["outcomes"] == {"no_address": 1}
