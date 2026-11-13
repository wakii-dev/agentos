"""Read one teach draft (as the API returned it) into a neutral STRUCTURE — golden T-12.

The run step (``teach_compose_run``) stores what the public API answered, raw. This module
turns that into the shape the golden expects — top-level nodes with a role, map nodes with
their item count, edges between top-level nodes, notify config, typed params, clarification
— so scoring is a pure function and a re-score never re-pays the model.

Only PUBLIC output is read (``GET /teach/{id}``: ``team_proposal.skills`` cards +
``current_graph`` nodes/edges + ``form_draft``; ``POST /teach/{id}/propose``). The map
convention comes from the DSL contract (spec D-7, stage-1 S1-C): a graph node
``{"type": "map", "data": {"body": <node id>}}`` wraps a device step; the body is nested,
not top-level; edges touching the body belong to the map.

Compose v2 (spec teach-compose-v2): a **pending** node (D-6 ``kind/status: "pending"``) is
read with the roles of its ``expected_kind`` and flagged ``pending`` — draft-strict slots it
like a real node, executable-strict drops it (:meth:`Structure.without_pending`). A node's
dry-run verdict (D-7) is read into ``Node.dry_run``. **Group D** (D-11, B #3): an upload
card's internal ``concat`` is a merge role only when :mod:`teach_compose_group_d` proves it
on the case's sample rows; otherwise the upload node carries no merge role.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from .teach_compose_group_d import concat_ops, concat_reads_as_merge

#: The ``clean`` role of the golden: one per-stream cleaning stage (filter, normalise,
#: dedupe, derive, aggregate) — spec D-2 ``transform_0`` / ``transform_1``.
CLEAN_OPS = frozenset({"transform", "derive_column", "aggregate"})
UPLOAD_TYPES = frozenset({"form_upload", "dataset_source"})
#: Param types of the typed schema (spec D-5).
PARAM_TYPES = frozenset({"text", "number", "integer", "date", "datetime", "enum", "boolean"})
#: Keys under which a draft may surface a question back to the person (R-9: ask, don't op).
CLARIFY_KEYS = frozenset({
    "clarification", "clarifications", "clarification_needed", "question", "questions",
    "open_questions",
    "ambiguities", "ambiguous_rules", "needs_clarification", "pending_questions",
    "unresolved", "rule_questions", "clarifying_questions", "followups", "follow_ups",
})
#: Where a list of map rows may sit (param set draft / map node data).
_ROW_KEYS = ("rows", "items", "param_rows", "values", "param_set")
#: D-6 pending marker (``kind`` / ``status`` / graph ``type``).
PENDING = "pending"
#: Keys under which a node carries its D-7 dry-run verdict.
_DRY_RUN_KEYS = ("dry_run", "dryrun")
#: ``expected_kind`` (IR step kind or skill type) → golden role.
_KIND_ROLES = {"clean": "clean", "transform": "clean", "derive_column": "clean",
               "aggregate": "clean", "merge_concat": "merge", "join": "merge",
               "merge": "merge"}


@dataclass
class Node:
    id: str
    roles: frozenset[str]
    device: str | None = None        # "map" | "single" | None
    items: int | None = None         # map rows, when observable
    items_source: str | None = None
    config: Any = None               # card/spec payload, for deep searches
    pending: bool = False            # D-6 pending node (no op)
    reason: str | None = None        # pending reason (D-6 enum)
    question: str | None = None      # pending question text
    dry_run: str | None = None       # D-7 verdict: pass | fail | no_rows | None (absent)


@dataclass
class Structure:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: set[tuple[str, str]] = field(default_factory=set)
    params: list[dict] = field(default_factory=list)
    clarification: str | None = None   # where a question was found, None if none
    form_draft: dict = field(default_factory=dict)
    raw_text: str = ""                 # lowercase JSON of proposal+graph+specs+form

    def without_pending(self) -> Structure:
        """The draft as executable-strict sees it: pending nodes are not real nodes."""
        keep = {k: n for k, n in self.nodes.items() if not n.pending}
        return replace(self, nodes=keep,
                       edges={(a, b) for a, b in self.edges if a in keep and b in keep})

    @property
    def pending_count(self) -> int:
        return sum(1 for n in self.nodes.values() if n.pending)


def _walk(obj: Any):
    """Yield every (key, value) pair of nested dict/list data."""
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                yield k, v
                stack.append(v)
        elif isinstance(cur, list):
            stack.extend(cur)


def _dicts(obj: Any):
    """Yield every dict nested anywhere in ``obj`` (list elements included)."""
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            yield cur
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)


def _ops(*sources: Any) -> set[str]:
    """Op kinds found under any ``operations`` list of the given payloads."""
    kinds: set[str] = set()
    for src in sources:
        for key, value in _walk(src):
            if key == "operations" and isinstance(value, list):
                kinds |= {str(op.get("kind") or op.get("type") or "")
                          for op in value if isinstance(op, dict)} - {""}
    return kinds


def _is_device(card: dict) -> bool:
    for key, value in _walk(card):
        if key == "access_method" and value == "device_recording":
            return True
        if key == "placement" and value == "device":
            return True
    return False


def _rows_len(value: Any) -> int | None:
    if isinstance(value, list) and value:
        return len(value)
    if isinstance(value, dict):
        for key in _ROW_KEYS:
            if isinstance(value.get(key), list) and value[key]:
                return len(value[key])
    return None


def _map_items(map_node: dict, body_id: str, form_draft: dict,
               body_card: dict | None = None) -> tuple[int | None, str | None]:
    """N of a map: the param-set draft (``form_draft.paramSets``), the param-set proposal on
    the body card (any ``*param_set*`` key holding rows), or the map node itself."""
    sets = form_draft.get("paramSets") if isinstance(form_draft, dict) else None
    if isinstance(sets, dict):
        for key in (map_node.get("id"), body_id):
            n = _rows_len(sets.get(key))
            if n:
                return n, f"form_draft.paramSets.{key}"
    for key, value in _walk(body_card or {}):
        if "param_set" in str(key).lower():
            n = _rows_len(value)
            if n:
                return n, f"body.{key}"
    data = map_node.get("data") or {}
    for key in _ROW_KEYS + ("over",):
        n = _rows_len(data.get(key))
        if n:
            return n, f"map.data.{key}"
    return None, None


def _asks(obj: Any) -> Any:
    """``obj`` without the composer's non-blocking notes (``blocking: false`` cards — shown
    to the person, not asked): a note is no question surfaced (review Pass 3)."""
    if isinstance(obj, dict):
        return {k: _asks(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_asks(v) for v in obj if not (isinstance(v, dict) and v.get("blocking") is False)]
    return obj


def _clarify_source(session: dict, propose: Any) -> str | None:
    for label, blob in (("analysis", session.get("analysis")), ("propose", propose),
                        ("team_proposal", session.get("team_proposal"))):
        for key, value in _walk(_asks(blob)):
            if str(key).lower() in CLARIFY_KEYS and value not in (None, "", [], {}, False):
                return f"{label}.{key}"
    for turn in session.get("chat_history") or []:
        if isinstance(turn, dict) and turn.get("role") == "assistant" \
                and "?" in str(turn.get("content") or ""):
            return "chat_history.assistant"
    return None


def _has_join(*sources: Any) -> bool:
    return any(k == "operations" and isinstance(v, list)
               and any(isinstance(op, dict) and op.get("kind") == "merge"
                       and (op.get("params") or {}).get("mode") == "join" for op in v)
               for src in sources for k, v in _walk(src))


def _params(cards: list[dict], form_draft: dict) -> list[dict]:
    return [d for blob in [*cards, form_draft] for d in _dicts(blob)
            if d.get("type") in PARAM_TYPES and ("key" in d or "name" in d)]


def _is_pending(*blobs: Any) -> bool:
    return any(isinstance(b, dict) and PENDING in (b.get("kind"), b.get("status"), b.get("type"))
               for b in blobs)


def _first(key: str, *blobs: Any) -> Any:
    for b in blobs:
        if isinstance(b, dict) and b.get(key) not in (None, ""):
            return b[key]
        data = b.get("data") if isinstance(b, dict) else None
        if isinstance(data, dict) and data.get(key) not in (None, ""):
            return data[key]
    return None


def _kind_roles(kind: Any) -> frozenset[str]:
    k = str(kind or "")
    roles = {k} if k else set()
    if k in _KIND_ROLES:
        roles.add(_KIND_ROLES[k])
    if k in UPLOAD_TYPES:
        roles.add("upload")
    return frozenset(roles)


def _dry_run(*blobs: Any) -> str | None:
    """D-7 verdict of a node: ``pass`` | ``fail`` | ``no_rows`` (``unverified_no_rows``)."""
    for b in blobs:
        if not isinstance(b, dict):
            continue
        if b.get("status") == "unverified_no_rows":
            return "no_rows"
        for blob in (b, b.get("data")):
            for key in _DRY_RUN_KEYS:
                got = blob.get(key) if isinstance(blob, dict) else None
                if isinstance(got, dict):
                    res = str(got.get("result") or got.get("status") or "")
                    return "no_rows" if "no_rows" in res else (res or "fail")
    return None


def extract(record: dict, case: dict | None = None) -> Structure:
    """Structure of one run record (``teach_compose_run`` output). Never raises on shape.
    ``case`` (with ``samples[].rows``) lets the group D rule prove an upload concat."""
    import json

    session = record.get("session") or {}
    propose = record.get("propose")
    proposal = session.get("team_proposal") or {}
    if not proposal and isinstance(propose, dict):
        proposal = propose.get("data") or {}
    cards = [c for c in (proposal.get("skills") or []) if isinstance(c, dict) and c.get("id")]
    specs = record.get("specs") or {}
    graph = session.get("current_graph") or {}
    gnodes = [n for n in (graph.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    form_draft = session.get("form_draft") if isinstance(session.get("form_draft"), dict) else {}

    by_card = {str(c["id"]): c for c in cards}
    maps = {str(n["id"]): n for n in gnodes
            if n.get("type") == "map" and (n.get("data") or {}).get("body")}
    body_of = {str((n.get("data") or {})["body"]): mid for mid, n in maps.items()}

    out = Structure(form_draft=form_draft)
    ids = list(dict.fromkeys([str(n["id"]) for n in gnodes] + list(by_card)))
    for nid in ids:
        if nid in body_of:
            continue
        if nid in maps:
            body = str(maps[nid]["data"]["body"])
            n, src = _map_items(maps[nid], body, form_draft, by_card.get(body))
            out.nodes[nid] = Node(nid, frozenset({"device"}), device="map", items=n,
                                  items_source=src, config=by_card.get(body))
            continue
        card = by_card.get(nid, {})
        gnode = next((g for g in gnodes if str(g["id"]) == nid), {})
        if _is_pending(card, gnode):
            out.nodes[nid] = Node(
                nid, _kind_roles(_first("expected_kind", card, gnode)), pending=True,
                reason=_first("reason", card, gnode), question=_first("question", card, gnode),
                config={"card": card})
            continue
        if card and _is_device(card):
            out.nodes[nid] = Node(nid, frozenset({"device"}), device="single", config=card)
            continue
        types = {str(t) for t in (card.get("skill_type"), gnode.get("type")) if t}
        ops = _ops(card, specs.get(nid))
        roles = set(types) | ops
        if ops & CLEAN_OPS or (not ops and "transform" in types):
            roles.add("clean")
        if types & UPLOAD_TYPES:
            roles.add("upload")
            spec = specs.get(nid)
            if concat_ops(card, spec) and not _has_join(card, spec) \
                    and not concat_reads_as_merge(card, spec, case):
                roles.discard("merge")  # group D: an unproven concat is not a merge stage
        out.nodes[nid] = Node(nid, frozenset(roles), config={"card": card,
                                                             "spec": specs.get(nid)},
                              dry_run=_dry_run(card, gnode))

    def top(x: str) -> str:
        return body_of.get(x, x)

    for edge in graph.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        a, b = top(str(edge.get("source") or "")), top(str(edge.get("target") or ""))
        if a and b and a != b and a in out.nodes and b in out.nodes:
            out.edges.add((a, b))
    out.params = _params(cards, form_draft)
    out.clarification = _clarify_source(session, propose)
    out.raw_text = json.dumps([proposal, graph, specs, form_draft],
                              ensure_ascii=False, default=str).lower()
    return out
