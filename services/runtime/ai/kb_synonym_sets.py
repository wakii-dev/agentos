"""Synonym SETS in ``kb_shorthand`` — the set half of the dictionary door (ADR-0098 §2–3).

A set is 2–10 EQUAL terms (no canonical term): the ``kind='synonym'`` rows sharing one
``group_id``. No new table (ADR-0098 A3): the ``(tenant, term)`` key already makes "a
term is in at most one set" structural, and ``group_id`` is the existing label.

How a set is stored so that the ONE expansion path (``kb_query_norm``, unchanged) reads
it correctly: each member's ``expansion`` is an EDGE to another member and the closure of
the edges is the set (:func:`_relink`):

* the ACTIVE members form a ring among themselves — an active row never points at a
  proposed one, so a pending addition widens nothing until a human approves it;
* every other member points at the first active member (or, in a set with no active
  member, the members form their own ring);
* ``group_id`` = the smallest member id — the same representative the union-find of
  ``migrations/kb_shorthand_group`` computes, so a boot never relabels a v2 set.

Every write runs in the caller's transaction through :func:`write_set` (validation →
upsert / reuse / detach → relink → audit); the public functions commit and invalidate
the cache. Rules (``kb_shorthand_store``): size 2–10 (422 ``SYNONYM_SET_SIZE``), a term
of another set (409 ``SYNONYM_TERM_TAKEN`` + ``group_id``), a shared entry (409
``SHARED_ENTRY_READONLY``), an abbreviation (409 ``TERM_EXISTS``); a rejected row is
REUSED (and leaves its old set). No write path ever merges two sets.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Sequence

from services.runtime.migrations.kb_lifecycle_v2 import SYNONYM_SET_MAX

from . import kb_shorthand_store as store
from .kb_shorthand_store import (
    STATUS_ACTIVE as ACTIVE,
    STATUS_PROPOSED as PROPOSED,
    STATUS_REJECTED as REJECTED,
    DictionaryRuleError,
)

logger = logging.getLogger("agentos.runtime.ai.kb_synonym_sets")

SET_MIN = 2
SET_MAX = SYNONYM_SET_MAX
_SEL = store._SELECT  # noqa: SLF001 — same module family, one column list


def _rows(cur: Any, where: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    cur.execute(f"SELECT {_SEL} FROM kb_shorthand WHERE kind = 'synonym' AND {where} "
                "ORDER BY id", params)
    return [dict(r) for r in cur.fetchall()]


def members(cur: Any, tenant_id: str | None, group_id: int) -> list[dict[str, Any]]:
    """The rows of set ``group_id`` (own tenant, or the shared set when ``None``)."""
    return _rows(cur, "group_id = %(g)s AND tenant_id IS NOT DISTINCT FROM %(t)s",
                 {"g": int(group_id), "t": tenant_id})


def _status(rows: Sequence[dict[str, Any]]) -> str:
    states = {r["status"] for r in rows}
    return ACTIVE if ACTIVE in states else PROPOSED if PROPOSED in states else REJECTED


def shape(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The API shape of one set. A pre-v2 pair whose edge names a term without a row
    shows that term too (``id: null``) — it is what ``kb_query_norm`` widens with."""
    terms = {r["term"] for r in rows}
    listed = [{"id": int(r["id"]), "term": r["term"], "status": r["status"]} for r in rows]
    for r in rows:
        edge = " ".join(str(r["expansion"] or "").split()).lower()
        if edge and edge not in terms:
            terms.add(edge)
            listed.append({"id": None, "term": edge, "status": r["status"]})
    status = _status(rows)
    return {
        "group_id": int(rows[0]["group_id"] or rows[0]["id"]),
        "shared": rows[0]["tenant_id"] is None,
        "status": status,
        "terms": [m["term"] for m in listed],
        "members": listed,
        "pending_terms": [m["term"] for m in listed
                          if status == ACTIVE and m["status"] == PROPOSED],
        "row_version": max(int(r["row_version"]) for r in rows),
        "updated_at": max(r["updated_at"] for r in rows),
    }


def is_member(conn: Any, tenant_id: str, row: dict[str, Any]) -> bool:
    """Does ``row`` belong to a v2-shaped set (≥ 2 rows under its ``group_id``)?"""
    if row.get("group_id") is None:
        return False
    with conn.cursor() as cur:
        return len(members(cur, tenant_id, int(row["group_id"]))) >= 2


def get_set(conn: Any, tenant_id: str, group_id: int) -> dict[str, Any] | None:
    """The set (own, else shared — read-only) or ``None``."""
    with conn.cursor() as cur:
        rows = members(cur, tenant_id, group_id) or members(cur, None, group_id)
    return shape(rows) if rows else None


def list_sets(conn: Any, tenant_id: str, *, status: str | None = None, q: str = "",
              limit: int = store.LIST_LIMIT) -> list[dict[str, Any]]:
    """Own + shared sets, newest change first; ``q`` matches ANY member term."""
    with conn.cursor() as cur:
        rows = _rows(cur, "group_id IS NOT NULL AND (tenant_id IS NULL OR tenant_id = %(t)s)",
                     {"t": tenant_id})
    grouped: dict[tuple[bool, int], list[dict[str, Any]]] = {}
    for r in rows:
        grouped.setdefault((r["tenant_id"] is None, int(r["group_id"])), []).append(r)
    needle = store.norm_term(q)
    out = [shape(g) for g in grouped.values()]
    out = [s for s in out if (not status or s["status"] == status)
           and (not needle or any(needle in t for t in s["terms"]))]
    out.sort(key=lambda s: (s["shared"], -s["row_version"]))
    return out[:max(1, min(int(limit or store.LIST_LIMIT), store.MAX_LIST_LIMIT))]


def _relink(cur: Any, rows: Sequence[dict[str, Any]]) -> int | None:
    """Rewrite the edges + label of one set's rows (module docstring). Returns the set's
    ``group_id`` (``None`` when fewer than 2 rows remain: a lone row is detached)."""
    if len(rows) < 2:
        for r in rows:
            cur.execute("UPDATE kb_shorthand SET group_id = NULL, expansion = '', "
                        f"updated_at = {store.STAMP} WHERE id = %s AND status <> 'active'",
                        (int(r["id"]),))
        return None
    gid = min(int(r["id"]) for r in rows)
    active = [r for r in rows if r["status"] == ACTIVE]
    rest = [r for r in rows if r["status"] != ACTIVE]
    if len(active) == 1:      # write_set refuses it: one live term would widen to a pending one
        raise RuntimeError(f"synonym set {gid} would have a single active member")
    edges = {}
    for ring in (active, rest if not active else []):
        for i, r in enumerate(ring):
            edges[int(r["id"])] = ring[(i + 1) % len(ring)]["term"]
    if active:
        edges.update({int(r["id"]): active[0]["term"] for r in rest})
    for r in rows:
        cur.execute(f"UPDATE kb_shorthand SET group_id = %s, expansion = %s, "
                    f"updated_at = {store.STAMP} WHERE id = %s",
                    (gid, edges[int(r["id"])], int(r["id"])))
    return gid


def _check_version(rows: Sequence[dict[str, Any]], row_version: int | None) -> None:
    if row_version is None or not rows:
        return
    current = max(int(r["row_version"]) for r in rows)
    if int(row_version) != current:
        raise DictionaryRuleError(store.CODE_STALE, "Bộ đồng nghĩa vừa được người khác "
                                  "sửa — tải lại rồi thao tác.", row_version=current)


def write_set(
    cur: Any, tenant_id: str, terms: Sequence[str], *, group_id: int | None,
    status_of: Callable[[str, dict[str, Any] | None], str], actor: str,
    source: str = "admin", note: str = "", row_version: int | None = None,
    action: str = "write", allow_size: bool = False,
    source_document_id: int | None = None,
) -> dict[str, Any]:
    """THE set writer (caller's transaction). ``terms`` = the set as it must be;
    ``status_of(term, current_row_or_None)`` = each member's status. Members of
    ``group_id`` not in ``terms`` are detached (Đã bỏ, no edge)."""
    wanted: list[str] = []
    for raw in terms:
        t = store.norm_term(raw)
        if t and t not in wanted:
            wanted.append(t)
        elif t:
            raise ValueError(f"“{t}” lặp lại trong bộ")
    if not allow_size and not SET_MIN <= len(wanted) <= SET_MAX:
        raise DictionaryRuleError(store.CODE_SET_SIZE, f"Bộ đồng nghĩa cần {SET_MIN}–"
                                  f"{SET_MAX} từ (đang có {len(wanted)}).", size=len(wanted))
    current = members(cur, tenant_id, group_id) if group_id is not None else []
    if group_id is not None and not current:
        raise LookupError(f"synonym set {group_id} not found")
    _check_version(current, row_version)
    before = shape(current) if current else None
    mine = {r["term"]: r for r in current}
    held = store.holders(cur, tenant_id, wanted)
    left_groups: set[int] = set()
    targets = {t: status_of(t, mine.get(t)) for t in wanted}
    for t in wanted:
        if t not in mine:
            store.refuse_held(held[t], own_group=group_id)
        elif targets[t] != REJECTED and (held[t].shared or held[t].edge_group not in (
                None, group_id)):   # a seed / another set reached a member meanwhile
            held[t].row = None
            store.refuse_held(held[t], own_group=group_id)
    live = sum(1 for v in targets.values() if v == ACTIVE)
    if 0 < live < SET_MIN:
        raise DictionaryRuleError(store.CODE_SET_SIZE, "Bộ đang dùng cần ít nhất "
                                  f"{SET_MIN} từ đang dùng.", size=live)
    for t in wanted:
        target = targets[t]
        row = mine.get(t) or held[t].row
        edge = wanted[0] if wanted[0] != t else wanted[-1]   # placeholder; _relink rewires
        if row is not None:
            if row["group_id"] is not None and t not in mine:
                left_groups.add(int(row["group_id"]))
            cur.execute("UPDATE kb_shorthand SET kind = 'synonym', status = %s, "
                        "expansion = %s, source = CASE WHEN status = 'rejected' THEN %s "
                        f"ELSE source END, updated_at = {store.STAMP} WHERE id = %s",
                        (target, edge, source, int(row["id"])))
        else:
            cur.execute("INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, status, "
                        "source, note, created_by, source_document_id) VALUES (%s, %s, %s, "
                        "'synonym', %s, %s, %s, %s, %s) ON CONFLICT "
                        "(coalesce(tenant_id, ''), term) DO NOTHING RETURNING id",
                        (tenant_id, t, edge, target, source, note[:store.NOTE_CHARS], actor,
                         source_document_id))
            if cur.fetchone() is None:
                raise DictionaryRuleError(store.CODE_TERM_EXISTS, f"“{t}” vừa được thêm.",
                                          term=t)
    for t, r in mine.items():
        if t not in wanted:
            cur.execute("UPDATE kb_shorthand SET status = 'rejected', group_id = NULL, "
                        f"expansion = '', updated_at = {store.STAMP} WHERE id = %s",
                        (int(r["id"]),))
    cur.execute(f"SELECT {_SEL} FROM kb_shorthand WHERE tenant_id = %s AND term = ANY(%s) "
                "ORDER BY id", (tenant_id, wanted))
    by_term = {r["term"]: dict(r) for r in cur.fetchall()}
    gid = _relink(cur, [by_term[t] for t in wanted])
    for old in left_groups - {gid}:
        _relink(cur, members(cur, tenant_id, old))
    after_rows = members(cur, tenant_id, gid) if gid is not None else []
    after = shape(after_rows) if after_rows else None
    store.audit(cur, tenant_id, actor, store.AUDIT_REVIEW if action in (
        "approve", "reject", "reuse", "approve_member", "reject_member")
        else store.AUDIT_WRITE, {"action": action, "kind": "synonym_set", "source": source,
                                 "group_id": gid, "before": _brief(before),
                                 "after": _brief(after)})
    return after or {"group_id": None, "terms": wanted, "status": REJECTED}


def _brief(s: dict[str, Any] | None) -> dict[str, Any] | None:
    return None if s is None else {"group_id": s["group_id"], "status": s["status"],
                                   "terms": s["terms"]}


def _commit(conn: Any, result: dict[str, Any]) -> dict[str, Any]:
    conn.commit()
    store.invalidate()
    return result


def create_set(conn: Any, tenant_id: str, terms: Sequence[str], *, status: str, actor: str,
               source: str = "admin", note: str = "") -> dict[str, Any]:
    """A NEW set (``status`` = ``active`` for Cấp 2 / Quản trị, ``proposed`` otherwise)."""
    if status not in (ACTIVE, PROPOSED):
        raise ValueError(f"status phải là active hoặc proposed, nhận {status!r}")
    with conn.cursor() as cur:
        result = write_set(cur, tenant_id, terms, group_id=None,
                           status_of=lambda _t, _r: status, actor=actor, source=source,
                           note=note, action="create")
    return _commit(conn, result)


def update_set(conn: Any, tenant_id: str, group_id: int, terms: Sequence[str], *,
               status: str | None, actor: str, row_version: int | None = None) -> dict[str, Any]:
    """Sửa: the set becomes ``terms``. ``status`` None keeps each member's status (a new
    member takes the set's status); otherwise every member takes ``status``."""
    if status is not None and status not in (ACTIVE, PROPOSED):
        raise ValueError(f"status phải là active hoặc proposed, nhận {status!r}")
    with conn.cursor() as cur:
        current = members(cur, tenant_id, group_id)
        if not current:
            raise LookupError(f"synonym set {group_id} not found")
        default = status or _status(current)

        def status_of(_t: str, row: dict[str, Any] | None) -> str:
            return str(row["status"]) if status is None and row is not None else default

        result = write_set(cur, tenant_id, terms, group_id=group_id, status_of=status_of,
                           actor=actor, row_version=row_version, action="update")
    return _commit(conn, result)


def transition(conn: Any, tenant_id: str, group_id: int, verb: str, *, actor: str,
               row_version: int | None = None) -> dict[str, Any]:
    """``approve`` (every pending member → active) · ``reject`` (whole set → Đã bỏ) ·
    ``reuse`` (an all-rejected set → active). Wrong state ⇒ 409 INVALID_TRANSITION."""
    with conn.cursor() as cur:
        rows = members(cur, tenant_id, group_id)
        if not rows:
            raise LookupError(f"synonym set {group_id} not found")
        view, state = shape(rows), _status(rows)
        ok = {"approve": state != REJECTED and any(r["status"] == PROPOSED for r in rows),
              "reject": state != REJECTED, "reuse": state == REJECTED}
        if verb not in ok:
            raise ValueError(f"verb không hợp lệ: {verb!r}")
        if not ok[verb]:
            raise DictionaryRuleError(store.CODE_INVALID_TRANSITION, f"Bộ đang ở trạng thái "
                                      f"“{state}” — không {verb} được.", status=state)
        target = REJECTED if verb == "reject" else ACTIVE
        result = write_set(cur, tenant_id, view["terms"], group_id=group_id,
                           status_of=lambda _t, _r: target, actor=actor,
                           row_version=row_version, action=verb,
                           allow_size=verb == "reject")
    return _commit(conn, result)


def decide_member(conn: Any, tenant_id: str, row: dict[str, Any], *, status: str,
                  actor: str) -> dict[str, Any]:
    """``PATCH /kb/shorthand/{id}`` on a set member: a pending addition to an ACTIVE set is
    decided alone; any other member decides its whole set. Returns the member row."""
    gid = int(row["group_id"])
    with conn.cursor() as cur:
        rows = members(cur, tenant_id, gid)
    alone = _status(rows) == ACTIVE and row["status"] == PROPOSED
    if alone and status in (ACTIVE, REJECTED):
        terms = [r["term"] for r in rows if status == ACTIVE or r["id"] != row["id"]]
        with conn.cursor() as cur:
            write_set(cur, tenant_id, terms, group_id=gid, actor=actor,
                      status_of=lambda t, r: ACTIVE if t == row["term"] or r is None
                      else str(r["status"]),
                      action="approve_member" if status == ACTIVE else "reject_member")
        _commit(conn, {})
    elif status == ACTIVE:
        transition(conn, tenant_id, gid, "reuse" if _status(rows) == REJECTED else "approve",
                   actor=actor)
    elif status == REJECTED:
        transition(conn, tenant_id, gid, "reject", actor=actor)
    else:
        raise ValueError("thành viên của bộ: chỉ duyệt (active) hoặc bỏ (rejected)")
    return store.get_shorthand(conn, tenant_id, int(row["id"])) or row


def suggest_set(cur: Any, tenant_id: str, terms: Sequence[str], *, actor: str, source: str,
                note: str = "", source_document_id: int | None = None) -> dict[str, Any]:
    """An AI / sample suggestion → ``proposed`` only (ADR-0098 §7), idempotent per set.

    ``created`` a new proposed set · ``added_to`` (pending members of the ONE active set
    it touches) · ``skipped`` with a ``reason``: ``shared_entry``, ``term_is_abbreviation``,
    ``rejected_by_human``, ``already_in_dictionary``, ``touches_multiple_sets``,
    ``set_full``, ``set_invalid`` (the touched set has < 2 active members). A re-run finds its own earlier result and is ``already_in_dictionary``."""
    wanted = [t for t in dict.fromkeys(store.norm_term(x) for x in terms) if t]
    held = store.holders(cur, tenant_id, wanted)
    groups: set[int] = set()
    for t in wanted:
        h, row = held[t], held[t].row
        if h.shared:
            return {"action": "skipped", "reason": "shared_entry", "terms": wanted}
        if row is not None and row["status"] == REJECTED:
            return {"action": "skipped", "reason": "rejected_by_human", "terms": wanted}
        if row is not None and row["kind"] != store.KIND_SYNONYM:
            return {"action": "skipped", "reason": "term_is_abbreviation", "terms": wanted}
        if row is not None:
            groups.add(int(row["group_id"] or row["id"]))
        elif h.edge_group is not None:
            groups.add(h.edge_group)
    if len(groups) > 1:
        return {"action": "skipped", "reason": "touches_multiple_sets", "terms": wanted,
                "group_ids": sorted(groups)}
    if not groups:
        result = write_set(cur, tenant_id, wanted, group_id=None, actor=actor, source=source,
                           note=note, status_of=lambda _t, _r: PROPOSED, action="suggest",
                           source_document_id=source_document_id)
        return {"action": "created", "group_id": result["group_id"], "terms": wanted}
    gid = groups.pop()
    rows = members(cur, tenant_id, gid)
    view = shape(rows) if rows else {"terms": [], "status": PROPOSED}
    missing = [t for t in wanted if t not in view["terms"]]
    if not missing or view["status"] != ACTIVE:
        return {"action": "skipped", "reason": "already_in_dictionary", "terms": wanted,
                "group_id": gid}
    if len(view["terms"]) + len(missing) > SET_MAX:
        return {"action": "skipped", "reason": "set_full", "terms": wanted, "group_id": gid}
    if sum(1 for r in rows if r["status"] == ACTIVE) < SET_MIN:
        # A pre-v2 set "đang dùng" with < 2 active members (one survivor + proposals):
        # ``write_set`` refuses it (SET_SIZE). A suggestion must not abort the scan — it is
        # skipped with its reason and the set is left for a person to repair (S11).
        return {"action": "skipped", "reason": "set_invalid", "terms": wanted, "group_id": gid}
    result = write_set(cur, tenant_id, [*view["terms"], *missing], group_id=gid, actor=actor,
                       source=source, note=note, action="suggest",
                       source_document_id=source_document_id,
                       status_of=lambda t, r: str(r["status"]) if r else PROPOSED)
    return {"action": "added_to", "group_id": result["group_id"], "terms": missing}


__all__ = ["SET_MAX", "SET_MIN", "create_set", "decide_member", "get_set", "is_member",
           "list_sets", "members", "shape", "suggest_set", "transition", "update_set",
           "write_set"]
