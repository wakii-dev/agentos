"""DSN guard + ``team_sessions`` SQL inventory for the persistence owner.

Split out of ``test_teams_session_store_seams.py`` at MR394 Stage 18 / Package 3B when
that file passed the 500-line budget. The shared helpers live in
``_teams_store_seam_helpers`` and are imported under their original private names, so no
test body changed in the split. The row-lock / compare-and-set door pins stay in the
original file.

What it pins:

  1. the **DSN guard** (``_teams_session_backend``) — a PostgreSQL DSN is accepted and
     anything else FAILS LOUD. Before 3B this was a silent fallback seam that returned a
     process-local in-memory store; that branch and the production in-memory module are
     both gone. Assertions that moved are marked ``changed_by_3b`` with the reason, so
     the semantic diff is visible instead of a pin being quietly deleted;
  2. the closed set of production modules issuing ``team_sessions`` SQL, and that the
     owner passes only literal statements with bound parameters.
"""
from __future__ import annotations

import ast
import re

import pytest

from services.api._teams_session_backend import (
    NonPostgresTeamsStoreError,
    is_postgres_url,
    require_postgres_dsn,
)
from services.api.teams_session_store import TeamsSessionStore
from services.tests._teams_store_seam_helpers import (
    OWNER,
    TENANT,
    SERVICES as _SERVICES,
    calls_names as _calls_names,
    production_py_files as _production_py_files,
    rel as _rel,
    store as _store,
)

# ── 1. the sole runtime fallback seam ───────────────────────────────────────

class TestDsnGuard:
    @pytest.mark.parametrize("dsn", [
        "postgresql://u:p@h:5432/db",
        "postgres://u:p@h:5432/db",
        "postgresql://u:p@h:5432/db?sslmode=require",
    ])
    def test_postgres_dsn_is_accepted_unchanged(self, dsn):
        assert is_postgres_url(dsn) is True
        assert require_postgres_dsn(dsn) == dsn

    @pytest.mark.parametrize("dsn", [
        "",
        None,
        "sqlite:///tmp/session-store-test.db",
        "mysql://u:p@h/db",
        "/var/lib/session-store/state.json",
        "POSTGRESQL://u:p@h/db",  # scheme match is case-sensitive
    ])
    def test_non_postgres_dsn_fails_loud(self, dsn):
        """changed_by_3b — was ``test_non_postgres_dsn_falls_back_to_memory``, which
        pinned the SILENT fallback: a blank/unknown DSN produced a process-local store
        and drafts were lost on restart with no error. Package 3B deleted the fallback
        branch and the production in-memory module, so an unusable DSN is now a
        configuration fault that fails loud. Same DSN corpus, inverted expectation."""
        if dsn is not None:
            assert is_postgres_url(dsn) is False
        with pytest.raises(NonPostgresTeamsStoreError):
            require_postgres_dsn(dsn)

    def test_store_construction_refuses_a_non_postgres_dsn(self):
        """The guard is wired where it matters: no ``TeamsSessionStore`` can exist
        holding a DSN it cannot drive, so there is no half-usable object to fall back
        on later."""
        with pytest.raises(NonPostgresTeamsStoreError):
            TeamsSessionStore("sqlite:///tmp/nope.db")

    def test_refusal_never_echoes_the_dsn(self):
        """A DSN can embed a password — the refusal must not leak it into logs."""
        dsn = "mysql://leak_user:leak_pw@db.internal/agentops"
        with pytest.raises(NonPostgresTeamsStoreError) as exc:
            require_postgres_dsn(dsn)
        message = str(exc.value)
        for fragment in ("leak_pw", "leak_user", "db.internal", dsn):
            assert fragment not in message

    def test_live_singleton_is_the_postgres_store(self):
        """Under the PG-only harness the live door returns the PG backend. There is no
        selector left to return anything else."""
        from services.api.teams_session_store import get_teams_session_store, reset_store

        reset_store()
        try:
            assert isinstance(get_teams_session_store(), TeamsSessionStore)
        finally:
            reset_store()

    def test_singleton_is_cached_until_reset(self):
        from services.api.teams_session_store import get_teams_session_store, reset_store

        reset_store()
        try:
            first = get_teams_session_store()
            assert get_teams_session_store() is first
            reset_store()
            assert get_teams_session_store() is not first
        finally:
            reset_store()

    def test_no_production_module_constructs_an_in_memory_store(self):
        """changed_by_3b — was ``test_seam_function_is_the_only_production_constructor``
        (one allowed site: the fallback seam). Now the in-memory class must not be
        constructible from production AT ALL, and the PostgreSQL store may only be
        constructed by its own module's singleton door."""
        offenders = {
            _rel(path) for path in _production_py_files()
            if _calls_names(path, {"InMemoryTeamsSessionStore"})
        }
        assert offenders == set(), (
            "production constructs an in-memory team-session store — Package 3B "
            f"removed that path. Found: {sorted(offenders)}"
        )
        pg_sites = {
            _rel(path) for path in _production_py_files()
            if _calls_names(path, {"TeamsSessionStore"})
        }
        assert pg_sites == {"api/teams_session_store.py"}, (
            f"a second production constructor of the PG store appeared: {sorted(pg_sites)}"
        )

    def test_the_in_memory_module_is_gone_from_production(self):
        """The double lives in the test tree only; the old production module is deleted
        so it cannot be re-imported by accident."""
        assert not (_SERVICES / "api" / "_teams_session_memory.py").exists()
        assert (_SERVICES / "tests" / "_teams_session_double.py").exists()
        with pytest.raises(ImportError):
            __import__("services.api._teams_session_memory")

    def test_owner_module_reexports_the_legacy_verdict_names(self):
        """changed_by_3b — the ``InMemoryTeamsSessionStore`` re-export is gone with the
        class (an importer of it MUST break: production may not have one). The verdict
        helper and the DSN predicate remain re-exported so no other importer moved."""
        import services.api.teams_session_store as owner
        from services.api._teams_session_verdict import apply_trial_verdict_invariant

        assert owner._is_postgres_url is is_postgres_url
        assert owner._apply_trial_verdict_invariant is apply_trial_verdict_invariant
        assert not hasattr(owner, "InMemoryTeamsSessionStore")

    def test_postgres_owner_module_holds_no_in_memory_class(self):
        tree = ast.parse(
            (_SERVICES / "api" / "teams_session_store.py").read_text(encoding="utf-8")
        )
        classes = {n.name for n in tree.body if isinstance(n, ast.ClassDef)}
        assert classes == {"TeamsSessionStore"}


# ── 3. inventory of team_sessions readers/writers outside the owner ─────────

class TestTeamSessionsSqlInventory:
    def test_raw_sql_touchpoints_are_a_known_closed_set(self):
        """The closed set of production modules that issue ``team_sessions`` SQL.

        changed_by_3b — ``api/_teams_session_locked.py`` was added: the compare-and-set
        ``UPDATE`` lives with the locked-row handle, not in the store class, so both the
        lock and the write it guards are reviewable in one file.

        TD-0085 closed — ``routes_recording`` no longer reads with its own SQL: the draft
        NAME lookup for a session label now routes through the tenant-scoped owner accessor
        ``TeamsSessionStore.get_scoped``, so the owner (+ its locked-row handle) is once
        again the ONLY reader/writer of ``team_sessions``. Migrations are excluded because
        DDL/backfill is not a runtime read path.
        """
        sql = re.compile(r"(?:FROM|INTO|UPDATE|JOIN)\s+team_sessions", re.IGNORECASE)
        touchpoints = {
            _rel(path) for path in _production_py_files()
            if "migrations/" not in _rel(path) and sql.search(path.read_text(encoding="utf-8"))
        }
        assert touchpoints == {
            "api/teams_session_store.py",
            "api/_teams_session_locked.py",
        }, f"team_sessions SQL touchpoints changed: {sorted(touchpoints)}"

    def test_store_module_owns_every_statement_shape(self):
        source = (_SERVICES / "api" / "teams_session_store.py").read_text(encoding="utf-8")
        for shape in (
            "INSERT INTO team_sessions",
            "SELECT data FROM team_sessions",
            "UPDATE team_sessions SET data = data || %s::jsonb",
            "DELETE FROM team_sessions",
        ):
            assert shape in source, f"owner lost statement shape: {shape}"

    def test_no_string_interpolated_sql_in_the_owner(self):
        """Parameterized SQL only — proved on the AST, not by a line prefix.

        A prefix scan (``line.startswith('f"')``) misses the form that actually
        occurs in real code, ``cur.execute(f"... {value}")``, because the line
        starts with ``cur.execute(``. It also passes ``"..." % value`` outright.

        So inspect the STATEMENT ARGUMENT of every ``execute()`` instead: it must be
        a string literal, or a name whose every assignment is a string literal (how
        the paginated queries append ``LIMIT``/``OFFSET``). Scoped to the SQL
        argument on purpose — the owner legitimately uses f-strings elsewhere (the
        generated session id, the ``KeyError`` message), which a module-wide ban
        would flag.

        Covers BOTH owner modules that issue ``team_sessions`` SQL (senior review [P2]):
        the compare-and-set lives in ``_teams_session_locked.py`` and builds its
        statement by the same append pattern, so it needs the same guard.
        """
        for owner in ("teams_session_store.py", "_teams_session_locked.py"):
            self._assert_only_literal_sql(_SERVICES / "api" / owner)

    @staticmethod
    def _assert_only_literal_sql(path) -> None:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)

        # A name is SQL-safe only if EVERY assignment to it is a string literal.
        assigned: dict[str, list[ast.expr]] = {}
        for node in ast.walk(tree):
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                assigned.setdefault(node.targets[0].id, []).append(node.value)
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                assigned.setdefault(node.target.id, []).append(node.value)

        def _is_str_literal(expr: ast.expr) -> bool:
            if isinstance(expr, ast.Constant):
                return isinstance(expr.value, str)
            if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
                return _is_str_literal(expr.left) and _is_str_literal(expr.right)
            return False

        literal_names = {
            name for name, values in assigned.items()
            if values and all(_is_str_literal(v) for v in values)
        }

        executes = [n for n in ast.walk(tree)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr == "execute" and n.args]
        assert executes, "the owner must issue its SQL through execute()"
        for call in executes:
            stmt = call.args[0]
            if _is_str_literal(stmt):
                continue
            if isinstance(stmt, ast.Name) and stmt.id in literal_names:
                continue
            kind = (
                "f-string" if isinstance(stmt, ast.JoinedStr)
                else "%-format" if isinstance(stmt, ast.BinOp) and isinstance(stmt.op, ast.Mod)
                else ".format()" if (isinstance(stmt, ast.Call)
                                     and isinstance(stmt.func, ast.Attribute)
                                     and stmt.func.attr == "format")
                else "non-literal"
            )
            pytest.fail(
                f"{kind} SQL passed to execute() at line {call.lineno} — the owner "
                "must pass a literal statement and bind parameters"
            )
        assert "%s" in source, "the owner must bind parameters, not interpolate"
