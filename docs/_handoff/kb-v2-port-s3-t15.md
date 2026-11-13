# kb-v2-port — S3 · T-15 done (2026-10-21)

> Spec `docs/specs/kb-v2-port.html` T-15 (R-21). Not committed, not deployed.

## Result

- **69 KB operations on 58 paths** in `contracts/openapi/agentos-core.yaml`. Both counts were measured from `app.routes`.
  - 67 operations are under `/kb*`. The spec said 66.
  - 2 are T-16's `/admin/kb-settings` and `/admin/kb-settings/{key}`, added here because the YAML is single-owner. They require `admin_flags.manage`, tag `kb-settings`, schemas `KbSetting*`.
- No KB route is public: every one sits behind `require_permission` / `require_faq_edit`. **156 `Kb*` schemas** were added under 9 tags (`kb-chat, kb-documents, kb-faq, kb-approval, kb-categories, kb-dictionary, kb-sources, kb-worklist, kb-settings`).
- Shared error components:
  - `KbError` describes the body the KB routes really emit, `{"detail": {"error": CODE, …}}`.
  - `KbErrorEnvelope` is either `Error` or `KbError`.
  - Responses `KbBadRequest / KbForbidden / KbNotFound / KbConflict / KbUnprocessable / KbServiceUnavailable`.
  - `KbProblem` + `KbProblemResponse` cover `/kb/chat/confirm`, which emits RFC 9457 `application/problem+json`. The existing `Error` schema was **not** changed.
- `make contracts-gen` regenerated `contracts/generated/ts/openapi.ts` and `contracts/generated/python/openapi_models.py`. Rust is unchanged: it is generated from the JSON schemas only.
- New test `services/tests/test_kb_openapi_route_coverage.py` (5 tests). It compares (path, method) in both directions between `app.routes` and the YAML, for the prefixes `/kb*` and `/admin/kb*`. It also checks:
  - bare paths;
  - no `security: []`;
  - `kb_` operationIds;
  - every operation declares 200 and 401;
  - the comparator still reports a dropped path (a self-check).

## Gate (all run)

- `make contracts-check`: **OK**. check.sh compares the regenerated tree with the git index, so the 3 contract files are **staged (`git add`), not committed**.
- New test on PG 5434 with `-n 0`: **5 passed**.
  - Deleting `/kb/gate-log` from the YAML made 2 tests fail and named `('/kb/gate-log','GET')`. Deleting `/admin/kb-settings/{key}` did the same. Restoring the file turned them green again.
- `test_workforce_contract`, `test_sso_providers`, `test_run_status_contract` and `scripts/ci/tests/test_contract_shapes.py`: 80 passed, 1 failed.
  - The failure is `test_contract_shapes::…WorkflowUpdated…`. It is **pre-existing**: it fails the same way with the HEAD YAML.
- `ruff`: clean.
- Local only: `scripts/contracts/{node_modules,.venv}` are symlinked from the main checkout. Both are git-excluded.

## Typed vs untyped

- **Requests:** typed. They use Pydantic bodies, Query/Form parameters and multipart.
- **Responses:** all 65 `/kb` JSON responses are untyped `-> dict` with no `response_model`. Their shapes were written by reading the code that builds each dict.
- `POST /kb/chat` is an SSE stream. Its frames are documented as `KbChat*Frame`.
- `GET /kb/unanswered/export` returns a file.
- The 2 `/admin/kb-settings` responses are also untyped `dict`, but their shape is fixed by `kb_settings_store.describe`.

**T-16 note:** if T-16 changes a route or the `describe()` row, it must update `KbSetting*` in the YAML and rerun `make contracts-gen`. The coverage test only catches path and method drift, not shape drift.

## Debt for the orchestrator to put in the ledger (code was not changed)

| Sev | Item |
|---|---|
| P2 | All 65 JSON KB responses are untyped `dict`. Add `response_model`s generated from the contract, so a drift test can validate shapes and not only paths. |
| P2 | Responses echo `tenant_id`, against R-21. Affected: `/kb/facts`, approval stages + `warnings[]`, `/kb/scopes*`, `/kb/categories*`, `/kb/tables` items, `/kb/shorthand*` (incl. synonym mining), `/kb/sources*` + runs. `credential_ref` also embeds the tenant id. |
| P2 | There are 3 error bodies: KB `{detail:{error}}`, legacy `{detail:str}` and problem+json (`/kb/chat/confirm`). Converging them needs an ADR (api-contract §4). There are also 413/429/502 statuses with no shared response, described inline. |
| P1 | `_kb_approval_db.update_stage`: a taken `ord` re-reads inside an aborted transaction, so the response is 500 instead of 422. |
| P1 | `PATCH /kb/shorthand/{id}` with `{expansion:""}` on an active row hits a CHECK violation and returns 500. |
| P1 | FAQ: `request-changes` skips the stage-role check. `retract` has no status/chain check. `acknowledge` republishes without the restore gate checks. `restore`/`acknowledge` use the tenant-wide chain, not the row's category chain. |
| P1 | Document approve silently stops at 500 rows, so a document can be half-released. The queue and `pending_total` ignore `alias_ids`. |
| P2 | `POST /kb/conflicts/{id}/resolve` is a mutation guarded by the read key `kb.admin` and is not audited. `GET /kb/jobs/{id}` writes status back. |
| P2 | Upload/link commit the job row before dispatching the ingest workflow, so a dispatch failure leaves an orphan `processing` job. Non-digit `supersedes_id`/`category_id` are ignored silently. |
| P2 | Sources: a duplicate name or a rename race gives an unhandled 500. Synonym mining tags a real tenant corpus as `dataset_kind="synthetic"`. Shorthand import reads the whole file before the size check. |
| P3 | Many `limit` parameters are clamped silently instead of rejected. Router tags in code (`kb-feedback`, `kb-admin`, `kb-faq-approval`) differ from the contract tags. |
| P3 | The SSE `done` frame drops `next_step` (it is still in the transcript). |

## For T-16 / T-17

- FE `kb*Api.ts` should import `paths` / `components` types from `contracts/generated/ts/openapi.ts` (`operations["kb_list_faq"]`, `components["schemas"]["KbFaq"]` …).
- Schema owners:

  | Area | Schemas |
  |---|---|
  | FAQ row | `KbFaq` |
  | Approval transitions | `KbApprovalFaqRow` (a subset of `KbFaq`) |
  | Document row | `KbDocument` |
  | Link response document | `KbDocLinkDocument` (no `processing`, may be `{}`) |
