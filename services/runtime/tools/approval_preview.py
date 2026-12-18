"""What approving a card will do: the planned writes shown to the approver.

Harness component (rules.md §0): **Governance** (the human sees the consequence before
deciding). Built from the same resolved candidates as the egress bindings, so it needs no
per-workflow text. Display only: the gate on what is sent stays ``mcp_egress_guard``.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path
from typing import Any

from prometheus_client import Counter

from ..object_refs import SCHEMES
from .mcp_egress_bindings import APPROVAL_VALUES_KEY

PLANNED_KEY = "planned_actions"
#: A card row of a step the approval's ``on_reject_steps`` lists: it runs only when the card is
#: REJECTED, so the Portal shows it apart from what approving does (#2361).
ON_REJECT_KEY = "on_reject"
#: A PAT-attributed per-item card row's raw acting-person reference (``item_actor_pat``,
#: e.g. the Monitor's email) — what the decide gate checks the PAT of (#2156).
ACTOR_REF_KEY = "actor_ref"
#: A card row's files the approver can open (spec run-form-inputs-image-preview R-6):
#: ``[{file_id, filename, content_type}]`` — only on a row that attaches a readable file.
PREVIEW_FILES_KEY = "preview_files"
#: Payload key, SERVER-SIDE ONLY: ``{file_id: {"ref", "max_bytes"}}`` — what
#: ``GET /approvals/{id}/files/{file_id}`` reads back. Never rendered (the card shows
#: ``preview_files``); the refs are those the run's own inputs/outputs already carry.
PREVIEW_REFS_KEY = "_preview_file_refs"
#: Largest file the approver's preview serves (the Portal preview's own ceiling).
PREVIEW_MAX_BYTES = 20 * 1024 * 1024
#: Longest argument value kept on the card (the marker below included).
MAX_VALUE_CHARS = 1000
#: Ends a value cut to :data:`MAX_VALUE_CHARS`: the approver sees it is not the whole text
#: (#2335 review: a silent cut hid the end of a ticket comment on the card).
CUT_MARK = " …(đã cắt)"
_KEY_ARGS = ("issue_key", "key", "ticket_key")
#: A platform object ref in any argument (AD-34): its key never reaches the card.
_OBJECT_REF = re.compile("(?:" + "|".join(SCHEMES) + r")[^\s'\"]+")
REF_MASK = "(tệp của nền tảng)"
#: The card row of a declared file argument, whatever the tool calls that field on the wire.
FILE_ROW = "file"
_ACTOR_BY_STRATEGY = {"skill_owner_secret": "owner", "approver_pat": "approver",
                      "runner_pat": "runner", "user": "runner",
                      "client_credentials": "service", "item_actor_pat": "item",
                      "item_actor_sso": "item", "approver_sso": "approver"}


def actor_kind(strategy: str | None) -> str:
    """Whose credential a write of token ``strategy`` acts with — ``owner`` | ``approver`` |
    ``runner`` | ``service`` | ``item`` | ``unknown`` (the card's ``actor``; also the admin
    auto-approval catalog, spec approval-policy-admin R-9)."""
    return _ACTOR_BY_STRATEGY.get(str(strategy), "unknown")

#: The one source of the reader-facing words of a card row (#2361): see the file's ``_comment``.
LABELS_PATH = Path(__file__).with_name("approval_labels.json")
LABEL_KEY, LINES_KEY, UNLABELED_KEY = "label", "lines", "unlabeled"
#: What a written Jira field with no value reads as on the card (it clears the field).
EMPTY_VALUE = "(trống)"
#: The row's ONE ordinary sentence of what approving does, and the plain words of when it may
#: not happen (spec approval-ux-wave-3 A-1 / A-2) — both ``""`` when nothing declares them
#: (the Portal then has its own generic sentence). Keys added to the row; none renamed.
ACTION_TEXT_KEY, CONDITION_TEXT_KEY = "action_text", "condition_text"
#: The step's own words a candidate carries (``mcp_egress_bindings._card_words``).
_STEP_TITLE, _STEP_ACTION, _STEP_CONDITION = "title", "approval_text", "approval_condition"
#: A card row whose tool has no entry in ``approval_labels.json`` (shown raw, flagged): a
#: measurable gap, so a new write tool is noticed, not silently printed as a tool name.
UNLABELED_TOTAL = Counter(
    "agentos_approval_unlabeled_total",
    "Approval card rows whose tool has no reader words in approval_labels.json", ["tool"])


@functools.lru_cache(maxsize=1)
def _labels() -> dict[str, Any]:
    return json.loads(LABELS_PATH.read_text("utf-8"))


@functools.lru_cache(maxsize=1)
def _not_reader_words() -> re.Pattern[str]:
    """The words an approver must not read on the main line (system / connector names,
    internal step codes) — DATA in ``approval_labels.json`` (``not_reader_words``)."""
    return re.compile(_labels()["not_reader_words"], re.IGNORECASE)


def reader_title(title: Any) -> bool:
    """May a step ``title`` stand as the card's main sentence? Text, not blank, and free of
    :func:`_not_reader_words` (A-1: a title like «Ghi kết quả lên ticket → WF-W1-04 (4.1)»
    falls through to the tool's plain sentence instead of reaching the approver)."""
    return isinstance(title, str) and bool(title.strip()) and not _not_reader_words().search(title)


_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _fields_map(value: Any) -> dict[str, Any]:
    """The Jira ``fields`` argument as a map (it may arrive as its JSON text); ``{}`` otherwise."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return {str(k): v for k, v in value.items()} if isinstance(value, dict) else {}


def _value_text(value: Any) -> str:
    """One Jira field value as an approver reads it: an ISO date as dd/mm/yyyy, a
    ``{name|value|key}`` as that text, a list joined by ", ", an ``{id}`` with no name as its id."""
    if value is None or value == {} or value == []:
        return ""
    if isinstance(value, str):
        text = value.strip()
        date = _ISO_DATE.fullmatch(text)
        return f"{date[3]}/{date[2]}/{date[1]}" if date else text
    if isinstance(value, dict):
        for key in ("name", "value", "key", "id"):
            if value.get(key) not in (None, ""):
                return _value_text(value[key])
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return ", ".join(t for t in (_value_text(v) for v in value) if t)
    return str(value)


def _id_only(value: Any) -> bool:
    """The raw value is an option / user id and nothing else (``{id}`` or a list of them)."""
    items = value if isinstance(value, (list, tuple)) and value else [value]
    return all(isinstance(i, dict) and set(i) == {"id"} for i in items)


def _directory_name(ref: str) -> str | None:
    """The AgentOS username an email reference names (``directory_subject.subject_of``);
    ``None`` when the directory cannot say (unknown, ambiguous or unavailable)."""
    from ..directory_subject import subject_of
    from ..keycloak_client import DirectoryUnavailableError

    try:
        return subject_of(ref)
    except DirectoryUnavailableError:
        return None


def _field_shown(raw: Any, declared: Any) -> str:
    """One field's value on the card: the raw value as read, or — when the step declared a
    reading for it (``approval_values``) — that reading (an email becomes its AgentOS username,
    kept as the email when the directory cannot say). A raw value that is only an id shows the
    reading alone; any other raw value that differs from it follows in brackets."""
    text = _text(_value_text(raw))
    named = _value_text(declared)
    if not named:
        return text or EMPTY_VALUE
    if "@" in named:
        named = _directory_name(named) or named
    named = _text(named)
    if not text or _id_only(raw) or named == text:
        return named
    return f"{named} ({text})"


def _field_values(value: Any, labels: dict[str, Any], declared: dict[str, Any]) -> str:
    """``<name>: <value>`` of every written field joined by " · " — named fields first in
    ``field_ids`` order, then each unknown one as ``unknown_field`` (never its id)."""
    fields = _fields_map(value)
    known = labels["field_ids"]
    parts = [f"{name}: {_field_shown(fields[fid], declared.get(fid))}"
             for fid, name in known.items() if fid in fields]
    parts += [f"{labels['unknown_field']}: {_field_shown(v, None)}"
              for fid, v in fields.items() if fid not in known]
    return " · ".join(parts)


def _reader_lines(tool: dict[str, Any], arguments: dict[str, Any], shown: dict[str, Any],
                  labels: dict[str, Any], declared: dict[str, Any] | None = None) -> list[str]:
    """The sentences of one labeled row, from the RAW arguments (``shown`` = the masked,
    cut text of each; ``declared`` = the step's ``approval_values``): a line whose argument
    is absent or empty is left out."""
    lines = []
    for line in tool.get(LINES_KEY) or ():
        arg = line["arg"]
        if arguments.get(arg) in (None, "", {}, []):
            continue
        value = {"text": lambda: str(shown.get(arg, "")),
                 "field_values": lambda: _field_values(arguments[arg], labels, declared or {}),
                 "const": lambda: ""}[line["as"]]()
        text = line["text"]
        when = line.get("when")
        if when and str(arguments.get(when["arg"]) or "").startswith(when["prefix"]):
            text = when["text"]
        if value or line["as"] == "const":
            lines.append(text.replace("{}", value))
    return lines


def _text(value: Any) -> str:
    text = value if isinstance(value, str) else repr(value)
    text = _OBJECT_REF.sub(REF_MASK, text)
    if len(text) <= MAX_VALUE_CHARS:
        return text
    return text[:MAX_VALUE_CHARS - len(CUT_MARK)] + CUT_MARK


def describe_action(candidate: dict[str, Any], *, strategy: str | None, owner: str,
                    runner: str, browse_url: str, files: dict[str, str] | None = None,
                    previews: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """One card row (pure): tool, arguments, whose credential, ticket link. ``files`` =
    ``mcp_file_input.describe_file_inputs``: a file shows its name and size, not its ref.
    ``previews`` (``mcp_file_input.card_file_inputs``) ⇒ :data:`PREVIEW_FILES_KEY`, with
    the id, name and type only (the ref stays server side)."""
    files = files or {}
    arguments = candidate.get("arguments") or {}
    actor = actor_kind(strategy)
    key = next((str(arguments[k]) for k in _KEY_ARGS if arguments.get(k)), "")
    link = browse_url.replace("{key}", key) if key and "{key}" in browse_url else ""
    row = {"step_id": str(candidate.get("step_id") or ""), "server": candidate.get("server"),
            "tool": candidate.get("tool"), "conditional": bool(candidate.get("conditional")),
            "arguments": {FILE_ROW if k in files else str(k): files.get(k) or _text(v)
                          for k, v in arguments.items()},
            "actor": actor,
            "actor_name": {"owner": owner, "runner": runner,
                           "item": _item_actor_name(candidate)}.get(actor, ""),
            "ticket": key, "ticket_url": link}
    tool = _labels()["tools"].get(str(candidate.get("tool")))
    if tool:
        if tool.get(LABEL_KEY):
            row[LABEL_KEY] = tool[LABEL_KEY]
        declared = candidate.get(APPROVAL_VALUES_KEY)
        row[LINES_KEY] = _reader_lines(tool, arguments, row["arguments"], _labels(),
                                       declared if isinstance(declared, dict) else None)
    else:
        row[UNLABELED_KEY] = True  # no reader words declared: the raw row stays, visibly
        UNLABELED_TOTAL.labels(str(candidate.get("tool") or "")).inc()
    # One sentence, first that exists: the step's own card words, its title (only when it reads
    # as plain words — a title naming a system / internal code falls through), the tool's plain.
    title = candidate.get(_STEP_TITLE)
    row[ACTION_TEXT_KEY] = next((_text(w) for w in (candidate.get(_STEP_ACTION),
                                                    title if reader_title(title) else None,
                                                    (tool or {}).get("plain"))
                                 if isinstance(w, str) and w.strip()), "")
    cond = candidate.get(_STEP_CONDITION)
    row[CONDITION_TEXT_KEY] = _text(cond) if isinstance(cond, str) and cond.strip() else ""
    if strategy == "item_actor_pat" and str(candidate.get("actor") or "").strip():
        # #2156: the raw per-item reference of a PAT-attributed write, read by the decide
        # gate (``_approval_actor_ready``) — the same value ``actor_name`` already shows.
        row[ACTOR_REF_KEY] = str(candidate["actor"]).strip()
    if previews:
        row[PREVIEW_FILES_KEY] = [{k: p[k] for k in ("file_id", "filename", "content_type")}
                                  for p in previews]
    return row


def _item_actor_name(candidate: dict[str, Any]) -> str:
    """Who a per-item write is attributed to (``item_actor_pat``): the AgentOS username the
    item's reference names (an email ⇒ ``directory_subject.subject_of``), shown with the
    reference when they differ; the bare reference when the directory cannot say — the
    call itself fails closed then (spec ams-w1-03-monitor-pat-auto R-10/R-11)."""
    ref = str(candidate.get("actor") or "").strip()
    if not ref:
        return ""
    sub = _directory_name(ref)
    return ref if not sub or sub == ref else f"{sub} ({ref})"


def planned_actions(store: Any, run_id: str, candidates: list[dict]) -> list[dict[str, Any]]:
    """The card rows of ``run_id`` (the run's workflow decides each server's strategy)."""
    return plan_for_card(store, run_id, candidates)[0]


def attach_plan(payload: dict[str, Any], store: Any, run_id: str,
                candidates: list[dict], approval_step_id: str | None = None) -> None:
    """Put the card rows on ``payload`` (:data:`PLANNED_KEY`) and, when a row attaches a
    readable file, the server-side refs the approval file endpoint serves
    (:data:`PREVIEW_REFS_KEY`)."""
    rows, refs = plan_for_card(store, run_id, candidates, approval_step_id)
    payload[PLANNED_KEY] = rows
    if refs:
        payload[PREVIEW_REFS_KEY] = refs


def _reject_only_ids(definition: dict[str, Any], approval_step_id: str | None) -> set[str]:
    """The step ids the approval step ``approval_step_id`` lists in ``on_reject_steps`` — the
    one source of «runs only on a rejection» (the engine reads the same list)."""
    for step in definition.get("steps") or ():
        if isinstance(step, dict) and step.get("id") == approval_step_id:
            return {str(s) for s in step.get("on_reject_steps") or ()}
    return set()


def mark_reject_only(rows: list[dict[str, Any]], reject_only: set[str]) -> None:
    """Set :data:`ON_REJECT_KEY` on the rows of ``reject_only`` steps (a ``for_each`` child id
    is «<step>[<n>]»)."""
    for row in rows:
        if str(row.get("step_id")).split("[", 1)[0] in reject_only:
            row[ON_REJECT_KEY] = True


def plan_for_card(store: Any, run_id: str, candidates: list[dict],
                  approval_step_id: str | None = None
                  ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """``(card rows, {file_id: {"ref", "max_bytes"}})`` of ``run_id``. With the approval step
    id, a row of one of its ``on_reject_steps`` carries :data:`ON_REJECT_KEY` ``True``."""
    from services.api.config_integrations import get_ticket_browse_url

    from ..triggers.targets import worker_owner
    from .mcp_credentials_resolve import usage_strategies
    from .mcp_external_call import run_definition
    from .mcp_file_input import card_file_inputs

    run = store.get_run(run_id) or {}
    workflow_id, tenant_id = str(run.get("workflow_id") or ""), str(run.get("tenant_id") or "")
    with store._conn() as conn:
        strategies = usage_strategies(conn, tenant_id=tenant_id, workflow_id=workflow_id)
        executors = {i: _bound_executor(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                        candidate=c) for i, c in enumerate(candidates)
                     if strategies.get(str(c.get("server"))) == "skill_owner_secret"}
        files = [card_file_inputs(conn, tenant_id=tenant_id, server_key=str(c.get("server")),
                                  tool_name=str(c.get("tool")),
                                  arguments=c.get("arguments") or {}, run_id=run_id)
                 for c in candidates]
        reject_only = (_reject_only_ids(run_definition(conn, run_id)[0], approval_step_id)
                       if approval_step_id else set())
    owner = worker_owner(store, workflow_id)
    browse = get_ticket_browse_url()
    rows = [describe_action(c, strategy=strategies.get(str(c.get("server"))),
                            owner=executors.get(i) or owner,
                            runner=str(run.get("initiator") or ""), browse_url=browse,
                            files=files[i][0], previews=files[i][1])
            for i, c in enumerate(candidates)]
    mark_reject_only(rows, reject_only)
    refs = {p["file_id"]: {"ref": p["ref"], "max_bytes": p["max_bytes"]}
            for _, previews in files for p in previews}
    return rows, refs


def strip_server_only(row: Any) -> None:
    """Drop :data:`PREVIEW_REFS_KEY` from an approval row as READ (its ``payload`` and the raw
    ``payload_json`` the row also carries) — the one place every approval read passes
    (``Store._approval_view``: get / list / decide / run detail / chat cards), so no response
    ever carries a storage ref. Only :func:`held_refs` reads them."""
    if not isinstance(row, dict):
        return
    for key in ("payload", "payload_json"):
        value = row.get(key)
        if isinstance(value, dict):
            value.pop(PREVIEW_REFS_KEY, None)
        elif isinstance(value, str) and PREVIEW_REFS_KEY in value:
            parsed = row.get("payload")
            row[key] = json.dumps(parsed if isinstance(parsed, dict) else {}, ensure_ascii=False)


def held_refs(store: Any, approval_id: str) -> dict[str, Any]:
    """The server-side ``{file_id: {"ref", "max_bytes"}}`` of ``approval_id``, read straight
    from the row (the approval views strip them — :func:`strip_server_only`)."""
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        row = store._fetchone(conn, "SELECT payload_json FROM approvals WHERE approval_id=%s",
                              (approval_id,))
    raw = (row or {}).get("payload_json") if isinstance(row, dict) else None
    payload = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    refs = payload.get(PREVIEW_REFS_KEY) if isinstance(payload, dict) else None
    return refs if isinstance(refs, dict) else {}


class PreviewFileNotFound(LookupError):
    """The approval names no such file (or it can no longer be read) — the route's 404."""


def preview_file(store: Any, approval: dict[str, Any], file_id: str) -> tuple[bytes, str, str]:
    """``(bytes, filename, content_type)`` of one file a card row of ``approval`` attaches.

    Only an id listed in a row's :data:`PREVIEW_FILES_KEY` AND in the server-side
    :data:`PREVIEW_REFS_KEY` (:func:`held_refs`, read from the row) is read — never a ref built from the request; the read goes
    through the same door as the send (a run of the approval's chain wrote it, tenant +
    bucket + cap: ``mcp_file_input._read`` rules), capped at the tool's declared size and
    :data:`PREVIEW_MAX_BYTES`. The type is read off the bytes, else the row's. Anything
    else ⇒ :class:`PreviewFileNotFound` (no key, no reason leaks)."""
    from ..object_refs import RefError, read_ref_bytes
    from .mcp_file_input import _require_own_file, file_id_of, sniff_content_type

    payload = approval.get("payload") or {}
    listed = next((f for row in payload.get(PLANNED_KEY) or () if isinstance(row, dict)
                   for f in row.get(PREVIEW_FILES_KEY) or ()
                   if isinstance(f, dict) and f.get("file_id") == file_id), None)
    approval_id = str(approval.get("approval_id") or "")
    held = held_refs(store, approval_id).get(file_id) if listed and approval_id else None
    run_id = str(approval.get("run_id") or "")
    if not isinstance(held, dict) or not run_id or not isinstance(held.get("ref"), str) \
            or file_id_of(held["ref"].strip()) != file_id:
        raise PreviewFileNotFound(file_id)
    run = store.get_run(run_id) or {}
    tenant_id = str(run.get("tenant_id") or "")
    cap = min(int(held.get("max_bytes") or PREVIEW_MAX_BYTES), PREVIEW_MAX_BYTES)
    try:
        with store._conn() as conn:
            _require_own_file(conn, held.get("ref"), run_id=run_id, tenant_id=tenant_id)
        body = read_ref_bytes(held.get("ref"), max_bytes=cap, extra={"tenant_id": tenant_id},
                              kind="approval_preview")
    except RefError as exc:
        raise PreviewFileNotFound(file_id) from exc
    ctype = sniff_content_type(body) or str(listed.get("content_type") or "")
    return body, str(listed.get("filename") or "tệp"), ctype or "application/octet-stream"


def _bound_executor(conn: Any, *, tenant_id: str, workflow_id: str,
                    candidate: dict) -> str | None:
    """Whose credential a ``skill_owner_secret`` row will present: the bound credential's
    owner — the workflow owner, or the admin who bound their own (spec
    approver-executor-split R-11/R-5) — read through THE resolver the call uses. ``None``
    when the usage is not bound yet (the run refuses it at call time; the card then names
    the workflow owner, who must bind it)."""
    from .mcp_credentials_resolve import CredentialUnavailable, resolve_owner_credential

    try:
        return resolve_owner_credential(
            conn, tenant_id=tenant_id, server_key=str(candidate.get("server") or ""),
            usage_id=str(candidate.get("step_id") or "") or None,
            workflow_id=workflow_id or None).owner_sub
    except CredentialUnavailable:
        return None
