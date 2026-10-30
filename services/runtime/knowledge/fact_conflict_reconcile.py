"""Re-evaluate open fact-value conflicts when the gate rules change (spec kb-learning-loop
R-4, T-4). Harness components: **Validation** (the SAME predicate as the live gate) +
**Governance** (dry-run first, a ``kb.admin`` applies it — HITL) + **Observability**
(every plan / apply is a ``kb_job_run`` row; every restored fact a ``kb_gate_log`` line).

Replaces the one-off script of 2026-10-29 (101 fake flags closed, 61 facts restored on CI).

* **Classification** — :func:`classify_open_conflicts` is the exact call sequence of
  :func:`fact_normalize.rescan_conflicts` (open rows, ``fact:`` attribute,
  ``classify_attribute`` → junk / unmapped, else the re-scan's fake-reason over
  :mod:`fact_conflict_rules`). ``faq:`` rows and non-``value`` kinds are never touched.
* **Close** — :func:`faq_conflict_store.resolve_conflict` with the HUMAN actor (what the
  admin "resolve" button calls).
* **Restore** — only facts the gate demoted FOR THIS conflict, through the writers the gate
  itself uses (``fact_store.set_fact_status`` + ``faq_store.write_applicability`` +
  ``faq_store.log_gate(decision='restored')``). A fact comes back only when its document is
  live (``faq_gate.verify_source_live``), its section active, no other conflict that stays
  open names it, the two sides do not truly disagree (``is_value_conflict``) and the gate's
  condition 4 (``conflicting_rivals``) finds no published rival. Otherwise: skipped + reason.
* **Keyed-conflict guard** — each conflict runs in its own SAVEPOINT; if its restores make
  the registry-key detection (``rescan``'s ``after_detected``) grow, the savepoint is rolled
  back (a raw-attribute check cannot see two attributes that map to ONE registry key).

:func:`plan` runs all of that and ROLLS BACK (no journal lines, no metric), storing the
report as a ``kb_job_run`` row (``job = kb_conflict_reconcile.plan``) the Portal shows.
:func:`apply` re-runs it FOR REAL on exactly the conflicts of the latest plan, re-verifying
each one (a conflict that is real now, or already closed, is left alone). Applying the same
plan twice returns the first apply's report (idempotent). :func:`scheduled_plan` is the
daily-job entry: it plans only when :func:`rules_version` differs from the latest plan's.
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import pathlib
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

import psycopg

from . import fact_conflict_rules as fcr
from . import fact_normalize as fn
from . import fact_store, faq_store
from . import faq_gate as gate
from .business_date import business_today
from .faq_conflict_store import resolve_conflict
from .faq_publish import CONFLICT_KIND_VALUE

logger = logging.getLogger(__name__)

JOB_PLAN = "kb_conflict_reconcile.plan"
JOB_APPLY = "kb_conflict_reconcile.apply"
TRIGGER_MANUAL = "manual"
TRIGGER_SCHEDULE = "schedule"
SCHEDULE_ACTOR = "system:kb-conflict-reconcile"
#: Per-conflict rows kept in a stored report (the counts always cover everything).
ITEMS_MAX = 1000

OUTCOME_CLOSED = "closed"
OUTCOME_ROLLED_BACK = "rolled_back_new_keyed_conflict"
OUTCOME_NOT_OPEN = "conflict_not_open"
OUTCOME_NO_LONGER_FAKE = "no_longer_fake"
OUTCOME_FAILED = "failed"

#: The modules + data whose change changes what the gate calls a conflict.
_RULE_SOURCES = ("fact_conflict_rules.py", "fact_normalize.py", "attribute_registry.py",
                 "attribute_registry.fixture.json")

_FACT_ROW = ("SELECT f.id, f.attribute, f.value, f.status, f.reject_reason, s.document_id, "
             "s.section_path, s.status AS section_status FROM kb_fact f "
             "JOIN kb_section s ON s.id = f.section_id WHERE f.tenant_id = %s ")


class PlanNotFound(LookupError):
    """No such plan for this tenant."""


class PlanStale(RuntimeError):
    """The plan is not the latest one, or the rules changed since it was made."""


class _NewKeyedConflict(Exception):
    """Raised inside a conflict's SAVEPOINT to undo it (closing + restores)."""


class _DryRun(Exception):
    """Raised to roll the whole dry-run back."""


@functools.lru_cache(maxsize=1)
def rules_version() -> str:
    """``<gate_version>+<digest of the predicate's code and vocabulary>`` — changes on any
    deploy that changes the rules, even when nobody bumps ``AGENTOS_KB_GATE_VERSION``."""
    from services.api.config_flags_extra import kb_gate_version

    here = pathlib.Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for name in _RULE_SOURCES:
        digest.update(name.encode())
        digest.update((here / name).read_bytes())
    return f"{kb_gate_version()}+{digest.hexdigest()[:12]}"


def _gate_version() -> str:
    from services.api.config_flags_extra import kb_gate_version

    return kb_gate_version()


# ── classification (the re-scan's predicate) ────────────────────────────────


@dataclass
class Classification:
    fake: list[tuple[dict[str, Any], str]] = field(default_factory=list)
    real: list[int] = field(default_factory=list)
    open_fact: list[dict[str, Any]] = field(default_factory=list)


def classify_open_conflicts(conn: Any, tenant_id: str) -> Classification:
    """Open fact-value conflicts split into fake ``(row, reason)`` and real ids — exactly
    :func:`fact_normalize.rescan_conflicts`' sequence (asserted equal in the tests)."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, kind, attribute, subject_a, subject_b FROM kb_conflict "
                    "WHERE tenant_id = %s AND status = 'open' ORDER BY id", (tenant_id,))
        rows = [dict(r) for r in cur.fetchall()]
    fact_docs = fn._fact_document_map(conn, tenant_id)  # noqa: SLF001 - the re-scan's own reader
    lineage = fcr.load_lineage(conn, tenant_id, fact_docs.values())
    out = Classification()
    for row in rows:
        attribute = str(row["attribute"] or "")
        if not attribute.startswith("fact:"):
            continue
        out.open_fact.append(row)
        if row["kind"] != CONFLICT_KIND_VALUE:
            continue
        raw = attribute[len("fact:"):]
        cls, _key, _r = fn.classify_attribute(raw)
        reason = (fn.FAKE_REASON_JUNK if cls == fn.CLASS_JUNK else
                  fn.FAKE_REASON_UNMAPPED if cls == fn.CLASS_UNMAPPED else
                  fn._fake_reason(conn, tenant_id, row, raw, fact_docs, lineage))  # noqa: SLF001
        if reason is None:
            out.real.append(int(row["id"]))
        else:
            out.fake.append((row, reason))
    return out


def keyed_conflict_count(conn: Any, tenant_id: str) -> int:
    """Registry-key conflict groups among published facts (the re-scan's ``after_detected``)."""
    return fn._detect_real_conflicts(conn, tenant_id)  # noqa: SLF001 - the ONE detector


# ── per-conflict close + restore ────────────────────────────────────────────


def side_candidates(conn: Any, tenant_id: str, subject: str,
                    raw: str) -> tuple[list[dict[str, Any]], str | None]:
    """Facts the gate demoted for this conflict side, or ``([], skip_reason)``."""
    kind, _, ident = str(subject).partition(":")
    if not ident.isdigit() or kind not in ("fact", "document"):
        return [], "unresolvable_subject"
    with conn.cursor() as cur:
        if kind == "fact":
            cur.execute(_FACT_ROW + "AND f.id = %s", (tenant_id, int(ident)))
            rows = [dict(r) for r in cur.fetchall()]
            if not rows or rows[0]["attribute"] != raw:
                return [], "rival_fact_missing"
            if rows[0]["status"] == "published":
                return [], "already_published"
            if rows[0]["status"] != "retracted" or rows[0]["reject_reason"] != gate.REASON_CONFLICT:
                return [], "rival_not_retracted_by_gate"
            return rows, None
        cur.execute(
            _FACT_ROW + "AND f.attribute = %s AND s.document_id = %s AND f.status = 'rejected' "
            "AND f.reject_reason = %s AND (SELECT (g.decision, g.reason_code, g.document_id) "
            "  FROM kb_gate_log g WHERE g.tenant_id = f.tenant_id AND g.subject_kind = 'fact' "
            "   AND g.subject_id = f.id ORDER BY g.id DESC LIMIT 1) "
            "  = (%s::text, %s::text, %s::bigint) ORDER BY f.id",
            (tenant_id, raw, int(ident), gate.REASON_CONFLICT, gate.DECISION_REJECTED,
             gate.REASON_CONFLICT, int(ident)))
        rows = [dict(r) for r in cur.fetchall()]
    return rows, (None if rows else "new_fact_not_rejected_by_gate")


def names_fact(conflict: dict[str, Any], fact: dict[str, Any]) -> bool:
    subjects = {conflict["subject_a"], conflict["subject_b"]}
    return (f"fact:{fact['id']}" in subjects or (
        f"document:{fact['document_id']}" in subjects
        and conflict["attribute"] == f"fact:{fact['attribute']}"))


def restore_blocker(conn: Any, tenant_id: str, fact: dict[str, Any], today: Any,
                    staying_open: Sequence[dict[str, Any]]) -> tuple[str | None, list[int]]:
    """``(skip_reason, scope_ids)`` — ``None`` reason ⇒ the gate would publish it today."""
    doc = gate.load_document(conn, tenant_id, int(fact["document_id"]))
    if doc is None or not gate.verify_source_live(doc, today=today).ok:
        return "document_not_live", []
    if fact["section_status"] != "active":
        return "section_retired", []
    if any(names_fact(c, fact) for c in staying_open):
        return "other_open_conflict", []
    with conn.cursor() as cur:
        cur.execute("SELECT array_agg(scope_id ORDER BY scope_id) AS s FROM kb_applicability "
                    "WHERE tenant_id = %s AND status = 'active' AND subject_kind = 'fact' "
                    "AND subject_id = %s", (tenant_id, int(fact["id"])))
        own = cur.fetchone()["s"] or []
    scopes = sorted({int(s) for s in (own or doc.get("scope_ids") or [])})
    if not scopes:
        return "no_scope", []
    rivals = fact_store.published_fact_rivals(conn, tenant_id, attribute=fact["attribute"],
                                              scope_ids=scopes, exclude_id=int(fact["id"]))
    if fcr.conflicting_rivals(conn, tenant_id, int(fact["document_id"]), fact["value"], rivals):
        return "would_conflict_with_published", []
    return None, scopes


@dataclass
class _Ctx:
    tenant: str
    actor: str
    journal: bool
    today: Any
    version: str
    staying_open: list[dict[str, Any]]


def _item(row: dict[str, Any], reason: str, outcome: str) -> dict[str, Any]:
    return {"conflict_id": int(row["id"]), "attribute": str(row["attribute"]),
            "subject_a": row["subject_a"], "subject_b": row["subject_b"],
            "fake_reason": reason, "outcome": outcome, "restored_fact_ids": [],
            "skipped": []}


def _close_one(conn: Any, row: dict[str, Any], reason: str, ctx: _Ctx,
               item: dict[str, Any]) -> None:
    """Close one fake conflict and restore what the gate demoted for it (caller's SAVEPOINT)."""
    raw = str(row["attribute"])[len("fact:"):]
    cands: list[dict[str, Any]] = []
    for subject in (row["subject_a"], row["subject_b"]):
        found, why = side_candidates(conn, ctx.tenant, subject, raw)
        if why:
            item["skipped"].append({"subject": subject, "reason": why})
        cands.extend(found)
    if not resolve_conflict(conn, ctx.tenant, int(row["id"]), actor=ctx.actor):
        item["outcome"] = OUTCOME_NOT_OPEN
        return
    lineage = fcr.load_lineage(conn, ctx.tenant, (c["document_id"] for c in cands))
    if any(fcr.is_value_conflict(a["value"], b["value"],
                                 new_doc=lineage.get(int(a["document_id"])),
                                 rival_doc=lineage.get(int(b["document_id"])))
           for i, a in enumerate(cands) for b in cands[i + 1:]):
        # fake only by attribute class: the values truly disagree — both stay down
        item["skipped"].extend({"fact_id": int(c["id"]), "reason": "sides_really_conflict"}
                               for c in cands)
        return
    for fact in cands:
        why, scopes = restore_blocker(conn, ctx.tenant, fact, ctx.today, ctx.staying_open)
        if why:
            item["skipped"].append({"fact_id": int(fact["id"]), "reason": why})
            continue
        fact_store.set_fact_status(conn, ctx.tenant, int(fact["id"]), status="published")
        faq_store.write_applicability(conn, ctx.tenant, int(fact["id"]), scopes,
                                      subject_kind="fact")
        if ctx.journal:
            faq_store.log_gate(
                conn, ctx.tenant, subject_kind=gate.SUBJECT_FACT,
                decision=gate.DECISION_RESTORED, subject_id=int(fact["id"]),
                document_id=int(fact["document_id"]),
                section_path=str(fact.get("section_path") or ""),
                reason_code=gate.REASON_CONFLICT,
                detail=(f"cờ mâu thuẫn #{row['id']} là cờ giả theo luật {ctx.version} "
                        f"({reason}) — đã đóng, trả fact (trước: {fact['status']}) về published"),
                gate_version=_gate_version(), actor=ctx.actor)
        item["restored_fact_ids"].append(int(fact["id"]))


def _evaluate(conn: Any, tenant_id: str, *, actor: str, journal: bool,
              only_ids: Iterable[int] | None = None) -> dict[str, Any]:
    """Classify, then close + restore fake conflicts (each in a SAVEPOINT). Returns the
    report body. Writes inside the caller's transaction — :func:`plan` rolls it back."""
    version = rules_version()
    cls = classify_open_conflicts(conn, tenant_id)
    fake_by_id = {int(r["id"]): (r, why) for r, why in cls.fake}
    wanted = sorted({int(i) for i in only_ids}) if only_ids is not None else sorted(fake_by_id)
    closing = set(wanted) & set(fake_by_id)
    ctx = _Ctx(tenant=tenant_id, actor=actor, journal=journal, today=business_today(conn),
               version=version,
               staying_open=[r for r in cls.open_fact if int(r["id"]) not in closing])
    open_ids = {int(r["id"]) for r in cls.open_fact}
    by_reason: dict[str, int] = {}
    for _r, why in cls.fake:
        by_reason[why] = by_reason.get(why, 0) + 1
    keyed = keyed_conflict_count(conn, tenant_id)
    items: list[dict[str, Any]] = []
    for cid in wanted:
        if cid not in fake_by_id:
            row = {"id": cid, "attribute": "", "subject_a": None, "subject_b": None}
            items.append(_item(row, "", OUTCOME_NO_LONGER_FAKE if cid in open_ids
                               else OUTCOME_NOT_OPEN))
            continue
        row, why = fake_by_id[cid]
        item = _item(row, why, OUTCOME_CLOSED)
        try:
            with conn.transaction():  # SAVEPOINT per conflict
                _close_one(conn, row, why, ctx, item)
                now = keyed_conflict_count(conn, tenant_id)
                if now > keyed:  # restores would form a NEW conflict under the registry key
                    raise _NewKeyedConflict
            keyed = now
        except _NewKeyedConflict:
            item.update(outcome=OUTCOME_ROLLED_BACK, restored_fact_ids=[], skipped=[])
        except (psycopg.Error, ValueError, LookupError) as exc:  # savepoint rolled back
            logger.warning("kb conflict reconcile #%s failed tenant=%s: %s", cid, tenant_id,
                           exc)
            item.update(outcome=OUTCOME_FAILED, restored_fact_ids=[], skipped=[],
                        error=f"{type(exc).__name__}: {str(exc)[:200]}")
        items.append(item)
    return _summary(tenant_id, version, cls, by_reason, items)


def _summary(tenant_id: str, version: str, cls: Classification, by_reason: dict[str, int],
             items: list[dict[str, Any]]) -> dict[str, Any]:
    outcomes: dict[str, int] = {}
    skipped: dict[str, int] = {}
    for it in items:
        outcomes[it["outcome"]] = outcomes.get(it["outcome"], 0) + 1
        for s in it["skipped"]:
            skipped[s["reason"]] = skipped.get(s["reason"], 0) + 1
    counts = {
        "open_fact_conflicts": len(cls.fake) + len(cls.real), "fake": len(cls.fake),
        "real_left_open": len(cls.real), "closed": outcomes.get(OUTCOME_CLOSED, 0),
        "restored_facts": sum(len(i["restored_fact_ids"]) for i in items),
        "rolled_back": outcomes.get(OUTCOME_ROLLED_BACK, 0),
        "failed": outcomes.get(OUTCOME_FAILED, 0),
    }
    return {"tenant": tenant_id, "rules_version": version, "gate_version": _gate_version(),
            "counts": counts, "outcomes": outcomes, "by_fake_reason": by_reason,
            "skipped": skipped, "real_conflict_ids": cls.real[:ITEMS_MAX],
            "conflict_ids": [i["conflict_id"] for i in items],
            "items": items[:ITEMS_MAX], "items_truncated": len(items) > ITEMS_MAX}


# ── plan / apply / read ─────────────────────────────────────────────────────


def _lock(conn: Any, tenant_id: str) -> None:
    """One reconcile per tenant at a time (held until the caller's commit)."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (f"kb_conflict_reconcile:{tenant_id}",))


def _record(conn: Any, tenant_id: str, job: str, body: dict[str, Any]) -> int:
    outcome = "partial" if body.get("counts", {}).get("failed") else "ok"
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_job_run (tenant_id, job, finished_at, outcome, detail) "
                    "VALUES (%s, %s, NOW(), %s, %s::jsonb) RETURNING id",
                    (tenant_id, job, outcome, json.dumps(body, default=str,
                                                         ensure_ascii=False)))
        return int(cur.fetchone()["id"])


def plan(conn: Any, tenant_id: str, *, actor: str,
         trigger: str = TRIGGER_MANUAL) -> dict[str, Any]:
    """DRY-RUN: evaluate everything, roll it back, store + return the report. Caller commits."""
    _lock(conn, tenant_id)
    before = fn.rescan_conflicts(conn, tenant_id).as_dict()
    body: dict[str, Any] = {}
    try:
        with conn.transaction():
            body = _evaluate(conn, tenant_id, actor=actor, journal=False)
            body["rescan_after"] = fn.rescan_conflicts(conn, tenant_id).as_dict()
            raise _DryRun
    except _DryRun:
        pass
    body.update(mode="dry_run", actor=actor, trigger=trigger, rescan_before=before)
    plan_id = _record(conn, tenant_id, JOB_PLAN, body)
    return get_plan(conn, tenant_id, plan_id)


def _plan_row(conn: Any, tenant_id: str, plan_id: int | None) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute("SELECT id, started_at, finished_at, outcome, detail FROM kb_job_run "
                    "WHERE tenant_id = %s AND job = %s AND (%s::bigint IS NULL OR id = %s) "
                    "ORDER BY id DESC LIMIT 1",
                    (tenant_id, JOB_PLAN, plan_id, plan_id))
        row = cur.fetchone()
    return dict(row) if row else None


def _apply_row(conn: Any, tenant_id: str, plan_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute("SELECT id, started_at, outcome, detail FROM kb_job_run "
                    "WHERE tenant_id = %s AND job = %s AND detail->>'plan_id' = %s "
                    "ORDER BY id LIMIT 1", (tenant_id, JOB_APPLY, str(int(plan_id))))
        row = cur.fetchone()
    return dict(row) if row else None


def _applied_view(row: dict[str, Any]) -> dict[str, Any]:
    detail = row["detail"] or {}
    return {"apply_id": int(row["id"]), "applied_at": row["started_at"],
            "actor": detail.get("actor"), "outcome": row["outcome"],
            "counts": detail.get("counts", {})}


def _view(conn: Any, tenant_id: str, row: dict[str, Any]) -> dict[str, Any]:
    detail = dict(row["detail"] or {})
    latest = _plan_row(conn, tenant_id, None)
    applied = _apply_row(conn, tenant_id, int(row["id"]))
    current = rules_version()
    return {**detail, "plan_id": int(row["id"]), "created_at": row["started_at"],
            "outcome": row["outcome"], "current_rules_version": current,
            "stale": (detail.get("rules_version") != current
                      or (latest is not None and int(latest["id"]) != int(row["id"]))),
            "applied": _applied_view(applied) if applied else None}


def get_plan(conn: Any, tenant_id: str, plan_id: int) -> dict[str, Any]:
    row = _plan_row(conn, tenant_id, int(plan_id))
    if row is None:
        raise PlanNotFound(plan_id)
    return _view(conn, tenant_id, row)


def latest_plan(conn: Any, tenant_id: str) -> dict[str, Any] | None:
    row = _plan_row(conn, tenant_id, None)
    return _view(conn, tenant_id, row) if row else None


def apply(conn: Any, tenant_id: str, plan_id: int, *, actor: str) -> dict[str, Any]:
    """HITL apply of the LATEST plan (re-verified per conflict). Idempotent: a plan already
    applied returns that apply. Raises :class:`PlanNotFound` / :class:`PlanStale`. Caller
    commits."""
    _lock(conn, tenant_id)
    row = _plan_row(conn, tenant_id, int(plan_id))
    if row is None:
        raise PlanNotFound(plan_id)
    done = _apply_row(conn, tenant_id, int(plan_id))
    if done is not None:
        return {**dict(done["detail"] or {}), "apply_id": int(done["id"]),
                "already_applied": True}
    view = _view(conn, tenant_id, row)
    if view["stale"]:
        raise PlanStale(plan_id)
    before = fn.rescan_conflicts(conn, tenant_id).as_dict()
    with conn.transaction():
        body = _evaluate(conn, tenant_id, actor=actor, journal=True,
                         only_ids=view.get("conflict_ids") or [])
    body.update(mode="apply", actor=actor, plan_id=int(plan_id), rescan_before=before,
                rescan_after=fn.rescan_conflicts(conn, tenant_id).as_dict())
    apply_id = _record(conn, tenant_id, JOB_APPLY, body)
    logger.info("kb conflict reconcile applied tenant=%s plan=%s counts=%s", tenant_id,
                plan_id, body["counts"])
    return {**body, "apply_id": apply_id, "already_applied": False}


def scheduled_plan(conn: Any, tenant_id: str) -> dict[str, Any]:
    """Daily-job step: plan only when the rules changed since the latest plan."""
    latest = _plan_row(conn, tenant_id, None)
    version = rules_version()
    if latest is not None and (latest["detail"] or {}).get("rules_version") == version:
        return {"planned": False, "plan_id": int(latest["id"]), "rules_version": version}
    report = plan(conn, tenant_id, actor=SCHEDULE_ACTOR, trigger=TRIGGER_SCHEDULE)
    return {"planned": True, "plan_id": report["plan_id"], "rules_version": version,
            "counts": report["counts"]}


__all__ = [
    "ITEMS_MAX", "JOB_APPLY", "JOB_PLAN", "OUTCOME_CLOSED", "OUTCOME_FAILED",
    "OUTCOME_NOT_OPEN", "OUTCOME_NO_LONGER_FAKE", "OUTCOME_ROLLED_BACK", "TRIGGER_MANUAL",
    "TRIGGER_SCHEDULE", "Classification", "PlanNotFound", "PlanStale", "apply",
    "classify_open_conflicts", "get_plan", "keyed_conflict_count", "latest_plan",
    "names_fact", "plan", "restore_blocker", "rules_version", "scheduled_plan",
    "side_candidates",
]
