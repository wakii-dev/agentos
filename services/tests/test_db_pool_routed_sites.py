"""TD-0274 — every app connection carries the ``db_pool`` session timeouts.

1. A repo-wide AST scan fails on any raw ``psycopg.connect`` in ``services/`` outside
   an explicit, reasoned allowlist; app code must use ``db_pool.pooled_connection`` or
   ``db_pool.direct_connect`` (both built on ``_connect_kwargs``).
2. Each converted site, run against real PG, opens a session whose
   ``idle_in_transaction_session_timeout`` / ``statement_timeout`` are the configured ones.
3. The builder-v3 helpers scope (and return) their connections instead of leaking them.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SERVICES = _ROOT / "services"

# path (relative to repo root) or directory prefix ending in "/" -> reason.
_ALLOWED_RAW_CONNECT: dict[str, str] = {
    "services/runtime/db_pool.py": "the canonical implementation (direct_connect)",
    "services/runtime/migrate.py": "migration entrypoint sets its own lock_timeout; "
    "app statement/idle timeouts must not abort DDL",
    "services/runtime/etl_v2/job.py": "one-shot v2->v3 ETL CLI over two DSNs; long bulk copies",
    "services/runtime/knowledge/reembed.py": "operator CLI main (offline re-embed sweep)",
    "services/runtime/knowledge/faq_clean.py": "operator CLI main (offline FAQ clean)",
    "services/runtime/knowledge/fact_normalize.py": "operator CLI main (offline normalize)",
    "services/runtime/ai/eval/kb_bakeoff.py": "offline eval runner",
    "services/runtime/ai/eval/kb_tool_calc.py": "offline eval runner",
    "services/runtime/ai/eval/kb_faq_golden_source.py": "offline eval runner",
    "services/runtime/ai/eval/intent_golden_run.py": "offline eval runner",
    "services/runtime/ai/eval/run_retrieval_eval.py": "offline eval runner (long sweeps)",
    "services/runtime/ai/eval/kb_uat_ready.py": "offline eval/UAT readiness tool",
    "services/runtime/ai/eval/kb_golden_synth.py": "offline golden synthesis tool",
    "services/tests/": "test harness (admin DSNs, clone/template DBs, fixtures)",
}


def _is_raw_connect(node: ast.AST) -> bool:
    """``psycopg.connect(...)`` / ``psycopg.Connection.connect(...)`` / a bare
    ``connect(...)`` imported from psycopg (checked by the caller)."""
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    if isinstance(f, ast.Attribute) and f.attr == "connect":
        base = f.value
        if isinstance(base, ast.Name) and base.id == "psycopg":
            return True
        if (isinstance(base, ast.Attribute) and base.attr == "Connection"
                and isinstance(base.value, ast.Name) and base.value.id == "psycopg"):
            return True
    return False


def _raw_connect_lines(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    bare = {
        (a.asname or a.name)
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module == "psycopg"
        for a in n.names if a.name == "connect"
    }
    hits = []
    for n in ast.walk(tree):
        if _is_raw_connect(n) or (
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in bare
        ):
            hits.append(n.lineno)
    return sorted(hits)


def _allowed(rel: str) -> bool:
    return any(rel == k or (k.endswith("/") and rel.startswith(k)) for k in _ALLOWED_RAW_CONNECT)


def _scan() -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for path in _SERVICES.rglob("*.py"):
        if "node_modules" in path.parts or ".venv" in path.parts:
            continue
        lines = _raw_connect_lines(path)
        if lines:
            found[path.relative_to(_ROOT).as_posix()] = lines
    return found


def test_no_raw_psycopg_connect_outside_allowlist() -> None:
    offenders = {rel: lines for rel, lines in _scan().items() if not _allowed(rel)}
    assert not offenders, (
        "raw psycopg.connect bypasses the db_pool session timeouts (TD-0274) — use "
        f"db_pool.pooled_connection / db_pool.direct_connect: {offenders}"
    )


def test_allowlist_has_no_stale_file_entries() -> None:
    """Ratchet: a file entry whose raw connect is gone must leave the allowlist."""
    found = _scan()
    stale = [k for k in _ALLOWED_RAW_CONNECT if not k.endswith("/") and k not in found]
    assert not stale, f"remove stale allowlist entries: {stale}"


def test_scan_detects_every_raw_connect_shape(tmp_path) -> None:
    src = tmp_path / "m.py"
    src.write_text(
        "import psycopg\nfrom psycopg import connect as c\n"
        "psycopg.connect('x')\npsycopg.Connection.connect('x')\nc('x')\n",
        encoding="utf-8",
    )
    assert _raw_connect_lines(src) == [3, 4, 5]


def test_direct_connect_refuses_options_override() -> None:
    from services.runtime.db_pool import direct_connect

    with pytest.raises(ValueError):
        direct_connect("postgresql://u@h/db", options="-c statement_timeout=0")


# ── real-PG session settings per converted site ───────────────────────────────

_IDLE_MS = 54321
_STMT_MS = 43210


@pytest.fixture
def session_spy(monkeypatch):
    """Configure distinctive timeouts and record, for every ``psycopg.connect`` the
    code under test makes, what the NEW backend session reports via ``SHOW``."""
    import psycopg

    monkeypatch.setenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", str(_IDLE_MS))
    monkeypatch.setenv("AGENTOS_DB_STATEMENT_TIMEOUT_MS", str(_STMT_MS))
    real = psycopg.connect
    seen: list[tuple[str, str]] = []

    def _spy(*args, **kwargs):
        conn = real(*args, **kwargs)
        with conn.cursor() as cur:
            vals = []
            for guc in ("idle_in_transaction_session_timeout", "statement_timeout"):
                cur.execute(f"SHOW {guc}")
                row = cur.fetchone()
                vals.append(row[guc] if isinstance(row, dict) else row[0])
        conn.rollback()  # leave the session exactly as the caller would get it
        seen.append(tuple(vals))
        return conn

    monkeypatch.setattr(psycopg, "connect", _spy)
    return seen


_EXPECTED = (f"{_IDLE_MS}ms", f"{_STMT_MS}ms")


def _dsn() -> str:
    from services.api.config import get_db_url

    return get_db_url()


def _vault_conn():
    from services.tests._vault_real import load_real_vault_class

    vault = object.__new__(load_real_vault_class())  # conftest swaps in a double
    vault._dsn = _dsn()
    return vault._conn()


def _teams_store_conn():
    from services.api.teams_session_store import TeamsSessionStore

    return TeamsSessionStore(_dsn())._conn()


def _worker_memory_conn():
    from services.runtime import worker_activities

    return worker_activities._connect_memory(_dsn())


def _workers_db_conn():
    from services.runtime.workers import db

    return db.connect(_dsn())


def _notifications_conn():
    from services.notifications import recipients

    return recipients._get_conn()


@pytest.mark.parametrize("opener", [
    _vault_conn, _teams_store_conn, _worker_memory_conn, _workers_db_conn,
    _notifications_conn,
])
def test_converted_site_session_has_timeouts(session_spy, opener) -> None:
    conn = opener()
    try:
        assert session_spy == [_EXPECTED]
        # existing per-site semantics preserved: dict rows, explicit transactions
        assert conn.execute("SELECT 1 AS one").fetchone() == {"one": 1}
        assert conn.autocommit is False
    finally:
        conn.close()


def test_ai_team_audit_sessions_have_timeouts(session_spy) -> None:
    from services.runtime.ai import ai_team_audit as audit

    eid = audit.record_audit_event(tenant_id="td0274", session_id="s1", action="probe")
    assert eid is not None
    rows = audit.get_audit_events("td0274", "s1")
    assert [r["id"] for r in rows] == [eid]
    audit._reset_audit_events()
    assert session_spy == [_EXPECTED] * 3


def test_builder_memory_store_session_has_timeouts_and_is_scoped(monkeypatch) -> None:
    """The builder memory store's connection carries the timeouts and is returned
    (not leaked) when the ``with`` block exits."""
    from services.api import _builder_v3_helpers as helpers
    from services.runtime import db_pool

    monkeypatch.setenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", str(_IDLE_MS))
    monkeypatch.setenv("AGENTOS_DB_STATEMENT_TIMEOUT_MS", str(_STMT_MS))
    db_pool.close_all_pools()  # a pool cached by an earlier test holds old kwargs
    try:
        with helpers.get_memory_store("td0274") as mem:
            got = tuple(
                mem.conn.execute(f"SHOW {g}").fetchone()[g]
                for g in ("idle_in_transaction_session_timeout", "statement_timeout")
            )
            conn = mem.conn
        assert got == _EXPECTED
        assert conn.closed or conn.info.transaction_status.name == "IDLE"
    finally:
        db_pool.close_all_pools()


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


def test_get_memory_store_scopes_its_connection(monkeypatch) -> None:
    from services.api import _builder_v3_helpers as helpers
    from services.runtime import db_pool

    events: list[str] = []

    @contextmanager
    def _recording_pool(dsn: str):
        events.append("enter")
        yield object()
        events.append("exit")

    class _Store:
        dsn = "postgresql://u@h/db"

    monkeypatch.setattr(db_pool, "pooled_connection", _recording_pool)
    monkeypatch.setattr("services.api.app.get_store", lambda: _Store())

    with helpers.get_memory_store("tenant-a") as mem:
        assert mem.tenant_id == "tenant-a"
        assert events == ["enter"]
    assert events == ["enter", "exit"]
