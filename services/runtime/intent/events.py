"""S7 — audit every decision, and learn only from CONFIRMED turns (SDD ch.3.3/3.6).

Two writes live here:

``write_intent_event`` records what the gateway decided — the top-k it saw after
RBAC, the decision-tier readout, the plan hash. It is the audit trail, the input
of the eval's confusion matrix, and the row a later confirmation updates. It is
written on EVERY path, including blocked and clarified turns: a gate with no
record of what it refused is not auditable.

``confirm`` closes the loop. When the user says "yes, that is what I meant", the
turn becomes a new example — but **always owner-scoped** (``owner_sub`` = the
confirming subject). B-P1-30: a single confirmation is a weak signal, and
writing it tenant-wide poisoned the shared label. Promotion to tenant-wide is a
periodic job that needs N distinct confirmations and a golden re-run before it
writes ``owner_sub = NULL``; that job is NOT in this slice (handoff IR-10).

The text stored is the REDACTED text. The gateway redacts before anything is
persisted or sent to a model, so the audit trail cannot become a PII store.
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Sequence

from .schema_ddl import TABLE_EVENT, TABLE_EXAMPLE
from services.runtime.knowledge.kb_acl_predicates import row_active

#: ``origin`` of an example learned from a confirmed turn.
ORIGIN_CONFIRMED = "confirmed"

_INSERT_EVENT = f"""
    INSERT INTO {TABLE_EVENT}
        (tenant_id, principal_sub, surface, turn_id, text_redacted, t0_top, t1,
         decision, kind, target, plan_hash)
    VALUES (%(tenant)s, %(sub)s, %(surface)s, %(turn)s, %(text)s, %(t0)s,
            %(t1)s, %(decision)s, %(kind)s, %(target)s, %(plan_hash)s)
    RETURNING id
"""

_UPDATE_CONFIRM = f"""
    UPDATE {TABLE_EVENT}
       SET confirmed = %(ok)s, confirmed_label = %(label)s
     WHERE tenant_id = %(tenant)s AND turn_id = %(turn)s
     RETURNING id, target, text_redacted
"""

#: Owner-scoped upsert. ``ON CONFLICT`` on the unique index keeps a repeated
#: confirmation idempotent instead of growing duplicate rows.
_UPSERT_EXAMPLE = f"""
    INSERT INTO {TABLE_EXAMPLE}
        (tenant_id, label, text, origin, owner_sub, source_ref, confirmed_by,
         embedding)
    VALUES (%(tenant)s, %(label)s, %(text)s, %(origin)s, %(owner)s,
            %(source_ref)s, %(confirmed_by)s, %(embedding)s::vector)
    ON CONFLICT (tenant_id, COALESCE(owner_sub, ''), label, text)
    DO UPDATE SET origin = EXCLUDED.origin,
                  confirmed_by = EXCLUDED.confirmed_by,
                  embedding = EXCLUDED.embedding
    RETURNING id
"""


def _vector_literal(vector: Sequence[float] | None) -> str | None:
    if vector is None:
        return None
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def write_intent_event(
    conn: Any, *, tenant_id: str, principal_sub: str, surface: str, turn_id: str,
    text_redacted: str, decision: str, t0_top: Sequence[Mapping[str, Any]] = (),
    t1: Mapping[str, Any] | None = None, kind: str | None = None,
    target: str | None = None, plan_hash: str | None = None,
) -> int:
    """Append the audit row; returns its id."""
    with conn.cursor() as cur:
        cur.execute(_INSERT_EVENT, {
            "tenant": tenant_id, "sub": principal_sub, "surface": surface,
            "turn": turn_id, "text": text_redacted,
            "t0": json.dumps(list(t0_top), ensure_ascii=False, default=str),
            "t1": json.dumps(dict(t1), ensure_ascii=False, default=str)
            if t1 else None,
            "decision": decision, "kind": kind, "target": target,
            "plan_hash": plan_hash,
        })
        row = cur.fetchone()
    conn.commit()
    return int(row["id"])


def upsert_example(
    conn: Any, *, tenant_id: str, label: str, text: str,
    embedding: Sequence[float] | None, origin: str = "seed",
    owner_sub: str | None = None, source_ref: str | None = None,
    confirmed_by: str | None = None,
) -> int:
    """Insert (or refresh) one kNN example. Used by seeding and by :func:`confirm`."""
    with conn.cursor() as cur:
        cur.execute(_UPSERT_EXAMPLE, {
            "tenant": tenant_id, "label": label, "text": text, "origin": origin,
            "owner": owner_sub, "source_ref": source_ref,
            "confirmed_by": confirmed_by,
            "embedding": _vector_literal(embedding),
        })
        row = cur.fetchone()
    conn.commit()
    return int(row["id"])


#: v2 KB-router intents → gateway labels. ``action:*`` is NOT imported: an effect
#: must come from a real workflow/tool label, never from a v2 closed-set row.
KB_INTENT_LABELS: dict[str, str] = {
    "policy_question": "kb:default", "faq": "kb:default",
    "smalltalk": "smalltalk", "out_of_scope": "out_of_scope",
}

_IMPORT_KB = f"""
    INSERT INTO {TABLE_EXAMPLE}
        (tenant_id, label, text, origin, owner_sub, source_ref, embedding)
    SELECT k.tenant_id, m.label, k.text, 'generated', NULL, %(ref)s, k.embedding
    FROM kb_intent_example k
    JOIN unnest(%(intents)s::text[], %(labels)s::text[]) AS m(intent, label)
      ON m.intent = k.intent
    WHERE k.tenant_id = %(tenant)s AND k.embedding IS NOT NULL AND {row_active("k")}
    ORDER BY k.id DESC
    LIMIT %(cap)s
    ON CONFLICT (tenant_id, COALESCE(owner_sub, ''), label, text) DO NOTHING
"""


def import_kb_examples(conn: Any, *, tenant_id: str, cap: int,
                       source_ref: str = "kb_intent_example") -> int:
    """Copy the KB router's grounded corpus into the gateway's, tenant-wide.

    ``kb_intent_example`` already holds the tenant's REAL policy questions
    (published FAQ questions + paraphrases, ``intent_seed.sync_from_published_faq``)
    embedded with the SAME model and ``query`` prefix, so the vectors are copied as
    they are — no second embedding pass. Without these rows ``kb:*`` has nothing to
    score in the gateway's kNN and every same-domain question looks like a workflow
    (spec tax-reconciliation-onboarding R-2, measured in the stage-1a handoff).
    Idempotent (``ON CONFLICT DO NOTHING``); returns rows added. Commits.
    """
    with conn.cursor() as cur:
        cur.execute(_IMPORT_KB, {
            "tenant": tenant_id, "ref": source_ref, "cap": max(1, int(cap)),
            "intents": list(KB_INTENT_LABELS), "labels": list(KB_INTENT_LABELS.values()),
        })
        added = cur.rowcount or 0
    conn.commit()
    return int(added)


def confirm(
    conn: Any, *, tenant_id: str, turn_id: str, confirmed_by: str,
    chosen_label: str | None = None, learn: bool = True,
    embed: Any = None,
) -> dict[str, Any]:
    """Record the user's verdict on a routed turn, and maybe learn from it.

    ``chosen_label is None`` ⇒ "the route was right" (``confirmed = TRUE`` on the
    routed target). A DIFFERENT label ⇒ the route was wrong: the event records
    ``confirmed = FALSE`` with the label the user picked, and the new example is
    written for THAT label — a correction is the most valuable example there is.

    ``learn=False`` (Settings ``intent.learn_from_confirmed``) records the
    verdict and writes nothing to the corpus.
    """
    with conn.cursor() as cur:
        cur.execute(_UPDATE_CONFIRM, {
            "ok": chosen_label is None, "label": chosen_label,
            "tenant": tenant_id, "turn": turn_id,
        })
        rows = list(cur.fetchall())
    conn.commit()
    if not rows:
        return {"updated": 0, "learned": None}
    routed_target = rows[0]["target"]
    text = rows[0]["text_redacted"]
    if chosen_label is not None and chosen_label != routed_target:
        from .metrics import INTENT_WRONG_ROUTE, count

        count(INTENT_WRONG_ROUTE, signal="chip_other")
    label = chosen_label or routed_target
    learned = None
    if learn and label and text:
        vector = embed(text) if embed is not None else None
        if vector is not None:
            learned = upsert_example(
                conn, tenant_id=tenant_id, label=str(label), text=str(text),
                embedding=vector, origin=ORIGIN_CONFIRMED,
                owner_sub=confirmed_by, source_ref=f"turn:{turn_id}",
                confirmed_by=confirmed_by)
    return {"updated": len(rows), "learned": learned, "label": label}


def count_examples(conn: Any, *, tenant_id: str) -> int:
    """Corpus size for a tenant (used by the eval runner's preflight)."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT count(*) AS n FROM {TABLE_EXAMPLE} WHERE tenant_id = %s",
            (tenant_id,))
        return int(cur.fetchone()["n"])


__all__ = [
    "KB_INTENT_LABELS", "ORIGIN_CONFIRMED", "confirm", "count_examples",
    "import_kb_examples", "upsert_example", "write_intent_event",
]
