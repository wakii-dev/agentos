#!/usr/bin/env python3
"""Report every session the run gate will refuse, and say exactly why (TD-0138).

WHY THIS EXISTS
---------------
MR !394 made the session gate fail closed: a login session whose probe policy cannot be
resolved types as ``unknown`` and REFUSES interactive runs, Mode-B trials and scheduled
firings. A 2026-07-27 pre-deploy audit measured every existing session in that state, and
after the read-time catalog fallback plus the backfill, 19 of them still are — the ones whose
portal is not in ``portal_catalog`` at all (a NULL ``source_system``, or a portal nobody
curated). That is correct fail-closed behaviour, not a defect, but it is invisible until a
user tries to run something.

This script makes it a one-command pre-deploy check. It answers three questions:

1. Which sessions cannot resolve a policy, and what is the typed reason?
2. Which of them a catalog entry WOULD fix (so the fix is "curate the portal"), versus which
   need a re-capture (so the fix is "log in again")?
3. Which sessions would refuse a REVOKE for want of a ``source_system`` — the other
   operational trap the audit found.

READ-ONLY. It opens one connection, runs SELECTs, and writes nothing. Safe against
production.

USAGE
-----
    python3 scripts/diagnose_session_policy.py --dsn "$AGENTOPS_DB_URL"
    python3 scripts/diagnose_session_policy.py --dsn "$AGENTOPS_DB_URL" --json

Exit status: 0 when every live session can run, 1 when at least one cannot — either because
no probe policy resolves (policy gate) or because it was never captured (metadata gate, typed
UNPROBEABLE) — so it can gate a deploy step; 2 on a usage or connection error.
"""
from __future__ import annotations

import argparse
import json
import sys

# The three queries below deliberately mirror the production predicates rather than
# re-deriving them: ``metadata_outcome`` refuses revoked/expired rows BEFORE the policy gate
# runs, so a session that is already dead is not an operational problem to fix here.
ACTIVE = (
    "s.revoked IS NOT TRUE "
    "AND s.status = 'captured' "
    "AND (s.expires_at IS NULL OR s.expires_at > now())"
)

UNRESOLVED_SQL = f"""
SELECT COALESCE(NULLIF(btrim(s.source_system), ''), '(none)') AS source_system,
       count(*)                                              AS sessions,
       count(pc.source_system)                               AS catalog_rows,
       count(NULLIF(btrim(pc.success_pattern), ''))          AS catalog_patterns
  FROM sessions s
  LEFT JOIN portal_catalog pc ON pc.source_system = s.source_system
                             AND pc.tenant_id = s.tenant_id
 WHERE {ACTIVE}
   AND COALESCE(NULLIF(btrim(s.success_pattern), ''),
                NULLIF(btrim(pc.success_pattern), '')) IS NULL
 GROUP BY 1
 ORDER BY 2 DESC, 1
"""

UNNAVIGABLE_SQL = f"""
SELECT COALESCE(NULLIF(btrim(s.source_system), ''), '(none)') AS source_system,
       count(*)                                              AS sessions
  FROM sessions s
  LEFT JOIN portal_catalog pc ON pc.source_system = s.source_system
                             AND pc.tenant_id = s.tenant_id
 WHERE {ACTIVE}
   AND COALESCE(NULLIF(btrim(s.target_url), ''), NULLIF(btrim(pc.login_url), '')) IS NULL
 GROUP BY 1
 ORDER BY 2 DESC, 1
"""

# A revoke builds a repair descriptor, which needs a portal to point the user at; a row with
# owners but no source_system refuses with REMEDIATION_CONTEXT_MISSING even for an admin.
REVOKE_TRAP_SQL = f"""
SELECT count(*) AS sessions
  FROM sessions s
 WHERE {ACTIVE}
   AND NULLIF(btrim(s.source_system), '') IS NULL
   AND EXISTS (SELECT 1 FROM session_agent_binding b WHERE b.session_key = s.key)
"""

# A live row that was never CAPTURED (or whose blob cannot be decoded) is refused by the
# metadata gate as UNPROBEABLE, before the policy gate is consulted — so it never appears in
# the policy queries above. Reviewed 2026-07-27: without this the command printed "Nothing to
# do" and exited 0 on a database whose live rows the gate refuses, which is the opposite of
# what a pre-deploy gate is for.
NOT_CAPTURED_SQL = """
SELECT COALESCE(NULLIF(btrim(s.status), ''), '(none)') AS status,
       count(*)                                        AS sessions
  FROM sessions s
 WHERE s.revoked IS NOT TRUE
   AND (s.expires_at IS NULL OR s.expires_at > now())
   AND COALESCE(NULLIF(btrim(s.status), ''), '') <> 'captured'
 GROUP BY 1
 ORDER BY 2 DESC, 1
"""

TOTAL_SQL = f"SELECT count(*) AS sessions FROM sessions s WHERE {ACTIVE}"


def _rows(conn, sql: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql)
        columns = [c.name for c in cur.description]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def collect(conn) -> dict:
    """Gather the whole picture in one pass. Pure reads."""
    unresolved = _rows(conn, UNRESOLVED_SQL)
    not_captured = _rows(conn, NOT_CAPTURED_SQL)
    return {
        "active_sessions": _rows(conn, TOTAL_SQL)[0]["sessions"],
        "policy_unresolved": unresolved,
        "target_unnavigable": _rows(conn, UNNAVIGABLE_SQL),
        "revoke_would_refuse": _rows(conn, REVOKE_TRAP_SQL)[0]["sessions"],
        "not_captured": not_captured,
        "not_captured_sessions": sum(int(row["sessions"]) for row in not_captured),
        "blocked_sessions": sum(int(row["sessions"]) for row in unresolved),
    }


def _advice(row: dict) -> str:
    """The specific fix for this group — never a generic 'investigate'."""
    if row["source_system"] == "(none)":
        return (
            "no source_system at all: the portal cannot be inferred. Re-capture these logins "
            "(POST /sessions/{key}/capture re-resolves the identity from the catalog)."
        )
    if not row["catalog_rows"]:
        return (
            f"portal {row['source_system']!r} has NO portal_catalog row: add it "
            "(POST /portal-catalog with a validated success_pattern), then these sessions "
            "resolve with no re-capture."
        )
    if not row["catalog_patterns"]:
        return (
            f"portal {row['source_system']!r} exists in portal_catalog but its success_pattern "
            "is empty: set a validated pattern on the catalog row."
        )
    return "policy present in the catalog — re-run the migration backfill to converge the rows."


def render(report: dict) -> str:
    lines: list[str] = []
    lines.append("Session policy readiness")
    lines.append("=" * 24)
    lines.append(f"captured, unexpired        : {report['active_sessions']}")
    lines.append(f"cannot resolve a policy    : {report['blocked_sessions']}")
    lines.append(f"never captured (UNPROBEABLE): {report.get('not_captured_sessions', 0)}")
    lines.append(f"revoke would refuse (409)  : {report['revoke_would_refuse']}")
    lines.append("")
    if not report["policy_unresolved"]:
        lines.append("Every captured session can resolve a probe policy.")
    else:
        lines.append("Sessions the run gate will REFUSE, grouped by portal:")
        for row in report["policy_unresolved"]:
            lines.append(f"  · {row['source_system']:<24} {row['sessions']:>4} session(s)")
            lines.append(f"      → {_advice(row)}")
    if report["target_unnavigable"]:
        lines.append("")
        lines.append("Sessions with no navigable probe target (typed UNPROBEABLE):")
        for row in report["target_unnavigable"]:
            lines.append(f"  · {row['source_system']:<24} {row['sessions']:>4} session(s)")
            lines.append("      → set login_url on the portal_catalog row, or re-capture.")
    if report["revoke_would_refuse"]:
        lines.append("")
        lines.append(
            f"{report['revoke_would_refuse']} bound session(s) have no source_system, so a "
            "revoke returns 409 REMEDIATION_CONTEXT_MISSING even for an admin — a repair "
            "descriptor cannot be built without a portal. Fill source_system first."
        )
    if report.get("not_captured"):
        lines.append("")
        lines.append(
            "Live sessions the metadata gate refuses BEFORE the policy gate (never captured, "
            "so typed UNPROBEABLE):"
        )
        for row in report["not_captured"]:
            lines.append(f"  · status={row['status']:<17} {row['sessions']:>4} session(s)")
        lines.append(
            "      → capture the login (POST /sessions/{key}/capture); a row that was never "
            "captured has nothing to probe, so no policy fix can help it."
        )
    if not (
        report["policy_unresolved"]
        or report["target_unnavigable"]
        or report["revoke_would_refuse"]
        or report.get("not_captured")
    ):
        lines.append("")
        lines.append("Nothing to do.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    # The DSN is passed EXPLICITLY rather than read from the environment here: the repo's
    # code-health guardrail owns env access (all of it belongs in the config module), and for
    # an operations command an explicit target is also safer — nobody points a pre-deploy
    # check at the wrong database because a shell still had a variable exported.
    parser.add_argument(
        "--dsn",
        default="",
        help='PostgreSQL DSN, e.g. --dsn "$AGENTOPS_DB_URL"',
    )
    args = parser.parse_args(argv)
    if not args.dsn:
        print('--dsn is required, e.g. --dsn "$AGENTOPS_DB_URL"', file=sys.stderr)
        return 2
    try:
        import psycopg
    except ImportError:  # pragma: no cover - psycopg is a hard dependency of the app
        print("psycopg is not installed in this interpreter", file=sys.stderr)
        return 2
    try:
        with psycopg.connect(args.dsn) as conn:
            report = collect(conn)
    except Exception as exc:  # noqa: BLE001 - a diagnostic must explain, not traceback
        print(f"cannot read the database: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True) if args.json else render(report))
    # A deploy gate must be non-zero whenever a LIVE session cannot run — whether the policy
    # gate refuses it (no usable pattern) or the metadata gate does (never captured).
    return 1 if (report["blocked_sessions"] or report["not_captured_sessions"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
