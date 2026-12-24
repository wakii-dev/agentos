"""Shared mocks cho harness tests — tách khỏi test_harness (guardrail 981 LOC, tk_922d6a407d)."""
from __future__ import annotations

import pytest

from services.api import bot_detail, harness, harness_watch


def _mock_expander(monkeypatch: pytest.MonkeyPatch, counter: list) -> None:
    """Mock orca mutate: taskCreate trả id tăng dần; ghi lại mọi call."""

    async def fake_mutate(method: str, params: dict) -> dict:
        counter.append((method, params))
        if method == "orchestration.taskCreate":
            n = sum(1 for m, _ in counter if m == "orchestration.taskCreate")
            return {"task": {"id": f"task_h{n}", "task_title": params.get("taskTitle", ""),
                             "status": "pending", "run_id": "run_h_org"}}
        return {}

    async def fake_identity() -> str:
        return "term_portal"

    class FakeClient:
        async def call(self, method: str, params: dict, timeout_s: int = 8) -> dict:
            if method == "agent.list":  # naming-ignore: tên method/key RPC của orca
                return {"agents": [{"orcaSessionId": "sess_bot1", "title": "bot 1"}]}  # naming-ignore: tên method/key RPC của orca
            return {}

    monkeypatch.setattr(harness, "_mutate", fake_mutate)
    monkeypatch.setattr(harness, "_portal_identity", fake_identity)
    monkeypatch.setattr(harness, "get_client", lambda: FakeClient())
    monkeypatch.setattr(harness_watch, "_mutate", fake_mutate)
    monkeypatch.setattr(harness_watch, "_portal_identity", fake_identity)
    # (tk_922d6a407d) expander tách module — patch seam của nó nữa
    from services.api import harness_expand
    monkeypatch.setattr(harness_expand, "_mutate", fake_mutate)
    monkeypatch.setattr(harness_expand, "_portal_identity", fake_identity)
    # đường serial quickfix đọc orchestration db sqlite — mock rỗng cho deterministic
    monkeypatch.setattr(harness_watch, "_ro_rows", lambda *_a, **_k: [])

