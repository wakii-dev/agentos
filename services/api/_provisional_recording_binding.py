"""Draft source recording -> proposed fetch-agent reconciliation.

The portal-v2 wizard records sources before agents exist.  This module attaches
those draft-owned recordings after the generic composer creates fetch agents.
Matching is deterministic: stable source key, exact URL, URL host, then remaining
declaration order. Explicit duplicate identities fail loud instead of guessing.
"""
from __future__ import annotations

from urllib.parse import urlparse


class RecordingBindingAmbiguous(RuntimeError):
    """A draft recording cannot be mapped to exactly one portal fetch agent."""


def _host(value: object) -> str:
    try:
        return (urlparse(str(value or "")).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def _portal_agents(proposal: dict) -> list[dict]:
    found: list[dict] = []
    for card in proposal.get("agents") or []:
        if not isinstance(card, dict):
            continue
        spec = card.get("agent_spec") or {}
        recording_op = next((
            op for op in spec.get("operations") or []
            if isinstance(op, dict) and op.get("kind") == "fetch"
            and (op.get("params") or {}).get("access_method") == "browser_recording"
        ), None)
        if recording_op:
            cfg = card.get("config_draft") or {}
            params = recording_op.get("params") or {}
            found.append({
                "card": card,
                "agent_id": card.get("id") or spec.get("agent_id"),
                "source_key": cfg.get("source_key") or params.get("source_key"),
                "target_url": cfg.get("target_url") or params.get("target_url"),
            })
    return [item for item in found if item["agent_id"]]


def _unique_match(recording: dict, remaining: list[dict], field: str) -> dict | None:
    value = recording.get(field)
    if not value:
        return None
    matches = [candidate for candidate in remaining if candidate.get(field) == value]
    if len(matches) > 1:
        raise RecordingBindingAmbiguous(f"multiple fetch agents match {field}={value!r}")
    return matches[0] if matches else None


def _mapping(recordings: list[dict], agents: list[dict]) -> list[tuple[dict, dict]]:
    if len(recordings) != len(agents):
        raise RecordingBindingAmbiguous(
            f"{len(recordings)} provisional recordings for {len(agents)} portal fetch agents"
        )
    remaining = list(agents)
    pairs: list[tuple[dict, dict]] = []
    unmatched: list[dict] = []
    for rec in recordings:
        candidate = _unique_match(rec, remaining, "source_key")
        if candidate is None:
            candidate = _unique_match(rec, remaining, "target_url")
        if candidate is None:
            rec_host = _host(rec.get("target_url"))
            host_matches = [a for a in remaining if rec_host and _host(a.get("target_url")) == rec_host]
            if len(host_matches) == 1:
                candidate = host_matches[0]
            elif len(host_matches) > 1:
                raise RecordingBindingAmbiguous(
                    f"multiple fetch agents match target host {rec_host!r}"
                )
        if candidate is None:
            unmatched.append(rec)
            continue
        remaining.remove(candidate)
        pairs.append((rec, candidate))
    # Composer and persisted recordings both preserve source declaration order.
    if len(unmatched) > len(remaining):
        raise RecordingBindingAmbiguous("not enough portal fetch agents for provisional recordings")
    pairs.extend(zip(unmatched, remaining, strict=False))
    return pairs


def reconcile_provisional_recordings(store, proposal: dict, *, team_session_id: str,
                                     tenant_id: str | None = None) -> int:
    """Attach this draft's provisional recordings and hydrate proposal cards."""
    if not tenant_id:
        raise RecordingBindingAmbiguous(
            "tenant_id is required for provisional recording reconciliation"
        )
    agents = _portal_agents(proposal)
    if not agents:
        return 0
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT ar.id, ar.tenant_id, ar.source_key, ar.target_url, ar.session_ref "
               "FROM agent_recordings ar WHERE ar.team_session_id=%s AND ar.tenant_id=%s "
               "AND ar.agent_id IS NULL ORDER BY ar.recorded_at, ar.id",
            (team_session_id, tenant_id),
        )
    recordings = [dict(row) for row in rows]
    if not recordings:
        return 0
    tenant_ids = {row["tenant_id"] for row in recordings}
    if len(tenant_ids) != 1:
        raise RecordingBindingAmbiguous("draft recordings span multiple tenants")

    pairs = _mapping(recordings, agents)
    with store._conn() as c:
        for rec, match in pairs:
            aid = str(match["agent_id"])
            card = match["card"]
            cfg = card.setdefault("config_draft", {})
            cfg["recording_id"] = rec["id"]
            cfg["access_method"] = "browser_recording"
            store._exec(
                c, "INSERT INTO agents (agent_id, display_name, archetype, config_json, status) "
                   "VALUES (%s,%s,'fetch',%s,'active') ON CONFLICT (agent_id) DO NOTHING",
                (aid, card.get("name") or aid,
                 store._json({"recording_id": rec["id"], "access_method": "browser_recording"})),
            )
            version_row = store._fetchone(
                c, "SELECT COALESCE(MAX(version),0) AS mv FROM agent_recordings "
                   "WHERE agent_id=%s AND id<>%s", (aid, rec["id"]),
            )
            version = int(dict(version_row).get("mv", 0) if version_row else 0) + 1
            store._exec(
                c, "UPDATE agent_recordings SET agent_id=%s, version=%s "
                   "WHERE id=%s AND tenant_id=%s",
                (aid, version, rec["id"], rec["tenant_id"]),
            )
            store._exec(
                c, "UPDATE workflow_session_bindings SET agent_id=%s, updated_at=NOW() "
                   "WHERE tenant_id=%s AND team_session_id=%s AND source_key=%s "
                   "AND recording_id=%s AND scope='draft'",
                (aid, rec["tenant_id"], team_session_id, rec["source_key"], rec["id"]),
            )
    # Bind captured credentials only after a real agent identity exists.
    from services.runtime.session_vault import SessionVault
    vault = SessionVault()
    for rec, match in pairs:
        if rec.get("session_ref"):
            vault.bind_agent(rec["session_ref"], str(match["agent_id"]), bound_by="proposal_reconcile")
    return len(pairs)


__all__ = ["RecordingBindingAmbiguous", "reconcile_provisional_recordings"]
