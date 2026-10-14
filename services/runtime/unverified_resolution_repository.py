"""PostgreSQL source of truth for ER-3 questions, answers, and resolutions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from psycopg.types.json import Jsonb
from psycopg.errors import UniqueViolation
from ._store_base import PgConnMixin

class ResolutionConflict(RuntimeError):
    pass

@dataclass(frozen=True)
class QuestionRecord:
    question_id: str
    source_revision: str
    step_id: str
    kind: str
    fingerprint_sha256: str
    identity: Mapping[str, Any]
    masked_display: Mapping[str, Any]
    offered_value_encrypted: bytes | None
    reason_code: str
    allowed_actions: Sequence[str]

@dataclass(frozen=True)
class AcceptedAnswer:
    question_id: str
    question_version: int
    action: str
    protected_payload_encrypted: bytes | None
    payload_sha256: str
    provenance: str | None = None

class UnverifiedResolutionRepository(PgConnMixin):
    def __init__(self, dsn: str, *, vault: Any | None = None,
                 outbox_lease_seconds: int = 300,
                 max_attempts: int = 3, max_concurrency: int = 1) -> None:
        super().__init__(dsn)
        self._vault = vault
        self._outbox_lease_seconds = max(1, outbox_lease_seconds)
        self._max_attempts = max(1, max_attempts)
        self._max_concurrency = max(1, max_concurrency)

    def project_question(
        self, tenant_id: str, run_id: str, question: QuestionRecord,
    ) -> dict[str, Any]:
        self._scope(tenant_id, run_id)
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """INSERT INTO unverified_questions
                          (question_id,tenant_id,run_id,source_revision,step_id,kind,
                           fingerprint_sha256,identity_json,masked_display_json,
                           offered_value_encrypted,reason_code,allowed_actions_json)
                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                          ON CONFLICT (tenant_id,run_id,source_revision,fingerprint_sha256)
                          DO UPDATE SET updated_at=unverified_questions.updated_at
                          RETURNING *""",
                        (question.question_id, tenant_id, run_id,
                         question.source_revision, question.step_id, question.kind,
                         question.fingerprint_sha256, Jsonb(dict(question.identity)),
                         Jsonb(dict(question.masked_display)), question.offered_value_encrypted,
                         question.reason_code, Jsonb(list(question.allowed_actions))),
                    )
                    row = cur.fetchone()
                    cur.execute(
                        """UPDATE unverified_questions SET state='superseded',
                                  deleted_at=NOW(),updated_at=NOW(),version=version+1
                            WHERE tenant_id=%s AND run_id=%s AND kind=%s
                              AND identity_json=%s AND source_revision<>%s
                              AND state='open' AND deleted_at IS NULL""",
                        (tenant_id, run_id, question.kind, Jsonb(dict(question.identity)),
                         question.source_revision),
                    )
        return dict(row)

    def list_questions(
        self, tenant_id: str, run_id: str, *, state: str | None = None,
        kind: str | None = None, after_question_id: str | None = None, limit: int = 50,
    ) -> list[dict[str, Any]]:
        self._scope(tenant_id, run_id)
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        sql = ("SELECT * FROM unverified_questions WHERE tenant_id=%s AND run_id=%s "
               "AND deleted_at IS NULL")
        params: list[Any] = [tenant_id, run_id]
        if state:
            sql += " AND state=%s"
            params.append(state)
        if kind:
            sql += " AND kind=%s"
            params.append(kind)
        if after_question_id:
            sql += " AND question_id>%s"
            params.append(after_question_id)
        sql += " ORDER BY question_id LIMIT %s"
        params.append(limit)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return [dict(row) for row in cur.fetchall()]

    def count_questions(self, tenant_id: str, run_id: str) -> dict[str, int]:
        self._scope(tenant_id, run_id)
        counts = {state: 0 for state in (
            "open", "answered", "applying", "resolved", "failed", "superseded",
            "unknown", "kept_separate", "deferred",
        )}
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT state,COUNT(*) AS count FROM unverified_questions
                        WHERE tenant_id=%s AND run_id=%s AND deleted_at IS NULL
                        GROUP BY state""",
                    (tenant_id, run_id),
                )
                for row in cur.fetchall():
                    counts[row["state"]] = int(row["count"])
        return counts

    def accept_batch(
        self, tenant_id: str, run_id: str, *, resolution_id: str,
        idempotency_key: str, request_sha256: str, actor_id: str,
        answers: Sequence[AcceptedAnswer],
    ) -> dict[str, Any]:
        self._scope(tenant_id, run_id)
        if not answers or len({a.question_id for a in answers}) != len(answers):
            raise ValueError("answers must be a non-empty set of unique questions")
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """SELECT * FROM unverified_resolutions
                            WHERE tenant_id=%s AND run_id=%s AND idempotency_key=%s""",
                        (tenant_id, run_id, idempotency_key),
                    )
                    prior = cur.fetchone()
                    if prior is not None:
                        if prior["request_sha256"] != request_sha256:
                            raise ResolutionConflict("idempotency key payload mismatch")
                        return dict(prior)
                    cur.execute(
                        "SELECT run_id FROM runs WHERE run_id=%s AND tenant_id=%s FOR UPDATE",
                        (run_id, tenant_id),
                    )
                    if cur.fetchone() is None:
                        raise KeyError("run not found in tenant")
                    ids = [a.question_id for a in answers]
                    cur.execute(
                        """SELECT question_id,version,state,kind,identity_json,
                                  allowed_actions_json
                             FROM unverified_questions
                            WHERE tenant_id=%s AND run_id=%s
                              AND question_id = ANY(%s) FOR UPDATE""",
                        (tenant_id, run_id, ids),
                    )
                    rows = {row["question_id"]: row for row in cur.fetchall()}
                    self._validate_answers(rows, answers)
                    # Reserve after both namespaces; the locked run serialises accepts.
                    cur.execute(
                        """SELECT GREATEST(COALESCE((SELECT MAX(revision) FROM
                            unverified_resolutions WHERE tenant_id=%s AND run_id=%s),0),
                            COALESCE((SELECT MAX(projection_revision) FROM
                            reconciliation_projection_revisions WHERE tenant_id=%s AND
                            run_id=%s),0))+1 AS revision""",
                        (tenant_id, run_id, tenant_id, run_id),
                    )
                    revision = int(cur.fetchone()["revision"])
                    try:
                        cur.execute(
                            """INSERT INTO unverified_resolutions
                              (resolution_id,tenant_id,run_id,revision,idempotency_key,
                               request_sha256,actor_id)
                              VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                            (resolution_id, tenant_id, run_id, revision,
                             idempotency_key, request_sha256, actor_id),
                        )
                    except UniqueViolation as exc:
                        raise ResolutionConflict("another resolution is active") from exc
                    resolution = dict(cur.fetchone())
                    cur.execute(
                        "INSERT INTO resolution_dispatch_outbox (resolution_id) VALUES (%s)",
                        (resolution_id,),
                    )
                    for ordinal, answer in enumerate(answers):
                        cur.execute(
                            """INSERT INTO unverified_answers
                              (resolution_id,ordinal,tenant_id,run_id,question_id,
                               expected_question_version,action,protected_payload_encrypted,
                               payload_sha256,provenance)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            (resolution_id, ordinal, tenant_id, run_id,
                             answer.question_id, answer.question_version, answer.action,
                             answer.protected_payload_encrypted, answer.payload_sha256,
                             answer.provenance),
                        )
                        cur.execute(
                            """UPDATE unverified_questions
                                  SET state='answered',resolution_id=%s,version=version+1,
                                      updated_at=NOW()
                                WHERE tenant_id=%s AND run_id=%s AND question_id=%s
                                  AND version=%s AND state='open'""",
                            (resolution_id, tenant_id, run_id, answer.question_id,
                             answer.question_version),
                        )
                        if cur.rowcount != 1:
                            raise ResolutionConflict("question changed concurrently")
        return resolution

    def claim_outbox(self, limit: int):
        from .resolution_outbox import ResolutionDispatch
        if limit < 1:
            raise ValueError("limit must be positive")
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """WITH picked AS (
                          SELECT resolution_id FROM resolution_dispatch_outbox
                           WHERE (status='pending' AND available_at<=NOW())
                              OR (status='claimed' AND claim_expires_at<=NOW())
                           ORDER BY available_at,resolution_id
                           FOR UPDATE SKIP LOCKED LIMIT %s)
                        UPDATE resolution_dispatch_outbox o
                           SET status='claimed',attempt=o.attempt+1,
                               claim_expires_at=NOW()+make_interval(secs => %s),
                               updated_at=NOW()
                          FROM picked WHERE o.resolution_id=picked.resolution_id
                        RETURNING o.resolution_id,o.attempt""",
                        (limit, self._outbox_lease_seconds),
                    )
                    rows = cur.fetchall()
        return [ResolutionDispatch(row["resolution_id"], int(row["attempt"])) for row in rows]

    def complete_outbox(self, resolution_id: str, attempt: int) -> None:
        self._outbox_transition(resolution_id, attempt, "dispatched", None)

    def release_outbox(self, resolution_id: str, attempt: int, error_code: str) -> None:
        if not error_code.strip():
            raise ValueError("error_code is required")
        if attempt >= self._max_attempts:
            with self._conn() as conn:
                with conn.transaction():
                    with conn.cursor() as cur:
                        cur.execute(
                            """UPDATE resolution_dispatch_outbox SET status='failed',
                                      last_error_code=%s,claim_expires_at=NULL,updated_at=NOW()
                                WHERE resolution_id=%s AND attempt=%s AND status='claimed'""",
                            (error_code, resolution_id, attempt),
                        )
                        if cur.rowcount != 1:
                            raise ResolutionConflict("outbox claim is stale")
                        cur.execute(
                            """UPDATE unverified_resolutions SET status='failed',
                                      failure_code='dispatch_failed',completed_at=NOW(),updated_at=NOW()
                                WHERE resolution_id=%s AND status='queued'""",
                            (resolution_id,),
                        )
                        cur.execute(
                            """UPDATE unverified_questions SET state='failed',version=version+1,
                                      updated_at=NOW() WHERE resolution_id=%s
                                      AND state='answered'""",
                            (resolution_id,),
                        )
            return
        self._outbox_transition(resolution_id, attempt, "pending", error_code)

    def _outbox_transition(
        self, resolution_id: str, attempt: int, status: str, error_code: str | None,
    ) -> None:
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """UPDATE resolution_dispatch_outbox SET status=%s,
                                  last_error_code=%s,claim_expires_at=NULL,updated_at=NOW()
                            WHERE resolution_id=%s AND attempt=%s AND status='claimed'""",
                        (status, error_code, resolution_id, attempt),
                    )
                    if cur.rowcount != 1:
                        raise ResolutionConflict("outbox claim is stale")

    def load_plan_seed(self, resolution_id: str) -> Mapping[str, Any]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT r.*,run.workflow_id,run.workflow_version,run.inputs_json,
                              run.workspace,w.definition_json
                         FROM unverified_resolutions r
                         JOIN runs run ON run.run_id=r.run_id AND run.tenant_id=r.tenant_id
                         JOIN workflows w ON w.id=run.workflow_id AND w.tenant_id=r.tenant_id
                        WHERE r.resolution_id=%s""",
                    (resolution_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise KeyError("resolution not found")
                cur.execute(
                    """SELECT q.step_id,q.kind,q.identity_json,q.offered_value_encrypted,
                              a.action,a.protected_payload_encrypted
                         FROM unverified_answers a
                         JOIN unverified_questions q ON q.question_id=a.question_id
                        WHERE a.resolution_id=%s ORDER BY a.ordinal""",
                    (resolution_id,),
                )
                answer_rows = cur.fetchall()
                cur.execute(
                    """SELECT step_id,outputs_json FROM run_steps
                        WHERE run_id=%s AND status='succeeded' ORDER BY id""",
                    (row["run_id"],),
                )
                snapshots = cur.fetchall()
        variables = dict(row["inputs_json"] or {})
        for snapshot in snapshots:
            variables[snapshot["step_id"]] = snapshot["outputs_json"] or {}
        corrections = [self._decode_correction(item) for item in answer_rows]
        variables["_unverified_corrections"] = corrections
        return {
            "workflow_definition": row["definition_json"],
            "producing_step_ids": sorted({item["step_id"] for item in answer_rows}),
            "snapshot_variables": variables, "workspace": row["workspace"],
            "tenant_id": row["tenant_id"], "run_id": row["run_id"],
            "max_attempts": self._max_attempts,
            "max_concurrency": self._max_concurrency,
        }

    def _decode_correction(self, row: Mapping[str, Any]) -> dict[str, Any]:
        from .unverified_payload_vault import reveal_payload
        if self._vault is None:
            from .session_vault import SessionVault
            self._vault = SessionVault()
        answer_encrypted = row.get("protected_payload_encrypted")
        offered_encrypted = row.get("offered_value_encrypted")
        payload = (reveal_payload(self._vault, answer_encrypted)
                   if answer_encrypted is not None else {})
        # The entity mapper needs the protected source key while the answer carries
        # only the opaque target id. Keep both inside the worker activity; neither is
        # returned by the public questions or workflow response.
        if offered_encrypted is not None:
            offered = reveal_payload(self._vault, offered_encrypted)
            if row.get("action") == "accept_offered":
                payload = offered
            elif row.get("kind") == "entity_mapping":
                payload = {**offered, **payload}
        return {"step_id": row["step_id"], "kind": row["kind"],
                "identity": dict(row.get("identity_json") or {}),
                "action": row["action"], "payload": payload}

    def start_attempt(self, resolution_id: str, step_id: str) -> Mapping[str, Any]:
        if not step_id.strip():
            raise ValueError("step_id is required")
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """SELECT r.tenant_id,r.run_id,run.workspace
                             FROM unverified_resolutions r JOIN runs run ON run.run_id=r.run_id
                            WHERE r.resolution_id=%s AND r.status IN ('queued','running')
                            FOR UPDATE OF r""", (resolution_id,),
                    )
                    scope = cur.fetchone()
                    if scope is None:
                        raise ResolutionConflict("resolution is not executable")
                    cur.execute(
                        """SELECT COALESCE(MAX(attempt),0)+1 AS attempt
                             FROM resolution_step_attempts
                            WHERE resolution_id=%s AND step_id=%s""",
                        (resolution_id, step_id),
                    )
                    attempt = int(cur.fetchone()["attempt"])
                    cur.execute(
                        """INSERT INTO resolution_step_attempts
                          (resolution_id,step_id,attempt,status)
                          VALUES (%s,%s,%s,'running')""",
                        (resolution_id, step_id, attempt),
                    )
                    cur.execute(
                        """UPDATE unverified_resolutions SET status='running',updated_at=NOW()
                            WHERE resolution_id=%s AND status='queued'""", (resolution_id,),
                    )
                    if cur.rowcount:
                        cur.execute(
                            """UPDATE unverified_questions SET state='applying',
                                      version=version+1,updated_at=NOW()
                                WHERE resolution_id=%s AND state='answered'""",
                            (resolution_id,),
                        )
        return {**dict(scope), "attempt": attempt}

    def complete_attempt(
        self, resolution_id: str, step_id: str, attempt: int,
        outputs: Mapping[str, Any],
    ) -> None:
        from .specs.run_agent_spec_exec import jsonsafe_outputs
        from .unverified_payload_vault import protect_payload
        if self._vault is None:
            from .session_vault import SessionVault
            self._vault = SessionVault()
        encrypted = protect_payload(self._vault, jsonsafe_outputs(dict(outputs)))
        self._finish_attempt(resolution_id, step_id, attempt, "succeeded", encrypted, None)

    def fail_attempt(
        self, resolution_id: str, step_id: str, attempt: int, error_code: str,
    ) -> None:
        if not error_code.strip():
            raise ValueError("error_code is required")
        self._finish_attempt(resolution_id, step_id, attempt, "failed", None, error_code)

    def _finish_attempt(
        self, resolution_id: str, step_id: str, attempt: int, status: str,
        output_encrypted: bytes | None, error_code: str | None,
    ) -> None:
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """UPDATE resolution_step_attempts SET status=%s,
                                  output_encrypted=%s,error_code=%s,completed_at=NOW()
                            WHERE resolution_id=%s AND step_id=%s AND attempt=%s
                              AND status='running'""",
                        (status, output_encrypted, error_code,
                         resolution_id, step_id, attempt),
                    )
                    if cur.rowcount != 1:
                        raise ResolutionConflict("attempt is stale or terminal")

    def fail_resolution(self, resolution_id: str, error_code: str) -> Mapping[str, Any] | None:
        if not error_code.strip():
            raise ValueError("error_code is required")
        with self._conn() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """UPDATE unverified_resolutions SET status='failed',
                                  failure_code=%s,completed_at=NOW(),updated_at=NOW()
                            WHERE resolution_id=%s AND status IN ('queued','running')
                            RETURNING tenant_id,run_id""",
                        (error_code, resolution_id),
                    )
                    scope = cur.fetchone()
                    if scope:
                        cur.execute(
                            """UPDATE reconciliation_projection_revisions
                                  SET status='failed',failure_code=%s,updated_at=NOW()
                                WHERE (tenant_id,run_id,projection_revision) = (
                                  SELECT tenant_id,run_id,revision FROM unverified_resolutions
                                   WHERE resolution_id=%s)
                                  AND status='building'""",
                            (error_code, resolution_id),
                        )
                        cur.execute(
                            """UPDATE reconciliation_projections
                                  SET status='failed',summary_json=NULL,coverage_json=NULL,
                                      rows_inline_json=NULL,rows_object_ref=NULL,row_count=0,
                                      checksum_sha256=NULL,failure_code=%s,updated_at=NOW()
                                WHERE (tenant_id,run_id,projection_revision) = (
                                  SELECT tenant_id,run_id,revision FROM unverified_resolutions
                                   WHERE resolution_id=%s)
                                  AND status='building'""",
                            (error_code, resolution_id),
                        )
                        cur.execute(
                            """UPDATE unverified_questions SET state='failed',version=version+1,
                                      updated_at=NOW()
                                WHERE resolution_id=%s AND state IN ('answered','applying')""",
                            (resolution_id,),
                        )
        return dict(scope) if scope else None

    def _validate_answers(self, rows: Mapping[str, Any], answers: Sequence[AcceptedAnswer]) -> None:
        if len(rows) != len(answers):
            raise ResolutionConflict("question not found in run")
        for answer in answers:
            row = rows[answer.question_id]
            if row["state"] != "open" or row["version"] != answer.question_version:
                raise ResolutionConflict("stale question version")
            if answer.action not in row["allowed_actions_json"]:
                raise ValueError("action is not allowed for question")
            if answer.action == "provide_value":
                if self._vault is None or answer.protected_payload_encrypted is None:
                    raise ValueError("provided value is missing")
                from .unverified_payload_vault import reveal_payload
                payload = reveal_payload(self._vault, answer.protected_payload_encrypted)
                field = (row.get("identity_json") or {}).get("field")
                field_type = field.get("type") if isinstance(field, Mapping) else None
                from .unverified_validation import value_matches_type
                if not value_matches_type(payload.get("value"), field_type):
                    raise ValueError("provided value does not match question field type")

    @staticmethod
    def _scope(tenant_id: str, run_id: str) -> None:
        if not tenant_id.strip() or not run_id.strip():
            raise ValueError("tenant_id and run_id are required")


__all__ = ["AcceptedAnswer", "QuestionRecord", "ResolutionConflict",
           "UnverifiedResolutionRepository"]
