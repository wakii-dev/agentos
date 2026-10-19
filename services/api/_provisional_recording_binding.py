"""Draft source recording -> proposed fetch-skill reconciliation.

The portal-v2 wizard records sources before skills exist.  This module attaches
those draft-owned recordings after the generic composer creates fetch skills.
Matching is deterministic: stable source key, exact URL, URL host, then remaining
declaration order. Explicit duplicate identities fail loud instead of guessing.
"""
from __future__ import annotations

from urllib.parse import urlparse


class RecordingBindingAmbiguous(RuntimeError):
    """A draft recording cannot be mapped to exactly one portal fetch skill."""


def _host(value: object) -> str:
    try:
        return (urlparse(str(value or "")).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def _portal_skills(proposal: dict) -> list[dict]:
    found: list[dict] = []
    for card in proposal.get("skills") or []:
        if not isinstance(card, dict):
            continue
        spec = card.get("skill_spec") or {}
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
                "skill_id": card.get("id") or spec.get("skill_id"),
                "source_key": cfg.get("source_key") or params.get("source_key"),
                "target_url": cfg.get("target_url") or params.get("target_url"),
            })
    return [item for item in found if item["skill_id"]]


def _unique_match(recording: dict, remaining: list[dict], field: str) -> dict | None:
    value = recording.get(field)
    if not value:
        return None
    matches = [candidate for candidate in remaining if candidate.get(field) == value]
    if len(matches) > 1:
        raise RecordingBindingAmbiguous(f"multiple fetch skills match {field}={value!r}")
    return matches[0] if matches else None


def _mapping(recordings: list[dict], skills: list[dict]) -> list[tuple[dict, dict]]:
    if len(recordings) != len(skills):
        raise RecordingBindingAmbiguous(
            f"{len(recordings)} provisional recordings for {len(skills)} portal fetch skills"
        )
    remaining = list(skills)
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
                    f"multiple fetch skills match target host {rec_host!r}"
                )
        if candidate is None:
            unmatched.append(rec)
            continue
        remaining.remove(candidate)
        pairs.append((rec, candidate))
    # Composer and persisted recordings both preserve source declaration order.
    if len(unmatched) > len(remaining):
        raise RecordingBindingAmbiguous("not enough portal fetch skills for provisional recordings")
    pairs.extend(zip(unmatched, remaining, strict=False))
    return pairs


def reconcile_provisional_recordings(store, proposal: dict, *, team_session_id: str,
                                     tenant_id: str | None = None) -> int:
    """Attach this draft's provisional recordings and hydrate proposal cards."""
    if not tenant_id:
        raise RecordingBindingAmbiguous(
            "tenant_id is required for provisional recording reconciliation"
        )
    skills = _portal_skills(proposal)
    if not skills:
        return 0
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT ar.id, ar.tenant_id, ar.source_key, ar.target_url, ar.session_ref "
               "FROM skill_recordings ar WHERE ar.team_session_id=%s AND ar.tenant_id=%s "
               "AND ar.skill_id IS NULL ORDER BY ar.recorded_at, ar.id",
            (team_session_id, tenant_id),
        )
    recordings = [dict(row) for row in rows]
    if not recordings:
        return 0
    tenant_ids = {row["tenant_id"] for row in recordings}
    if len(tenant_ids) != 1:
        raise RecordingBindingAmbiguous("draft recordings span multiple tenants")

    pairs = _mapping(recordings, skills)
    with store._conn() as c:
        for rec, match in pairs:
            aid = str(match["skill_id"])
            card = match["card"]
            cfg = card.setdefault("config_draft", {})
            cfg["recording_id"] = rec["id"]
            cfg["access_method"] = "browser_recording"
            store._exec(
                # No skill-type column in v3 (OQ-22 / ADR-0058 §6) — the v2 'fetch'
                # value is derived from the worker's capability links on read.
                c, "INSERT INTO workers (worker_id, display_name, config_json, status) "
                   "VALUES (%s,%s,%s,'active') ON CONFLICT (worker_id) DO NOTHING",
                (aid, card.get("name") or aid,
                 store._json({"recording_id": rec["id"], "access_method": "browser_recording"})),
            )
            # v3: the recording's FK parent is ``skills(id)``, not the roster row —
            # reconciliation attaches the provisional recording to this skill id, so the
            # skill must exist first (same ensure the v1 teach lane uses).
            from ._recording_shared import ensure_skill_row

            ensure_skill_row(store, c, skill_id=aid, tenant_id=tenant_id,
                             name=card.get("name") or aid)
            version_row = store._fetchone(
                c, "SELECT COALESCE(MAX(version),0) AS mv FROM skill_recordings "
                   "WHERE skill_id=%s AND id<>%s", (aid, rec["id"]),
            )
            version = int(dict(version_row).get("mv", 0) if version_row else 0) + 1
            store._exec(
                c, "UPDATE skill_recordings SET skill_id=%s, version=%s "
                   "WHERE id=%s AND tenant_id=%s",
                (aid, version, rec["id"], rec["tenant_id"]),
            )
            store._exec(
                c, "UPDATE workflow_session_bindings SET worker_id=%s, updated_at=NOW() "
                   "WHERE tenant_id=%s AND team_session_id=%s AND source_key=%s "
                   "AND recording_id=%s AND scope='draft'",
                (aid, rec["tenant_id"], team_session_id, rec["source_key"], rec["id"]),
            )
    # Bind captured credentials only after a real skill identity exists.
    from services.runtime.session_vault import SessionVault
    vault = SessionVault()
    for rec, match in pairs:
        if rec.get("session_ref"):
            vault.bind_worker(rec["session_ref"], str(match["skill_id"]),
                              bound_by="proposal_reconcile")
    return len(pairs)


__all__ = ["RecordingBindingAmbiguous", "reconcile_provisional_recordings"]
