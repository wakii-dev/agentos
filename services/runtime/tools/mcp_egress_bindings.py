"""Bind an approval to the external content it lets out (spec mcp-external-gateway R-6, T-10).

Harness component (rules.md §0): **Governance**. The egress guard (``mcp_egress_guard``)
lets an external WRITE leave only when an APPROVED approval of the run, decided by a
person, carries an ``egress_bindings`` entry for that step with the SAME content hash.
This module writes those entries when the approval is CREATED, so what the approver sees
is exactly what may be sent; content changed afterwards no longer matches (blocked).

Two halves, split by the Temporal determinism rule:

* :func:`egress_candidates` — PURE (no I/O, sandbox-safe, called in the workflow body):
  every ``mcp_call`` WRITE step downstream of the approval whose arguments resolve
  against the blackboard NOW. An argument that cannot be resolved yet is not a candidate
  ⇒ that write will be blocked ``approval_missing`` at send time (fail-closed).
* :func:`bindings_for` — in the ``record_governed_approval_step`` activity: keeps the
  candidates whose server is in the external zone (the registry is the one source) and
  turns each into ``mcp_egress_guard.approval_binding`` with its ``external_content``
  flag (untrusted lineage, T-7), which the approval card shows as "nội dung từ bên ngoài".
"""
from __future__ import annotations

from typing import Any, Callable

#: The approval payload key the workflow body fills and the activity consumes (never
#: persisted: the activity replaces it with ``egress_bindings``).
CANDIDATES_KEY = "_egress_candidates"
#: The approval payload key of the bindings (defined HERE, the sandbox-safe module the
#: workflow body imports; ``mcp_egress_guard.BINDINGS_KEY`` re-exports it).
BINDINGS_KEY = "egress_bindings"
_MCP_ACTIVITY = "mcp_call"
#: A candidate built for ONE ``for_each`` item (display only): the card shows each item's
#: write (ticket, text, who it is attributed to), but such a row never becomes an egress
#: binding — a per-item external write stays as it was (spec ams-w1-03-monitor-pat-auto R-11).
ITEM_FLAG = "for_each_item"
#: #2511: the Temporal patch under which a downstream write whose guard is ALREADY settled
#: false (every step it reads ran before the card) is left off the card.
SETTLED_GUARD_PATCH = "approval-card-settled-guard-v1"
#: The Temporal patch under which a downstream write whose guard contradicts the card's own
#: guard (:func:`..specs.guard_algebra.contradicts`) is left off the card.
CONTRADICT_GUARD_PATCH = "approval-card-contradict-guard-v1"


#: The step's own words for the approval card, carried on its candidate row (spec
#: approval-ux-wave-3 A-1 / A-2): ``approval_text`` = the sentence of what the write does,
#: ``approval_condition`` = when it may not happen, ``title`` = the author's step title.
CARD_WORD_KEYS = ("title", "approval_text", "approval_condition")
#: The step key naming, per written field id, the value the approver should READ for it
#: (``{field_id: "${…}"}``, e.g. a PL name for an option id): carried on the candidate as
#: :data:`APPROVAL_VALUES_KEY`, resolved like the arguments (spec approval-card-concise R-3).
APPROVAL_VALUES_KEY = "approval_values"


def _card_words(step: dict) -> dict[str, str]:
    """The non-empty :data:`CARD_WORD_KEYS` of ``step`` (pure; text only)."""
    return {k: step[k].strip() for k in CARD_WORD_KEYS
            if isinstance(step.get(k), str) and step[k].strip()}


def _approval_values(step: dict, vars_: dict[str, Any],
                     resolve: Callable[..., Any]) -> dict[str, Any]:
    """``{APPROVAL_VALUES_KEY: {field_id: resolved value}}`` of ``step`` — a value that cannot be
    resolved now is left out (the card then shows the raw argument value); no key when the step
    declares none or declares a non-mapping (pure)."""
    resolved = _resolved_arguments(step.get(APPROVAL_VALUES_KEY), vars_, resolve)
    return {APPROVAL_VALUES_KEY: resolved} if resolved else {}


def _descendants(steps: list[dict], root: str) -> set[str]:
    children: dict[str, set[str]] = {}
    for s in steps:
        for parent in s.get("depends_on") or []:
            children.setdefault(str(parent), set()).add(str(s.get("id")))
    seen: set[str] = set()
    frontier = [root]
    while frontier:
        for child in children.get(frontier.pop(), set()) - seen:
            seen.add(child)
            frontier.append(child)
    return seen


def settled_false(step: dict, step_ids: set[str], below: set[str],
                  vars_: dict[str, Any], frozen: set[str] = frozenset()) -> bool:
    """#2511: ``step``'s guard is ALREADY false at the card, so the step will be skipped and the
    card does not list it (a W1-01 «nhờ … làm rõ: .» comment that is never posted). Settled only
    when EVERY root name the guard reads (``guard_algebra.referenced_roots``: dotted or bare) is a
    step that ran before the approval, none below it and none in ``frozen`` — the steps the
    card's editable inputs re-run (``approval_amendments.dependent_steps``), since the approver
    may still change them (review !836 P1: a bare input / re-run step never settles). A guard
    that cannot be evaluated is NOT settled (the row stays, «Chỉ chạy khi…»)."""
    guard = step.get("guard")
    if not guard:
        return False
    from ..specs.guard import eval_guard_tristate
    from ..specs.guard_algebra import referenced_roots

    roots = referenced_roots(str(guard))
    if not roots or any(r not in step_ids or r in below or r in frozen or r not in vars_
                        for r in roots):
        return False
    return eval_guard_tristate(str(guard), vars_) is False


def _frozen(steps: list[dict], approval_step_id: str) -> set[str]:
    """The pre-approval steps the card's editable inputs would re-run (never settled)."""
    from ..approval_amendments import dependent_steps, editable_entries

    card = next((s for s in steps if str(s.get("id")) == str(approval_step_id)), {})
    names = set(editable_entries(card))
    return ({str(s.get("id")) for s in dependent_steps(steps, approval_step_id, names)}
            | names) if names else set()


def egress_candidates(steps: list[dict], approval_step_id: str, vars_: dict[str, Any],
                      resolve: Callable[..., Any], *,
                      drop_settled: bool = False,
                      drop_contradicted: bool = False) -> list[dict[str, Any]]:
    """Downstream ``mcp_call`` writes with their arguments resolved now (pure).
    ``drop_settled`` (#2511, :data:`SETTLED_GUARD_PATCH`): leave off a write whose guard is
    already false (:func:`settled_false`).
    ``drop_contradicted`` (:data:`CONTRADICT_GUARD_PATCH`): leave off a write whose guard
    contradicts the card's own guard (``guard_algebra.contradicts``). A card is open only while
    its guard is true, and after an approver edits an input that guard is checked again
    (``approval_amendments.own_guard`` / ``recheck_problem``), so a write needing the opposite
    cannot run after this card. A card with no guard to re-check (``own_guard`` is ``None``,
    e.g. ``amend_recheck_guard: false``) drops nothing."""
    steps = [s for s in steps or [] if isinstance(s, dict)]
    below = _descendants(steps, str(approval_step_id))
    step_ids = {str(s.get("id")) for s in steps}
    frozen = _frozen(steps, approval_step_id) if drop_settled else set()
    card_guard = _card_guard(steps, approval_step_id) if drop_contradicted else None
    out: list[dict[str, Any]] = []
    for step in steps:
        inputs = step.get("inputs") or {}
        if (str(step.get("id")) not in below or step.get("activity") != _MCP_ACTIVITY
                or inputs.get("compiled_effects") == "read"):
            continue
        if card_guard and _contradicts(card_guard, step.get("guard")):
            continue
        if drop_settled and settled_false(step, step_ids, below, vars_, frozen):
            continue
        if step.get("for_each"):  # one row per item, resolved with the item in scope
            out += _item_candidates(step, inputs, vars_, resolve)
            continue
        try:
            arguments = resolve(inputs.get("arguments") or {}, vars_, fail_loud=True)
        except Exception:  # noqa: BLE001 - unresolvable now ⇒ no binding ⇒ blocked later
            continue
        if isinstance(arguments, dict):
            out.append({"step_id": str(step["id"]), "server": str(inputs.get("server") or ""),
                        "conditional": bool(step.get("guard")),
                        "tool": str(inputs.get("tool") or ""), "arguments": arguments,
                        **_card_words(step), **_approval_values(step, vars_, resolve)})
    return out


def _card_guard(steps: list[dict], approval_step_id: str) -> str | None:
    """The guard the card re-checks after an amendment (``approval_amendments.own_guard``)."""
    from ..approval_amendments import own_guard

    card = next((s for s in steps if str(s.get("id")) == str(approval_step_id)), None)
    guard = own_guard(card) if card is not None else None
    return guard if isinstance(guard, str) and guard.strip() else None


def _contradicts(card_guard: str, guard: Any) -> bool:
    from ..specs.guard_algebra import contradicts

    return isinstance(guard, str) and contradicts(card_guard, guard)


def _item_candidates(step: dict, inputs: dict, vars_: dict[str, Any],
                     resolve: Callable[..., Any]) -> list[dict[str, Any]]:
    """The rows of a ``for_each`` write: each item's resolved arguments and its acting
    person (``for_each.actor_from``, ``step_for_each.actor_sub_of``) — the same reading the
    child call makes. Pure (the workflow body calls it). A list that cannot be resolved yet
    gives no rows; an ARGUMENT that cannot be resolved yet (e.g. an id a later step picks)
    is left off its row, so the row still names the ticket and who the write is attributed
    to (#2156: the card checks that person's PAT before the decision). Nothing is sent here."""
    from ..step_for_each import actor_sub_of, child_id, item_var, resolve_items

    try:
        items = resolve_items(step, vars_, resolve)
    except Exception:  # noqa: BLE001 - unresolvable now ⇒ no rows (display only)
        return []
    as_var, out = item_var(step), []
    for index, item in enumerate(items):
        scope = {**vars_, as_var: item}
        arguments = _resolved_arguments(inputs.get("arguments"), scope, resolve)
        if isinstance(arguments, dict):
            out.append({"step_id": child_id(str(step["id"]), index),
                        "server": str(inputs.get("server") or ""),
                        "conditional": bool(step.get("guard")),
                        "tool": str(inputs.get("tool") or ""), "arguments": arguments,
                        "actor": actor_sub_of(step, item) or "", ITEM_FLAG: True,
                        **_card_words(step), **_approval_values(step, scope, resolve)})
    return out


def _resolved_arguments(raw: Any, vars_: dict[str, Any],
                        resolve: Callable[..., Any]) -> dict[str, Any] | None:
    """``raw`` (a step's ``arguments``) with each top-level argument resolved now; one that
    cannot be resolved yet is dropped (display only — the call resolves it itself later).
    ``None`` when ``raw`` is not a mapping."""
    if not isinstance(raw, dict):
        return {} if raw is None else None
    out: dict[str, Any] = {}
    for key, value in raw.items():
        try:
            out[key] = resolve(value, vars_, fail_loud=True)
        except Exception:  # noqa: BLE001 - not resolvable before the decision
            continue
    return out


def strip_authored(payload: dict[str, Any]) -> dict[str, Any]:
    """The authored approval payload without the keys only the platform may write
    (``egress_bindings`` and the candidates): an author cannot pre-approve content (A2).
    Pure — called in the workflow body and again in the activity."""
    return {k: v for k, v in (payload or {}).items() if k not in (BINDINGS_KEY, CANDIDATES_KEY)}


def bound_account(conn, *, tenant_id: str, server_key: str, usage_id: str | None,
                  run_id: str | None, credential_id: str | None = None) -> dict[str, Any] | None:
    """``{credential_id, account_ref}`` of the vendor connection THIS usage sends as — the
    same resolver as the send (``resolve_owner_credential``). Part of the hashed content on
    both sides, so a rebind between approval and send is ``content_changed`` (A7).
    Not resolvable (no binding yet) ⇒ ``None``: the hash then differs from the send-time one
    and the write is blocked (fail-closed)."""
    from .mcp_credentials_resolve import CredentialUnavailable, resolve_owner_credential
    from .mcp_external_call import _credential_row

    if not credential_id:
        try:
            credential_id = resolve_owner_credential(
                conn, tenant_id=tenant_id, server_key=server_key, usage_id=usage_id,
                run_id=run_id).credential_id
        except CredentialUnavailable:
            return None
    row = _credential_row(conn, tenant_id=tenant_id, credential_id=credential_id)
    return {"credential_id": str(credential_id), "account_ref": row.get("account_ref")}


def _audience(conn, server_key: str, tool_name: str) -> str | None:
    """The tool's audience from its ACTIVE vendor profile (unknown ⇒ ``public``, the
    egress guard's own reading); no profile/tool entry ⇒ ``None`` (omitted on the card)."""
    from .mcp_egress_guard import ToolEgressPolicy
    from .vendor_profiles import get_profile

    row = get_profile(conn, server_key)
    if not row or row.get("status") != "active":
        return None
    tool = ((row.get("profile") or {}).get("tools") or {}).get(tool_name)
    return ToolEgressPolicy.from_profile_tool(tool).audience if isinstance(tool, dict) else None


def bindings_for(conn, *, tenant_id: str, run_id: str,
                 candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ``egress_bindings`` of an approval: one per EXTERNAL-zone candidate, carrying
    the resolved arguments (display-capped), the tool audience and the hash over the full
    arguments + the bound vendor connection (``approval_binding``)."""
    from .mcp_egress_guard import approval_binding
    from .mcp_external_call import egress_untrusted_sources, run_definition, zone_lookup
    from .mcp_provenance import EXTERNAL_ZONE

    if not candidates:
        return []
    zone_of = zone_lookup(conn, tenant_id)
    definition, _ = run_definition(conn, run_id)
    out = []
    for cand in candidates:
        if cand.get(ITEM_FLAG) or zone_of(cand["server"]) != EXTERNAL_ZONE:
            continue
        out.append(approval_binding(
            step_id=cand["step_id"], server_key=cand["server"], tool_name=cand["tool"],
            arguments=cand["arguments"],
            untrusted_sources=egress_untrusted_sources(definition, run_id, cand["step_id"],
                                                       zone_of),
            audience=_audience(conn, cand["server"], cand["tool"]),
            account=bound_account(conn, tenant_id=tenant_id, server_key=cand["server"],
                                  usage_id=cand["step_id"], run_id=run_id)))
    return out


__all__ = ["APPROVAL_VALUES_KEY", "BINDINGS_KEY", "CANDIDATES_KEY", "CONTRADICT_GUARD_PATCH",
           "bindings_for", "bound_account", "egress_candidates", "strip_authored"]
