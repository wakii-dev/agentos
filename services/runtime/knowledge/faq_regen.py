"""Regenerate machine FAQs that fail the new gate (spec kb-faq-admin-restore R-6, OQ-6, T-9).

Harness components **Governance** (who may be touched) and **Orchestration** (the work runs
through the ONE derivation path, ``KbDeriveKnowledgeWorkflow``). The new deterministic
checks of R-3/R-4 (``faq_gate.verify_proposal``, ``faq_derived.select_batch_holds``) apply
to every NEW proposal; this module applies them to the FAQs already stored, under three
hard rules:

1. **Only untouched machine FAQs are selected.** ``origin='generated'``, ``edited_by``
   empty, ``published_by`` empty or a gate stamp (``gate:<version>``), and NO human
   decision on the row in ``kb_gate_log`` (:data:`HUMAN_DECISION_SQL`). Everything a
   person edited, approved, released, restored or deleted is never written — not even a
   flag (:func:`is_human_touched`).
2. **Never overwrite, never hard-delete.** A selected FAQ that fails R-3 is SUPERSEDED:
   ``status='archived'`` (a status the dedupe probe ``faq_store.find_existing`` ignores,
   so the regenerated proposal becomes a NEW row) with ``retract_reason='regen:<reason>'``,
   a revision snapshot and a ``superseded`` journal line. Then its document is re-derived
   through ``KbDeriveKnowledgeWorkflow``; whatever passes the gate enters the approval
   chain as a new ``candidate`` (OQ-6). A row that cannot be regenerated (its source is
   not live) is FLAGGED instead (``needs_review`` + reason), which takes it out of T1.
   A same-document near-duplicate (R-4) is flagged the R-4 way: held as a ``candidate``
   outside the chain with ``needs_dup_review``; the partner it duplicates is kept.
3. **Idempotent.** Archived, held and flagged rows are no longer "live and untouched", and
   a regenerated row has passed the gate, so a second ``--apply`` selects nothing.

The CLI is :mod:`faq_regen_cli`. ``--dry-run`` (default) writes nothing.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Any, Callable, Sequence

from . import faq_derived, faq_gate as gate, faq_store

logger = logging.getLogger(__name__)

#: FAQ statuses that are LIVE (served, or waiting in the chain). Anything else
#: (rejected / retracted / archived / deleted) is already out of service.
LIVE_STATUSES = ("published", "candidate", "changes_requested")
#: ``kb_faq.published_by`` written by the automatic gate (``faq_publish._publish_faq``).
#: Every other stamp (``approval:<user>``, ``manual:<user>``, ``cache-promote``) is a
#: human or a human-triggered path.
MACHINE_PUBLISHED_PREFIX = "gate:"
#: Journal decisions only a person makes (the chain's step approval / send-back).
HUMAN_DECISIONS = ("stage_approved", "changes_requested")
#: Reasons this command acts on — the R-3 checks and the R-4 duplicate rule.
REGEN_REASONS = (gate.REASON_ANSWER_HEADING_ONLY, gate.REASON_QUESTION_MISSING_QUALIFIER)
ACTION_REGENERATE = "regenerate"
ACTION_FLAG = "flag"
ACTION_HOLD_DUPLICATE = "hold_duplicate"
ACTOR = "faq-regen"
#: A machine FAQ whose section could not be re-verified (the stored ``kb_section`` hash no
#: longer matches the document content split by today's splitter) — it is REPORTED, never
#: guessed at, so an operator sees which documents need ``kb_reingest --apply`` first.
SKIP_SECTION_UNVERIFIABLE = "section_unverifiable"
#: A machine FAQ with no ``section_ord`` at all (rows imported before section binding):
#: nothing to verify against; ``kb_reingest --apply`` rebinds it.
SKIP_NO_SECTION = "no_section_binding"
RETRACT_PREFIX = "regen:"

#: A human decision on a FAQ: an act journalled with a chain role (``actor_role``), a
#: manual verdict (``reason_code='manual'`` — edit, retract, restore, delete, submit),
#: or a step approval / send-back. Gate-run lines carry none of the three.
HUMAN_DECISION_SQL = """
    SELECT DISTINCT subject_id FROM kb_gate_log
     WHERE tenant_id = %(tenant)s AND subject_kind = 'faq' AND subject_id = ANY(%(ids)s)
       AND (coalesce(actor_role, '') <> '' OR reason_code = 'manual'
            OR decision = ANY(%(decisions)s))
"""
_DOCS_SQL = """
    SELECT DISTINCT f.tenant_id, f.source_document_id, d.lifecycle_status FROM kb_faq f
      JOIN kb_document d ON d.id = f.source_document_id
     WHERE f.origin = 'generated' AND f.status = ANY(%(live)s)
       AND (%(tenant)s::text IS NULL OR f.tenant_id = %(tenant)s)
       AND (%(docs)s::bigint[] IS NULL OR f.source_document_id = ANY(%(docs)s))
     ORDER BY f.tenant_id, f.source_document_id
"""
#: ``skipped`` reason of a lifecycle document (v2 R-34 / D-20: never regenerated).
SKIP_LIFECYCLE = "lifecycle_doc_immutable"


@dataclass(frozen=True)
class Selection:
    """One FAQ this command will act on, and why."""

    tenant_id: str
    document_id: int
    faq_id: int
    reason: str
    action: str
    question: str
    detail: str = ""
    kept_faq_id: int | None = None
    score: float | None = None


def _human_decided(conn: Any, tenant_id: str, ids: Sequence[int]) -> set[int]:
    if not ids:
        return set()
    with conn.cursor() as cur:
        cur.execute(HUMAN_DECISION_SQL, {"tenant": tenant_id, "ids": [int(i) for i in ids],
                                         "decisions": list(HUMAN_DECISIONS)})
        return {int(r["subject_id"]) for r in cur.fetchall()}


def _touched_by_row(row: dict[str, Any]) -> bool:
    published_by = str(row.get("published_by") or "")
    return (str(row.get("origin") or "") != "generated"
            or bool(str(row.get("edited_by") or "").strip())
            or bool(published_by and not published_by.startswith(MACHINE_PUBLISHED_PREFIX)))


def is_human_touched(conn: Any, tenant_id: str, row: dict[str, Any]) -> bool:
    """A person edited, released or decided on this FAQ — it is theirs, never the model's."""
    return _touched_by_row(row) or int(row["id"]) in _human_decided(conn, tenant_id,
                                                                    [int(row["id"])])


def is_protected(conn: Any, tenant_id: str, row: dict[str, Any]) -> bool:
    """A re-derivation must leave this row byte-identical (R-28, R-6).

    A manual row (``origin <> 'generated'``) always — the gate's historical rule. A
    generated row when it is LIVE and a human released, edited or decided on it. The
    publish gate asks this before regenerating OR rejecting an existing row
    (``faq_publish._gate_one_faq``), so neither this command nor a re-ingest can push a
    human-approved answer back to stage 1 or quarantine it. A retracted generated row (its
    source changed) is not live and is re-derived as before."""
    if str(row.get("origin") or "") != "generated":
        return True
    return str(row.get("status") or "") in LIVE_STATUSES and is_human_touched(
        conn, tenant_id, row)


def _parked(row: dict[str, Any]) -> bool:
    """Already held by R-4 (candidate outside the chain) or flagged by an earlier run:
    a human's queue now, not ours — and what makes a second ``--apply`` a no-op."""
    held = (row.get("status") == "candidate" and row.get("approval_stage_id") is None
            and bool(row.get("needs_dup_review")))
    flagged = bool(row.get("needs_review")) and row.get("needs_review_reason") in REGEN_REASONS
    return held or flagged


def _quality_selections(conn: Any, tenant_id: str, doc: dict[str, Any],
                        rows: Sequence[dict[str, Any]],
                        skipped: list[dict[str, Any]]) -> list[Selection]:
    from .faq_gen import PROPOSER_LLM, FaqProposal

    sections = gate.load_sections(conn, tenant_id, int(doc["id"]), doc.get("content") or "")
    scope_ids = sorted({int(s) for s in (doc.get("scope_ids") or [])})
    live_source = gate.verify_source_live(doc).ok
    out: list[Selection] = []
    for row in rows:
        ord_ = row.get("section_ord")
        if ord_ is None or int(ord_) not in sections:
            # Cannot be re-verified against its section: never guessed at, but REPORTED.
            skipped.append({"tenant_id": tenant_id, "document_id": int(doc["id"]),
                            "faq_id": int(row["id"]),
                            "reason": SKIP_NO_SECTION if ord_ is None
                            else SKIP_SECTION_UNVERIFIABLE})
            continue
        proposal = FaqProposal(section_ord=int(ord_), question=str(row["question"]),
                               answer_spans=tuple(row.get("answer_spans") or ()),
                               proposer=PROPOSER_LLM)
        outcome = gate.verify_proposal(conn, tenant_id, sections, proposal, scope_ids)
        if outcome.reason in REGEN_REASONS:
            out.append(Selection(
                tenant_id, int(doc["id"]), int(row["id"]), outcome.reason,
                ACTION_REGENERATE if live_source else ACTION_FLAG, str(row["question"]),
                outcome.detail))
    return out


def _duplicate_selections(conn: Any, tenant_id: str, doc: dict[str, Any],
                          machine: Sequence[dict[str, Any]], protected: Sequence[dict[str, Any]],
                          skip: set[int]) -> list[Selection]:
    """R-4 over the stored rows of one document — the publish gate's own policy
    (:func:`faq_derived.select_batch_holds`), with every human-touched row as an anchor
    that always stays."""
    from ..kb_settings_store import effective

    candidates = [r for r in machine if int(r["id"]) not in skip]
    ids = [int(r["id"]) for r in (*candidates, *protected)]
    if not candidates or len(ids) < 2:
        return []
    with conn.cursor() as cur:
        cur.execute(faq_derived._BATCH_PAIRS_SQL,
                    {"tenant": tenant_id, "ids": ids, "doc": int(doc["id"])})
        pairs = [dict(r) for r in cur.fetchall()]
    holds = faq_derived.select_batch_holds(candidates, pairs,
                                           float(effective("kb.faq.near_dup_tau")), protected,
                                           document_text=str(doc.get("content") or ""))
    by_id = {int(r["id"]): r for r in candidates}
    return [Selection(tenant_id, int(doc["id"]), faq_id, gate.REASON_DUPLICATE,
                      ACTION_HOLD_DUPLICATE, str(by_id[faq_id]["question"]),
                      kept_faq_id=kept, score=score)
            for faq_id, (kept, score) in sorted(holds.items())]


def select(conn: Any, *, tenant_id: str | None = None,
           document_ids: Sequence[int] | None = None) -> list[Selection]:
    """Every untouched machine FAQ the new gate refuses — read-only."""
    return select_with_skips(conn, tenant_id=tenant_id, document_ids=document_ids)[0]


def select_with_skips(conn: Any, *, tenant_id: str | None = None,
                      document_ids: Sequence[int] | None = None,
                      ) -> tuple[list[Selection], list[dict[str, Any]]]:
    """:func:`select` plus what could not be checked, with the reason (a lifecycle
    document is ``SKIP_LIFECYCLE``; named in ``document_ids`` ⇒ 409, v2 R-34)."""
    from .doc_lifecycle_rules import is_lifecycle, refuse_lifecycle_rewrite

    skipped: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        cur.execute(_DOCS_SQL, {"live": list(LIVE_STATUSES), "tenant": tenant_id,
                                "docs": [int(d) for d in document_ids] if document_ids else None})
        found = [dict(r) for r in cur.fetchall()]
    lifecycle = [r for r in found if is_lifecycle(r)]
    if document_ids and lifecycle:   # asked for by id ⇒ 409, never silently skipped
        refuse_lifecycle_rewrite(int(lifecycle[0]["source_document_id"]), tool="faq_regen")
    skipped += [{"tenant_id": str(r["tenant_id"]), "document_id": int(r["source_document_id"]),
                 "reason": SKIP_LIFECYCLE} for r in lifecycle]
    docs = [(str(r["tenant_id"]), int(r["source_document_id"])) for r in found
            if not is_lifecycle(r)]
    out: list[Selection] = []
    for tenant, document_id in docs:
        doc = gate.load_document(conn, tenant, document_id)
        if doc is None:
            continue
        rows = [r for r in faq_store.list_faq(conn, tenant, document_id=document_id, limit=500)
                if str(r.get("status") or "") in LIVE_STATUSES]
        decided = _human_decided(conn, tenant, [int(r["id"]) for r in rows])
        protected = [r for r in rows if _touched_by_row(r) or int(r["id"]) in decided]
        protected_ids = {int(r["id"]) for r in protected}
        machine = [r for r in rows if int(r["id"]) not in protected_ids and not _parked(r)]
        quality = _quality_selections(conn, tenant, doc, machine, skipped)
        out.extend(quality)
        out.extend(_duplicate_selections(conn, tenant, doc, machine, protected,
                                         {s.faq_id for s in quality}))
    return out, skipped


def _supersede(conn: Any, sel: Selection, version: str) -> None:
    faq_store.add_revision(conn, sel.tenant_id, sel.faq_id,
                           note=f"sinh lại: {sel.reason}", edited_by=ACTOR)
    faq_store.update_faq(conn, sel.tenant_id, sel.faq_id, status="archived",
                         retract_reason=f"{RETRACT_PREFIX}{sel.reason}", bump_revision=True)
    faq_store.log_gate(conn, sel.tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision="superseded", subject_id=sel.faq_id,
                       document_id=sel.document_id, reason_code=sel.reason,
                       detail=f"thay bằng bản sinh lại — {sel.detail}"[:1000],
                       gate_version=version, actor=ACTOR)


def _flag(conn: Any, sel: Selection, version: str) -> None:
    faq_store.update_faq(conn, sel.tenant_id, sel.faq_id, needs_review=True,
                         needs_review_reason=sel.reason)
    faq_store.log_gate(conn, sel.tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RETRACTED, subject_id=sel.faq_id,
                       document_id=sel.document_id, reason_code=sel.reason,
                       detail=f"không sinh lại được (nguồn không còn hiệu lực) — "
                              f"gỡ khỏi T1 chờ người xem: {sel.detail}"[:1000],
                       gate_version=version, actor=ACTOR)


def _hold(conn: Any, sel: Selection, version: str) -> None:
    faq_store.add_revision(conn, sel.tenant_id, sel.faq_id,
                           note="giữ lại: trùng gần cùng văn bản", edited_by=ACTOR)
    faq_store.update_faq(conn, sel.tenant_id, sel.faq_id, status=faq_store.STATUS_CANDIDATE,
                         approval_stage_id=None, bump_revision=True)
    with conn.cursor() as cur:  # derived judgement columns — same write as faq_derived R-4
        cur.execute("UPDATE kb_faq SET needs_dup_review = TRUE, near_dup_of = %(k)s, "
                    "near_dup_score = %(s)s WHERE id = %(f)s AND tenant_id = %(t)s",
                    {"k": sel.kept_faq_id, "s": sel.score, "f": sel.faq_id, "t": sel.tenant_id})
    faq_store.log_gate(conn, sel.tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision="superseded", subject_id=sel.faq_id,
                       document_id=sel.document_id, reason_code=gate.REASON_DUPLICATE,
                       detail=f"trùng gần ({sel.score:.3f}) với FAQ #{sel.kept_faq_id} "
                              "cùng văn bản — giữ lại chờ HR xem",
                       gate_version=version, actor=ACTOR)


Dispatcher = Callable[[str, int], dict[str, Any]]


def _preflight_derive_route(selections: Sequence[Selection]) -> None:
    """Resolve the derive route of every tenant about to be regenerated BEFORE any row is
    archived: a tenant opted into a dedicated tier (ADR-0084) whose config is missing on
    this deploy raises here (:class:`LLMTierNotConfiguredError`), so --apply never archives
    FAQ that a re-derive could not replace. The same resolution the derive itself makes."""
    from services.api.config_llm import get_llm_tier_config
    from services.runtime.ai.llm_feature_tier import opt_in_tier

    from .faq_gen import FEATURE

    for tenant in sorted({s.tenant_id for s in selections if s.action == ACTION_REGENERATE}):
        tier = opt_in_tier(FEATURE, tenant)
        if tier:
            get_llm_tier_config(tier)


def summarize(selections: Sequence[Selection]) -> dict[str, Any]:
    by_reason: dict[str, int] = {}
    by_tenant: dict[str, int] = {}
    by_action: dict[str, int] = {}
    for s in selections:
        by_reason[s.reason] = by_reason.get(s.reason, 0) + 1
        by_tenant[s.tenant_id] = by_tenant.get(s.tenant_id, 0) + 1
        by_action[s.action] = by_action.get(s.action, 0) + 1
    return {"selected": len(selections), "by_reason": dict(sorted(by_reason.items())),
            "by_tenant": dict(sorted(by_tenant.items())),
            "by_action": dict(sorted(by_action.items()))}


def run(conn: Any, *, tenant_id: str | None = None, document_ids: Sequence[int] | None = None,
        dry_run: bool = True, dispatch: Dispatcher | None = None) -> dict[str, Any]:
    """Select, and with ``dry_run=False`` act. Writes are committed BEFORE the re-derivation
    is dispatched, so a workflow that starts immediately sees the superseded rows gone."""
    from services.api.config_flags_extra import kb_gate_version

    selections, skipped = select_with_skips(conn, tenant_id=tenant_id,
                                            document_ids=document_ids)
    skipped_docs: dict[str, int] = {}
    skipped_reasons: dict[str, int] = {}
    for item in skipped:
        key = f"{item['tenant_id']}/doc#{item['document_id']}"
        skipped_docs[key] = skipped_docs.get(key, 0) + 1
        skipped_reasons[item["reason"]] = skipped_reasons.get(item["reason"], 0) + 1
    report = {**summarize(selections), "dry_run": dry_run,
              "items": [asdict(s) for s in selections], "dispatched": [],
              "skipped": skipped, "skipped_by_document": dict(sorted(skipped_docs.items())),
              "skipped_by_reason": dict(sorted(skipped_reasons.items()))}
    if skipped:
        logger.warning("faq_regen: %d machine FAQ not re-checked %s — documents %s need "
                       "kb_reingest --apply first", len(skipped), skipped_reasons,
                       sorted(skipped_docs))
    if dry_run or not selections:
        return report
    _preflight_derive_route(selections)
    version = kb_gate_version()
    writer = {ACTION_REGENERATE: _supersede, ACTION_FLAG: _flag,
              ACTION_HOLD_DUPLICATE: _hold}
    for sel in selections:
        writer[sel.action](conn, sel, version)
    conn.commit()
    docs = sorted({(s.tenant_id, s.document_id) for s in selections
                   if s.action == ACTION_REGENERATE})
    for tenant, document_id in docs:
        if dispatch is None:
            raise RuntimeError("faq_regen.run(dry_run=False) needs a dispatcher")
        report["dispatched"].append({"tenant_id": tenant, "document_id": document_id,
                                     **dispatch(tenant, document_id)})
    logger.info("faq_regen applied %s", {k: report[k] for k in ("selected", "by_reason")})
    return report


__all__ = ["ACTION_FLAG", "ACTION_HOLD_DUPLICATE", "ACTION_REGENERATE", "HUMAN_DECISIONS",
           "LIVE_STATUSES", "REGEN_REASONS", "SKIP_LIFECYCLE", "Selection", "is_human_touched", "is_protected",
           "SKIP_NO_SECTION", "SKIP_SECTION_UNVERIFIABLE", "run", "select",
           "select_with_skips", "summarize"]
