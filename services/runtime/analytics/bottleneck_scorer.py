"""Composite bottleneck scorer + deterministic ranking (T-03, R-01).

Pure functions over the raw rows returned by :mod:`bottleneck_queries`. No DB, no
HTTP — fully unit-testable. The scorer:

  1. aggregates each of the four signals into per-bottleneck rows, where a
     bottleneck is one of kind ``gate`` | ``worker`` | ``handoff`` | ``step``;
  2. min-max normalizes each raw signal into ``[0, 1]`` within the result set;
  3. combines them with explicit, config-driven weights into a single
     ``composite`` score;
  4. ranks rows by composite DESC with a DETERMINISTIC tie-break
     (``-composite, kind, ref``) so the same input window always yields the same
     order (R-01 acceptance);
  5. flags rows whose sample size is below ``min_sample`` as ``low_confidence``
     (kept, never hidden) and attaches evidence refs.

The four signals (definitions are the load-bearing contract, R-01..R-04):

  * ``p95_wait_ms``         — p95 of (decided_at − created_at) per approval gate.
  * ``escalation_density``  — escalate/require_human ÷ invocations per policy/worker.
  * ``retry_rate``          — fraction of attempt-groups whose max attempt > 1.
  * ``blocked_blast_radius``— distinct downstream steps blocked by this step.

Composite = w_wait·norm(p95_wait) + w_esc·norm(esc) + w_retry·norm(retry)
          + w_block·norm(blast). Each kind contributes whichever signals are
defined for it; undefined signals are 0 so a gate's score is wait-dominated and
a worker's score is escalation/retry-dominated, as intended.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

ESCALATE_EFFECTS = {"escalate", "require_human"}

# Matches the dag_scheduler blocked-propagation message format
# ("blocked by upstream failure: <step>") to attribute a blocked downstream step
# back to the originating step (R-04 blast radius).
_BLOCKED_RE = re.compile(r"blocked by upstream failure:\s*([^\s,;]+)", re.IGNORECASE)


@dataclass(frozen=True)
class SignalWeights:
    """Composite weights for the four normalized signals (config-driven, §4.2)."""

    wait: float = 0.40
    escalation: float = 0.25
    retry: float = 0.20
    blocked: float = 0.15

    def normalized(self) -> "SignalWeights":
        """Re-normalize so the weights sum to 1.0 (defensive against bad config)."""
        total = self.wait + self.escalation + self.retry + self.blocked
        if total <= 0:
            return SignalWeights()
        return SignalWeights(
            wait=self.wait / total,
            escalation=self.escalation / total,
            retry=self.retry / total,
            blocked=self.blocked / total,
        )


DEFAULT_WEIGHTS = SignalWeights()


@dataclass
class BottleneckRow:
    """One ranked bottleneck with its signals, composite, confidence + evidence."""

    kind: str  # gate | worker | handoff | step
    ref: str  # gate role+step / worker_id / from→to pair / step_id
    label: str  # human-readable display ref
    # Raw signals (None when not applicable to this kind).
    p95_wait_ms: float | None = None
    p50_wait_ms: float | None = None
    max_wait_ms: float | None = None
    pending_n: int = 0
    oldest_pending_ms: float | None = None
    escalation_density: float | None = None
    retry_rate: float | None = None
    blocked_blast_radius: int | None = None
    handoff_failure_rate: float | None = None
    # Confidence + composite.
    sample_n: int = 0
    low_confidence: bool = False
    composite: float = 0.0
    rank: int = 0
    # Drill-down context.
    top_reasons: list[str] = field(default_factory=list)
    dominant_error_code: str | None = None
    evidence: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "ref": self.ref,
            "label": self.label,
            "signals": {
                "p95_wait_ms": _round(self.p95_wait_ms),
                "p50_wait_ms": _round(self.p50_wait_ms),
                "max_wait_ms": _round(self.max_wait_ms),
                "pending_n": self.pending_n,
                "oldest_pending_ms": _round(self.oldest_pending_ms),
                "escalation_density": _round(self.escalation_density, 4),
                "retry_rate": _round(self.retry_rate, 4),
                "blocked_blast_radius": self.blocked_blast_radius,
                "handoff_failure_rate": _round(self.handoff_failure_rate, 4),
            },
            "sample_n": self.sample_n,
            "low_confidence": self.low_confidence,
            "composite": _round(self.composite, 6),
            "rank": self.rank,
            "top_reasons": self.top_reasons,
            "dominant_error_code": self.dominant_error_code,
            "evidence": self.evidence,
        }


# ── per-signal aggregation ────────────────────────────────────────────────────
def aggregate_gates(wait_samples: list[dict], *, sla_ms: float | None = None) -> list[BottleneckRow]:
    """Group approval rows into per-(approver_role, step_id) gate bottlenecks (R-02)."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for s in wait_samples:
        groups.setdefault((s["approver_role"], s["step_id"]), []).append(s)

    rows: list[BottleneckRow] = []
    for (role, step_id), samples in groups.items():
        decided = [s["wait_ms"] for s in samples if s["wait_ms"] is not None]
        pending = [s for s in samples if s["decided_at"] is None]
        pending_ages = [a for a in (_pending_age_ms(s) for s in pending) if a is not None]
        ref = f"{role}::{step_id}"
        row = BottleneckRow(
            kind="gate", ref=ref, label=f"{role} @ {step_id}" if role else step_id,
            p50_wait_ms=_percentile(decided, 50),
            p95_wait_ms=_percentile(decided, 95),
            max_wait_ms=max(decided) if decided else None,
            pending_n=len(pending),
            oldest_pending_ms=max(pending_ages) if pending_ages else None,
            sample_n=len(decided),
        )
        row.evidence = _evidence_from([
            {"run_id": s["run_id"], "approval_id": s["approval_id"], "step_id": s["step_id"]}
            for s in samples
        ])
        rows.append(row)
    return rows


def aggregate_escalations(rows: list[dict], *, max_reasons: int = 3) -> list[BottleneckRow]:
    """Group policy-decision rows into per-(policy_name, worker_id) bottlenecks (R-03)."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        groups.setdefault((r["policy_name"], r["worker_id"]), []).append(r)

    out: list[BottleneckRow] = []
    for (policy, worker), items in groups.items():
        total = len(items)
        escalated = [it for it in items if it["effect"] in ESCALATE_EFFECTS]
        density = (len(escalated) / total) if total else None
        # Top distinct reasons (preserve first-seen order, de-duplicated, capped).
        reasons: list[str] = []
        for it in escalated:
            rsn = it["reason"].strip()
            if rsn and rsn not in reasons:
                reasons.append(rsn)
            if len(reasons) >= max_reasons:
                break
        ref = f"{policy}::{worker}"
        row = BottleneckRow(
            kind="worker", ref=ref, label=f"{worker} · {policy}" if worker else policy,
            escalation_density=density, sample_n=total, top_reasons=reasons,
        )
        row.evidence = _evidence_from([
            {"run_id": it["run_id"], "invocation_id": it["invocation_id"], "step_id": it["step_id"]}
            for it in escalated
        ])
        out.append(row)
    return out


def aggregate_retries(rows: list[dict]) -> list[BottleneckRow]:
    """Group invocation rows into per-(worker_id, step_id) retry bottlenecks (R-04).

    An attempt-GROUP is the set of invocations sharing
    ``(worker_id, step_id, run_id, correlation_id)``. retry_rate = fraction of
    groups whose max attempt > 1. The dominant error_code is the mode over
    retried groups.
    """
    by_key: dict[tuple[str, str], dict[tuple, dict]] = {}
    for r in rows:
        key = (r["worker_id"], r["step_id"])
        grp_id = (r["run_id"], r["correlation_id"], r["step_id"], r["worker_id"])
        grp = by_key.setdefault(key, {}).setdefault(
            grp_id, {"max_attempt": 0, "error_codes": [], "run_id": r["run_id"]})
        grp["max_attempt"] = max(grp["max_attempt"], r["attempt"])
        if r["error_code"]:
            grp["error_codes"].append(r["error_code"])

    out: list[BottleneckRow] = []
    for (worker, step_id), groups in by_key.items():
        total = len(groups)
        retried = [g for g in groups.values() if g["max_attempt"] > 1]
        rate = (len(retried) / total) if total else None
        dominant = _mode([ec for g in retried for ec in g["error_codes"]])
        ref = f"{worker}::{step_id}"
        row = BottleneckRow(
            kind="step", ref=ref, label=f"{step_id} ({worker})" if worker else step_id,
            retry_rate=rate, sample_n=total, dominant_error_code=dominant,
        )
        row.evidence = _evidence_from([
            {"run_id": g["run_id"], "step_id": step_id} for g in retried
        ])
        # Fold blast radius in later (see merge_blocked).
        out.append(row)
    return out


def aggregate_blocked(rows: list[dict]) -> dict[str, dict]:
    """Compute blocked blast radius per originating step (R-04).

    Returns ``{origin_step_id: {radius, evidence}}`` — distinct downstream steps
    that entered blocked/waiting because the origin failed/stalled, parsed from
    the dag_scheduler propagation message.
    """
    origin_downstream: dict[str, set[str]] = {}
    origin_evidence: dict[str, list[dict]] = {}
    for r in rows:
        if r["status"] not in ("blocked", "waiting"):
            continue
        m = _BLOCKED_RE.search(r["error"])
        if not m:
            continue
        origin = m.group(1)
        origin_downstream.setdefault(origin, set()).add(r["step_id"])
        origin_evidence.setdefault(origin, []).append(
            {"run_id": r["run_id"], "step_id": r["step_id"]})
    return {
        origin: {"radius": len(downstream), "evidence": origin_evidence.get(origin, [])}
        for origin, downstream in origin_downstream.items()
    }


def aggregate_handoffs(rows: list[dict]) -> list[BottleneckRow]:
    """Group handoff rows into per-(from→to) friction bottlenecks (R-04)."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        groups.setdefault((r["from_worker_id"], r["to_worker_id"]), []).append(r)

    out: list[BottleneckRow] = []
    for (frm, to), items in groups.items():
        total = len(items)
        failed = [it for it in items if it["status"] == "failed"]
        fail_rate = (len(failed) / total) if total else None
        ref = f"{frm}->{to}"
        row = BottleneckRow(
            kind="handoff", ref=ref, label=f"{frm} → {to}",
            handoff_failure_rate=fail_rate, sample_n=total,
        )
        row.evidence = _evidence_from([
            {"run_id": it["run_id"]} for it in failed
        ])
        out.append(row)
    return out


# ── ranking ───────────────────────────────────────────────────────────────────
def rank_bottlenecks(rows: list[BottleneckRow], *, weights: SignalWeights,
                     min_sample: int) -> list[BottleneckRow]:
    """Normalize signals, compute composite, flag confidence, rank deterministically.

    Each raw signal is min-max scaled into [0,1] across ALL rows that define it.
    A row's composite uses only the signals applicable to its kind; absent signals
    contribute 0. Ties break on ``(kind, ref)`` so ordering is reproducible (R-01).
    """
    w = weights.normalized()

    wait_vals = [r.p95_wait_ms for r in rows if r.p95_wait_ms is not None]
    esc_vals = [r.escalation_density for r in rows if r.escalation_density is not None]
    retry_vals = [r.retry_rate for r in rows if r.retry_rate is not None]
    block_vals = [float(r.blocked_blast_radius) for r in rows if r.blocked_blast_radius]
    # Handoff failure is structural friction, so it shares the "blocked" weight
    # axis (not retry) — see the score accumulation below.
    hand_vals = [r.handoff_failure_rate for r in rows if r.handoff_failure_rate is not None]

    wait_norm = _minmax(wait_vals)
    esc_norm = _minmax(esc_vals)
    retry_norm = _minmax(retry_vals)
    block_norm = _minmax(block_vals)
    hand_norm = _minmax(hand_vals)

    for r in rows:
        score = 0.0
        if r.p95_wait_ms is not None:
            score += w.wait * wait_norm(r.p95_wait_ms)
        if r.escalation_density is not None:
            score += w.escalation * esc_norm(r.escalation_density)
        if r.retry_rate is not None:
            score += w.retry * retry_norm(r.retry_rate)
        if r.blocked_blast_radius:
            score += w.blocked * block_norm(float(r.blocked_blast_radius))
        if r.handoff_failure_rate is not None:
            # Handoff friction is structural — share the blocked weight axis.
            score += w.blocked * hand_norm(r.handoff_failure_rate)
        r.composite = score
        r.low_confidence = r.sample_n < min_sample

    ranked = sorted(rows, key=lambda r: (-r.composite, r.kind, r.ref))
    for i, r in enumerate(ranked, start=1):
        r.rank = i
    return ranked


# ── helpers ───────────────────────────────────────────────────────────────────
def _minmax(values: list[float]):
    """Return a min-max normalizer over ``values`` mapping into [0,1].

    Constant or empty input → everything maps to 0.0 (no spurious differentiation).
    """
    if not values:
        return lambda _v: 0.0
    lo, hi = min(values), max(values)
    if hi <= lo:
        return lambda _v: 0.0
    span = hi - lo
    return lambda v: (v - lo) / span


def _percentile(values: list[float], pct: int) -> float | None:
    """Linear-interpolation percentile (matches metrics.value_service._percentile)."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def _mode(values: list[str]) -> str | None:
    """Most frequent string (deterministic tie-break by value), or None."""
    if not values:
        return None
    counts: dict[str, int] = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def _pending_age_ms(sample: dict) -> float | None:
    """Age of a still-pending approval gate from created_at to now (ms)."""
    from datetime import datetime, timezone

    created = sample.get("created_at")
    if isinstance(created, str):
        try:
            created = datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(created, datetime):
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    now = datetime.now(created.tzinfo)
    return max(0.0, (now - created).total_seconds() * 1000.0)


def _evidence_from(refs: list[dict], *, cap: int = 5) -> list[dict]:
    """De-duplicate + cap evidence refs so each bottleneck links to concrete runs."""
    seen: set[tuple] = set()
    out: list[dict] = []
    for ref in refs:
        key = tuple(sorted((k, v) for k, v in ref.items() if v))
        if key in seen:
            continue
        seen.add(key)
        out.append({k: v for k, v in ref.items() if v})
        if len(out) >= cap:
            break
    return out


def _round(v: float | None, ndigits: int = 2) -> float | None:
    return round(v, ndigits) if v is not None else None
