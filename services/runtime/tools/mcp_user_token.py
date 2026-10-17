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
    is what lets the activity read it as a service caller.

    Raises on an empty token or a vault failure: a run that is going to need the
    person's credential must fail NOW, where the caller can report it, rather
    than half-way through with "missing credential" after side effects started.
    """
    return cache_access_token(
        vault, tenant_id=tenant_id, op_ref=token_op_ref(run_id), token=token,
        ttl_seconds=ttl_seconds, actor=actor, variant=TOKEN_VARIANT,
        worker_id=worker_id,
    )


def load_user_token(vault: Any, *, tenant_id: str, run_id: str,
                    worker_id: str | None = None) -> str | None:
    """The requester's token for ``run_id``, or ``None`` when absent/expired.

    ``None`` (never a platform fallback) so the hub's ``user`` strategy fails
    closed with a message naming the tool, instead of calling a system of record
    under the wrong identity.
    """
    if vault is None or not run_id:
        return None
    try:
        return load_cached_token(
            vault, tenant_id=tenant_id, op_ref=token_op_ref(run_id),
            variant=TOKEN_VARIANT,
            # A worker reads as a SERVICE caller: its authority is the
            # worker↔session binding written above plus the tenant scope, not a
            # human role (``session_vault.get``). Without this the read is
            # judged as a human whose actor does not match the owner → denied.
            caller_kind="service", caller_worker_id=worker_id)
    except Exception as exc:  # noqa: BLE001 - absence is a normal answer here
        logger.warning("requester token lookup failed (run=%s): %s", run_id, exc)
        return None


__all__ = [
    "DEFAULT_TTL_SECONDS",
    "TOKEN_OWNER",
    "TOKEN_VARIANT",
    "load_user_token",
    "store_user_token",
    "token_op_ref",
]
