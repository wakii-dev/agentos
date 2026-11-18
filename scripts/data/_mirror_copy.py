"""Data side of the CI→EKS mirror and of the prod relay: connections, per-table copy,
sequences, verify — ONE implementation, two transports (spec prod-data-relay R-2/R-6).

A table copy is two halves joined by a byte stream of ``COPY`` data:

* :func:`dump_table` — SOURCE half: ``COPY (SELECT cols FROM ONLY t) TO STDOUT`` into a
  sink (the relay export writes a file; the mirror feeds the import half directly);
* :func:`load_table` — TARGET half: one transaction per table,
  ``SET LOCAL session_replication_role = replica`` (FK + user triggers do not fire, so
  table order does not matter), clear (``TRUNCATE ONLY`` when no other table references
  it, else ``DELETE FROM ONLY`` — a per-table ``TRUNCATE … CASCADE`` would wipe the
  already-copied children on a resumed run), then ``COPY … FROM STDIN`` from the chunks.
  A dropped connection rolls the table back whole, so a retry or a resumed run never
  leaves half a table.

* SOURCE is opened read-only (``default_transaction_read_only=on``, asserted after
  connect), autocommit, with a generous per-statement timeout — it only ever runs
  ``SELECT`` / ``COPY … TO STDOUT``. ``row_security=off``: a table whose RLS policy would
  hide rows from the source role makes the read FAIL instead of copying (and verifying —
  both sides counted by the same filtered role) a silent subset.
* TARGET must be a LOCAL endpoint (loopback / unix socket: the ``kubectl port-forward`` of
  the target PG) — a swapped pair of env vars can never point the TRUNCATE side at CI.
* TARGET must be a superuser (``session_replication_role`` needs it).
* Errors are printed through :func:`safe_err` — the parts of every connection string
  (host, user, password, db) are masked; the DSN itself is never printed.
"""
from __future__ import annotations

import random
import time
from collections.abc import Iterable
from dataclasses import dataclass

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

import _mirror_guard as guard
from _mirror_catalog import Sequence, TablePlan, ident, label

#: Per-statement ceiling on the SOURCE (largest CI table ≈ 120 MB; a slow VPN link).
SOURCE_STATEMENT_TIMEOUT_MS = 45 * 60 * 1000
RETRY_ATTEMPTS = 5
RETRY_BASE_S = 2.0
RETRY_CAP_S = 60.0


class MirrorError(RuntimeError):
    """A precondition the mirror refuses to run without (fail loud)."""


class Secrets:
    """The whole strings + host/user/password of every connection string, for masking."""

    def __init__(self, *dsns: str) -> None:
        self._parts: set[str] = set()
        for dsn in dsns:
            self._parts.add(dsn)
            try:
                parts = conninfo_to_dict(dsn)
            except psycopg.ProgrammingError:
                continue
            for key in ("host", "hostaddr", "user", "password"):
                value = str(parts.get(key) or "")
                if len(value) >= 3:
                    self._parts.add(value)

    def mask(self, text: str) -> str:
        for part in sorted(self._parts, key=len, reverse=True):
            text = text.replace(part, "***")
        return text


def safe_err(exc: BaseException, secrets: Secrets) -> str:
    """One masked line for ``exc``: class, SQLSTATE, primary message."""
    diag = getattr(exc, "diag", None)
    primary = getattr(diag, "message_primary", None) if diag else None
    lines = str(exc).splitlines()
    text = primary or (lines[0] if lines else "")
    state = getattr(exc, "sqlstate", None)
    return secrets.mask(f"{type(exc).__name__}{f' [{state}]' if state else ''}: {text}")


APP_NAME = "agentos-data-mirror"


def connect_source(dsn: str):
    conn = psycopg.connect(
        dsn, autocommit=True, connect_timeout=20, application_name=APP_NAME,
        options=(f"-c default_transaction_read_only=on -c row_security=off "
                 f"-c statement_timeout={SOURCE_STATEMENT_TIMEOUT_MS}"),
        keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=6)
    if conn.execute("SHOW default_transaction_read_only").fetchone()[0] != "on":
        conn.close()
        raise MirrorError("source session is not read-only — refusing to continue")
    return conn


def connect_target(dsn: str):
    conn = psycopg.connect(dsn, autocommit=True, connect_timeout=20,
                           application_name=APP_NAME, keepalives=1,
                           keepalives_idle=30, keepalives_interval=10, keepalives_count=6)
    if not conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
                        ).fetchone()[0]:
        conn.close()
        raise MirrorError("target role is not a superuser (session_replication_role "
                          "needs it) — use the postgres role of the target PG")
    if conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "on":
        conn.close()
        raise MirrorError("target session is read-only — is the target DSN the source?")
    return conn


def assert_local_target(dsn: str) -> None:
    """Refuse a target that is not on this machine (loopback or a unix socket dir).

    The target is TRUNCATEd/DELETEd table by table; it is always reached through
    ``kubectl port-forward``, the source (CI) never is. A remote target therefore means
    the two env vars were swapped or mistyped — fail before connecting. Every ``host`` AND
    ``hostaddr`` entry counts (libpq connects to ``hostaddr`` when it is set), read by the
    ONE parser of the guard (``_mirror_guard.dsn_hosts``)."""
    try:
        hosts = guard.dsn_hosts(dsn)
    except guard.GuardError:
        raise MirrorError("target connection string does not parse") from None
    if not all(guard.is_loopback(h) for h in hosts):
        raise MirrorError("target must be the local port-forward of the target PG "
                          "(127.0.0.1/localhost, host and hostaddr) — refusing a remote target")


class Links:
    """The two live connections, re-opened after a transient network failure."""

    def __init__(self, source_dsn: str, target_dsn: str) -> None:
        if source_dsn == target_dsn:
            raise MirrorError("source and target are the same connection string")
        assert_local_target(target_dsn)
        self._src_dsn, self._dst_dsn = source_dsn, target_dsn
        self.secrets = Secrets(source_dsn, target_dsn)
        self.src = connect_source(source_dsn)
        self.dst = connect_target(target_dsn)

    def reopen(self) -> None:
        for conn in (self.src, self.dst):
            try:
                conn.close()
            except psycopg.Error:
                pass  # already dead — that is why we reopen
        self.src = connect_source(self._src_dsn)
        self.dst = connect_target(self._dst_dsn)

    def close(self) -> None:
        self.src.close()
        self.dst.close()


class Link:
    """ONE live connection (relay export: source; relay import: target), re-opened
    after a transient failure — the same ``reopen``/``secrets`` contract as :class:`Links`
    so :func:`with_retry` serves both."""

    def __init__(self, dsn: str, *, target: bool) -> None:
        if target:
            assert_local_target(dsn)
        self._dsn, self._target = dsn, target
        self.secrets = Secrets(dsn)
        self.conn = self._open()

    def _open(self):
        return connect_target(self._dsn) if self._target else connect_source(self._dsn)

    def reopen(self) -> None:
        try:
            self.conn.close()
        except psycopg.Error:
            pass  # already dead — that is why we reopen
        self.conn = self._open()

    def close(self) -> None:
        self.conn.close()


def with_retry(links: Links, what: str, fn, *, attempts: int = RETRY_ATTEMPTS,
               sleep=time.sleep):
    """Run ``fn()``; on a transient connection error back off (exp + full jitter),
    reconnect and retry. Non-transient errors propagate at once."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
            if isinstance(exc, psycopg.errors.QueryCanceled) or attempt == attempts:
                raise
            delay = random.uniform(0, min(RETRY_CAP_S, RETRY_BASE_S * 2 ** attempt))
            print(f"  retry {attempt}/{attempts - 1} {what} in {delay:.1f}s — "
                  f"{safe_err(exc, links.secrets)}", flush=True)
            sleep(delay)
            links.reopen()
    raise AssertionError("unreachable")


@dataclass
class CopyResult:
    rows: int
    bytes: int
    seconds: float


def copy_out_sql(key, columns, binary: bool) -> sql.Composed:
    # ONLY: an inheritance parent never reads its children's rows (each child is its
    # own relkind='r' table in the plan and is copied on its own).
    return sql.SQL("COPY (SELECT {} FROM ONLY {}) TO STDOUT (FORMAT {})").format(
        sql.SQL(", ").join(sql.Identifier(c) for c in columns), ident(*key),
        sql.SQL("BINARY" if binary else "TEXT"))


def copy_in_sql(key, columns, binary: bool) -> sql.Composed:
    return sql.SQL("COPY {} ({}) FROM STDIN (FORMAT {})").format(
        ident(*key), sql.SQL(", ").join(sql.Identifier(c) for c in columns),
        sql.SQL("BINARY" if binary else "TEXT"))


def clear_sql(key, referenced: bool) -> sql.Composed:
    return (sql.SQL("DELETE FROM ONLY {}") if referenced else sql.SQL("TRUNCATE ONLY {}")
            ).format(ident(*key))


def dump_table(conn, key, columns, binary: bool, sink) -> tuple[int, int]:
    """SOURCE half: stream the table's COPY data into ``sink.write``; (rows, bytes)."""
    moved = 0
    with conn.cursor() as cur:
        with cur.copy(copy_out_sql(key, columns, binary)) as out:
            for chunk in out:
                sink.write(chunk)
                moved += len(chunk)
        return int(cur.rowcount), moved


def load_table(conn, key, columns, binary: bool, referenced: bool,
               chunks: Iterable[bytes], expected_rows: int | None = None) -> int:
    """TARGET half: replace the rows of ``key`` with ``chunks`` (one transaction).

    ``expected_rows`` (relay: the manifest count): a different COPY count raises INSIDE
    the transaction, so the table is rolled back, never committed short."""
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute("SET LOCAL statement_timeout = 0")
        conn.execute(clear_sql(key, referenced))
        with conn.cursor() as cur:
            with cur.copy(copy_in_sql(key, columns, binary)) as into:
                for chunk in chunks:
                    into.write(chunk)
            rows = int(cur.rowcount)
        if expected_rows is not None and rows != expected_rows:
            raise MirrorError(f"{label(key)}: loaded {rows} rows, bundle has "
                              f"{expected_rows} — table rolled back")
        return rows


class _Counter:
    """Iterate ``chunks`` while counting their bytes."""

    def __init__(self, chunks) -> None:
        self._chunks, self.bytes = chunks, 0

    def __iter__(self):
        for chunk in self._chunks:
            self.bytes += len(chunk)
            yield chunk


def copy_table(links: Links, plan: TablePlan, referenced: bool) -> CopyResult:
    """Mirror: both halves joined in memory (source COPY stream → target COPY)."""
    started = time.monotonic()
    with links.src.cursor() as scur:
        with scur.copy(copy_out_sql(plan.key, plan.columns, plan.binary)) as out:
            counted = _Counter(out)
            rows = load_table(links.dst, plan.key, plan.columns, plan.binary, referenced,
                              counted)
    return CopyResult(rows, counted.bytes, time.monotonic() - started)


def _next_value(conn, seq: Sequence) -> int:
    last, called = conn.execute(sql.SQL("SELECT last_value, is_called FROM {}").format(
        ident(*seq.key))).fetchone()
    return int(last) + 1 if called else int(last)


def _owner_max(conn, seq: Sequence) -> int | None:
    if seq.owner is None:
        return None
    schema, table, column = seq.owner
    row = conn.execute(sql.SQL("SELECT max({})::bigint FROM {}").format(
        sql.Identifier(column), ident(schema, table))).fetchone()
    return None if row[0] is None else int(row[0])


def sequence_positions(conn, seqs) -> dict[tuple[str, str], int]:
    """``{key: next value}`` of every sequence (the relay manifest carries these)."""
    return {key: _next_value(conn, seq) for key, seq in sorted(seqs.items())}


def apply_sequences(conn, positions, dst_seqs) -> list[str]:
    """Every target sequence: next value = max(source next value, owner column max + 1).

    Standalone sequences (no owner) take the source position, so a counter like a
    display sequence keeps counting where CI stopped. Returns one line per sequence."""
    lines = []
    for key, seq in sorted(dst_seqs.items()):
        candidates = [1]
        if key in positions:
            candidates.append(int(positions[key]))
        top = _owner_max(conn, seq)
        if top is not None:
            candidates.append(top + 1)
        nxt = max(candidates)
        conn.execute("SELECT setval(%s::regclass, %s, false)", (f'"{key[0]}"."{key[1]}"', nxt))
        lines.append(f"{label(key)} → next {nxt}")
    return lines


def reset_sequences(links: Links, src_seqs, dst_seqs) -> list[str]:
    """Mirror: the source positions read live, applied by :func:`apply_sequences`."""
    return apply_sequences(links.dst, sequence_positions(links.src, src_seqs), dst_seqs)


def check_sequences(conn, seqs) -> list[str]:
    """Problems: an owned sequence whose next value would collide with an existing id."""
    bad = []
    for key, seq in sorted(seqs.items()):
        top = _owner_max(conn, seq)
        if top is not None and _next_value(conn, seq) <= top:
            bad.append(f"{label(key)}: next value {_next_value(conn, seq)} ≤ max({top})")
    return bad


def analyze(conn, keys) -> None:
    for key in keys:
        conn.execute(sql.SQL("ANALYZE {}").format(ident(*key)))
