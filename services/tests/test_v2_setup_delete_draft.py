"""TD-0399 — ``DELETE /v2/teach/{sid}`` composes the REAL draft-delete handler.

It imported ``delete_draft`` from ``routes_teams_drafts``, which has no such symbol,
so every call raised ``ImportError`` (→ 500). The handler lives in
``routes_teams_draft_delete``.
"""
from __future__ import annotations

import asyncio


def test_v2_delete_draft_forwards_to_the_real_handler(monkeypatch):
    from services.api import routes_teams_draft_delete, routes_v2_setup
    from services.api.auth import Principal

    calls = []

    async def fake_delete(session_id, p):
        calls.append((session_id, p.username))
        return {"ok": True, "session_id": session_id}

    monkeypatch.setattr(routes_teams_draft_delete, "delete_draft", fake_delete)
    p = Principal(username="finance.lead", email="", name="", roles=[], groups=[],
                  tenant_id="fptshop")
    out = asyncio.run(routes_v2_setup.v2_delete_draft("sess_1", p))
    assert out == {"ok": True, "session_id": "sess_1"}
    assert calls == [("sess_1", "finance.lead")]
