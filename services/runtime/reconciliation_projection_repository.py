"""PostgreSQL source of truth for generic reconciliation projections."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping

from psycopg.types.json import Jsonb

from ._store_base import PgConnMixin

ProjectionStatus = Literal["building", "ready", "failed", "deleted"]


@dataclass(frozen=True)
class ProjectionKey:
    tenant_id: str
    run_id: str
    step_id: str
    schema_version: int = 1
    projection_revision: int = 1


@dataclass(frozen=True)
class ReadyProjection:
    summary: Mapping[str, Any]
    coverage: Mapping[str, Any]
    row_count: int
    checksum_sha256: str
    rows_inline: list[Mapping[str, Any]] | None = None
    rows_object_ref: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.row_count < 0:
            raise ValueError("row_count must be non-negative")
        if not self.checksum_sha256.strip():
            raise ValueError("checksum_sha256 is required")
        if self.rows_inline is not None and self.rows_object_ref is not None:
            raise ValueError("detail rows must be inline or object-backed, not both")


class ReconciliationProjectionRepository(PgConnMixin):
    """Own lifecycle writes and tenant-scoped reads for the ER-2 read model."""

    def begin(self, key: ProjectionKey) -> dict[str, Any]:
        """Start/retry a build without replacing a ready projection or tombstone."""
        self._validate_key(key)
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO reconciliation_projection_revisions
                          (tenant_id, run_id, projection_revision, status)
                        VALUES (%s, %s, %s, 'building')
                        ON CONFLICT (tenant_id, run_id, projection_revision) DO NOTHING
                        """,
                        (key.tenant_id, key.run_id, key.projection_revision),
                    )
                    cur.execute(
                        """
                        INSERT INTO reconciliation_projections
                          (tenant_id, run_id, step_id, schema_version,
                           projection_revision, status)
                        VALUES (%s, %s, %s, %s, %s, 'building')
                        ON CONFLICT (tenant_id, run_id, step_id, schema_version,
                                     projection_revision)
                        DO UPDATE SET status = 'building', summary_json = NULL,
                          coverage_json = NULL, rows_inline_json = NULL,
                          rows_object_ref = NULL, row_count = 0,
                          checksum_sha256 = NULL, failure_code = NULL,
                          updated_at = NOW(), deleted_at = NULL
                        WHERE reconciliation_projections.status IN ('building','failed')
                        RETURNING *
                        """,
                        self._params(key),
                    )
                    row = cur.fetchone()
                    if row is None:
                        cur.execute(self._select_sql(), self._params(key))
                        row = cur.fetchone()
        return self._row(row)

    def mark_ready(self, key: ProjectionKey, value: ReadyProjection) -> bool:
        """Atomically publish a complete snapshot, only from ``building``."""
        self._validate_key(key)
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE reconciliation_projections
                           SET status = 'ready', summary_json = %s, coverage_json = %s,
                               rows_inline_json = %s, rows_object_ref = %s,
                               row_count = %s, checksum_sha256 = %s,
                               failure_code = NULL, updated_at = NOW()
                         WHERE tenant_id = %s AND run_id = %s AND step_id = %s
                           AND schema_version = %s AND status = 'building'
                           AND projection_revision = %s
                        """,
                        (Jsonb(dict(value.summary)), Jsonb(dict(value.coverage)),
                         Jsonb(list(value.rows_inline)) if value.rows_inline is not None else None,
                         Jsonb(dict(value.rows_object_ref)) if value.rows_object_ref is not None else None,
                         value.row_count, value.checksum_sha256, *self._params(key)),
                    )
                    changed = cur.rowcount
                    if changed == 1 and key.projection_revision == 1:
                        cur.execute(
                            """UPDATE reconciliation_projection_revisions
                                  SET status='ready', failure_code=NULL, updated_at=NOW()
                                WHERE tenant_id=%s AND run_id=%s
                                  AND projection_revision=%s AND status='building'""",
                            (key.tenant_id, key.run_id, key.projection_revision),
                        )
        return changed == 1

    def mark_failed(self, key: ProjectionKey, failure_code: str) -> bool:
        """Fail loud without retaining a partial payload."""
        self._validate_key(key)
        if not failure_code.strip():
            raise ValueError("failure_code is required")
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE reconciliation_projections
                           SET status = 'failed', summary_json = NULL,
                               coverage_json = NULL, rows_inline_json = NULL,
                               rows_object_ref = NULL, row_count = 0,
                               checksum_sha256 = NULL, failure_code = %s,
                               updated_at = NOW()
                         WHERE tenant_id = %s AND run_id = %s AND step_id = %s
                           AND schema_version = %s AND status = 'building'
                           AND projection_revision = %s
                        """,
                        (failure_code, *self._params(key)),
                    )
                    changed = cur.rowcount
                    if changed == 1:
                        cur.execute(
                            """UPDATE reconciliation_projection_revisions
                                  SET status='failed', failure_code=%s, updated_at=NOW()
                                WHERE tenant_id=%s AND run_id=%s
                                  AND projection_revision=%s AND status='building'""",
                            (failure_code, key.tenant_id, key.run_id,
                             key.projection_revision),
                        )
        return changed == 1

    def get(self, key: ProjectionKey) -> dict[str, Any] | None:
        self._validate_key(key)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(self._select_sql() + " AND status <> 'deleted'", self._params(key))
                row = cur.fetchone()
        return self._row(row) if row is not None else None

    def list_for_run(
        self, tenant_id: str, run_id: str, *, step_id: str | None = None,
        schema_version: int = 1, projection_revision: int | None = None,
    ) -> list[dict[str, Any]]:
        """Return live projections for one tenant/run in stable step order."""
        if not tenant_id.strip() or not run_id.strip():
            raise ValueError("tenant_id and run_id are required")
        if schema_version <= 0:
            raise ValueError("schema_version must be positive")
        params: list[Any] = [tenant_id, run_id, schema_version]
        sql = (
            "SELECT * FROM reconciliation_projections WHERE tenant_id = %s "
            "AND run_id = %s AND schema_version = %s AND status <> 'deleted'"
        )
        if projection_revision is None:
            sql += (
                " AND projection_revision = (SELECT MAX(projection_revision) "
                "FROM reconciliation_projection_revisions WHERE tenant_id = %s "
                "AND run_id = %s AND status = 'ready')"
            )
            params.extend((tenant_id, run_id))
        else:
            if projection_revision <= 0:
                raise ValueError("projection_revision must be positive")
            sql += " AND projection_revision = %s"
            params.append(projection_revision)
        if step_id is not None:
            if not step_id.strip():
                raise ValueError("step_id must be non-empty")
            sql += " AND step_id = %s"
            params.append(step_id)
        sql += " ORDER BY step_id"
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [dict(row) for row in rows]

    def publish_revision(self, tenant_id: str, run_id: str, revision: int) -> bool:
        """Expose a complete revision only when all of its rows are ready."""
        if not tenant_id.strip() or not run_id.strip() or revision <= 0:
            raise ValueError("tenant_id, run_id and positive revision are required")
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """UPDATE reconciliation_projection_revisions r
                              SET status='ready', failure_code=NULL, updated_at=NOW()
                            WHERE tenant_id=%s AND run_id=%s
                              AND projection_revision=%s AND status='building'
                              AND EXISTS (
                                SELECT 1 FROM reconciliation_projections p
                                 WHERE p.tenant_id=r.tenant_id AND p.run_id=r.run_id
                                   AND p.projection_revision=r.projection_revision)
                              AND NOT EXISTS (
                                SELECT 1 FROM reconciliation_projections p
                                 WHERE p.tenant_id=r.tenant_id AND p.run_id=r.run_id
                                   AND p.projection_revision=r.projection_revision
                                   AND p.status <> 'ready')""",
                        (tenant_id, run_id, revision),
                    )
                    changed = cur.rowcount
        return changed == 1

    def soft_delete_run(self, tenant_id: str, run_id: str) -> int:
        """Tombstone every projection for a run; object cleanup is a separate job."""
        if not tenant_id.strip() or not run_id.strip():
            raise ValueError("tenant_id and run_id are required")
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE reconciliation_projections
                           SET status = 'deleted', deleted_at = NOW(), updated_at = NOW()
                         WHERE tenant_id = %s AND run_id = %s AND status <> 'deleted'
                        """,
                        (tenant_id, run_id),
                    )
                    changed = cur.rowcount
                    cur.execute(
                        """UPDATE reconciliation_projection_revisions
                              SET status='deleted', deleted_at=NOW(), updated_at=NOW()
                            WHERE tenant_id=%s AND run_id=%s AND status <> 'deleted'""",
                        (tenant_id, run_id),
                    )
        return changed

    @staticmethod
    def _params(key: ProjectionKey) -> tuple[str, str, str, int, int]:
        return (key.tenant_id, key.run_id, key.step_id, key.schema_version,
                key.projection_revision)

    @staticmethod
    def _select_sql() -> str:
        return ("SELECT * FROM reconciliation_projections WHERE tenant_id = %s "
                "AND run_id = %s AND step_id = %s AND schema_version = %s "
                "AND projection_revision = %s")

    @staticmethod
    def _row(row: Any) -> dict[str, Any]:
        if row is None:
            raise RuntimeError("projection write did not return its durable row")
        return dict(row)

    @staticmethod
    def _validate_key(key: ProjectionKey) -> None:
        if not key.tenant_id.strip() or not key.run_id.strip() or not key.step_id.strip():
            raise ValueError("tenant_id, run_id and step_id are required")
        if key.schema_version <= 0:
            raise ValueError("schema_version must be positive")
        if key.projection_revision <= 0:
            raise ValueError("projection_revision must be positive")
