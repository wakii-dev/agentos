"""Data side of the CI→EKS mirror: connections, per-table copy, sequences, verify.

* SOURCE is opened read-only (``default_transaction_read_only=on``, asserted after
  connect), autocommit, with a generous per-statement timeout — it only ever runs
  ``SELECT`` / ``COPY … TO STDOUT``. ``row_security=off``: a table whose RLS policy would
  hide rows from the source role makes the read FAIL instead of copying (and verifying —
  both sides counted by the same filtered role) a silent subset.
* TARGET must be a LOCAL endpoint (loopback / unix socket: the ``kubectl port-forward`` of
  the EKS PG) — a swapped pair of env vars can never point the TRUNCATE side at CI.
* TARGET must be a superuser: each table is ONE transaction —
  ``SET LOCAL session_replication_role = replica`` (FK triggers + user triggers do not
  fire, so table order does not matter), clear (``TRUNCATE ONLY`` when no other table
  references it, else ``DELETE`` — a per-table ``TRUNCATE … CASCADE`` would wipe the
  already-copied children on a resumed run), then binary ``COPY`` streamed chunk by
  chunk from the source. A dropped connection rolls the table back whole, so a retry
  or a resumed run never leaves half a table.
* Errors are printed through :func:`safe_err` — the parts of both connection strings
  (host, user, password, db) are masked; the DSN itself is never printed.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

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


def connect_source(dsn: str):
    conn = psycopg.connect(
        dsn, autocommit=True, connect_timeout=20, application_name="ci-to-eks-mirror",
        options=(f"-c default_transaction_read_only=on -c row_security=off "
                 f"-c statement_timeout={SOURCE_STATEMENT_TIMEOUT_MS}"),
        keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=6)
    if conn.execute("SHOW default_transaction_read_only").fetchone()[0] != "on":
        conn.close()
        raise MirrorError("source session is not read-only — refusing to continue")
    return conn


def connect_target(dsn: str):
    conn = psycopg.connect(dsn, autocommit=True, connect_timeout=20,
                           application_name="ci-to-eks-mirror", keepalives=1,
                           keepalives_idle=30, keepalives_interval=10, keepalives_count=6)
    if not conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
                        ).fetchone()[0]:
        conn.close()
        raise MirrorError("target role is not a superuser (session_replication_role "
                          "needs it) — use the postgres role of the EKS PG")
    if conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "on":
        conn.close()
        raise MirrorError("target session is read-only — is the target DSN the source?")
    return conn


#: Hosts a TARGET connection string may name: the local end of the EKS PG port-forward.
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def assert_local_target(dsn: str) -> None:
    """Refuse a target that is not on this machine (loopback or a unix socket dir).

    The target is TRUNCATEd/DELETEd table by table; it is always reached through
    ``kubectl port-forward``, the source (CI) never is. A remote target therefore means
    the two env vars were swapped or mistyped — fail before connecting."""
    try:
        hosts = str(conninfo_to_dict(dsn).get("host") or "")
    except psycopg.ProgrammingError as exc:
        raise MirrorError(f"target connection string does not parse ({type(exc).__name__})"
                          ) from None
    for host in hosts.split(",") if hosts else [""]:
        host = host.strip()
        if host and not host.startswith("/") and host not in LOCAL_HOSTS:
            raise MirrorError("target must be the local port-forward of the EKS PG "
                              "(127.0.0.1/localhost) — refusing a remote target")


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


def copy_table(links: Links, plan: TablePlan, referenced: bool) -> CopyResult:
    """Replace the target rows of ``plan.key`` with the source rows (one transaction)."""
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in plan.columns)
    fmt = sql.SQL("BINARY" if plan.binary else "TEXT")
    target = ident(*plan.key)
    q_out = sql.SQL("COPY (SELECT {} FROM ONLY {}) TO STDOUT (FORMAT {})").format(cols, target, fmt)
    q_in = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT {})").format(target, cols, fmt)
    # ONLY: an inheritance parent never reads/clears its children's rows (each child is
    # its own relkind='r' table in the plan and is copied on its own).
    clear = (sql.SQL("DELETE FROM ONLY {}") if referenced else sql.SQL("TRUNCATE ONLY {}")
             ).format(target)
    started, moved = time.monotonic(), 0
    dst = links.dst
    with dst.transaction():
        dst.execute("SET LOCAL session_replication_role = replica")
        dst.execute("SET LOCAL statement_timeout = 0")
        dst.execute(clear)
        with links.src.cursor() as scur, dst.cursor() as dcur:
            with scur.copy(q_out) as out, dcur.copy(q_in) as into:
                for chunk in out:
                    into.write(chunk)
                    moved += len(chunk)
            rows = dcur.rowcount
    return CopyResult(int(rows), moved, time.monotonic() - started)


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


def reset_sequences(links: Links, src_seqs, dst_seqs) -> list[str]:
    """Every target sequence: next value = max(source next value, owner column max + 1).

    Standalone sequences (no owner) take the source position, so a counter like a
    display sequence keeps counting where CI stopped. Returns one line per sequence."""
    lines = []
    for key, seq in sorted(dst_seqs.items()):
        candidates = [1]
        if key in src_seqs:
            candidates.append(_next_value(links.src, src_seqs[key]))
        top = _owner_max(links.dst, seq)
        if top is not None:
            candidates.append(top + 1)
        nxt = max(candidates)
        links.dst.execute("SELECT setval(%s::regclass, %s, false)",
                          (f'"{key[0]}"."{key[1]}"', nxt))
        lines.append(f"{label(key)} → next {nxt}")
    return lines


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
