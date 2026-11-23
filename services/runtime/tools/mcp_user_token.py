"""The requesting person's token for a run, kept in the canonical vault.

A tool server configured with ``token_strategy="user"`` must see the REQUESTING
PERSON's credential, so the company system applies its own authorisation to the
real human instead of to a shared platform identity (R-8b; the passthrough
itself stays **unverified** until the company SSO metadata lands — plan OQ-8).

The problem that needs one home: the token is known at the moment the person
confirms (an HTTP request on the API) and it is needed later, on a worker, when
the activity dials the server. The two obvious shortcuts are both wrong:

* **put it in the run inputs** — ``runs.inputs_json`` is persisted, snapshotted
  into audit payloads and read by anything that inspects a run. That stores a
  live credential at rest in plain data (rules.md §9).
* **mint a platform token instead** — silently changes WHO the call is made as,
  which is the one thing ``token_strategy="user"`` exists to pin down.

So it goes where every other secret in this platform goes: the session vault
(Fernet at rest) through :mod:`services.runtime.api_credentials` — no second
secret store — under a RUN-SCOPED key with a short TTL. The key convention lives
HERE so the writer (the chat dispatch) and the reader (the ``mcp_call``
activity) cannot drift.
"""
from __future__ import annotations

import logging
from typing import Any

from ..api_credentials import cache_access_token, load_cached_token, op_ref

logger = logging.getLogger("agentos.runtime.tools.mcp_user_token")

#: Pseudo-worker segment of the vault key. Not a real worker id — the credential
#: belongs to the RUN, which is why the second segment is the run id.
TOKEN_OWNER = "mcp_user"

#: The ``variant`` that separates this slot from an OAuth2 token cached for the
#: same op by ``api_fetch``: different thing, different key, never reused.
TOKEN_VARIANT = "principal"

#: How long the credential may sit in the vault. Long enough for a run that
#: waits for a manager (the approval barrier parks the run), short enough that a
#: forgotten token expires on its own. The vault enforces it, not a sweeper.
DEFAULT_TTL_SECONDS = 24 * 60 * 60

#: The service identity the slot is bound to and read as when the run has NO owning
#: digital worker — a chat MCP tool plan (``ai/mcp_chat_plan.compile_tool_plan``) or a
#: portal run of a workflow with no worker both carry ``worker_id=None``. The vault only
#: lets a service caller read a slot BOUND to its worker id, so an unbound slot was
#: unreadable and every ``user``-strategy call failed ``reason=auth`` (run_647a081c…,
#: 2026-10-27). Same pattern as ``session_vault._VENDOR_SERVICE_ID``; the key stays
#: run-scoped and tenant-gated, so this widens nothing beyond the run that stored it.
REQUESTER_SERVICE_ID = "system-mcp-requester"


def _slot_identity(worker_id: str | None) -> str:
    """The worker id the slot is bound to / read as — one rule for both sides."""
    return (worker_id or "").strip() or REQUESTER_SERVICE_ID


def token_op_ref(run_id: str) -> str:
    """Vault ``op_ref`` for a run's requester token (one definition, two sides)."""
    ref = (run_id or "").strip()
    if not ref:
        raise ValueError("a run id is required to key the requester's token")
    return op_ref(TOKEN_OWNER, ref)


def store_user_token(
    vault: Any, *, tenant_id: str, run_id: str, token: str,
    ttl_seconds: int = DEFAULT_TTL_SECONDS, actor: str | None = None,
    worker_id: str | None = None,
) -> str:
    """Put the requester's token in the vault for ``run_id``. Returns the key.

    ``worker_id`` BINDS the slot to the digital worker that owns the run, which
    is what lets the activity read it as a service caller; a run with no owning
    worker binds :data:`REQUESTER_SERVICE_ID` instead (never an unbound slot).

    Raises on an empty token or a vault failure: a run that is going to need the
    person's credential must fail NOW, where the caller can report it, rather
    than half-way through with "missing credential" after side effects started.
    """
    return cache_access_token(
        vault, tenant_id=tenant_id, op_ref=token_op_ref(run_id), token=token,
        ttl_seconds=ttl_seconds, actor=actor, variant=TOKEN_VARIANT,
        worker_id=_slot_identity(worker_id),
    )


def _own_slot(vault: Any, *, tenant_id: str, run_id: str, worker_id: str | None) -> str | None:
    try:
        return load_cached_token(
            vault, tenant_id=tenant_id, op_ref=token_op_ref(run_id),
            variant=TOKEN_VARIANT,
            # A worker reads as a SERVICE caller: its authority is the
            # worker↔session binding written above plus the tenant scope, not a
            # human role (``session_vault.get``). Without this the read is
            # judged as a human whose actor does not match the owner → denied.
            caller_kind="service", caller_worker_id=_slot_identity(worker_id))
    except Exception as exc:  # noqa: BLE001 - absence is a normal answer here
        logger.warning("requester token lookup failed (run=%s): %s", run_id, exc)
        return None


def load_user_token(vault: Any, *, tenant_id: str, run_id: str,
                    worker_id: str | None = None, store: Any = None,
                    actor: str | None = None) -> str | None:
    """The requester's token for ``run_id``, or ``None`` when absent/expired.

    ``None`` (never a platform fallback) so the hub's ``user`` strategy fails
    closed with a message naming the tool, instead of calling a system of record
    under the wrong identity.

    A HANDOFF child is minted with no slot of its own (nobody holds the person's
    request at that moment), so when the run's own slot is empty and ``store`` +
    ``actor`` are given, the slot of the nearest ancestor (``runs.parent_run_id``, at
    most ``handoff.MAX_CHAIN_DEPTH`` hops — the whole chain, across a #2373 boundary) is read instead — only an ancestor of the SAME
    tenant that acts for the SAME ``actor`` and whose bearer is still live (#2374). No
    match ⇒ ``None`` as before (the step parks ``awaiting_login``). Nothing is copied.
    """
    if vault is None or not run_id:
        return None
    own = _own_slot(vault, tenant_id=tenant_id, run_id=run_id, worker_id=worker_id)
    if own or store is None or not actor:
        return own
    return _lineage_slot(vault, store, tenant_id=tenant_id, run_id=run_id, actor=actor)


def _lineage_slot(vault: Any, store: Any, *, tenant_id: str, run_id: str,
                  actor: str) -> str | None:
    from ..activities.handoff import MAX_CHAIN_DEPTH, _inputs_of, _run_row, acting_subject
    from .mcp_person_session import bearer_expired

    try:
        row = _run_row(store, run_id)
        cursor = row.get("parent_run_id") if row else None
        seen = {run_id}
        for _ in range(MAX_CHAIN_DEPTH + 1):
            if not cursor or cursor in seen:
                return None
            seen.add(cursor)
            anc = _run_row(store, cursor)
            if (anc is None or str(anc.get("tenant_id") or "") != tenant_id
                    or acting_subject(anc) != actor):
                return None
            # the slot is bound to the worker the ANCESTOR ran under (its stamped input)
            worker = _inputs_of(anc.get("inputs_json")).get("worker_id") or None
            token = _own_slot(vault, tenant_id=tenant_id, run_id=cursor, worker_id=worker)
            if token and not bearer_expired(token):
                return token
            cursor = anc.get("parent_run_id")
    except Exception as exc:  # noqa: BLE001 - lineage is best-effort; absence ⇒ old behaviour
        logger.warning("requester token lineage lookup failed (run=%s): %s", run_id, exc)
    return None


#: Variant prefix of an APPROVER's bearer for one approval of the run (spec
#: mcp-aegis-jira-confluence R-11: an ``approver_pat`` step acts as its approver). Same
#: run-scoped key, a different slot per approval — never the requester's slot.
APPROVER_VARIANT_PREFIX = "approver:"


def approver_variant(approval_id: str) -> str:
    ref = (approval_id or "").strip()
    if not ref:
        raise ValueError("an approval id is required to key the approver's token")
    return f"{APPROVER_VARIANT_PREFIX}{ref}"


def store_approver_token(
    vault: Any, *, tenant_id: str, run_id: str, approval_id: str, token: str,
    actor: str | None = None, worker_id: str | None = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> str:
    """Vault the approver's bearer for ``(run_id, approval_id)``; worker-bound like the
    requester's slot. Raises on an empty token / vault failure (caller decides)."""
    return cache_access_token(
        vault, tenant_id=tenant_id, op_ref=token_op_ref(run_id), token=token,
        ttl_seconds=ttl_seconds, actor=actor, variant=approver_variant(approval_id),
        worker_id=worker_id)


def load_approver_token(vault: Any, *, tenant_id: str, run_id: str, approval_id: str,
                        worker_id: str | None = None) -> str | None:
    """The approver's bearer for ``(run_id, approval_id)``, or ``None`` (absent/expired)."""
    if vault is None or not run_id or not approval_id:
        return None
    try:
        return load_cached_token(
            vault, tenant_id=tenant_id, op_ref=token_op_ref(run_id),
            variant=approver_variant(approval_id), caller_kind="service",
            caller_worker_id=worker_id)
    except Exception as exc:  # noqa: BLE001 - absence is a normal answer here
        logger.warning("approver token lookup failed (run=%s): %s", run_id, exc)
        return None


#: Variant prefix of the PER-ITEM acting person's SSO bearer (spec ams-inc-03-1-aegis R-3,
#: ADR-0103 ``item_actor_sso``): one slot per (tenant, run, person) — e.g. a ticket's Monitor.
#: Same run-scoped key and TTL; never the requester's or an approver's slot.
ACTOR_VARIANT_PREFIX = "actor:"


def actor_variant(person: str) -> str:
    ref = (person or "").strip()
    if not ref:
        raise ValueError("a person is required to key the item actor's token")
    return f"{ACTOR_VARIANT_PREFIX}{ref}"


def store_actor_token(
    vault: Any, *, tenant_id: str, run_id: str, person: str, token: str,
    actor: str | None = None, worker_id: str | None = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> str:
    """Vault ``person``'s bearer for ``run_id`` (their own item slot), worker-bound like the
    approver's slot. Raises on an empty token / vault failure (caller decides)."""
    return cache_access_token(
        vault, tenant_id=tenant_id, op_ref=token_op_ref(run_id), token=token,
        ttl_seconds=ttl_seconds, actor=actor or person, variant=actor_variant(person),
        worker_id=worker_id)


def load_actor_token(vault: Any, *, tenant_id: str, run_id: str, person: str,
                     worker_id: str | None = None) -> str | None:
    """``person``'s item-actor bearer for ``run_id``, or ``None`` (absent/expired)."""
    if vault is None or not run_id or not (person or "").strip():
        return None
    try:
        return load_cached_token(
            vault, tenant_id=tenant_id, op_ref=token_op_ref(run_id),
            variant=actor_variant(person), caller_kind="service",
            caller_worker_id=worker_id)
    except Exception as exc:  # noqa: BLE001 - absence is a normal answer here
        logger.warning("item actor token lookup failed (run=%s): %s", run_id, exc)
        return None


__all__ = [
    "ACTOR_VARIANT_PREFIX",
    "APPROVER_VARIANT_PREFIX",
    "DEFAULT_TTL_SECONDS",
    "REQUESTER_SERVICE_ID",
    "TOKEN_OWNER",
    "TOKEN_VARIANT",
    "actor_variant",
    "approver_variant",
    "load_actor_token",
    "load_approver_token",
    "store_actor_token",
    "load_user_token",
    "store_approver_token",
    "store_user_token",
    "token_op_ref",
]
