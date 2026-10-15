"""BottleneckService — tenant-scoped diagnosis orchestration (T-04, T-05, T-06).

Spec: ``docs/specs/flow-bottleneck-diagnosis-goals.html`` §4.2/§4.3.

Wires :mod:`bottleneck_queries` (tenant-scoped read SQL) into
:mod:`bottleneck_scorer` (pure composite ranking) to produce a ranked,
evidence-linked diagnosis for a ``(tenant, domain, window)`` scope, plus:

  * an evidence resolver (T-04, R-05) — given a bottleneck ``ref``, return the
    concrete run/step/approval references behind it so a leader can drill in;
  * a snapshot refresh path (T-05) — materialize the ranked diagnosis into
    ``bottleneck_snapshots`` for dashboard speed (cache, never authoritative).

This layer is pure-compute + read SQL (no HTTP knowledge). The API adapter
(:mod:`services.api.routes_diagnosis`) derives the tenant from identity and calls
:meth:`diagnose` / :meth:`evidence_for` / :meth:`refresh_snapshot`.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from services.time_utils import utc_now_iso

from . import bottleneck_queries as q
from .bottleneck_scorer import (
    BottleneckRow,
    SignalWeights,
    aggregate_blocked,
    aggregate_escalations,
    aggregate_gates,
    aggregate_handoffs,
    aggregate_retries,
    rank_bottlenecks,
)

Window = tuple[str, str]


class BottleneckService:
    """Compute + cache the ranked bottleneck diagnosis for a scope."""

    def __init__(self, store: Any, *, weights: SignalWeights, min_sample: int,
                 pending_sla_hours: float = 24.0):
        self._store = store
        self._weights = weights
        self._min_sample = min_sample
        self._pending_sla_ms = pending_sla_hours * 3600_000.0

    # ── core diagnosis (R-01..R-05) ──────────────────────────────────────
    def diagnose(self, *, tenant_id: str | None, window: Window,
                 domain: str | None = None, limit: int | None = None) -> dict:
        """Ranked, evidence-linked bottleneck diagnosis for the scope.

        ``tenant_id=None`` is the admin cross-tenant scope (no tenant predicate).
        Returns a serializable dict: scope echo, run sample size, and the ranked
        bottleneck rows (each with signals, composite, low_confidence + evidence).
        """
        rows = self._collect_rows(tenant_id=tenant_id, window=window, domain=domain)
        ranked = rank_bottlenecks(rows, weights=self._weights, min_sample=self._min_sample)
        if limit is not None:
            ranked = ranked[:limit]
        run_n = q.run_count(self._store, tenant_id=tenant_id, window=window, domain=domain)
        return {
            "scope": {
                "tenant_id": tenant_id,
                "domain": domain,
                "window": {"from": window[0], "to": window[1]},
            },
            "run_count": run_n,
            "weights": {
                "wait": self._weights.wait,
                "escalation": self._weights.escalation,
                "retry": self._weights.retry,
                "blocked": self._weights.blocked,
            },
            "pending_sla_hours": self._pending_sla_ms / 3600_000.0,
            "bottlenecks": [self._decorate(r).as_dict() for r in ranked],
        }

    def _collect_rows(self, *, tenant_id: str | None, window: Window,
                      domain: str | None) -> list[BottleneckRow]:
        """Run every signal query + aggregate into a single bottleneck-row list."""
        gate_samples = q.gate_wait_samples(
            self._store, tenant_id=tenant_id, window=window, domain=domain)
        esc_rows = q.escalation_rows(
            self._store, tenant_id=tenant_id, window=window, domain=domain)
        attempt_rows = q.invocation_attempt_rows(
            self._store, tenant_id=tenant_id, window=window, domain=domain)
        blocked_rows = q.blocked_step_rows(
            self._store, tenant_id=tenant_id, window=window, domain=domain)
        handoff_rows = q.handoff_rows(
            self._store, tenant_id=tenant_id, window=window, domain=domain)

        gates = aggregate_gates(gate_samples, sla_ms=self._pending_sla_ms)
        workers = aggregate_escalations(esc_rows)
        steps = aggregate_retries(attempt_rows)
        handoffs = aggregate_handoffs(handoff_rows)

        # Fold blocked blast radius into the matching retry/step row (or emit a
        # standalone 'step' row when the origin had no retries).
        blocked = aggregate_blocked(blocked_rows)
        steps = self._merge_blocked(steps, blocked)

        return [*gates, *workers, *steps, *handoffs]

    @staticmethod
    def _merge_blocked(steps: list[BottleneckRow], blocked: dict[str, dict]) -> list[BottleneckRow]:
        """Attach blast radius to the step row sharing the origin step_id.

        A retry row's ``ref`` is ``"<worker>::<step_id>"``; we match on the trailing
        ``step_id``. Origins with no retry row get a standalone ``step`` row so the
        blast-radius signal is never dropped (R-04).
        """
        by_step: dict[str, BottleneckRow] = {}
        for s in steps:
            step_id = s.ref.split("::", 1)[-1]
            by_step.setdefault(step_id, s)
        for origin, info in blocked.items():
            radius = info["radius"]
            evidence = info["evidence"]
            existing = by_step.get(origin)
            if existing is not None:
                existing.blocked_blast_radius = radius
                existing.evidence = _merge_evidence(existing.evidence, evidence)
            else:
                row = BottleneckRow(
                    kind="step", ref=f"::{origin}", label=origin,
                    blocked_blast_radius=radius, sample_n=radius,
                    evidence=evidence[:5])
                steps.append(row)
                by_step[origin] = row
        return steps

    def _decorate(self, row: BottleneckRow) -> BottleneckRow:
        """Mark gates whose oldest pending exceeds the SLA as at-risk (R-02)."""
        if row.kind == "gate" and row.oldest_pending_ms is not None:
            if row.oldest_pending_ms > self._pending_sla_ms:
                row.top_reasons = [*row.top_reasons, "pending_over_sla"]
        return row

    # ── evidence resolver (T-04, R-05) ───────────────────────────────────
    def evidence_for(self, *, ref: str, tenant_id: str | None, window: Window,
                     domain: str | None = None) -> dict | None:
        """Resolve concrete run/step/approval refs for one bottleneck ``ref``.

        Recomputes the diagnosis for the scope and returns the matching row's
        evidence (so the link is always tenant-scoped + fresh). Returns None when
        no bottleneck with that ref exists in scope (caller → 404, no existence
        leak across tenants).
        """
        rows = self._collect_rows(tenant_id=tenant_id, window=window, domain=domain)
        ranked = rank_bottlenecks(rows, weights=self._weights, min_sample=self._min_sample)
        for r in ranked:
            if r.ref == ref:
                d = self._decorate(r).as_dict()
                return {"ref": ref, "kind": r.kind, "label": r.label,
                        "evidence": d["evidence"], "signals": d["signals"]}
        return None

    # ── snapshot refresh (T-05) ──────────────────────────────────────────
    def refresh_snapshot(self, *, workspace: str, window_days: int,
                         domain: str | None = None) -> dict:
        """Compute + persist a ranked snapshot for dashboard speed (cache only).

        The snapshot is NEVER authoritative — the live ``diagnose`` path remains
        source of truth. ``workspace`` is the chain from the caller's identity.
        """
        window = _trailing_window(window_days)
        result = self.diagnose(tenant_id=workspace, window=window, domain=domain)
        ranked_json = json.dumps(result["bottlenecks"])
        computed_at = utc_now_iso()
        with self._store._conn() as c:
            # Phase-1: stamp tenant_id (= workspace, the caller's chain) so tenant
            # isolation is a uniform schema invariant. Reads stay scoped by
            # ``workspace`` (no behaviour change).
            self._store._exec(c, (
                "INSERT INTO bottleneck_snapshots (workspace, domain, window_days, "
                "computed_at, ranked_json, tenant_id) VALUES (%s,%s,%s,%s,%s,%s)"
            ), (workspace, domain or "", window_days, computed_at, ranked_json, workspace))
        return {"workspace": workspace, "domain": domain or "",
                "window_days": window_days, "computed_at": computed_at,
                "bottlenecks": result["bottlenecks"]}

    def latest_snapshot(self, *, workspace: str, window_days: int,
                        domain: str | None = None) -> dict | None:
        """Most recent cached snapshot for the scope, or None (R-01)."""
        sql = (
            "SELECT computed_at, ranked_json FROM bottleneck_snapshots "
            "WHERE workspace = %s AND domain = %s AND window_days = %s "
            "ORDER BY computed_at DESC LIMIT 1"
        )
        with self._store._conn() as c:
            row = self._store._fetchone(c, sql, (workspace, domain or "", window_days))
        if not row:
            return None
        d = dict(row)
        raw = d.get("ranked_json")
        try:
            bottlenecks = json.loads(raw) if isinstance(raw, str) else (raw or [])
        except (ValueError, TypeError):
            bottlenecks = []
        return {"workspace": workspace, "domain": domain or "",
                "window_days": window_days, "computed_at": _iso(d.get("computed_at")),
                "bottlenecks": bottlenecks}


# ── helpers ──────────────────────────────────────────────────────────────────
def _merge_evidence(a: list[dict], b: list[dict], *, cap: int = 5) -> list[dict]:
    """Merge two evidence lists, de-duplicating, capped."""
    seen: set[tuple] = set()
    out: list[dict] = []
    for ref in [*a, *b]:
        key = tuple(sorted((k, v) for k, v in ref.items() if v))
        if key in seen:
            continue
        seen.add(key)
        out.append(ref)
        if len(out) >= cap:
            break
    return out


def _trailing_window(days: int) -> Window:
    """A ``[now - days, now)`` window as ISO strings (UTC)."""
    now = datetime.now(timezone.utc)
    return ((now - timedelta(days=days)).isoformat(), now.isoformat())


def _iso(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v)
