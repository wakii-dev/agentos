"""Capability cards — generate, review, index (spec R-1, R-3, T-4b).

Harness components: **Context** (the reviewed text the router reads) + **Governance**
(no card reaches the router before a human approves it; every state change is an
``audit_events`` row).

Lifecycle of one label's cards::

    generate ──► draft v(n) ──approve──► approved v(n)  (v(n-1) approved → retired)
                   │                         │
                   └── a newer draft ──► retired (superseded)      └─retire─► retired

* **Generation is deterministic** and reads only stored data: the workflow row, its
  running version, the pack's authored examples already in ``intent_example``
  (``origin='seed'``, ``source_ref='pack:…'``) and, when the caller has it, the pack
  workflow dict (``negative_examples`` → ``not_this``). No model is called; the EN
  half stays empty (``translated_by: null``) until the factory's translation step
  (T-19b). Re-generating an unchanged card is a no-op (same ``card_hash``).
* **Approval** is refused when the running version moved since generation
  (``version_hash`` ≠ running hash, R-1) — a stale description must be regenerated.
* **Index**: an approved card's ``examples`` + ``name`` + ``purpose`` (both languages,
  non-empty) are written through ``intent.events.upsert_example`` with
  ``origin='card'``, ``source_ref='card:<id>'``; retire/supersede deletes them. The
  index step runs after the status commit and degrades to resolvable: a failure is a
  metric + ``indexed: false`` in the result, and re-approving re-syncs the index.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Callable, Iterable, Mapping, Sequence

from prometheus_client import Counter

from ..intent.schema_ddl import TABLE_EXAMPLE
from . import registry
from .card_render import card_hash
from .cards_ddl import TABLE_CARDS
from .system_cards import system_card_bodies

logger = logging.getLogger("agentos.runtime.capabilities.cards")

ORIGIN_CARD = "card"
MAX_EXAMPLES = 3
MAX_NOT_THIS = 2
_FAMILY = {"workflow": "task", "skill": "task"}

CARD_EVENTS = Counter("agentos_capability_card_events_total",
                      "Capability card lifecycle events", ["event"])
CARD_INDEX_ERRORS = Counter("agentos_capability_card_index_errors_total",
                            "Approved cards whose intent index could not be written")


class CardError(Exception):
    """A refused card operation. ``code`` is stable (the route maps it to HTTP)."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


def card_row_id(tenant_id: str, label: str, version: int) -> str:
    digest = hashlib.sha256(f"{tenant_id}\x1f{label}".encode()).hexdigest()[:20]
    return f"cc_{digest}_v{version}"


def _empty_lang() -> dict[str, Any]:
    return {"name": "", "purpose": "", "keys": [], "examples": [], "not_this": []}


def _pack_examples(conn: Any, tenant_id: str, label: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(f"SELECT text FROM {TABLE_EXAMPLE} WHERE tenant_id=%s AND label=%s "
                    "AND origin='seed' AND owner_sub IS NULL AND source_ref LIKE 'pack:%%' "
                    "ORDER BY text", (tenant_id, label))
        return [str(r["text"]) for r in cur.fetchall()]


def workflow_card_body(row: Mapping[str, Any], *, pack_examples: Sequence[str] = (),
                       pack_workflow: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The card body of one published workflow row (PURE, deterministic)."""
    from ..intent.examples import workflow_example_texts

    definition = row.get("definition_json") or {}
    intent = (pack_workflow or {}).get("intent") or {}
    authored = [str(t) for t in intent.get("examples") or []] or list(pack_examples)
    generated = list(workflow_example_texts(str(row.get("name") or ""),
                                            str(row.get("description") or ""))["workflow"])
    examples = list(dict.fromkeys(authored + generated))[:MAX_EXAMPLES]
    not_this = [{"hint": str(t), "see": None}
                for t in (intent.get("negative_examples") or [])[:MAX_NOT_THIS]]
    keys = sorted({s for s, _ in registry.definition_tool_refs(definition)}
                  | ({str(definition.get("domain"))} if definition.get("domain") else set()))
    version = registry.running_version(dict(row))
    return {
        "kind": "workflow", "family": _FAMILY["workflow"], "label": f"workflow:{row['id']}",
        "vi": {"name": str(row.get("name") or row["id"]),
               "purpose": registry.first_sentence(row.get("description")),
               "keys": keys, "examples": examples, "not_this": not_this},
        "en": dict(_empty_lang(), translated_by=None, reviewed_by=None),
        "slots": registry.typed_inputs(definition.get("inputs")),
        "filters": {"tenant": row.get("tenant_id"), "visibility": row.get("visibility"),
                    "worker_id": row.get("worker_id")},
        "source": {"ref": version["ref"], "version_hash": version["version_hash"]},
    }


def _audit(conn: Any, *, tenant_id: str, actor: str, event: str, payload: dict) -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO audit_events (actor, event_type, payload_json, created_at, "
                    "tenant_id) VALUES (%s, %s, %s::jsonb, NOW(), %s)",
                    (actor, event, json.dumps(payload, ensure_ascii=False), tenant_id))
    CARD_EVENTS.labels(event=event.rsplit(".", 1)[-1]).inc()


def _latest(conn: Any, tenant_id: str, label: str) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {TABLE_CARDS} WHERE tenant_id=%s AND label=%s "
                    "ORDER BY card_version DESC LIMIT 1", (tenant_id, label))
        return cur.fetchone()


def upsert_draft(conn: Any, *, tenant_id: str, body: dict, actor: str) -> dict[str, Any]:
    """Store ``body`` as the label's next draft unless the latest live card has the
    same hash (idempotent). Older drafts are retired (superseded). Commits."""
    label, digest = str(body["label"]), card_hash(body)
    latest = _latest(conn, tenant_id, label)
    if latest and latest["card_hash"] == digest and (
            latest["status"] != "retired" or latest["retired_reason"] == "rejected"):
        # unchanged, or the reviewer already REJECTED exactly this text: no new draft
        return {"card_id": latest["id"], "created": False, "status": latest["status"]}
    version = int(latest["card_version"]) + 1 if latest else 1
    card_id = card_row_id(tenant_id, label, version)
    source = body.get("source") or {}
    with conn.cursor() as cur:
        cur.execute(f"UPDATE {TABLE_CARDS} SET status='retired', retired_reason='superseded',"
                    " updated_at=NOW() WHERE tenant_id=%s AND label=%s AND status='draft'",
                    (tenant_id, label))
        cur.execute(
            f"INSERT INTO {TABLE_CARDS} (id, tenant_id, label, kind, card_version, card_hash,"
            " version_ref, version_hash, body, status, generated_by) VALUES "
            "(%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, 'draft', %s)",
            (card_id, tenant_id, label, body["kind"], version, digest,
             str(source.get("ref") or ""), str(source.get("version_hash") or ""),
             json.dumps(body, ensure_ascii=False), actor))
    _audit(conn, tenant_id=tenant_id, actor=actor, event="capability_card.generated",
           payload={"card_id": card_id, "label": label, "card_version": version,
                    "card_hash": digest})
    conn.commit()
    return {"card_id": card_id, "created": True, "status": "draft"}


def generate_workflow_cards(conn: Any, *, tenant_id: str, actor: str,
                            workflow_ids: Iterable[str] | None = None,
                            pack_workflows: Mapping[str, Mapping[str, Any]] | None = None,
                            ) -> dict[str, Any]:
    """Draft a card for every published workflow (or the given ids) of the tenant."""
    ids = list(workflow_ids) if workflow_ids is not None else \
        registry.all_published_workflow_ids(conn, tenant_id=tenant_id)
    created, unchanged = [], []
    for row in registry.published_workflows(conn, tenant_id=tenant_id, workflow_ids=ids):
        label = f"workflow:{row['id']}"
        body = workflow_card_body(row, pack_examples=_pack_examples(conn, tenant_id, label),
                                  pack_workflow=(pack_workflows or {}).get(row["id"]))
        result = upsert_draft(conn, tenant_id=tenant_id, body=body, actor=actor)
        (created if result["created"] else unchanged).append(result["card_id"])
    return {"created": created, "unchanged": unchanged}


def ensure_system_cards(conn: Any, *, tenant_id: str, actor: str) -> dict[str, Any]:
    created, unchanged = [], []
    for body in system_card_bodies(tenant_id):
        result = upsert_draft(conn, tenant_id=tenant_id, body=body, actor=actor)
        (created if result["created"] else unchanged).append(result["card_id"])
    return {"created": created, "unchanged": unchanged}


def get_card(conn: Any, *, tenant_id: str, card_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {TABLE_CARDS} WHERE id=%s AND tenant_id=%s",
                    (card_id, tenant_id))
        row = cur.fetchone()
    if row is None:
        raise CardError("card_not_found", f"card {card_id!r} not found")
    return row


def list_cards(conn: Any, *, tenant_id: str, status: str | None = None,
               label: str | None = None, after: tuple[str, int] | None = None,
               limit: int = 50) -> list[dict]:
    """Cards ordered by ``(label, card_version)``; ``after`` is the keyset cursor."""
    clauses, params = ["tenant_id=%s"], [tenant_id]
    if status:
        clauses.append("status=%s")
        params.append(status)
    if label:
        clauses.append("label=%s")
        params.append(label)
    if after is not None:
        clauses.append("(label, card_version) > (%s, %s)")
        params += [str(after[0]), int(after[1])]
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {TABLE_CARDS} WHERE {' AND '.join(clauses)} "
                    "ORDER BY label, card_version LIMIT %s", (*params, int(limit)))
        return list(cur.fetchall())


def _running_hash(conn: Any, tenant_id: str, label: str) -> str | None:
    if not label.startswith("workflow:"):
        return None
    rows = registry.published_workflows(conn, tenant_id=tenant_id,
                                        workflow_ids=[label.split(":", 1)[1]])
    return registry.running_version(rows[0])["version_hash"] if rows else ""


def _index_texts(body: Mapping[str, Any]) -> list[str]:
    texts: list[str] = []
    for lang in ("vi", "en"):
        part = body.get(lang) or {}
        texts += [str(part.get("name") or ""), str(part.get("purpose") or "")]
        texts += [str(t) for t in part.get("examples") or []]
    return list(dict.fromkeys(" ".join(t.split()) for t in texts if t and t.strip()))


def _drop_index(conn: Any, tenant_id: str, card_ids: Sequence[str]) -> None:
    if card_ids:
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM {TABLE_EXAMPLE} WHERE tenant_id=%s AND origin=%s "
                        "AND source_ref = ANY(%s::text[])",
                        (tenant_id, ORIGIN_CARD, [f"card:{c}" for c in card_ids]))
        conn.commit()


def index_card(conn: Any, card: Mapping[str, Any], *,
               embed: Callable[[str], Sequence[float]] | None = None) -> int:
    """(Re)write the card's examples into the gateway corpus. Returns rows written."""
    from ..intent import events, router

    embed_fn = embed or router.embed
    _drop_index(conn, card["tenant_id"], [card["id"]])
    written = 0
    for text in _index_texts(card["body"]):
        events.upsert_example(conn, tenant_id=card["tenant_id"], label=card["label"],
                              text=text, embedding=list(embed_fn(text)), origin=ORIGIN_CARD,
                              owner_sub=None, source_ref=f"card:{card['id']}")
        written += 1
    return written


def approve(conn: Any, *, tenant_id: str, card_id: str, actor: str,
            embed: Callable[[str], Sequence[float]] | None = None) -> dict[str, Any]:
    """Approve a draft (or re-sync an approved card's index). Commits."""
    card = get_card(conn, tenant_id=tenant_id, card_id=card_id)
    if card["status"] == "retired":
        raise CardError("card_retired", f"card {card_id} is retired")
    running = _running_hash(conn, tenant_id, card["label"])
    if running is not None and running != card["version_hash"]:
        raise CardError("card_stale", f"card {card_id} describes {card['version_ref']}; the "
                        "running version changed — regenerate the card")
    superseded: list[str] = []
    if card["status"] == "draft":
        with conn.cursor() as cur:
            cur.execute(f"UPDATE {TABLE_CARDS} SET status='retired', retired_reason="
                        "'superseded', updated_at=NOW() WHERE tenant_id=%s AND label=%s AND "
                        "status='approved' RETURNING id", (tenant_id, card["label"]))
            superseded = [str(r["id"]) for r in cur.fetchall()]
            cur.execute(f"UPDATE {TABLE_CARDS} SET status='approved', approved_by=%s, "
                        "approved_at=NOW(), updated_at=NOW() WHERE id=%s",
                        (actor, card_id))
        _audit(conn, tenant_id=tenant_id, actor=actor, event="capability_card.approved",
               payload={"card_id": card_id, "label": card["label"],
                        "card_hash": card["card_hash"], "superseded": superseded})
        conn.commit()
    _drop_index(conn, tenant_id, superseded)
    try:
        indexed = index_card(conn, card, embed=embed)
    except Exception as exc:  # noqa: BLE001 — degrade-to-resolvable, see module doc
        conn.rollback()
        CARD_INDEX_ERRORS.inc()
        logger.error("card %s approved but not indexed: %s", card_id, exc)
        return {"card_id": card_id, "status": "approved", "indexed": False,
                "superseded": superseded}
    return {"card_id": card_id, "status": "approved", "indexed": True,
            "index_rows": indexed, "superseded": superseded}


def retire(conn: Any, *, tenant_id: str, card_id: str, actor: str,
           reason: str = "rejected") -> dict[str, Any]:
    """Reject a draft / withdraw an approved card. Idempotent. Commits."""
    card = get_card(conn, tenant_id=tenant_id, card_id=card_id)
    if card["status"] != "retired":
        with conn.cursor() as cur:
            cur.execute(f"UPDATE {TABLE_CARDS} SET status='retired', retired_reason=%s, "
                        "updated_at=NOW() WHERE id=%s", (reason[:200], card_id))
        _audit(conn, tenant_id=tenant_id, actor=actor, event="capability_card.retired",
               payload={"card_id": card_id, "label": card["label"], "reason": reason[:200]})
        conn.commit()
    _drop_index(conn, tenant_id, [card_id])
    return {"card_id": card_id, "status": "retired"}


def uncovered_workflows(conn: Any, *, tenant_id: str) -> list[str]:
    """Published workflows WITHOUT an approved card on their running version (R-1)."""
    ids = registry.all_published_workflow_ids(conn, tenant_id=tenant_id)
    rows = registry.published_workflows(conn, tenant_id=tenant_id, workflow_ids=ids)
    with conn.cursor() as cur:
        cur.execute(f"SELECT label, version_hash FROM {TABLE_CARDS} WHERE tenant_id=%s "
                    "AND status='approved' AND kind='workflow'", (tenant_id,))
        approved = {r["label"]: r["version_hash"] for r in cur.fetchall()}
    return [r["id"] for r in rows
            if approved.get(f"workflow:{r['id']}") != registry.running_version(r)["version_hash"]]


__all__ = [
    "CardError", "ORIGIN_CARD", "approve", "card_row_id", "ensure_system_cards",
    "generate_workflow_cards", "get_card", "index_card", "list_cards", "retire",
    "uncovered_workflows", "upsert_draft", "workflow_card_body",
]
