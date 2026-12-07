"""Is the person a per-item write is attributed to ready to act? (#2156 + #2259, specs
ams-w1-02-aegis D-6 / R-11…R-14 and ams-w1-02-single-card D-3 / R-7).

Harness components: **Validation** (the write's precondition is checked BEFORE the approver
commits) + **Governance** (the approval stays ``pending`` — the existing «Chờ duyệt» state —
until that person registers their PAT; nobody's PAT is borrowed).

A card row (``payload.planned_actions``, ``tools/approval_preview.describe_action``) of a
``item_actor_pat`` write carries ``actor_ref`` — the raw reference the call resolves (e.g. a
ticket's Monitor email) as it was when the card was made. Two readings of "who acts":

* LIST — :func:`with_actor_readiness`: ``GET /approvals`` rows gain ``actor_readiness`` =
  ``{ready, missing: [{actor, system, system_label}], reject_blocked}`` from the STORED
  ``actor_ref``, computed on every read (never stored). ``reject_blocked`` is the decide
  gate's own rule for «Từ chối» (:func:`reject_writes_as_item`) — the UI locks the button on
  it, never on ``ready`` alone. Absent when the card has no such row. No ticket is read here.
* DECISION — :func:`refuse_if_actor_not_ready`: ``POST /approvals/{id}/decide`` is refused
  (409 ``APPROVAL_ACTOR_NOT_READY``) BEFORE anything is written — ``approved`` always,
  ``rejected`` only when a step of the approval's ``on_reject_steps`` writes through an
  ``item_actor_pat`` server (review P2-4: a reject that writes nothing as that person is never
  blocked). The person checked is the CURRENT acting person, by the rule the run's own
  re-read steps follow (contract ``actor_source``, declared as DATA on the approval step —
  this module knows no input, tool or field name):

  1. the approval has an amendment of ``actor_source.input`` ⇒ that username;
  2. else the ticket re-read NOW (``read_tool``/``read_arg``/``read_field`` with the key of
     ``item_input``); the ticket naming nobody ⇒ the run's handed-over ``input`` value;
  3. the username → ``resolve_tool``/``resolve_arg``/``resolve_field`` (the directory
     identity) and only then the PAT check — a raw username never reaches ``subject_of``;
  4. anything undetermined (no ``actor_source``, a tool refusing / silent, nothing resolved)
     ⇒ the STORED ``actor_ref`` of that row (the #2156 gate, never "skip the check").

  Every tool call goes through the shared MCP read door (``mcp_options.call_read``, the one
  the card's pickers use) on a server of the write row's system; no HTTP of its own.
* CARD-AS-OFFERED — :func:`refuse_card_if_actor_not_ready`: the sync twin ``decide_refusal``
  runs on every chat-transcript read; it checks the stored refs only (no ticket read).

The directory not answering is not "missing" (AD-W2-13): that pair is skipped, the run-time
read stays fail-closed. Generic for every workflow; knows no use case (G0).
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Mapping

log = logging.getLogger(__name__)

#: The ``GET /approvals`` row key (read live, never persisted).
READINESS_KEY = "actor_readiness"
#: The approval-step key that declares where the acting person comes from (#2259 P1-1/P1-4).
ACTOR_SOURCE_KEY = "actor_source"
ACTOR_SOURCE_FIELDS = ("input", "item_input", "read_tool", "read_arg", "read_field",
                       "resolve_tool", "resolve_arg", "resolve_field")
_PAT_ROW_ACTOR = "item"
_ITEM_STRATEGY = "item_actor_pat"


def _item_rows(appr: Mapping[str, Any]) -> list[tuple[str, str, str, str]]:
    """``(actor_ref, server, shown name, ticket key)`` of each PAT-attributed row of a
    PENDING approval; ``[]`` for any other approval or row (nothing to check)."""
    from services.runtime.tools.approval_preview import ACTOR_REF_KEY, PLANNED_KEY

    payload = appr.get("payload")
    if str(appr.get("status") or "") != "pending" or not isinstance(payload, Mapping):
        return []
    view = payload.get("ticket_view")
    view_key = str(view.get("issue_key") or "").strip() if isinstance(view, Mapping) else ""
    out: list[tuple[str, str, str, str]] = []
    for row in payload.get(PLANNED_KEY) or ():
        if not isinstance(row, Mapping) or row.get("actor") != _PAT_ROW_ACTOR:
            continue
        ref = str(row.get(ACTOR_REF_KEY) or "").strip()
        server = str(row.get("server") or "").strip()
        if not ref or not server:
            continue  # a blank actor is the for_each fallback's business, not the PAT's
        out.append((ref, server, str(row.get("actor_name") or "").strip() or ref,
                    str(row.get("ticket") or "").strip() or view_key))
    return out


def _distinct(pairs: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str, str]] = []
    for ref, server, shown in pairs:
        if (ref, server) not in seen:
            seen.add((ref, server))
            out.append((ref, server, shown))
    return out


def _pairs(appr: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """``(actor_ref, server, shown name)`` per distinct STORED pair of a PENDING approval."""
    return _distinct([(ref, server, shown) for ref, server, shown, _key in _item_rows(appr)])


def _run_of(store: Any, appr: Mapping[str, Any]) -> dict:
    return (store.get_run(str(appr["run_id"])) or {}) if appr.get("run_id") else {}


def _tenant_of(store: Any, appr: Mapping[str, Any]) -> str:
    """The run's tenant — the one the card rows were resolved in (``plan_for_card``)."""
    return str(_run_of(store, appr).get("tenant_id") or appr.get("tenant_id") or "")


def _definition(store: Any, run: Mapping[str, Any]) -> dict:
    """The definition THIS run executes (pinned version, else live; ``{}`` when none)."""
    from services.runtime.workflow_versions.runtime_load import definition_for_activity

    if not run.get("run_id"):
        return {}
    definition, _src = definition_for_activity(
        store, str(run.get("workflow_id") or ""), run_id=str(run["run_id"]))
    return definition if isinstance(definition, Mapping) else {}


def _approval_step(definition: Mapping[str, Any], step_id: str) -> Mapping[str, Any]:
    return next((s for s in definition.get("steps") or ()
                 if isinstance(s, Mapping) and str(s.get("id")) == step_id), {})


@dataclass(frozen=True)
class ActorSource:
    """The approval step's ``actor_source`` (contract #2259): names only, no values."""
    input: str
    item_input: str
    read_tool: str
    read_arg: str
    read_field: str
    resolve_tool: str
    resolve_arg: str
    resolve_field: str


def actor_source_of(step: Mapping[str, Any]) -> ActorSource | None:
    """The step's :data:`ACTOR_SOURCE_KEY` when every field is a non-empty string, else
    ``None`` (absent ⇒ rule 4; malformed ⇒ rule 4 + a warning, never a guessed name)."""
    raw = step.get(ACTOR_SOURCE_KEY)
    if raw is None:
        return None
    values = {k: raw.get(k) for k in ACTOR_SOURCE_FIELDS} if isinstance(raw, Mapping) else {}
    if not values or not all(isinstance(v, str) and v.strip() for v in values.values()):
        log.warning("approval step %s: malformed %s ignored", step.get("id"), ACTOR_SOURCE_KEY)
        return None
    return ActorSource(**{k: str(v).strip() for k, v in values.items()})


def reject_writes_as_item(store: Any, *, tenant_id: str, workflow_id: str,
                          definition: Mapping[str, Any], step_id: str) -> bool:
    """Whether a step of ``step_id``'s ``on_reject_steps`` calls a server this workflow's
    usages reach with ``item_actor_pat`` — the ONLY case a «Từ chối» needs that person's PAT
    (review P2-4). Usages are read through ``definition_usages`` (THE "which step calls which
    server" reading) and strategies through ``usage_strategies``."""
    from services.runtime.ai.mcp_step import McpStepError
    from services.runtime.reject_steps import reject_step_ids
    from services.runtime.tools.mcp_credentials_resolve import definition_usages, usage_strategies

    ids = set(reject_step_ids(_approval_step(definition, step_id)))
    if not ids or not tenant_id:
        return False
    try:
        servers = {str(u["server_key"]) for u in definition_usages(dict(definition))
                   if str(u.get("usage_id")) in ids}
    except McpStepError as exc:  # an unbuildable definition never ran its reject steps
        log.warning("approval step %s: reject usages unreadable (%s)", step_id, exc)
        return False
    if not servers:
        return False
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary, read-only
        strategies = usage_strategies(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    return any(strategies.get(s) == _ITEM_STRATEGY for s in servers)


def _gaps(store: Any, tenant_id: str, pairs: list[tuple[str, str, str]],
          memo: dict | None = None) -> list[dict[str, str]]:
    """Who of ``pairs`` has no PAT usable unattended, ``[{actor, system, system_label}]``.
    ``memo`` (one list read, spec approvals-pagination-expiry R-8): ``(tenant, ref, server)``
    -> ``{system, system_label}`` or ``None`` (ready / directory silent), so a person shared
    by many cards is checked once per read."""
    memo = {} if memo is None else memo
    missing: list[dict[str, str]] = []
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary, read-only
        for ref, server, shown in pairs:
            key = (tenant_id, ref, server)
            if key not in memo:
                memo[key] = _gap_of(conn, tenant_id, ref, server)
            if memo[key] is None:
                continue
            gap = {"actor": shown, **memo[key]}
            if gap not in missing:  # two servers of one system => one PAT to register
                missing.append(gap)
    return missing


def _gap_of(conn: Any, tenant_id: str, ref: str, server: str) -> dict[str, str] | None:
    """``{system, system_label}`` when ``ref`` has no usable PAT on ``server``, else ``None``."""
    from services.runtime.keycloak_client import DirectoryUnavailableError
    from services.runtime.tools.mcp_person_pat import actor_can_comment, system_label, system_of

    try:
        if actor_can_comment(conn, tenant_id=tenant_id, person=ref, server_key=server):
            return None
    except DirectoryUnavailableError:
        return None  # AD-W2-13: unknown is not missing
    system = system_of(conn, tenant_id=tenant_id, server_key=server)
    return {"system": system,
            "system_label": system_label(conn, tenant_id=tenant_id, system=system)}


def actor_gaps(store: Any, appr: Mapping[str, Any],
               memo: dict | None = None) -> list[dict[str, str]] | None:
    """Who is not ready by the STORED refs, ``[{actor, system, system_label}]`` (``[]`` = all
    ready); ``None`` when the approval has nothing to check."""
    pairs = _pairs(appr)
    tenant_id = _tenant_of(store, appr) if pairs else ""
    if not pairs or not tenant_id:
        return None
    return _gaps(store, tenant_id, pairs, memo)


def _reject_blocked(store: Any, appr: Mapping[str, Any], gaps: list[dict[str, str]]) -> bool:
    if not gaps:
        return False
    run = _run_of(store, appr)
    return reject_writes_as_item(
        store, tenant_id=str(run.get("tenant_id") or ""),
        workflow_id=str(run.get("workflow_id") or ""), definition=_definition(store, run),
        step_id=str(appr.get("step_id") or ""))


def with_actor_readiness(store: Any, rows: list[dict]) -> list[dict]:
    """``rows`` with :data:`READINESS_KEY` on each pending row that has something to check."""
    out: list[dict] = []
    memo: dict = {}  # one check per (tenant, person, server) for the whole list (R-8)
    for row in rows:
        if str(row.get("status") or "") != "pending":
            out.append(row)  # decided rows have nothing to check (R-8)
            continue
        gaps = actor_gaps(store, row, memo)
        out.append(row if gaps is None else {**row, READINESS_KEY: {
            "ready": not gaps, "missing": gaps,
            "reject_blocked": _reject_blocked(store, row, gaps)}})
    return out


# ── the current acting person (decision time) ────────────────────────────────────────

@dataclass
class _Decision:
    """What one decision reads once: the run, its definition, who decides, and the answers
    already fetched (one call per (tool, argument, server))."""
    store: Any
    appr: Mapping[str, Any]
    run: Mapping[str, Any]
    definition: Mapping[str, Any]
    token: str | None
    sub: str
    answers: dict

    @property
    def tenant_id(self) -> str:
        return str(self.run.get("tenant_id") or "")


async def _read_field(d: _Decision, write_server: str, tool: str, args: dict[str, str],
                      field: str) -> str | None:
    """``field`` of ``tool``'s answer, called through ``mcp_options.call_read`` on a server
    of ``write_server``'s system that lists ``tool`` (the write server first), as the
    approver (or the workflow owner's bound credential for a ``skill_owner_secret`` server,
    exactly like the card's pickers). ``None`` = no answer (no such server, a refusal, a
    silent system); ``""`` = answered without that field."""
    cache_key = (tool, tuple(sorted(args.items())), write_server)
    if cache_key in d.answers:
        return d.answers[cache_key]
    from services.runtime.db_async import options_connection
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import (
        OptionsSourceError, call_read, owner_usage, server_serving_read)
    from services.runtime.workers.membership import worker_of_run

    run_id, workflow_id = str(d.run.get("run_id") or ""), str(d.run.get("workflow_id") or "")
    answer: str | None = None
    try:
        # off-loop acquire/release + the shared choices limit (#2711); the run's worker is read
        # on THIS connection — never a second acquire while this one is held
        async with options_connection(d.store) as conn:
            server = server_serving_read(conn, tenant_id=d.tenant_id,
                                         write_server=write_server, tool=tool)
            usage = owner_usage(conn, tenant_id=d.tenant_id, workflow_id=workflow_id,
                                run_id=run_id, definition=d.definition,
                                approval_step=str(d.appr.get("step_id") or ""), server=server)
            outcome = await call_read(
                conn, tenant_id=d.tenant_id, server=server, tool=tool, arguments=dict(args),
                principal_token=d.token, principal_sub=d.sub,
                worker_id=worker_of_run(conn, run_id) or None, usage=usage)
        output = outcome.output if isinstance(outcome.output, Mapping) else {}
        answer = str(output.get(field) or "").strip()
    except (OptionsSourceError, McpCallError) as exc:
        log.warning("approval %s: %s not answered (%s)", d.appr.get("approval_id"), tool,
                    type(exc).__name__)
    d.answers[cache_key] = answer
    return answer


def _chosen(d: _Decision, src: ActorSource, amendments: Mapping[str, Any] | None) -> str:
    """Rule 1: the value of ``src.input`` the approver set on the card — this decision's
    amendment, else the newest earlier amendment of this approval; ``""`` when none."""
    from services.runtime.approval_amendments import amended_values, rows_for

    value = (amendments or {}).get(src.input)
    if value is None:
        value = amended_values(rows_for(
            d.store, approval_id=str(d.appr.get("approval_id") or ""))).get(src.input)
    return str(value or "").strip()


async def _current_actor(d: _Decision, src: ActorSource, chosen: str, server: str,
                         row_key: str) -> str | None:
    """The identity (``resolve_field``) the write row on ``server`` acts as NOW — rules 1–3;
    ``None`` when it cannot be told (rule 4: the caller keeps the stored ``actor_ref``)."""
    username = chosen
    if not username:
        inputs = d.run.get("inputs") if isinstance(d.run.get("inputs"), Mapping) else {}
        key = str(inputs.get(src.item_input) or "").strip() or row_key
        if not key:
            return None
        named = await _read_field(d, server, src.read_tool, {src.read_arg: key}, src.read_field)
        if named is None:
            return None
        username = named or str(inputs.get(src.input) or "").strip()  # rule 2: handed over
    if not username:
        return None
    resolved = await _read_field(d, server, src.resolve_tool, {src.resolve_arg: username},
                                 src.resolve_field)
    return resolved or None  # rule 3: never the raw username


async def _current_pairs(d: _Decision, *, amendments: Mapping[str, Any] | None
                         ) -> list[tuple[str, str, str]]:
    """``(actor, server, shown)`` of the acting person per write row: the CURRENT one when the
    approval step declares ``actor_source`` and it can be told, else the STORED one."""
    rows = _item_rows(d.appr)
    src = actor_source_of(_approval_step(d.definition, str(d.appr.get("step_id") or "")))
    if src is None:
        return _distinct([(ref, server, shown) for ref, server, shown, _k in rows])
    chosen = await asyncio.to_thread(_chosen, d, src, amendments)
    pairs: list[tuple[str, str, str]] = []
    for ref, server, shown, key in rows:
        actor = await _current_actor(d, src, chosen, server, key)
        pairs.append((actor, server, actor) if actor else (ref, server, shown))
    return _distinct(pairs)


def _sentence(missing: list[dict[str, str]], status: str) -> tuple[str, str]:
    people = ", ".join(f"{m['actor']} ({m['system_label']})" for m in missing)
    verb_vi, verb_en = (("từ chối", "reject") if status == "rejected"
                        else ("duyệt", "approve"))
    return (f"Chưa {verb_vi} được: Monitor đứng tên các lần ghi chưa đăng ký PAT kèm đồng ý "
            f"tự động ghi — {people}.",
            f"Cannot {verb_en} yet: the Monitor the writes act as has no PAT with the "
            f"unattended-write consent — {people}.")


def _refuse(missing: list[dict[str, str]], approval_id: str, status: str) -> None:
    from services.runtime.tools.mcp_person_pat import CONNECTIONS_LABEL

    from .errors import workflow_problem

    detail, detail_en = _sentence(missing, status)
    raise workflow_problem(
        "APPROVAL_ACTOR_NOT_READY", detail=detail, detail_en=detail_en,
        resolution=(f"Nhờ người đó vào «{CONNECTIONS_LABEL}», đăng ký PAT và tick đồng ý tự "
                    "động ghi; phiếu vẫn ở «Chờ duyệt», đăng ký xong thì quyết lại. Hoặc đổi "
                    "Monitor ở ô sửa của phiếu."),
        resolution_en=("Ask that person to open «My connections», register the PAT and tick "
                       "the unattended-write consent; the request stays pending — decide it "
                       "again once that is done. Or change the Monitor in the request's "
                       "fields."),
        scope="approvals", phase="approval", resource_id=approval_id,
        extensions={"reason": "actor_not_ready", "missing": missing})


async def refuse_if_actor_not_ready(store: Any, appr: Mapping[str, Any], approval_id: str, *,
                                    status: str = "approved",
                                    amendments: Mapping[str, Any] | None = None,
                                    token: str | None = None, sub: str = "") -> None:
    """409 ``APPROVAL_ACTOR_NOT_READY`` when deciding ``appr`` would write as an acting person
    with no usable PAT: ``approved`` always, ``rejected`` only when its reject steps write as
    that person (:func:`reject_writes_as_item`); a no-op for any other status or a card with
    no PAT-attributed row."""
    if status not in ("approved", "rejected") or not _item_rows(appr):
        return
    run = await asyncio.to_thread(_run_of, store, appr)  # sync DB reads: off the loop (#2711)
    tenant_id = str(run.get("tenant_id") or appr.get("tenant_id") or "")
    if not tenant_id:
        return
    d = _Decision(store=store, appr=appr, run=run,
                  definition=await asyncio.to_thread(_definition, store, run),
                  token=token, sub=sub, answers={})
    if status == "rejected" and not await asyncio.to_thread(
            reject_writes_as_item, store, tenant_id=tenant_id,
            workflow_id=str(run.get("workflow_id") or ""), definition=d.definition,
            step_id=str(appr.get("step_id") or "")):
        return
    pairs = await _current_pairs(d, amendments=amendments)
    missing = await asyncio.to_thread(_gaps, store, tenant_id, pairs) if pairs else []
    if missing:
        _refuse(missing, approval_id, status)


def refuse_card_if_actor_not_ready(store: Any, appr: Mapping[str, Any],
                                   approval_id: str) -> None:
    """The sync twin for the chat card's «Đồng ý» (``decide_refusal``, run on every transcript
    read): the STORED refs, no ticket read; a no-op when there is nothing to check."""
    missing = actor_gaps(store, appr)
    if missing:
        _refuse(missing, approval_id, "approved")


__all__ = ["ACTOR_SOURCE_FIELDS", "ACTOR_SOURCE_KEY", "READINESS_KEY", "ActorSource",
           "actor_gaps", "actor_source_of", "refuse_card_if_actor_not_ready",
           "refuse_if_actor_not_ready", "reject_writes_as_item", "with_actor_readiness"]
