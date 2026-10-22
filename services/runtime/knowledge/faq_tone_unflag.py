"""One-shot: give back to T1 the FAQs withdrawn from it for a TONE reason (R-2).

:mod:`.faq_clean` stops WRITING the tone finding into ``kb_faq.needs_review``; this
module repairs the rows already carrying it. Both halves are needed — the code fix
alone leaves a published answer unservable forever, because nothing else ever clears
that column (``faq_approval._publish`` deliberately does not, ``faq_clean``'s backfill
no longer touches it).

Measured on the CI corpus (2026-10-17): 89 ``fptshop`` + 8 ``long_chau`` published rows
had ``needs_review = TRUE`` with ``needs_review_reason = 'tone_pronoun'``, which
``kb_answer_router._FAQ_SQL`` filters out (``AND NOT f.needs_review``) — 7 golden turns
were refused while the approved answer sat in the table.

Scope, deliberately narrow (the cheapest thing that is also safe):

* **only rows whose ONLY reason is a tone reason** — the column holds exactly one
  value, so ``needs_review_reason ∈`` :data:`faq_clean.TONE_REASONS` IS "only". A
  ``source_changed`` / ``span_gone`` / manual flag is a FACT concern a human still has
  to resolve and is never cleared here (ADR-0055 §6b, the rule
  :func:`faq_clean.clean_published_faqs` already followed);
* **dry-run by default** (``--apply`` writes), like :mod:`.faq_clean` and
  :mod:`.fact_normalize`;
* **idempotent** — the second run selects nothing, so it writes no row and no journal
  entry. "Already repaired" and "nothing to repair" are the same state;
* every clear is **journalled** (``kb_gate_log``: decision ``restored``, actor
  ``tone-observe-only``, reason ``tone_pronoun``) and snapshotted into
  ``kb_faq_revision`` — the flag disappears from the row but not from the record.

Run it against the live DSN after deploying the code fix::

    python -m services.runtime.knowledge.faq_tone_unflag             # count only
    python -m services.runtime.knowledge.faq_tone_unflag --apply     # clear
"""
from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass, field
from typing import Any

from . import faq_clean, faq_gate as gate, faq_store

logger = logging.getLogger(__name__)

#: ``kb_gate_log.actor`` for every row this module restores. A fixed, non-human actor
#: so the journal says WHY the flag went away ("tone is observe-only now") and the
#: entries of this one-shot can be told apart from an admin's restore.
ACTOR = "tone-observe-only"

#: ``None`` = every status. The default is ``published`` because that is the only
#: status ``needs_review`` changes anything for: a candidate / rejected / archived row
#: is out of T1 by its status alone.
DEFAULT_STATUS = "published"

_FLAGGED_SQL = """
    SELECT id, source_document_id, section_path, needs_review_reason
      FROM kb_faq
     WHERE tenant_id = %(tenant)s
       AND needs_review
       AND needs_review_reason = ANY(%(reasons)s::text[])
       AND (%(status)s::text IS NULL OR status = %(status)s)
     ORDER BY id
"""


@dataclass
class ToneUnflagReport:
    """What one run did (or would do) for one tenant."""

    tenant: str
    applied: bool
    #: Rows found flagged for a tone reason only.
    found: int = 0
    #: Rows whose flag was actually cleared (0 on a dry run).
    cleared: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)
    ids: list[int] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"tenant": self.tenant, "applied": self.applied, "found": self.found,
                "cleared": self.cleared, "by_reason": dict(self.by_reason),
                "ids": self.ids[:20]}


def _gate_version() -> str:
    # The ONE accessor for it (no scattered env reads, code-health §6.3).
    from services.api.config_flags_extra import kb_gate_version

    return kb_gate_version()


def unflag_tone_only(conn: Any, tenant_id: str, *, apply: bool = False,
                     status: str | None = DEFAULT_STATUS) -> ToneUnflagReport:
    """Clear ``needs_review`` on one tenant's tone-only rows. Caller commits.

    Writes nothing when ``apply`` is false (the counts are still exact — they come from
    the same statement the write loop walks).
    """
    report = ToneUnflagReport(tenant=tenant_id, applied=apply)
    with conn.cursor() as cur:
        cur.execute(_FLAGGED_SQL, {"tenant": tenant_id, "status": status or None,
                                   "reasons": sorted(faq_clean.TONE_REASONS)})
        rows = [dict(r) for r in cur.fetchall()]
    version = _gate_version() if (apply and rows) else ""
    for row in rows:
        faq_id = int(row["id"])
        reason = str(row.get("needs_review_reason") or "")
        report.found += 1
        report.by_reason[reason] = report.by_reason.get(reason, 0) + 1
        if len(report.ids) < 100:
            report.ids.append(faq_id)
        if not apply:
            continue
        faq_store.add_revision(conn, tenant_id, faq_id,
                               note=f"gỡ cờ needs_review ({reason}) — giọng văn chỉ quan sát",
                               edited_by=ACTOR)
        if not faq_store.update_faq(conn, tenant_id, faq_id, needs_review=False,
                                    needs_review_reason=None, bump_revision=True):
            # Tenant mismatch is the only way this fails, and the row came FROM that
            # tenant one statement ago — fail loud rather than report a phantom clear.
            raise RuntimeError(f"faq_tone_unflag: không cập nhật được FAQ {faq_id}")
        report.cleared += 1
        faq_store.log_gate(
            conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
            decision=gate.DECISION_RESTORED, subject_id=faq_id,
            document_id=row.get("source_document_id"),
            section_path=str(row.get("section_path") or ""), reason_code=reason,
            detail="giọng văn chỉ quan sát (R-2) — trả đáp án đã duyệt về T1",
            gate_version=version, actor=ACTOR)
    logger.info("faq_tone_unflag tenant=%s %s", tenant_id, report.as_dict())
    return report


# ── CLI ──────────────────────────────────────────────────────────────────────


def _tenants(conn: Any) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT tenant_id FROM kb_faq ORDER BY 1")
        return [str(r["tenant_id"] if isinstance(r, dict) else r[0])
                for r in cur.fetchall()]


def _resolve_dsn(cli_dsn: str | None) -> str:
    if cli_dsn:
        return cli_dsn
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn:
        raise SystemExit("faq_tone_unflag: no DSN (pass --dsn or set AGENTOS_DB_URL)")
    return dsn


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="faq_tone_unflag", description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="report only, write nothing (default)")
    mode.add_argument("--apply", action="store_true",
                      help="clear needs_review on tone-only rows + journal it")
    parser.add_argument("--tenant", help="limit to one tenant (default: all in kb_faq)")
    parser.add_argument("--status", default=DEFAULT_STATUS,
                        help=f"FAQ status to repair, 'all' for every status "
                             f"(default: {DEFAULT_STATUS})")
    parser.add_argument("--dsn", help="Postgres DSN (default: AGENTOS_DB_URL)")
    args = parser.parse_args(argv)
    apply = bool(args.apply)
    status = None if str(args.status).lower() == "all" else str(args.status)

    import json

    from services.runtime.db_pool import pooled_connection

    out: dict[str, Any] = {"mode": "apply" if apply else "dry-run", "unflag": []}
    with pooled_connection(_resolve_dsn(args.dsn)) as conn:  # the one door (db_pool)
        tenants = [args.tenant] if args.tenant else _tenants(conn)
        for tenant in tenants:
            out["unflag"].append(unflag_tone_only(
                conn, tenant, apply=apply, status=status).as_dict())
        if apply:
            conn.commit()
        else:
            conn.rollback()
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


__all__ = ["ACTOR", "DEFAULT_STATUS", "ToneUnflagReport", "main", "unflag_tone_only"]


if __name__ == "__main__":
    raise SystemExit(main())
