"""D6 (report side) — the OUTPUT config surface: ScoreRow, aggregates, CSV export.

Pure, side-effect-free (no DB, no I/O): given a :class:`~services.runtime.scoring.
aggregate.ScoreResult` per conversation, build the generic ``ScoreRow`` (the exact
shape persisted to the ``qa_scores`` table), roll rows up by owner / group / intent
(avg score, count, %critical), and render a CSV. The Postgres SINK lives in
:mod:`services.runtime.scoring.sink`; this module is import-cheap and unit-testable
without a database.

Nothing here is use-case specific — the columns are the generic score schema
(``conversation_id, rubric_id, intent, total, max_total, per_step, critical_pct,
owner, group_key, model, run_id``); a pharmacist run and a call-centre run produce
the identical row shape.
"""
from __future__ import annotations

import csv
import io
from dataclasses import asdict, dataclass, field
from typing import Any

from .aggregate import ScoreResult

# The grouping dimensions a report may aggregate by (generic, not use-case columns).
GROUP_DIMENSIONS = ("owner", "group_key", "intent")


@dataclass(frozen=True)
class ScoreRow:
    """One persisted score — the exact ``qa_scores`` row shape. ``per_step`` is the
    JSONB breakdown ``{step_id: {score, max, applicable, evidence}}``."""
    conversation_id: str
    rubric_id: str
    intent: str
    total: float
    max_total: float
    per_step: dict[str, Any]
    critical_pct: float
    owner: str = ""
    group_key: str = ""
    model: str = ""
    run_id: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _per_step_dict(result: ScoreResult) -> dict[str, dict[str, Any]]:
    """Serialise a ScoreResult's per-step breakdown into the JSONB payload."""
    return {
        s.step_id: {
            "score": s.score,
            "max": s.max,
            "applicable": s.applicable,
            "evidence": s.evidence,
        }
        for s in result.steps
    }


def build_score_row(
    result: ScoreResult,
    *,
    conversation_id: str,
    rubric_id: str,
    owner: str = "",
    group_key: str = "",
    model: str = "",
    run_id: str = "",
) -> ScoreRow:
    """Turn a deterministic :class:`ScoreResult` + the conversation's metadata into a
    persistable :class:`ScoreRow` (the ``qa_scores`` shape). No arithmetic here — the
    numbers come straight from ``aggregate()``."""
    return ScoreRow(
        conversation_id=conversation_id,
        rubric_id=rubric_id,
        intent=result.intent,
        total=result.total,
        max_total=result.max_total,
        per_step=_per_step_dict(result),
        critical_pct=result.critical_pct,
        owner=owner,
        group_key=group_key,
        model=model,
        run_id=run_id,
    )


@dataclass(frozen=True)
class GroupAggregate:
    """Roll-up for one group key: mean score, count, and the % of rows that hit a
    critical (điểm-liệt) penalty."""
    dimension: str
    key: str
    count: int
    avg_total: float
    avg_max_total: float
    critical_pct: float  # share of rows with critical_pct > 0, as a 0..100 percentage


def aggregate_scores(rows: list[ScoreRow], *, by: str) -> list[GroupAggregate]:
    """Aggregate ``rows`` by one dimension (``owner`` | ``group_key`` | ``intent``):
    per group → count, average total, average max_total, and the percentage of rows
    that incurred a critical penalty. Groups are returned in sorted-key order
    (deterministic)."""
    if by not in GROUP_DIMENSIONS:
        raise ValueError(f"aggregate 'by' must be one of {GROUP_DIMENSIONS}, got {by!r}")
    buckets: dict[str, list[ScoreRow]] = {}
    for r in rows:
        buckets.setdefault(str(getattr(r, by) or ""), []).append(r)

    out: list[GroupAggregate] = []
    for key in sorted(buckets):
        grp = buckets[key]
        n = len(grp)
        avg_total = sum(r.total for r in grp) / n if n else 0.0
        avg_max = sum(r.max_total for r in grp) / n if n else 0.0
        crit = sum(1 for r in grp if r.critical_pct > 0)
        out.append(GroupAggregate(
            dimension=by,
            key=key,
            count=n,
            avg_total=round(avg_total, 2),
            avg_max_total=round(avg_max, 2),
            critical_pct=round(100.0 * crit / n, 2) if n else 0.0,
        ))
    return out


# Per-conversation CSV columns (per_step is JSON-encoded into one cell).
CSV_COLUMNS = (
    "conversation_id", "owner", "group_key", "intent",
    "total", "max_total", "critical_pct", "model", "run_id", "per_step",
)


def rows_to_csv(rows: list[ScoreRow]) -> str:
    """Render score rows as CSV text (header + one row per conversation). ``per_step`` is
    JSON-encoded into a single cell so the CSV stays flat and generic."""
    import json

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_COLUMNS)
    for r in rows:
        writer.writerow([
            r.conversation_id, r.owner, r.group_key, r.intent,
            r.total, r.max_total, r.critical_pct, r.model, r.run_id,
            json.dumps(r.per_step, ensure_ascii=False),
        ])
    return buf.getvalue()


@dataclass(frozen=True)
class OutputConfig:
    """The OUTPUT config surface: WHERE scores go (``sink``: ``pg`` | ``memory``),
    the ``table`` name (pg), which dimensions to aggregate by, and whether to emit CSV."""
    sink: str = "pg"
    table: str = "qa_scores"
    group_by: list[str] = field(default_factory=lambda: ["owner"])
    csv_export: bool = False

    def validate(self) -> None:
        if self.sink not in ("pg", "memory"):
            raise ValueError(f"output.sink must be 'pg' | 'memory', got {self.sink!r}")
        bad = [g for g in self.group_by if g not in GROUP_DIMENSIONS]
        if bad:
            raise ValueError(f"output.group_by must be subset of {GROUP_DIMENSIONS}, bad={bad}")

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "OutputConfig":
        cfg = cls(
            sink=str(d.get("sink", "pg")),
            table=str(d.get("table", "qa_scores")),
            group_by=list(d.get("group_by") or ["owner"]),
            csv_export=bool(d.get("csv_export", False)),
        )
        cfg.validate()
        return cfg


__all__ = [
    "ScoreRow", "GroupAggregate", "OutputConfig",
    "build_score_row", "aggregate_scores", "rows_to_csv",
    "GROUP_DIMENSIONS", "CSV_COLUMNS",
]
