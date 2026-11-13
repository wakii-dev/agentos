"""The ``/kb/chat`` door for employees AND the regression-replay identity (kb-learning-loop R-3).

``POST /kb/chat`` is ``kb.read`` (every employee). The nightly replay asks the SAME door
as the tenant's runtime service identity (``knowledge.kb_regression_identity``): a
SERVICE principal whose verified token carries the optional client scope
``kb-regression-replay`` and a tenant. Such a principal is admitted with the reserved
actor ``kb-replay:<tenant>`` as its username (the conversation owner, and the marker
``kb_answer_frames.refuse`` uses to keep replay turns out of the unanswered backlog) and
no roles, groups or departments — it widens nothing.

Everything else is the ordinary gate: a human token, or a service token WITHOUT the
scope, goes through ``require_permission("kb.read")`` unchanged (deny-by-default).
"""
from __future__ import annotations

import dataclasses
import logging

from fastapi import Depends

from .auth import Principal, current_principal, require_permission

logger = logging.getLogger("agentos.api.kb_replay_principal")

_kb_read = require_permission("kb.read")


def replay_principal(p: Principal) -> Principal | None:
    """The replay identity ``p`` stands for, or ``None`` when ``p`` is not the replay."""
    from services.runtime.knowledge.kb_regression_identity import REPLAY_SCOPE, replay_actor

    if not (p.is_service and REPLAY_SCOPE in p.scopes and p.tenant_id):
        return None
    return dataclasses.replace(p, username=replay_actor(p.tenant_id), roles=[], groups=[],
                               departments=[], worker_id=None)


def kb_chat_principal(p: Principal = Depends(current_principal)) -> Principal:
    """``kb.read`` — or the tenant's regression-replay service identity."""
    replay = replay_principal(p)
    if replay is not None:
        logger.info("kb chat: regression replay turn for tenant %s", replay.tenant_id)
        return replay
    return _kb_read(p)


__all__ = ["kb_chat_principal", "replay_principal"]
