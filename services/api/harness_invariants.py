"""HARNESS-INVARIANTS — pure DAG & PR invariants (single-spine, no team-chat)."""

from __future__ import annotations

import subprocess
from typing import Any

from services.api.orgs import _rows

_repos_of = None  # seam — harness_watch gán _ticket_repos khi wire


def _checkpoint_waiting_findings(
    tickets: list[dict[str, Any]],
    live: list[dict[str, Any]],
    templates=None,
) -> list[dict[str, Any]]:
    """Flagged phase completed mà chưa có gate_decisions approved → finding
    checkpoint_waiting cho hộp Duyệt Gate; SLA 4h escalate."""
    out: list[dict[str, Any]] = []
    for t in tickets:
        template = (templates or {}).get(t.get("route") or "", [])
        for ph in template:
            if not ph.get("checkpoint") or ph.get("kind") == "checkpoint":
                continue
            key = ph["key"]
            done = any(
                (r.get("status") or "") == "completed"
                and str(r.get("task_title") or "").startswith(f"{t['id']}/{key}")
                for r in live
            )
            if not done:
                continue
            approved = _rows(
                "SELECT 1 FROM gate_decisions WHERE ticket_id=%s "
                "AND action='approved' AND gate_id LIKE %s LIMIT 1",
                (t["id"], f"%/{key}"),
            )
            if approved:
                continue
            out.append(
                {
                    "kind": "checkpoint_waiting",
                    "severity": "warning",
                    "message": (
                        f"Checkpoint '{key}' của ticket {t['id']} chờ duyệt "
                        "(decided_by người thật — SLA 4h quá hạn escalate)"
                    ),
                    "ticketId": t["id"],
                    "phase": key,
                }
            )
    return out


def work_done_ticket_open(tickets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """PR merged cho ticket mà ticket chưa done → converge registry.
    gh CLI fail-soft (không token / không mạng → bỏ qua)."""
    out: list[dict[str, Any]] = []
    if _repos_of is None:
        return out
    for t in tickets:
        if t.get("route") != "fullflow" or (t.get("status") or "") != "running":
            continue
        repos = _repos_of(t["id"])
        for repo in repos:
            try:
                res = subprocess.run(
                    [
                        "gh", "pr", "list", "-R", f"wakii-dev/{repo}",
                        "--state", "merged", "--search", t["id"],
                        "--json", "number", "--limit", "1",
                    ],
                    capture_output=True, text=True, timeout=15,
                )
            except Exception:  # noqa: BLE001
                continue
            if res.returncode == 0 and res.stdout.strip() not in ("[]", ""):
                out.append(
                    {
                        "kind": "work-done-ticket-open",
                        "severity": "error",
                        "message": (
                            f"PR cho ticket {t['id']} đã merged trên {repo} "
                            "mà ticket chưa done — converge registry"
                        ),
                        "ticketId": t["id"],
                        "repo": repo,
                    }
                )
                break
    return out
