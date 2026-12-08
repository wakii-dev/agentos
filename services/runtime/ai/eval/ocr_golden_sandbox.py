"""OCR golden runner — the process sandbox: production code, no writes, no app boot.

The runner (:mod:`.ocr_golden_run`) calls the production functions unchanged
(``_ref_document.read_document``, op ``extract``). Those functions WRITE on the way: the
OCR page image to the platform bucket (``pdf_ocr._store_page_image``), every model call to
``ai_invocations`` (``audit.record_ai_invocation`` → ``Store()``, whose constructor runs the
migrations). And a tenant-flag read on every gated model call
(``config_flag_overrides._tenant_flag_override``) does ``from services.api.app import
get_store`` — importing the FastAPI app boots it: ``Store()`` migrate + seed (S1 incident
§6.3). The doors below keep the reads real and stop every write, each one LOUD:

* :class:`ReadOnlyStore` — the ``tenant_config`` / KB-settings reads, on a connection that
  is ``default_transaction_read_only`` (Postgres refuses any write) with a statement
  timeout and autocommit (no transaction held across a sleep: S1 incident §6.2). Bound
  through the worker's own door ``kb_settings_store.bind_store`` and offered to the
  flag readers as ``services.api.app.get_store`` by :class:`_AppFacade`, which has NOTHING
  else: any other attribute of the app, or a real import of ``services.api.app`` /
  ``services.api._app_bootstrap``, raises :class:`SandboxViolation`;
* ``migrations.ensure_schema`` — raises :class:`SandboxViolation` (no ``Store()`` here);
* ``services.infra.s3_client.get_s3_client`` — the ONE object-store gateway, wrapped so
  ``put_object`` is recorded and NOT sent (the model still gets the same data-URI built
  from the same bytes); every other write op raises;
* ``audit.record_ai_invocation`` — recorded in memory (feature, status, tokens,
  latency) for K6 / K7 instead of an ``ai_invocations`` row;
* ``object_refs.read_ref_bytes`` — the golden bytes, behind the same tenant-scope check.

:class:`SandboxViolation` is a ``BaseException`` on purpose: the flag readers swallow
``Exception`` (fail-open to env/default), which would turn a refused import into a
silent drift from production. It ends the run instead.

The right-tier fix (the flag readers resolving the store through a bound store like
``kb_settings_store`` does, never importing the app) lives outside this eval — see the
T-1 handoff "Cần lane khác".
"""
from __future__ import annotations

import contextvars
import importlib.abc
import sys
import threading
import types
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

#: Session guards set first on every connection the runner opens (read only, bounded).
SESSION_GUARDS = ("SET default_transaction_read_only = on", "SET statement_timeout = '15s'",
                  "SET idle_in_transaction_session_timeout = '20s'")
_APP_MODULES = ("services.api.app", "services.api._app_bootstrap")
_S3_WRITE_OPS = frozenset({"delete_object", "delete_objects", "copy_object", "create_bucket",
                           "upload_fileobj", "upload_file", "put_bucket_policy",
                           "create_multipart_upload", "put_object_tagging"})
_CALLS: contextvars.ContextVar[list | None] = contextvars.ContextVar("ocr_golden_calls",
                                                                    default=None)


class SandboxViolation(BaseException):  # noqa: N818 — a BaseException so no handler eats it
    """The production path tried to boot the app, migrate, or write outside the sandbox."""


class ReadOnlyStore:
    """The ``_conn`` / ``_fetchone`` / ``_fetchall`` surface the config readers use."""

    dialect = "postgres"

    def __init__(self, dsn: str):
        if not dsn.startswith(("postgresql://", "postgres://")):
            raise SandboxViolation("ReadOnlyStore needs a postgresql:// DSN")
        self.dsn = dsn

    @contextmanager
    def _conn(self) -> Iterator[Any]:
        from psycopg.rows import dict_row

        from services.runtime.db_pool import direct_connect  # THE unpooled connect

        con = direct_connect(self.dsn, row_factory=dict_row, autocommit=True)
        try:
            for statement in SESSION_GUARDS:
                con.execute(statement)
            yield con
        finally:
            con.close()

    def _exec(self, con: Any, sql: str, params: tuple = ()) -> Any:
        cur = con.cursor()
        cur.execute(sql.replace("?", "%s"), params)
        return cur

    def _fetchone(self, con: Any, sql: str, params: tuple = ()) -> Any:
        return self._exec(con, sql, params).fetchone()

    def _fetchall(self, con: Any, sql: str, params: tuple = ()) -> list[Any]:
        return self._exec(con, sql, params).fetchall()

    def assert_read_only(self) -> None:
        with self._conn() as con:
            row = self._fetchone(con, "SHOW default_transaction_read_only")
        if (row or {}).get("default_transaction_read_only") != "on":
            raise SandboxViolation("the runner's DB session is not read only")


class _AppFacade(types.ModuleType):
    """``services.api.app`` as the flag readers see it: ``get_store`` and nothing else."""

    def __init__(self, store: ReadOnlyStore):
        super().__init__(_APP_MODULES[0])
        self._ro_store = store

    def get_store(self) -> ReadOnlyStore:
        return self._ro_store

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):  # import machinery probes (__path__, __file__ …)
            raise AttributeError(name)
        raise SandboxViolation(f"services.api.app.{name} used inside the OCR golden runner")


class _RefuseAppImport(importlib.abc.MetaPathFinder):
    def find_spec(self, name: str, path: Any = None, target: Any = None) -> None:
        if name in _APP_MODULES:
            raise SandboxViolation(f"import of {name} refused (it boots + seeds the DB)")
        return None


class _ReadOnlyS3:
    """The gateway client with writes recorded, not sent (reads pass through)."""

    def __init__(self, client: Any, ledger: dict[str, int], lock: threading.Lock):
        self._client, self._ledger, self._lock = client, ledger, lock

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        with self._lock:
            self._ledger["put_object_skipped"] += 1
            self._ledger["put_bytes_skipped"] += len(kwargs.get("Body") or b"")
        return {}

    def __getattr__(self, name: str) -> Any:
        if name in _S3_WRITE_OPS:
            raise SandboxViolation(f"object-store write {name} refused in the OCR golden runner")
        return getattr(self._client, name)


class Sandbox:
    """Installed once per process by :meth:`install`; exposes the recorded side effects."""

    def __init__(self) -> None:
        self.ledger = {"put_object_skipped": 0, "put_bytes_skipped": 0, "ai_calls": 0}
        self._lock = threading.Lock()
        self._bytes: dict[str, bytes] = {}
        self.raw_s3: Any = None

    def install(self, dsn: str) -> ReadOnlyStore:
        if any(m in sys.modules for m in _APP_MODULES):
            raise SandboxViolation("services.api.app was imported before the sandbox")
        store = ReadOnlyStore(dsn)
        store.assert_read_only()
        sys.meta_path.insert(0, _RefuseAppImport())
        sys.modules[_APP_MODULES[0]] = _AppFacade(store)

        from services.infra import s3_client
        from services.runtime import kb_settings_store, migrations, object_refs
        from services.runtime.ai import audit
        from services.runtime.migrations import _apply_guard

        kb_settings_store.bind_store(store)
        migrations.ensure_schema = _apply_guard.ensure_schema = _refuse_migrate
        self.raw_s3 = s3_client.get_s3_client()
        guarded = _ReadOnlyS3(self.raw_s3, self.ledger, self._lock)
        s3_client.get_s3_client = lambda *a, **k: guarded
        audit.record_ai_invocation = self._record_call
        object_refs.read_ref_bytes = self._read_ref_bytes
        return store

    # ── doors ────────────────────────────────────────────────────────────────
    def _record_call(self, **kw: Any) -> None:
        with self._lock:
            self.ledger["ai_calls"] += 1
        calls = _CALLS.get()
        if calls is not None:
            calls.append({"feature": kw.get("feature"), "status": kw.get("status"),
                          "error_code": kw.get("error_code"),
                          "latency_ms": kw.get("latency_ms"),
                          "in": int(kw.get("input_tokens") or 0),
                          "out": int(kw.get("output_tokens") or 0)})

    def _read_ref_bytes(self, ref: Any, *, max_bytes: int, extra: dict | None = None,
                        kind: str = "read_ref") -> bytes:
        from services.runtime.object_refs import RefError, require_tenant_ref

        extra = extra or {}
        require_tenant_ref(ref, extra.get("tenant_id") or extra.get("tenant_of") or "",
                           kind=kind)
        body = self._bytes.get(ref)
        if body is None:
            raise RefError("OCR golden: no bytes staged for this ref", kind=kind)
        if len(body) > max_bytes:
            raise RefError(f"Tệp vượt giới hạn {max_bytes} byte", kind=kind)
        return body

    # ── per-item API for the runner ─────────────────────────────────────────
    @contextmanager
    def item(self, ref: str, body: bytes) -> Iterator[list[dict[str, Any]]]:
        """Stage ``body`` under ``ref`` and collect this thread's model calls."""
        calls: list[dict[str, Any]] = []
        token = _CALLS.set(calls)
        self._bytes[ref] = body
        try:
            yield calls
        finally:
            self._bytes.pop(ref, None)
            _CALLS.reset(token)


class MemoryDocumentStore:
    """``ctx.extra["document_store"]``: a large envelope spills here, not to the bucket."""

    def __init__(self) -> None:
        self._docs: dict[str, bytes] = {}

    def put(self, key: str, body: bytes) -> None:
        self._docs[key] = body

    def get(self, key: str) -> bytes:
        return self._docs[key]


def _refuse_migrate(*_a: Any, **_k: Any) -> None:
    raise SandboxViolation("Store() / migrations refused inside the OCR golden runner")


__all__ = ["MemoryDocumentStore", "SESSION_GUARDS", "ReadOnlyStore", "Sandbox",
           "SandboxViolation"]
