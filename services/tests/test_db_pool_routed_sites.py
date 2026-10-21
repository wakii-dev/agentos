"""TD-0274 — sites routed through ``services.runtime.db_pool.pooled_connection``.

Pins that the converted call sites no longer open raw ``psycopg.connect(`` and that
the builder-v3 citation lookup scopes (and returns) its connection instead of
leaking a never-closed raw connection.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_CONVERTED = (
    "services/api/routes_notification.py",
    "services/api/routes_onboarding.py",
    "services/api/teams_chat_store.py",
    "services/runtime/memory/maintenance.py",
)


@pytest.mark.parametrize("rel", _CONVERTED)
def test_converted_site_has_no_raw_connect(rel: str) -> None:
    src = (_ROOT / rel).read_text(encoding="utf-8")
    assert "psycopg.connect(" not in src
    assert "pooled_connection" in src


def test_retrieve_citations_scopes_its_connection(monkeypatch) -> None:
    from services.api import _builder_v3_helpers as helpers
    from services.runtime import db_pool
    from services.runtime.knowledge import retrieve

    events: list[str] = []
    fake_conn = object()

    @contextmanager
    def _recording_pool(dsn: str):
        events.append(f"enter:{dsn}")
        yield fake_conn
        events.append("exit")

    seen: dict = {}

    def _fake_retrieve(self, query, top_k=10, top_n=3):
        seen["conn"] = self.conn
        return [{"chunk_id": "c1", "text": "t", "score": 0.5, "metadata": {"source": "s"}}]

    class _Store:
        dsn = "postgresql://u@h/db"

    monkeypatch.setattr(db_pool, "pooled_connection", _recording_pool)
    monkeypatch.setattr(retrieve.KnowledgeRetriever, "retrieve", _fake_retrieve)
    monkeypatch.setattr("services.api.app.get_store", lambda: _Store())

    out = helpers.retrieve_citations("tenant-a", "q")
    assert out == [{"chunk_id": "c1", "text": "t", "score": 0.5, "source": "s"}]
    assert seen["conn"] is fake_conn
    assert events == ["enter:postgresql://u@h/db", "exit"]
