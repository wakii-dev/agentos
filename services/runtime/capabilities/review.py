"""Reviewer actions on the Portal review screen (spec R-3, T-4b screen, T-19b EN review).

Harness components: **Governance** (a human decides; every decision is an
``audit_events`` row) + **Context** (what is decided feeds the router's corpus only
through the canonical writers).

Two actions, both reusing the existing canonical paths — no second writer:

* **Revise a card** (``revise_card``): the reviewer edits the vi/en text of a card
  (name, purpose, keys, examples, not_this). The edited body becomes the label's NEXT
  draft through ``cards.upsert_draft`` (same hash rule, same supersede rule, same
  ``capability_card.generated`` audit) — approval stays a separate, explicit step.
  Slots, filters and source are NOT editable: they come from the running version, and
  editing them would let a card describe something that does not run. Writing EN text
  stamps ``en.reviewed_by`` (T-19b: "100% approved cards have a reviewed en").
* **Curate a confirmed turn** (``curation_queue`` / ``approve_suggestion`` /
  ``reject_suggestion``): ``events.confirm`` (a user picking a chip) only ever writes
  an OWNER-scoped example; R-3 says it *suggests* a tenant-wide example, never writes
  one. The queue is the confirmed ``intent_event`` rows whose (label, text) is neither
  already curated nor rejected. Approving writes ``origin='curated'`` tenant-wide via
  ``events.upsert_example``; rejecting records ``intent_example.curate_rejected`` in the
  audit trail, which is also what keeps the turn out of the queue.
"""
from __future__ import annotations

import copy
import json
import logging
from typing import Any, Callable, Mapping, Sequence

from prometheus_client import Counter

from ..intent.schema_ddl import TABLE_EVENT, TABLE_EXAMPLE
from . import cards, registry

logger = logging.getLogger("agentos.runtime.capabilities.review")

ORIGIN_CURATED = "curated"
EVENT_CURATED = "intent_example.curated"
EVENT_CURATE_REJECTED = "intent_example.curate_rejected"
EVENT_REVISED = "capability_card.revised"
#: Text fields a reviewer may edit, per language (the rest of the body is derived).
EDITABLE_TEXT = ("name", "purpose")
EDITABLE_LISTS = ("keys", "examples")

CURATION_EVENTS = Counter("agentos_intent_curation_total",
                          "Reviewer decisions on suggested intent examples", ["decision"])


class ReviewError(Exception):
    """A refused reviewer action. ``code`` is stable (the route maps it to HTTP)."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


def _audit(conn: Any, *, tenant_id: str, actor: str, event: str, payload: dict) -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO audit_events (actor, event_type, payload_json, created_at, "
                    "tenant_id) VALUES (%s, %s, %s::jsonb, NOW(), %s)",
                    (actor, event, json.dumps(payload, ensure_ascii=False), tenant_id))


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())


def _merge_lang(old: Mapping[str, Any], new: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(old)
    for field in EDITABLE_TEXT:
        if field in new:
            out[field] = _clean(new[field])
    for field in EDITABLE_LISTS:
        if field in new:
            out[field] = list(dict.fromkeys(t for t in (_clean(x) for x in new[field]) if t))
    if "not_this" in new:
        out["not_this"] = [{"hint": _clean(n.get("hint")), "see": (_clean(n.get("see")) or None)}
                           for n in new["not_this"] if _clean(n.get("hint"))]
    return out


def revise_card(conn: Any, *, tenant_id: str, card_id: str, actor: str,
                vi: Mapping[str, Any] | None = None,
                en: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Store the reviewer's edit of ``card_id`` as the label's next draft. Commits."""
    card = cards.get_card(conn, tenant_id=tenant_id, card_id=card_id)
    if card["status"] == "retired":
        raise ReviewError("card_retired", f"card {card_id} is retired — edit the live card")
    body = copy.deepcopy(dict(card["body"]))
    if vi is not None:
        body["vi"] = _merge_lang(body.get("vi") or {}, vi)
    if en is not None:
        merged = _merge_lang(body.get("en") or {}, en)
        if merged.get("name"):
            # T-19b: a human wrote or checked the EN half. Keep who translated it when
            # a translator (factory step / platform) already did; else the reviewer did.
            merged["translated_by"] = merged.get("translated_by") or actor
            merged["reviewed_by"] = actor
        body["en"] = merged
    if not _clean((body.get("vi") or {}).get("name")):
        raise ReviewError("card_name_required", "the Vietnamese name of a card is required")
    result = cards.upsert_draft(conn, tenant_id=tenant_id, body=body, actor=actor)
    if result["created"]:
        _audit(conn, tenant_id=tenant_id, actor=actor, event=EVENT_REVISED,
               payload={"card_id": result["card_id"], "from_card": card_id,
                        "label": card["label"]})
        conn.commit()
    return {**result, "from_card": card_id}


_QUEUE_SQL = f"""
    SELECT e.id, e.turn_id, e.text_redacted AS text, e.target AS routed_target,
           COALESCE(e.confirmed_label, e.target) AS label, e.confirmed, e.created_at
      FROM {TABLE_EVENT} e
     WHERE e.tenant_id = %(tenant)s AND e.confirmed IS NOT NULL
       AND COALESCE(e.confirmed_label, e.target) IS NOT NULL
       AND btrim(e.text_redacted) <> ''
       AND (%(after)s::bigint IS NULL OR e.id < %(after)s::bigint)
       AND (%(id)s::bigint IS NULL OR e.id = %(id)s::bigint)
       AND NOT EXISTS (
           SELECT 1 FROM {TABLE_EXAMPLE} x
            WHERE x.tenant_id = e.tenant_id AND x.owner_sub IS NULL
              AND x.origin = '{ORIGIN_CURATED}'
              AND x.label = COALESCE(e.confirmed_label, e.target) AND x.text = e.text_redacted)
       AND NOT EXISTS (
           SELECT 1 FROM audit_events a
            WHERE a.tenant_id = e.tenant_id AND a.event_type = '{EVENT_CURATE_REJECTED}'
              AND a.payload_json->>'label' = COALESCE(e.confirmed_label, e.target)
              AND a.payload_json->>'text' = e.text_redacted)
     ORDER BY e.id DESC
     LIMIT %(limit)s
"""


def _suggestion(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"event_id": int(row["id"]), "turn_id": row["turn_id"], "text": row["text"],
            "label": row["label"], "routed_target": row["routed_target"],
            "verdict": "confirmed" if row["confirmed"] else "corrected",
            "created_at": row["created_at"]}


def curation_queue(conn: Any, *, tenant_id: str, before_id: int | None = None,
                   limit: int = 50) -> list[dict[str, Any]]:
    """Confirmed turns not yet curated or rejected, newest first (keyset on id)."""
    with conn.cursor() as cur:
        cur.execute(_QUEUE_SQL, {"tenant": tenant_id, "after": before_id, "id": None,
                                 "limit": int(limit)})
        return [_suggestion(r) for r in cur.fetchall()]


def _pending(conn: Any, tenant_id: str, event_id: int) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute(_QUEUE_SQL, {"tenant": tenant_id, "after": None, "id": int(event_id),
                                 "limit": 1})
        row = cur.fetchone()
    if row is None:
        raise ReviewError("suggestion_not_found",
                          f"suggestion {event_id} is not pending (decided, or not yours)")
    return _suggestion(row)


def _label_live(conn: Any, tenant_id: str, label: str) -> bool:
    """A workflow label must still be published; other labels come from the router."""
    if not label.startswith("workflow:"):
        return True
    wid = label.split(":", 1)[1]
    return bool(registry.published_workflows(conn, tenant_id=tenant_id, workflow_ids=[wid]))


def approve_suggestion(conn: Any, *, tenant_id: str, event_id: int, actor: str,
                       embed: Callable[[str], Sequence[float]] | None = None,
                       ) -> dict[str, Any]:
    """Write the suggestion as a tenant-wide ``origin='curated'`` example. Commits."""
    from ..intent import events, router

    item = _pending(conn, tenant_id, event_id)
    if not _label_live(conn, tenant_id, item["label"]):
        raise ReviewError("label_not_published",
                          f"{item['label']} is no longer published — reject instead")
    vector = list((embed or router.embed)(item["text"]))
    example_id = events.upsert_example(
        conn, tenant_id=tenant_id, label=item["label"], text=item["text"],
        embedding=vector, origin=ORIGIN_CURATED, owner_sub=None,
        source_ref=f"event:{event_id}", confirmed_by=actor)
    _audit(conn, tenant_id=tenant_id, actor=actor, event=EVENT_CURATED,
           payload={"event_id": event_id, "example_id": example_id,
                    "label": item["label"], "text": item["text"]})
    conn.commit()
    CURATION_EVENTS.labels(decision="approved").inc()
    return {"event_id": event_id, "status": "curated", "example_id": example_id,
            "label": item["label"]}


def reject_suggestion(conn: Any, *, tenant_id: str, event_id: int, actor: str,
                      reason: str) -> dict[str, Any]:
    """Keep the suggestion out of the corpus (and out of the queue). Commits."""
    item = _pending(conn, tenant_id, event_id)
    _audit(conn, tenant_id=tenant_id, actor=actor, event=EVENT_CURATE_REJECTED,
           payload={"event_id": event_id, "label": item["label"], "text": item["text"],
                    "reason": reason[:200]})
    conn.commit()
    CURATION_EVENTS.labels(decision="rejected").inc()
    return {"event_id": event_id, "status": "rejected"}


__all__ = [
    "ORIGIN_CURATED", "ReviewError", "approve_suggestion", "curation_queue",
    "reject_suggestion", "revise_card",
]
