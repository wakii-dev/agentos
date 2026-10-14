"""Objective CRUD + validation + realized-point ingestion (T-08, T-13, R-07/R-08).

Tenant-scoped read/write SQL beside the psycopg sync store — the same convention
as ``metrics.value_queries``. ALL values are bound parameters; the only
interpolated fragments are the
dialect-fixed ON CONFLICT / placeholder shapes, which carry no user input.

An ``objective`` is a quantified leader goal (baseline → target by a horizon),
scoped to ``(workspace, domain)`` where ``workspace`` is the chain from the
caller's Keycloak identity (never a request field — enforced by the API layer).
``objective_points`` is an append-only realized-vs-expected series.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from services.time_utils import utc_now_iso as _now_iso

from .goal_status import GoalStatus, compute_status


class ObjectiveValidationError(ValueError):
    """A create/edit payload violated a field rule (maps to a 400 field error)."""

    def __init__(self, field: str, message: str):
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")


@dataclass(frozen=True)
class _Cols:
    """Column list shared by INSERT + SELECT so the row shape stays in sync."""

    names = (
        "objective_id", "workspace", "domain", "title", "metric_key", "direction",
        "baseline_value", "baseline_at", "target_value", "horizon_date",
        "bottleneck_ref", "created_by", "created_at", "updated_at", "status",
    )


_DIRECTIONS = ("increase", "decrease")


class GoalsStore:
    """Persistence for objectives + their realized series (R-07, R-08)."""

    def __init__(self, store: Any):
        self._store = store

    # ── validation ───────────────────────────────────────────────────────
    @staticmethod
    def validate(payload: dict) -> dict:
        """Validate + normalize a create payload (R-07).

        Enforces the direction/target consistency rule: a ``decrease`` objective
        must have ``target < baseline`` and an ``increase`` must have
        ``target > baseline`` — otherwise the objective is unachievable/nonsensical.
        Returns a normalized dict (typed values, trimmed strings). Raises
        :class:`ObjectiveValidationError` on the first offending field.
        """
        title = (payload.get("title") or "").strip()
        if not title:
            raise ObjectiveValidationError("title", "required")
        metric_key = (payload.get("metric_key") or "").strip()
        if not metric_key:
            raise ObjectiveValidationError("metric_key", "required")
        direction = (payload.get("direction") or "").strip().lower()
        if direction not in _DIRECTIONS:
            raise ObjectiveValidationError("direction", "must be increase|decrease")
        try:
            baseline = float(payload["baseline_value"])
            target = float(payload["target_value"])
        except (KeyError, TypeError, ValueError):
            raise ObjectiveValidationError("baseline_value", "baseline_value and target_value must be numbers")
        if direction == "decrease" and not (target < baseline):
            raise ObjectiveValidationError("target_value", "decrease objective requires target < baseline")
        if direction == "increase" and not (target > baseline):
            raise ObjectiveValidationError("target_value", "increase objective requires target > baseline")
        baseline_at = _norm_ts(payload.get("baseline_at"), "baseline_at")
        horizon_date = _norm_date(payload.get("horizon_date"), "horizon_date")
        if horizon_date <= baseline_at[:10]:
            raise ObjectiveValidationError("horizon_date", "horizon must be after baseline_at")
        domain = (payload.get("domain") or "").strip()
        return {
            "title": title,
            "metric_key": metric_key,
            "direction": direction,
            "baseline_value": baseline,
            "target_value": target,
            "baseline_at": baseline_at,
            "horizon_date": horizon_date,
            "domain": domain,
            "bottleneck_ref": payload.get("bottleneck_ref"),
        }

    # ── create / read / update ───────────────────────────────────────────
    def create(self, *, workspace: str, created_by: str, payload: dict) -> dict:
        """Create an objective bound to ``workspace`` (R-07). Validates first."""
        data = self.validate(payload)
        objective_id = f"obj_{uuid.uuid4().hex}"
        now = _now_iso()
        bn_ref = data["bottleneck_ref"]
        bn_json = json.dumps(bn_ref) if bn_ref is not None else None
        # Phase-1: stamp the dedicated tenant_id column (= workspace, which is the
        # caller's chain) so tenant isolation is a uniform schema invariant. Reads
        # still scope by ``workspace`` (no behaviour change).
        row = (
            objective_id, workspace, data["domain"], data["title"], data["metric_key"],
            data["direction"], data["baseline_value"], data["baseline_at"],
            data["target_value"], data["horizon_date"], bn_json, created_by,
            now, now, "on_track", workspace,
        )
        sql = (
            "INSERT INTO objectives (objective_id, workspace, domain, title, metric_key, "
            "direction, baseline_value, baseline_at, target_value, horizon_date, "
            "bottleneck_ref, created_by, created_at, updated_at, status, tenant_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
        )
        with self._store._conn() as c:
            self._store._exec(c, sql, row)
        return self.get(objective_id=objective_id, workspace=workspace)  # type: ignore[return-value]

    def get(self, *, objective_id: str, workspace: str) -> dict | None:
        """Fetch one objective, tenant-scoped (returns None for another tenant)."""
        sql = (
            "SELECT * FROM objectives WHERE objective_id = %s AND workspace = %s"
        )
        with self._store._conn() as c:
            row = self._store._fetchone(c, sql, (objective_id, workspace))
        return _row_to_dict(row) if row else None

    def list(self, *, workspace: str, domain: str | None = None) -> list[dict]:
        """List objectives for the tenant, optionally filtered by domain (R-09)."""
        params: list[Any] = [workspace]
        sql = "SELECT * FROM objectives WHERE workspace = %s"
        if domain:
            sql += " AND domain = %s"
            params.append(domain)
        sql += " ORDER BY created_at DESC"
        with self._store._conn() as c:
            rows = self._store._fetchall(c, sql, tuple(params))
        return [_row_to_dict(r) for r in rows]

    def update(self, *, objective_id: str, workspace: str, payload: dict) -> dict | None:
        """Edit mutable fields of an objective (R-07). Re-validates consistency.

        Title/target/horizon/baseline may change; ``workspace`` (tenant) and
        ``objective_id`` never. Returns None if the objective is not in this tenant.
        """
        existing = self.get(objective_id=objective_id, workspace=workspace)
        if existing is None:
            return None
        merged = {**existing, **{k: v for k, v in payload.items() if v is not None}}
        data = self.validate(merged)
        bn_ref = data["bottleneck_ref"]
        bn_json = json.dumps(bn_ref) if bn_ref is not None else None
        sql = (
            "UPDATE objectives SET title=%s, metric_key=%s, direction=%s, "
            "baseline_value=%s, baseline_at=%s, target_value=%s, horizon_date=%s, "
            "domain=%s, bottleneck_ref=%s, updated_at=%s "
            "WHERE objective_id=%s AND workspace=%s"
        )
        with self._store._conn() as c:
            self._store._exec(c, sql, (
                data["title"], data["metric_key"], data["direction"],
                data["baseline_value"], data["baseline_at"], data["target_value"],
                data["horizon_date"], data["domain"], bn_json, _now_iso(),
                objective_id, workspace,
            ))
        return self.get(objective_id=objective_id, workspace=workspace)

    # ── realized-point ingestion (T-13, R-08) ────────────────────────────
    def record_point(self, *, objective_id: str, workspace: str, realized_value: float,
                     observed_at: str | None = None, tolerance: float = 0.10) -> dict | None:
        """Append a realized point + recompute status (R-08, append-only).

        Computes the expected-trajectory value at ``observed_at`` and the resulting
        status, writes an ``objective_points`` row, and updates the objective's
        denormalized ``status`` column. Returns the computed status dict, or None
        when the objective is not in this tenant.
        """
        obj = self.get(objective_id=objective_id, workspace=workspace)
        if obj is None:
            return None
        at = observed_at or _now_iso()
        gs: GoalStatus = compute_status(
            baseline=obj["baseline_value"], target=obj["target_value"],
            realized=realized_value, direction=obj["direction"],
            baseline_at=obj["baseline_at"], horizon_date=obj["horizon_date"],
            at=at, tolerance=tolerance)
        with self._store._conn() as c:
            self._store._exec(c, (
                "INSERT INTO objective_points (objective_id, observed_at, realized_value, "
                "expected_value, status_at_point) VALUES (%s,%s,%s,%s,%s)"
            ), (objective_id, at, realized_value, gs.expected_value, gs.status))
            self._store._exec(c, (
                "UPDATE objectives SET status=%s, updated_at=%s WHERE objective_id=%s AND workspace=%s"
            ), (gs.status, _now_iso(), objective_id, workspace))
        return gs.as_dict()

    def series(self, *, objective_id: str, workspace: str) -> list[dict]:
        """Realized-vs-expected series for an objective, oldest→newest (R-09)."""
        # Tenant guard: confirm ownership before exposing the series.
        if self.get(objective_id=objective_id, workspace=workspace) is None:
            return []
        sql = (
            "SELECT observed_at, realized_value, expected_value, status_at_point "
            "FROM objective_points WHERE objective_id = %s ORDER BY observed_at ASC"
        )
        with self._store._conn() as c:
            rows = self._store._fetchall(c, sql, (objective_id,))
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            out.append({
                "observed_at": d.get("observed_at"),
                "realized_value": d.get("realized_value"),
                "expected_value": d.get("expected_value"),
                "status_at_point": d.get("status_at_point"),
            })
        return out


# ── helpers ──────────────────────────────────────────────────────────────────
def _norm_ts(value: Any, field: str) -> str:
    """Normalize a timestamp-ish value to an ISO string, or raise field error."""
    if value is None:
        raise ObjectiveValidationError(field, "required")
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    if isinstance(value, str) and value.strip():
        s = value.strip().replace("Z", "+00:00")
        try:
            datetime.fromisoformat(s if "T" in s else s + "T00:00:00")
        except ValueError:
            raise ObjectiveValidationError(field, "must be an ISO timestamp")
        return s if "T" in s else s + "T00:00:00+00:00"
    raise ObjectiveValidationError(field, "must be an ISO timestamp")


def _norm_date(value: Any, field: str) -> str:
    """Normalize a date-ish value to YYYY-MM-DD, or raise field error."""
    if value is None:
        raise ObjectiveValidationError(field, "required")
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, str) and value.strip():
        s = value.strip()
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            try:
                return datetime.fromisoformat(s + "T00:00:00").date().isoformat()
            except ValueError:
                raise ObjectiveValidationError(field, "must be a date (YYYY-MM-DD)")
    raise ObjectiveValidationError(field, "must be a date (YYYY-MM-DD)")


def _row_to_dict(row: Any) -> dict:
    """Map a DB row to a plain objective dict, parsing bottleneck_ref JSON."""
    d = dict(row)
    bn = d.get("bottleneck_ref")
    if isinstance(bn, str) and bn:
        try:
            bn = json.loads(bn)
        except (ValueError, TypeError):
            bn = None
    return {
        "objective_id": d.get("objective_id"),
        "workspace": d.get("workspace"),
        "domain": d.get("domain") or "",
        "title": d.get("title"),
        "metric_key": d.get("metric_key"),
        "direction": d.get("direction"),
        "baseline_value": _f(d.get("baseline_value")),
        "baseline_at": _iso(d.get("baseline_at")),
        "target_value": _f(d.get("target_value")),
        "horizon_date": _iso(d.get("horizon_date")),
        "bottleneck_ref": bn if isinstance(bn, (dict, list)) else None,
        "created_by": d.get("created_by") or "",
        "created_at": _iso(d.get("created_at")),
        "updated_at": _iso(d.get("updated_at")),
        "status": d.get("status") or "on_track",
    }


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _iso(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v)
