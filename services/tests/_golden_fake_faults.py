"""The tool-invocation LEDGER and the two HOLD doors of the offline golden engine (#2352, spec
approvals-rejected-block-failed-runs R-3 / D-2). No test lives here.

The platform holds every outbound write and every handoff once its run has a SYSTEM fault
(``run_faults``): ``activities.mcp_call`` before it claims a key, ``activities.handoff`` before it
mints a child. The golden engine walks the same compiled steps without a database, so it keeps its
own small ledger and asks the platform's OWN functions:

* :class:`FaultLedger` is the ``store`` ``run_faults.system_faults`` reads — it answers that one
  ``tool_invocations`` query from rows the engine writes when an ``mcp_call`` step fails
  (``reason`` / ``code`` as ``mcp_call._finish`` records them, ``degraded`` for a read that
  declared ``on_tool_error: degrade``). The classification (business / system / needs_person), the
  ``own_step`` rule, the metric and the ``SystemFaultHeld`` text are ``run_faults``', not copied;
* a write is held the way ``mcp_call`` holds it (``compiled_effects`` is not ``read`` AND the
  fixture tool says ``effects: write`` — the same fact ``resolve_tool_policy(...).is_write``
  reads from the tool row), refused with the activity's own non-retryable
  ``McpCallActivityError(reason="policy")``; a handoff with ``SpawnRefused(code=HELD_CODE)``.

What is recorded: an ``McpCallError`` (the hub's answer — an upstream tool error, an output that
breaks the contract) and a ``jsonschema.ValidationError`` of the mock's argument check. The hub
refuses bad arguments with ``McpCallError(reason="schema")`` (``mcp_client_hub``); the mock raises
the raw ``ValidationError``, which the engine still lets through UNCHANGED (``report[].reason`` of a
``for_each`` is read from it) — only the ledger row is written, as ``schema``. Not recorded: other
exceptions (a missing fixture is a test bug), an ``ArgumentFormatError`` (same class of refusal on
the hub, not asked for), and the parking of a person-wait (``pat_missing``, ``session_expired``).
A success under the same step id overwrites its failed row, as a retry's success does.

Not modelled: the key-reuse exemption of a write that already succeeded (``hold_write_after_fault``
``key``), retries (``final_only`` has nothing to skip: the engine has one attempt). The metric
``agentos_system_fault_held_total{door}`` is process-wide and moves when this engine holds.
Modelled (#2352): what a door HOLDS is recorded through ``run_held_writes.record`` (the same
builders ``held_write`` / ``held_handoff``, the same redactor) — the row lands in
:attr:`FaultLedger.held` instead of ``run_held_writes``.

The bottom block (``seed_cli`` … ``publish``) is NOT about faults: the PG helpers the pack tests
import from ``_golden_fake_engine``, moved here unchanged only so that file stays within its test
budget; the engine re-exports every name, so no importer changes.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator

ROOT = Path(__file__).resolve().parents[2]


class FaultLedger:
    """``tool_invocations`` as the golden engine needs it: failed MCP calls per run, enough for
    ``run_faults.system_faults`` (a ``store`` double: ``_fetchall`` for the fault read,
    ``_conn`` / ``_exec`` / ``_json`` for ``run_held_writes.record``)."""

    def __init__(self, tenant: str | None = None) -> None:
        self.tenant = tenant or ""
        self.rows: list[dict[str, Any]] = []
        #: ``run_held_writes`` rows the doors recorded (``run_held_writes.record``), in order
        self.held: list[dict[str, Any]] = []

    # ── the ``store`` ``run_faults`` / ``run_held_writes`` use ────────────────

    def _fetchall(self, conn: Any, sql: str, params: tuple) -> list[dict[str, Any]]:
        """The one query of ``run_faults.system_faults`` — ``(tenant_id, run_id, final_only)`` —
        i.e. this run's failed, non-degraded rows, oldest first. Any other query is a bug."""
        assert "FROM tool_invocations" in sql, f"FaultLedger answers only the fault read: {sql}"
        tenant, run_id = params[0], params[1]
        found = [r for r in self.rows if r["tenant_id"] == tenant and r["run_id"] == run_id
                 and r["status"] == "failed" and not r["degraded"]]
        return sorted(found, key=lambda r: (r["finished_at"], r["step_id"]))

    @contextmanager
    def _conn(self) -> Iterator[None]:
        yield None

    @staticmethod
    def _json(value: Any) -> Any:
        return value

    def _exec(self, conn: Any, sql: str, params: tuple) -> Any:
        """The one write of ``run_held_writes.record``: the row it would insert, kept in
        :attr:`held` (one per run / step / kind, like the unique index). Any other SQL is a bug."""
        from services.runtime.run_held_writes import COLUMNS, TABLE

        assert f"INSERT INTO {TABLE}" in sql, f"FaultLedger writes only held writes: {sql}"
        row = dict(zip(COLUMNS, params[:len(COLUMNS)]))
        key = (row["run_id"], row["step_id"], row["kind"])
        self.held = [h for h in self.held if (h["run_id"], h["step_id"], h["kind"]) != key]
        self.held.append(row)
        return SimpleNamespace(fetchone=lambda: {"id": len(self.held)})

    # ── writing the ledger ────────────────────────────────────────────────────

    def _forget(self, run_id: str, step_id: str) -> None:
        self.rows = [r for r in self.rows if (r["run_id"], r["step_id"]) != (run_id, step_id)]

    def _record(self, run_id: str, step_id: str, inputs: dict, exc: Exception) -> None:
        from jsonschema import ValidationError

        from services.runtime.tools.mcp_client_hub import McpCallError
        from services.runtime.tools.mcp_soft_read import degrades

        if isinstance(exc, McpCallError):
            reason, code = exc.reason, exc.code or None
        elif isinstance(exc, ValidationError):  # the mock's argument check: the hub's ``schema``
            reason, code = "schema", None
        else:
            return
        self._forget(run_id, step_id)  # one row per (run, step), like the idempotency key
        self.rows.append({
            "tenant_id": self.tenant, "run_id": run_id, "step_id": step_id,
            "server_key": inputs["server"], "tool_name": inputs["tool"], "status": "failed",
            "error_reason": reason, "error_code": code, "identity_sub": None,
            "degraded": degrades(inputs), "finished_at": datetime.now(timezone.utc)})

    # ── the doors ─────────────────────────────────────────────────────────────

    def call(self, run_id: str, step_id: str, inputs: dict, send: Callable[[], Any], *,
             arguments: dict | None = None) -> Any:
        """One ``mcp_call`` step: hold a write after a system fault of the run (recording the
        held ``arguments`` redacted, as the activity's ``request_redacted``), else ``send()``
        and write the ledger — a failure leaves its row and re-raises UNCHANGED, a success clears
        the step's earlier failed row."""
        if self._is_write(inputs):
            from services.runtime.activities.mcp_call import McpCallActivityError, _redact
            from services.runtime.run_held_writes import held_write

            self.hold(run_id, "mcp_write", lambda m: McpCallActivityError(
                m, reason="policy", non_retryable=True), own_step=step_id,
                held=lambda: held_write(step_id=step_id, server=inputs["server"],
                                        tool=inputs["tool"],
                                        request_redacted=_redact(dict(arguments or {}),
                                                                 self.tenant)))
        try:
            answer = send()
        except Exception as exc:  # noqa: BLE001 - recorded, then raised as it was
            self._record(run_id, step_id, inputs, exc)
            raise
        self._forget(run_id, step_id)
        return answer

    def hold_handoff(self, run_id: str, step_id: str = "", params: dict | None = None) -> None:
        """``activities.handoff._hold_system_fault`` for this run (before the target is read):
        the held hand-off keeps its target and redacted business inputs."""
        from services.runtime.run_faults import HELD_CODE
        from services.runtime.run_held_writes import held_handoff
        from services.runtime.triggers.targets import SpawnRefused

        step = params or {}
        self.hold(run_id, "handoff", lambda m: SpawnRefused(m, code=HELD_CODE),
                  held=lambda: held_handoff(step_id=step_id,
                                            target_workflow=step.get("target_workflow"),
                                            inputs=step.get("inputs"), tenant_id=self.tenant))

    def hold(self, run_id: str, door: str, refuse: Callable[[str], Exception], *,
             own_step: str | None = None, held: Callable[[], Any] | None = None) -> None:
        from services.runtime.run_faults import assert_no_system_fault

        assert_no_system_fault(self, None, run_id, tenant_id=self.tenant, door=door,
                               refuse=refuse, own_step=own_step, held=held)

    @staticmethod
    def _is_write(inputs: dict) -> bool:
        """``mcp_call``'s write test: not compiled as a read, and the tool is a write tool."""
        from tools.mcp_mock import load_fixture

        if inputs.get("compiled_effects") == "read":
            return False
        entry = next((t for t in load_fixture(inputs["server"])["tools"]
                      if t["name"] == inputs["tool"]), None)
        return bool(entry) and entry.get("effects") == "write"


# ── PG helpers: install the libraries, bind the owner's credentials, publish ─────
# (not about faults — moved from ``_golden_fake_engine`` unchanged, see the module docstring)

MAINTAINER = "maint.sub-s1"
SYNTHETIC_PAT = "pat-s1-w6w7-test-0000"  # test value for the in-memory vault double
HEADERS = {"X-Upstream-Token": "secret"}  # header NAME → template; admin-door config


def seed_cli(argv: list[str]) -> int:
    """``scripts/seed_worker_pack.py`` main, in-process (its ``Store()`` is the test's)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "seed_worker_pack_cli_s1", ROOT / "scripts" / "seed_worker_pack.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main(argv)


def install_libraries(packs: tuple[str, ...]) -> None:
    """Seed CLI install → maintainer CLI contract trial → seed CLI maintainer publish."""
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in packs:
        assert seed_cli(["--pack", pack_id, "--owner-sub", MAINTAINER]) == 0, pack_id
    for pack_id in packs:
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub",
                               MAINTAINER]) == 0, pack_id
    for pack_id in packs:
        assert seed_cli(["--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0, pack_id


def set_header_names(conn, tenant: str, servers: list[str]) -> None:
    """What the admin server door does before an owner can register (header NAMES only)."""
    with conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET credential_headers = %s::jsonb "
                    "WHERE tenant_id = %s AND server_key = ANY(%s)",
                    (json.dumps(HEADERS), tenant, servers))
    conn.commit()


def workflow_row(conn, workflow_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT w.status, w.tenant_id, v.definition_json AS version_def, "
                    "w.definition_json FROM workflows w LEFT JOIN workflow_versions v "
                    "ON v.id = w.current_version_id WHERE w.id = %s", (workflow_id,))
        return dict(cur.fetchone())


def bind_owner_credentials(conn, vault, *, tenant: str, workflow_id: str, owner: str) -> int:
    """One owner credential per server, bound to every MCP usage of the workflow on a server
    that takes a PAT — a usage on a ``user`` server (the runner's own token, e.g. INC-15.1's
    aegis reads, #2057) has nothing to bind and ``register_credential`` would refuse it."""
    from services.runtime.tools import mcp_credentials as mc
    from services.runtime.tools.mcp_credentials_resolve import definition_usages, pat_server_keys

    row = workflow_row(conn, workflow_id)
    takes_pat = pat_server_keys(conn, tenant)
    usages = [u for u in definition_usages(row["version_def"] or row["definition_json"])
              if u["server_key"] in takes_pat]
    creds: dict[str, str] = {}
    for usage in usages:
        server = usage["server_key"]
        if server not in creds:
            creds[server] = mc.register_credential(
                conn, vault, tenant_id=tenant, owner_sub=owner, server_key=server,
                secret=SYNTHETIC_PAT, expires_at=datetime.now(timezone.utc) + timedelta(days=30),
                consent_text_version="consent-v1", actor=owner)["id"]
        mc.bind_credential(conn, vault, tenant_id=tenant, workflow_id=workflow_id,
                           usage_id=usage["usage_id"], server_key=server,
                           credential_id=creds[server], actor=owner)
    return len(usages)


def publish(conn, workflow_id: str, tenant: str, owner: str) -> None:
    from services.runtime.workflow_versions import set_published

    with conn.cursor() as cur:
        set_published(cur, workflow_id, tenant_id=tenant, actor=owner, source="test")
    conn.commit()


__all__ = ["FaultLedger", "HEADERS", "MAINTAINER", "ROOT", "SYNTHETIC_PAT",
           "bind_owner_credentials", "install_libraries", "publish", "seed_cli",
           "set_header_names", "workflow_row"]
