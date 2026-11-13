"""Deterministic ``kb_fact`` normalization + conflict re-scan (spec kb-entity-layer
R-3/R-4, T-3/T-4). NO LLM anywhere — an LLM naming/mapping attributes is the defect
this closes (spec Context); mapping is a folded dictionary lookup against the tracked
registry, junk detection is fixed regex/length rules.

Three deterministic classes for a free-text ``kb_fact.attribute``
(:func:`classify_attribute`):

* **mapped**   — folds to a registry key via ``attribute_registry.map_attribute``
                 (synonym table). ``--apply`` sets ``kb_fact.attribute_key`` (the raw
                 ``attribute`` is KEPT for lineage).
* **junk**     — a spreadsheet column position (``cot_7`` / ``gia_tri_cot_12`` /
                 ``…_cot_14``), a sentence-as-name (≥ 7 underscore tokens), or a very
                 long key (≥ 48 chars). ``--apply`` sets ``status='rejected'`` with a
                 reason — HISTORY KEPT (B 2026-10-11: "attribute rác giữ lịch sử").
* **unmapped** — not in the vocab and not obviously junk. LEFT untouched: it is simply
                 not served (``fact_store.served_facts`` requires ``attribute_key``),
                 the fail-safe for the long tail (820 distinct published attributes).
                 Grows into the registry by curated edits, never by a guess.

:func:`rescan_conflicts` re-runs value-conflict detection under the NEW key —
``(subject_entity_id or source document, attribute_key, scope)`` — in DRY-RUN and
classifies the current ``kb_conflict`` backlog as **fake** (vanishes: a junk/unmapped
attribute, two facts of UNRELATED documents, or values equal once normalised) vs **real**.
"Unrelated" and "equal" are :mod:`fact_conflict_rules` — the SAME predicate the live
publish gate uses (spec kb-role-clarify-conflict-precision R-5), so the re-scan reports
exactly what the gate would file today. It writes NOTHING (B: "do NOT auto-resolve
kb_conflict rows").

The ``python -m services.runtime.knowledge.fact_normalize`` CLI exposes
``--dry-run`` (report only) and ``--apply`` (write attribute_key + reject junk).
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from dataclasses import dataclass, field
from typing import Any

from services.runtime.knowledge import fact_conflict_rules as fcr
from services.runtime.knowledge.attribute_registry import map_attribute

logger = logging.getLogger(__name__)

CLASS_MAPPED = "mapped"
CLASS_JUNK = "junk"
CLASS_UNMAPPED = "unmapped"

#: Spreadsheet column-position names: ``cot_7`` / ``gia_tri_cot_12`` /
#: ``so_phong_ngu_cot_14`` / ``ty_le_thanh_cong_cot_3`` — the position in a sheet
#: leaked in as the attribute name (spec Context).
_COLUMN_POS = re.compile(r"(?:^|_)cot_?\d")
#: ≥ this many underscore tokens ⇒ a whole phrase/sentence used as a name.
_JUNK_MAX_TOKENS = 7
#: ≥ this many characters ⇒ a very long key.
_JUNK_MAX_LEN = 48

JUNK_REASON_COLUMN = "column_position"
JUNK_REASON_SENTENCE = "sentence_as_name"
JUNK_REASON_LONG = "very_long"


def _junk_reason(attribute: str) -> str | None:
    """Which junk rule (if any) a non-mapped attribute trips — mapping takes
    precedence over all of these, so a meaningful long name added to the synonym
    table is never rejected."""
    attr = (attribute or "").strip()
    if _COLUMN_POS.search(attr):
        return JUNK_REASON_COLUMN
    if len(attr) >= _JUNK_MAX_LEN:
        return JUNK_REASON_LONG
    if attr.count("_") + 1 >= _JUNK_MAX_TOKENS:
        return JUNK_REASON_SENTENCE
    return None


def classify_attribute(attribute: str) -> tuple[str, str | None, str | None]:
    """Return ``(class, attribute_key, junk_reason)`` for one free-text attribute.

    Synonym mapping is checked FIRST (precedence), so a curated attribute that also
    looks long/sentence-like still maps. Pure function — unit-testable without a DB.
    """
    key = map_attribute(attribute)
    if key:
        return (CLASS_MAPPED, key, None)
    reason = _junk_reason(attribute)
    if reason:
        return (CLASS_JUNK, None, reason)
    return (CLASS_UNMAPPED, None, None)


# ── T-3: backfill ────────────────────────────────────────────────────────────


@dataclass
class NormalizeReport:
    tenant: str
    applied: bool
    scanned: int = 0
    mapped: int = 0
    junk: int = 0
    unmapped: int = 0
    by_key: dict[str, int] = field(default_factory=dict)
    by_junk_reason: dict[str, int] = field(default_factory=dict)
    sample_unmapped: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "tenant": self.tenant, "applied": self.applied, "scanned": self.scanned,
            "mapped": self.mapped, "junk": self.junk, "unmapped": self.unmapped,
            "distinct_keys": len(self.by_key), "by_junk_reason": dict(self.by_junk_reason),
            "sample_unmapped": self.sample_unmapped[:20],
        }


def normalize_facts(conn: Any, tenant_id: str, *, apply: bool = False,
                    statuses: tuple[str, ...] = ("published", "candidate")) -> NormalizeReport:
    """Classify every live fact's attribute; in ``apply`` mode set ``attribute_key``
    for mapped facts and ``status='rejected'`` for junk (history kept). Returns a
    report either way. Caller commits (``apply`` only writes inside the given conn)."""
    report = NormalizeReport(tenant=tenant_id, applied=apply)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, attribute, status FROM kb_fact "
            "WHERE tenant_id = %s AND status = ANY(%s::text[]) ORDER BY id",
            (tenant_id, list(statuses)))
        rows = [dict(r) for r in cur.fetchall()]
    for row in rows:
        report.scanned += 1
        cls, key, junk_reason = classify_attribute(row["attribute"])
        if cls == CLASS_MAPPED:
            report.mapped += 1
            report.by_key[key] = report.by_key.get(key, 0) + 1  # type: ignore[arg-type]
            if apply:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE kb_fact SET attribute_key = %s, updated_at = NOW() "
                        "WHERE id = %s AND tenant_id = %s",
                        (key, int(row["id"]), tenant_id))
        elif cls == CLASS_JUNK:
            report.junk += 1
            report.by_junk_reason[junk_reason] = report.by_junk_reason.get(junk_reason, 0) + 1  # type: ignore[arg-type]
            if apply:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE kb_fact SET status = 'rejected', "
                        "    reject_reason = %s, updated_at = NOW() "
                        "WHERE id = %s AND tenant_id = %s AND status <> 'rejected'",
                        (f"attribute_rejected:{junk_reason}", int(row["id"]), tenant_id))
        else:
            report.unmapped += 1
            if len(report.sample_unmapped) < 50:
                report.sample_unmapped.append(str(row["attribute"]))
    return report


# ── T-4: conflict re-scan (dry-run only) ─────────────────────────────────────

FAKE_REASON_JUNK = "junk_attribute"
FAKE_REASON_UNMAPPED = "unmapped_attribute"
#: The two sides' documents are not comparable (``fact_conflict_rules.comparable``) or a
#: side could not be resolved to a document.
FAKE_REASON_DIFF_SUBJECT = "different_subject"
#: Comparable documents, but every value is equal after ``normalise_value``.
FAKE_REASON_SAME_VALUE = "same_value_normalised"


@dataclass
class ConflictScanReport:
    tenant: str
    before_open: int = 0
    before_fact: int = 0
    before_faq: int = 0
    fake: int = 0
    real: int = 0
    after_detected: int = 0
    by_fake_reason: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "tenant": self.tenant, "before_open": self.before_open,
            "before_fact": self.before_fact, "before_faq": self.before_faq,
            "fake": self.fake, "real": self.real, "after_detected": self.after_detected,
            "by_fake_reason": dict(self.by_fake_reason),
        }


def _fact_document_map(conn: Any, tenant_id: str) -> dict[int, int]:
    """``{fact_id: source document_id}`` via ``section_id`` → ``kb_section.document_id``."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT f.id, s.document_id FROM kb_fact f "
            "JOIN kb_section s ON s.id = f.section_id WHERE f.tenant_id = %s",
            (tenant_id,))
        return {int(r["id"]): int(r["document_id"]) for r in cur.fetchall()
                if r["document_id"] is not None}


def _subject_document(subject: str, fact_docs: dict[int, int]) -> int | None:
    """Resolve a ``kb_conflict`` subject token (``document:<id>`` / ``fact:<id>``) to a
    source document id (the stand-in for ``subject_entity_id`` until entities land)."""
    kind, _, raw = str(subject or "").partition(":")
    try:
        ident = int(raw)
    except ValueError:
        return None
    if kind == "document":
        return ident
    if kind == "fact":
        return fact_docs.get(ident)
    return None


def _detect_real_conflicts(conn: Any, tenant_id: str) -> int:
    """Fresh detection under the NEW key: among PUBLISHED facts whose attribute maps
    to a registry key, count ``(attribute_key, scope)`` groups holding at least one pair
    that :func:`fact_conflict_rules.is_value_conflict` calls a conflict (comparable
    documents, values different once normalised)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT f.id, f.attribute, f.value, s.document_id, "
            "  (SELECT array_agg(ap.scope_id) FROM kb_applicability ap "
            "     WHERE ap.status = 'active' AND ap.subject_kind = 'fact' AND ap.subject_id = f.id) AS scope_ids "
            "FROM kb_fact f JOIN kb_section s ON s.id = f.section_id "
            "WHERE f.tenant_id = %s AND f.status = 'published'",
            (tenant_id,))
        rows = [dict(r) for r in cur.fetchall()]
    lineage = fcr.load_lineage(conn, tenant_id, (r["document_id"] for r in rows))
    groups: dict[tuple[str, int], list[tuple[Any, fcr.DocLineage | None]]] = {}
    for row in rows:
        cls, key, _ = classify_attribute(row["attribute"])
        if cls != CLASS_MAPPED or row["document_id"] is None:
            continue
        member = (row.get("value"), lineage.get(int(row["document_id"])))
        for scope_id in (row.get("scope_ids") or [None]):
            gk = (key, int(scope_id) if scope_id is not None else -1)  # type: ignore[arg-type]
            groups.setdefault(gk, []).append(member)
    return sum(1 for members in groups.values() if _has_conflict(members))


def _has_conflict(members: list[tuple[Any, fcr.DocLineage | None]]) -> bool:
    return any(fcr.is_value_conflict(va, vb, new_doc=da, rival_doc=db)
               for i, (va, da) in enumerate(members) for vb, db in members[i + 1:])


def _side_values(conn: Any, tenant_id: str, subject: str, raw_attr: str) -> list[Any]:
    """Values a ``kb_conflict`` side stands for: the fact itself (``fact:<id>``), or the
    document's facts under the same raw attribute (``document:<id>`` — the gate files the
    NEW side as its document, its fact row is kept as ``rejected``). Empty ⇒ unknown."""
    kind, _, raw = str(subject or "").partition(":")
    if kind not in ("fact", "document") or not raw.isdigit():
        return []
    with conn.cursor() as cur:
        if kind == "fact":
            cur.execute("SELECT f.value FROM kb_fact f WHERE f.tenant_id = %s AND f.id = %s",
                        (tenant_id, int(raw)))
        else:
            cur.execute(
                "SELECT f.value FROM kb_fact f JOIN kb_section s ON s.id = f.section_id "
                "WHERE f.tenant_id = %s AND f.attribute = %s AND s.document_id = %s",
                (tenant_id, raw_attr, int(raw)))
        return [r["value"] for r in cur.fetchall()]


def _fake_reason(conn: Any, tenant_id: str, row: dict[str, Any], raw_attr: str,
                 fact_docs: dict[int, int], lineage: dict[int, fcr.DocLineage]) -> str | None:
    """Why a mapped-attribute fact conflict is fake under ``fact_conflict_rules`` — or
    ``None`` when it is real. A side that resolves to no document stays fake (as before)."""
    doc_a = _subject_document(row["subject_a"], fact_docs)
    doc_b = _subject_document(row["subject_b"], fact_docs)
    if doc_a is None or doc_b is None:
        return FAKE_REASON_DIFF_SUBJECT
    lin_a = lineage.get(doc_a) or fcr.DocLineage(document_id=doc_a)
    lin_b = lineage.get(doc_b) or fcr.DocLineage(document_id=doc_b)
    if not fcr.comparable(lin_a, lin_b):
        return FAKE_REASON_DIFF_SUBJECT
    vals_a = _side_values(conn, tenant_id, row["subject_a"], raw_attr)
    vals_b = _side_values(conn, tenant_id, row["subject_b"], raw_attr)
    if vals_a and vals_b and not any(
            fcr.is_value_conflict(va, vb, new_doc=lin_a, rival_doc=lin_b)
            for va in vals_a for vb in vals_b):
        return FAKE_REASON_SAME_VALUE
    return None


def rescan_conflicts(conn: Any, tenant_id: str) -> ConflictScanReport:
    """DRY-RUN re-classification of the open ``kb_conflict`` backlog under the entity
    key. Writes NOTHING. Classifies each open fact-value conflict as fake vs real."""
    report = ConflictScanReport(tenant=tenant_id)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT attribute, subject_a, subject_b FROM kb_conflict "
            "WHERE tenant_id = %s AND status = 'open'", (tenant_id,))
        conflicts = [dict(r) for r in cur.fetchall()]
    report.before_open = len(conflicts)
    fact_docs = _fact_document_map(conn, tenant_id)
    lineage = fcr.load_lineage(conn, tenant_id, fact_docs.values())
    for row in conflicts:
        attribute = str(row["attribute"] or "")
        if not attribute.startswith("fact:"):
            report.before_faq += 1
            continue  # faq:/other conflicts are question-level — out of entity re-key scope
        report.before_fact += 1
        raw_attr = attribute[len("fact:"):]
        cls, _key, _reason = classify_attribute(raw_attr)
        if cls == CLASS_JUNK:
            report.fake += 1
            report.by_fake_reason[FAKE_REASON_JUNK] = report.by_fake_reason.get(FAKE_REASON_JUNK, 0) + 1
            continue
        if cls == CLASS_UNMAPPED:
            report.fake += 1
            report.by_fake_reason[FAKE_REASON_UNMAPPED] = report.by_fake_reason.get(FAKE_REASON_UNMAPPED, 0) + 1
            continue
        reason = _fake_reason(conn, tenant_id, row, raw_attr, fact_docs, lineage)
        if reason is None:
            report.real += 1
        else:
            report.fake += 1
            report.by_fake_reason[reason] = report.by_fake_reason.get(reason, 0) + 1
    report.after_detected = _detect_real_conflicts(conn, tenant_id)
    return report


# ── CLI ──────────────────────────────────────────────────────────────────────


def _tenants(conn: Any) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT tenant_id FROM kb_fact ORDER BY 1")
        return [str(r["tenant_id"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()]


def _resolve_dsn(cli_dsn: str | None) -> str:
    if cli_dsn:
        return cli_dsn
    # Route through the ONE config accessor (no scattered env reads, code-health §6.3).
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn:
        raise SystemExit("fact_normalize: no DSN (pass --dsn or set AGENTOS_DB_URL)")
    return dsn


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fact_normalize", description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="report only, write nothing (default)")
    mode.add_argument("--apply", action="store_true",
                      help="set attribute_key for mapped facts + reject junk (history kept)")
    parser.add_argument("--tenant", help="limit to one tenant (default: every tenant in kb_fact)")
    parser.add_argument("--conflicts", action="store_true",
                        help="also run the T-4 conflict re-scan (always dry-run)")
    parser.add_argument("--dsn", help="Postgres DSN (default: AGENTOS_DB_URL / AGENTOPS_TEST_PG_URL)")
    args = parser.parse_args(argv)
    apply = bool(args.apply)

    import json

    import psycopg
    from psycopg.rows import dict_row

    out: dict[str, Any] = {"mode": "apply" if apply else "dry-run", "normalize": [], "conflicts": []}
    with psycopg.connect(_resolve_dsn(args.dsn), row_factory=dict_row) as conn:
        tenants = [args.tenant] if args.tenant else _tenants(conn)
        for tenant in tenants:
            out["normalize"].append(normalize_facts(conn, tenant, apply=apply).as_dict())
            if args.conflicts:
                out["conflicts"].append(rescan_conflicts(conn, tenant).as_dict())
        if apply:
            conn.commit()
        else:
            conn.rollback()
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


__all__ = [
    "CLASS_JUNK", "CLASS_MAPPED", "CLASS_UNMAPPED",
    "FAKE_REASON_DIFF_SUBJECT", "FAKE_REASON_JUNK", "FAKE_REASON_SAME_VALUE",
    "FAKE_REASON_UNMAPPED",
    "JUNK_REASON_COLUMN", "JUNK_REASON_LONG", "JUNK_REASON_SENTENCE",
    "ConflictScanReport", "NormalizeReport", "classify_attribute",
    "main", "normalize_facts", "rescan_conflicts",
]


if __name__ == "__main__":
    raise SystemExit(main())
