"""Who asks the KB chatbot during a regression replay (spec kb-learning-loop R-3).

Harness component: **Security** (identity) feeding **Validation** (the replay). The
nightly replay must go through the REAL chat door (``POST /kb/chat``: auth, quota,
admission, kill switch, guard in/out, redaction, retrieval, verifier, SSE) — never an
in-process shortcut. A worker has no employee to log in as, so it asks as the tenant's
own platform identity:

* **token** — the tenant's runtime confidential client ``agentos-runtime-<tenant>``
  (client-credentials, ``chain`` claim, ``agentos-api`` audience — the identity the worker
  already uses for session reads, ``runtime_session_client``), minted with the OPTIONAL
  client scope :data:`REPLAY_SCOPE`. A default runtime token does not carry the scope, so
  no other worker call can reach the chatbot with it (same pattern as
  ``tools.mcp_external_identity.EXTERNAL_SCOPE``).
* **API side** — ``services.api._kb_replay_principal`` admits ONLY a service principal
  whose verified token carries :data:`REPLAY_SCOPE` and a tenant, and hands the turn the
  reserved actor :func:`replay_actor` (``kb-replay:<tenant>``). An IdP identity can never
  carry that prefix (``auth._refuse_reserved_username``), so a human cannot pose as the
  replay.
* **not an employee** — a replay turn is the platform asking itself: it must never be
  filed in the unanswered backlog it was built from (``kb_answer_frames.refuse`` checks
  :func:`is_replay_actor`), or every night would add up to 300 duplicate rows.

Fidelity limit (documented, by design of OQ-2): the replay asks the REDACTED question
with no department/role of the original employee (the backlog stores neither), so a
case whose answer depends on the asker's department replays as a department-less ask.
"""
from __future__ import annotations

#: Keycloak OPTIONAL client scope on every ``agentos-runtime-<tenant>`` client. Its
#: presence in the token's ``scope`` claim is what the API admits.
REPLAY_SCOPE = "kb-regression-replay"
#: Reserved ``user_sub`` prefix of a replay turn (never an IdP username).
REPLAY_ACTOR_PREFIX = "kb-replay:"


def replay_actor(tenant_id: str) -> str:
    """The conversation owner of a replay turn for ``tenant_id``."""
    if not tenant_id:
        raise ValueError("kb regression replay: tenant is required (fail-closed)")
    return f"{REPLAY_ACTOR_PREFIX}{tenant_id}"


def is_replay_actor(user_sub: str | None) -> bool:
    return str(user_sub or "").startswith(REPLAY_ACTOR_PREFIX)


__all__ = ["REPLAY_ACTOR_PREFIX", "REPLAY_SCOPE", "is_replay_actor", "replay_actor"]
