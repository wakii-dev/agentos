# Deep-pass Backend Core Audit — `services/runtime` + `services/api`

> READ-ONLY audit. Scope: `workflow.py` (2043 LOC), `executor.py`, `store.py`, `dag_scheduler.py` read in full;
> `?`-placeholder + silent-swallow + dead-code + PG/SQLite-divergence sweep across `services/runtime` and `services/api`.
> No source modified.

| severity | finding | file:line |
|----------|---------|-----------|
| P1 | `c.execute("UPDATE runs SET workspace=? WHERE run_id=?", …)` runs **directly** on the `store._conn()` psycopg connection, bypassing `_exec`'s `?`→`%s` translation. psycopg uses pyformat (`%s`); a `?` with params raises `ProgrammingError` on the mandated PG backend. **This is the executor.py:165/181 bug class.** Reachable in prod-like dev via API dev-fallback (`routes_runs.py:312 executor.start`, `app.py:146`). | `services/runtime/executor.py:168` |
| P1 | Identical `?`-on-psycopg bug in the sync path (`run_sync`). Same `UPDATE runs SET workspace=? WHERE run_id=?` direct execute. | `services/runtime/executor.py:182` |
| P1 | **PG/SQLite divergence (root cause of the two above):** `Store()` returns SQLite `TestStore` for non-`postgresql://` URLs, and SQLite accepts `?` natively → every executor test goes green while the PG path throws. The `?` bug is structurally invisible to the suite. | `services/runtime/store.py` (`Store()` factory) |
| P2 | Silent partial-write: per-row `INSERT` failure is swallowed to `logger.warning(... "continuing with remaining rows")` and the loop continues; activity returns a success dict with a short `count` and no failed-row surface → downstream steps reconcile against incomplete data. | `services/runtime/activities/db_bulk_insert.py:~178` |
| P2 | `_execute_step` is a **~520 LOC single method** (lines 992–1512) dispatching 5 step types × {governed, legacy, pre-action, fetch-route} sub-branches. Far over the 400-LOC controller / 500-LOC file guardrail; prime split target. | `services/runtime/workflow.py:992` |
| P2 | **DRY / engine-divergence risk:** `_lookup` / `_resolve`(`_resolve_value`) / `_REF_RE` are duplicated by-reference across the two engines (docstrings literally say "PARITY with workflow._resolve"). ~60 LOC twins that can silently drift → ref-resolution diverges between dev executor and Temporal body. | `workflow.py:~1990` ↔ `executor.py:38` |
| P2 | `workflow.py` (2043 LOC ≈ 4× the 500-LOC guardrail) inlines ~10 `@activity.defn` functions (~lines 211–897, ~690 LOC) inside the deterministic-workflow module. Should move to the existing `services/runtime/activities/` package. | `services/runtime/workflow.py:211-897` |
| P3 | Dead/unreachable branch: `NodeStatus.WAITING` is never set by the scheduler (nodes go RUNNING→SUCCEEDED/FAILED/BLOCKED; approvals block synchronously in `handle_approval`), so `run()`'s `if node.status == WAITING: pass`, the `if WAITING in statuses: return "waiting"`, and `executor._run_dag`'s `elif final_status == "waiting"` are unreachable. | `services/runtime/dag_scheduler.py:~150,~195` |
| P3 | Latent PG landmine: `_exec` does a blanket `sql.replace("?", "%s")`. Any future JSONB `?`/`?|`/`?&` operator or a `LIKE '%?%'` literal would be silently corrupted into `%s`. No current trigger (grep found no jsonb `?` operators), but the global string-replace is fragile by construction. | `services/runtime/store.py` (`_exec`) |
| P3 | Dead parameter: `mark_signal_pending(approval_id, error=None)` accepts `error` "for caller symmetry" but never persists/uses it — misleading API surface (callers think the error is recorded). | `services/runtime/store.py` (`mark_signal_pending`) |
| P3 | Observability gap: `audit()` SSE fan-out failure is logged at `logger.debug(...)`; the inline comment claims "log so a broken bus is observable", but DEBUG is below the default INFO threshold → a broken SSE bus is effectively silent. Should be `warning`. | `services/runtime/store.py` (`audit`) |

## Cross-check (no defect — documented for completeness)

- Every other `?`-placeholder SQL in `services/runtime` **and** `services/api` routes through `store._exec` / `_fetchone` / `_fetchall` / `paginate_query`, all of which translate `?`→`%s`. Confirmed safe: `repos/tasks.py:136`, `repos/policy_decisions.py:124`, `repos/workflow_drafts.py:89`, `routes_runs.py:453`, `workflow.py:453`/`:870`, `executor.py:566`, `executor_governance.py`, `recording_live_store.py`, `db_insert.py`, `activate_flow.py`, etc.
- Standalone API stores with their own `_conn()` (`marketplace_store.py`, `teams_session_store.py`, `teams_chat_store.py`, `routes_onboarding.py`, `routes_notification.py`) correctly use `%s` directly.
- No bare `except Exception: pass` exists in `services/runtime` (the only two matches are inside comments/docstrings: `operations/derive_column.py:68`, `db_pool.py:254`).

## Verdict

1. The `?`-on-psycopg bug class is **confined to `executor.py:168` & `:182`** (dev in-process fallback path) — there are **no other occurrences**; all other `?`-SQL across runtime+api safely routes through `_exec` translation or uses `%s`.
2. The dominant structural risks are `workflow.py`'s 2043-LOC sprawl (the 520-LOC `_execute_step` god-method + ~10 inline activities) and the by-reference-duplicated resolver shared with `executor.py`, which can silently drift the two engines apart.
3. SQLite-backed `TestStore` masks PG-only behavior (the executor `?` bug, `ON CONFLICT … WHERE`, `(xmax = 0)`, `now()`, JSONB), so green tests are **not** proof of PG correctness — a PG-backed integration lane should gate these paths.
