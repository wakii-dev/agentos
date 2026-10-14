"""Projection staging and atomic publication for ER-3 execution."""
from __future__ import annotations

from typing import Any, Mapping

from .reconciliation.hook import _ready_value
from .reconciliation.projector import project_reconciliation
from .reconciliation_projection_repository import ProjectionKey, ReconciliationProjectionRepository
from .unverified_resolution_repository import ResolutionConflict, UnverifiedResolutionRepository


class ExecutionResolutionRepository(UnverifiedResolutionRepository):
    def __init__(self, dsn: str, *, inline_max_rows: int = 1_000, **kwargs: Any) -> None:
        super().__init__(dsn, **kwargs)
        if inline_max_rows < 0:
            raise ValueError("inline_max_rows must be non-negative")
        self._inline_max_rows = inline_max_rows

    def load_step_corrections(
        self, resolution_id: str, step_id: str,
    ) -> list[dict[str, Any]]:
        """Decrypt corrections inside the execution activity, never workflow history."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT q.step_id,q.kind,q.identity_json,q.offered_value_encrypted,
                              a.action,a.protected_payload_encrypted
                         FROM unverified_answers a
                         JOIN unverified_questions q ON q.question_id=a.question_id
                        WHERE a.resolution_id=%s AND q.step_id=%s ORDER BY a.ordinal""",
                    (resolution_id, step_id),
                )
                rows = cur.fetchall()
        return [self._decode_correction(row) for row in rows]

    def stage_step_projection(
        self, resolution_id: str, step_id: str, attempt: int,
        operations: list[dict[str, Any]], op_outputs: Mapping[str, Any],
    ) -> None:
        """Build invisible ER-2 rows for one successful execution attempt."""
        import pandas as pd
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT tenant_id,run_id,revision FROM unverified_resolutions
                        WHERE resolution_id=%s AND status='running'""", (resolution_id,),
                )
                scope = cur.fetchone()
                cur.execute(
                    """SELECT status FROM resolution_step_attempts
                        WHERE resolution_id=%s AND step_id=%s AND attempt=%s""",
                    (resolution_id, step_id, attempt),
                )
                attempt_row = cur.fetchone()
        if scope is None or attempt_row is None or attempt_row["status"] != "running":
            raise ResolutionConflict("projection attempt is stale")
        repository = ReconciliationProjectionRepository(self._dsn)
        staged = 0
        for op in operations:
            if op.get("kind") != "reconcile":
                continue
            op_id = str(op.get("id") or "")
            frame = op_outputs.get(op_id)
            if not isinstance(frame, pd.DataFrame):
                raise ValueError("reconcile output must be a DataFrame")
            projection_step_id = f"{step_id}:{op_id}"
            params = op.get("params") or {}
            projection = project_reconciliation(
                step_id=projection_step_id, frame=frame,
                key_fields=list(params.get("key") or []),
                compare_fields=list(params.get("compare_fields") or []),
                expected_periods=params.get("expected_periods"), present_periods=(),
            )
            value = _ready_value(
                projection, run_id=scope["run_id"],
                projection_step_id=projection_step_id, inline_max_rows=self._inline_max_rows,
            )
            key = ProjectionKey(
                scope["tenant_id"], scope["run_id"], projection_step_id,
                projection_revision=int(scope["revision"]),
            )
            repository.begin(key)
            if not repository.mark_ready(key, value):
                raise ResolutionConflict("projection row was not staged")
            staged += 1
        if staged == 0:
            return

    def publish(self, resolution_id: str, outputs: Mapping[str, Any]) -> Mapping[str, Any]:
        """Atomically expose a complete staged revision and resolve its questions."""
        del outputs  # attempt outputs are already durably protected; never duplicate raw values.
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """SELECT tenant_id,run_id,revision FROM unverified_resolutions
                            WHERE resolution_id=%s AND status='running' FOR UPDATE""",
                        (resolution_id,),
                    )
                    scope = cur.fetchone()
                    if scope is None:
                        raise ResolutionConflict("resolution is not running")
                    cur.execute(
                        """WITH latest AS (SELECT DISTINCT ON (step_id) step_id,status
                              FROM resolution_step_attempts WHERE resolution_id=%s
                              ORDER BY step_id,attempt DESC)
                            SELECT COUNT(*) FILTER (WHERE status='running') AS running,
                                   COUNT(*) FILTER (WHERE status='failed') AS failed,
                                   COUNT(*) AS total FROM latest""",
                        (resolution_id,),
                    )
                    attempts = cur.fetchone()
                    if attempts["total"] == 0 or attempts["running"] or attempts["failed"]:
                        raise ResolutionConflict("resolution attempts are incomplete")
                    cur.execute(
                        """UPDATE reconciliation_projection_revisions r
                              SET status='ready',failure_code=NULL,updated_at=NOW()
                            WHERE tenant_id=%s AND run_id=%s AND projection_revision=%s
                              AND status='building'
                              AND EXISTS (SELECT 1 FROM reconciliation_projections p
                                WHERE p.tenant_id=r.tenant_id AND p.run_id=r.run_id
                                  AND p.projection_revision=r.projection_revision)
                              AND NOT EXISTS (SELECT 1 FROM reconciliation_projections p
                                WHERE p.tenant_id=r.tenant_id AND p.run_id=r.run_id
                                  AND p.projection_revision=r.projection_revision
                                  AND p.status<>'ready')""",
                        (scope["tenant_id"], scope["run_id"], scope["revision"]),
                    )
                    if cur.rowcount != 1:
                        raise ResolutionConflict("staged projection is incomplete")
                    cur.execute(
                        """UPDATE unverified_resolutions SET status='resolved',
                                  result_projection_revision=revision,completed_at=NOW(),updated_at=NOW()
                            WHERE resolution_id=%s AND status='running'""", (resolution_id,),
                    )
                    cur.execute(
                        """UPDATE unverified_questions q
                              SET state=CASE a.action
                                    WHEN 'mark_unknown' THEN 'unknown'
                                    WHEN 'keep_separate' THEN 'kept_separate'
                                    WHEN 'defer' THEN 'deferred'
                                    ELSE 'resolved' END,
                                  version=q.version+1,updated_at=NOW()
                             FROM unverified_answers a
                            WHERE a.resolution_id=%s AND a.question_id=q.question_id
                              AND q.resolution_id=%s
                              AND q.state IN ('answered','applying')""",
                        (resolution_id, resolution_id),
                    )
        return dict(scope)


__all__ = ["ExecutionResolutionRepository"]
