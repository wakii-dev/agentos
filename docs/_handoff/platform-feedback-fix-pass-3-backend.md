# platform-feedback — fix pass 3 (Backend + spec)

Spec `docs/specs/platform-feedback.html` · GitLab #1809 · fixes `platform-feedback-review-pass-3.md` findings 1, 2, 3 and 5 · **not committed** · `services/ui-v2/**` not touched (finding 4 belongs to the FE agent; `diagnostics.ts` was read only).

## For the FE agent: wire changes
- **Triage**: a `kind=service` principal is now `403 PERMISSION_DENIED` (`permission=feedback.triage`) on `/feedback/triage`, `GET` and `PATCH /feedback/{id}`, `/replies` and `/attachments/{id}`, whatever scopes it carries. Human callers behave exactly as before.
- **`context` is a closed schema**, and anything outside it returns **422 `FEEDBACK_INVALID`**:
  - Only these top-level keys are allowed: `url`, `route`, `timestamp`, `user_agent`, `locale` and `app_build` (all strings), `viewport` (`{w, h}`, integers 0–100000, bool rejected) and `console` (≤ 50 entries).
  - Each `console` entry must have exactly the keys `level` (`error` or `warn`), `message` (string) and `at` (string).
  - Every key is optional.
  - `collectContext()` already produces this shape. A literal sample of its output passes and comes back unchanged (`test_the_real_client_context_passes_validation_and_survives_redaction`). That includes the edge cases `console: []`, `app_build: ""`, `locale: ""` and `viewport {0,0}`.
  - Contract type is still `type: object, additionalProperties: true`. Only descriptions changed, so there is no TS type change.

## 1 [P2] Cross-tenant triage scope mintable by every worker pod: approach change (G4.3.6)
- **Why the approach changed**: this is the third finding on the service-principal triage path. Pass 1 found that any `is_service` principal could triage. Pass 2 found the scope was never provisioned. Pass 3 found the scope could be minted from every worker pod, because the worker chart holds both runtime secrets. The orchestrator decided that phase 1 has no AI automation calling triage, so the path is removed rather than patched again.
- **Code** (`services/api/routes_feedback.py`):
  - `_is_triager(p)` is now `not p.is_service and _allowed(p, "feedback.triage")`.
  - `require_viewer` refuses `p.is_service` first, with `permission_denied("feedback.triage")`.
  - `TRIAGE_SCOPE` is removed, both the constant and its `__all__` entry. The module and `store.py` docstrings are updated, including the `Viewer` docstring.
- **Deleted**: `infra/keycloak/provision-feedback-triage-scope.py`, `docs/devops-deployment/feedback-triage-scope.md` and `services/tests/test_feedback_triage_scope_provision.py`.
- **Reverted**: `infra/keycloak/_optional_scope.py` (`git checkout`). It no longer shows in `git status`.
- **Remaining references**: a grep finds no `TRIAGE_SCOPE`, `feedback-triage-scope` or `provision-feedback-triage` outside `_handoff/` and the spec's history rows.
- **Tests**: `SERVICE_SCOPES` covers `()`, `("feedback.triage",)`, `("openid","kb-regression-replay")` and `("feedback.triage","feedback.submit")`.
  - Pure `TestGates::test_any_service_principal_is_refused[gate × scopes]` (8 cases): 403 `PERMISSION_DENIED` even when `_allowed` is patched to grant every permission.
  - Pure `test_a_human_with_feedback_triage_passes_both_gates`.
  - PG `TestTriage::test_any_service_principal_is_refused_on_every_triage_and_viewer_route[×4]`: list, detail, PATCH, reply and download all return 403 with `permission=feedback.triage`, and the row stays `received`. **Not run** (no PG).
  - The old pass-2 scope tests (allowed with scope, denied without) were replaced.

## 2 [P3] Context redaction skipped dict keys and numbers: fixed at the validation layer
- **Reproduce (before)**: `validate_context({"note": {"<email>": "x", "cccd": <12 digits as int>}})` passed, and `redact_context` stored it verbatim.
- **Root cause (layer)**: domain `runtime/feedback`. `validate_context` constrained only the system keys, so caller-chosen keys and non-string scalars reached a redactor that only reads string values.
- **Fix**: `redaction.validate_context_shape` replaces `validate_system_fields` and is called from `store.validate_context` after the size and NUL checks. It enforces the closed schema above, using these constants:
  - `CONTEXT_FIELDS` and `STRING_FIELDS` (now including `timestamp`, `app_build` and `locale`).
  - `CONSOLE_ENTRY_FIELDS` and `CONSOLE_LEVELS`.
  - `MAX_VIEWPORT_PX = 100_000`.
  - The console count check moved here from `store.py`, which no longer imports `MAX_CONSOLE_ENTRIES`.
  - With this schema, no dict key chosen by the caller is ever stored, and no number other than the two viewport ints. Redaction itself is unchanged.
- **Behaviour change I chose**: `app_build` and `locale` must now be strings. They were previously "any type, redacted as free text". The client always sends strings, and the closed schema needs one type per key. A string that is not a safe token is still redacted as free text.
- **Tests** (`test_feedback_store.py`, pure):
  - `test_the_real_client_context_passes_validation_and_survives_redaction`.
  - `test_anything_outside_the_client_schema_is_a_validation_error[×29]`. It covers the reviewer's PII-in-key and PII-as-number repro, unknown keys, wrong-typed system keys, `timestamp` as an int, viewport `10**30`, `-1`, `100001` and `1.5`, and console entries with an extra key, a missing `at`, `level: info`, a non-string `message` or `at`, or a non-object item.
  - Existing inputs were updated to the real client shape. Console entries now carry `at`, and the bad-context cases use `url` instead of the unknown keys `blob`/`nul`.
  - The API PG test now includes a `{"note": {...}}` ⇒ 422 case. **Not run** (no PG).

## Revert check (G4.3.4)
Each change was reverted one at a time and then restored; `diff -q` against the backups is clean.

| Reverted | Red |
|---|---|
| `_is_triager`/`require_viewer` service refusal | `test_any_service_principal_is_refused` ×8 |
| unknown-key check | `…outside_the_client_schema…[context0-3]` |
| console entry check | `…[context20-28]` |
| viewport 0..100000 bound | `…[context16-18]` |
| console keys `at`→`ts` (over-strict) | `test_the_real_client_context…`, `test_context_strings_are_redacted_by_value…` |

## 3 and 5 [P3] Spec (`docs/specs/platform-feedback.html`)
- **R-7**: notes the closed schema. **R-12**: any service principal ⇒ 403 on list, detail, PATCH, reply and download, with no DB change. **R-13**: service principals are refused in phase 1.
- **AD-5** is rewritten. The decision: humans only. The reason: worker pods hold both runtime secrets, so a scope on `agentos-runtime-<chain>` could be minted cross-tenant by any worker process. This was the third finding, which triggered G4.3.6. The record also notes that no provisioner or runbook exists, and that a dedicated AI-team client is deferred to phase 2 (OQ-11).
- **AD-8**: the context paragraph now describes "schema đóng, rồi che theo giá trị".
- **Stale spots fixed**:
  - Diagram text at `:179` and the box at `:183` now read "Team AI (người, feedback.triage)".
  - The RLS paragraph at `:262` is corrected.
  - API table rows at `:273` and `:274` now read "`feedback.triage` (người; service ⇒ 403)".
- **OQ-10** is widened to cover both cases: a 10-digit id becomes `«TAXID_n»`, and a UUID whose last group is 12 digits becomes `«CCCD_n»`. **OQ-11** is new: "Đợt 2: client riêng cho AI team (không nằm trong chart worker) + allowlist `_principal_kind`".
- **Other updates**:
  - A new Changelog row.
  - Reviewer Log "Pass 4 — 2026-11-03" summarises review pass 3 and the approach change.
  - In §Verification, the provisioner rows are removed and the counts updated.
  - T-13 is updated.
- **Contract** (`contracts/openapi/agentos-core.yaml`): the descriptions of `list_feedback_triage`, `update_feedback`, `get_feedback`, `create_feedback_reply` and `download_feedback_attachment` now say "`feedback.triage` permission (platform admin by default); service principals are refused in phase 1 (`403`)". The `Feedback` schema, the `context` property and `FeedbackCreateForm.context` describe the closed shape. Python and TS clients were regenerated (descriptions only).

## Verification (exact commands, real exit codes)
| Command | Exit | Result |
|---|---|---|
| `.venv/bin/ruff check services/runtime/feedback services/api/routes_feedback.py services/api/_feedback_forms.py services/tests/test_feedback_store.py services/tests/test_feedback_api.py` | 0 | All checks passed |
| `PYTHONPATH=. .venv/bin/python -m pytest --noconftest -o addopts='' -q services/tests/test_feedback_store.py services/tests/test_feedback_api.py` | 1* | **83 passed**, 0 failed, 84 errors. All 84 are `fixture 'pg_store' not found`. |
| `pytest --noconftest -o addopts='' -q test_redactor.py test_redactor_patterns.py test_redactor_links.py test_redactor_unaccented.py test_redactor_entities.py test_kb_golden_sanitise.py` | 0 | 201 passed |
| `make contracts-gen` | 0 | 3 languages; ts typecheck, py import, rs parse ok |
| `make contracts-check` with `GIT_INDEX_FILE=<copy of real index>` + `git add` yaml and generated files | 0 | `[contracts/check] OK`. Real index md5 is the same before and after. The temp index was deleted. |
| `bash scripts/lint-guardrails.sh` | 0 | `PASSED WITH WARNINGS: 333 warning(s)`, 0 errors |
| `bash scripts/secret-scan.sh <the 9 changed files + this handoff>` | 0 | `BLOCK=0 WARN=0 INFO=0 CLEAN` |
| `html.parser` tag-balance on the spec | 0 | unclosed `[]`, mismatched `[]` |
| `scripts/test-eks.sh …` (PG) | — | **not run**: EKS is unreachable from this machine |

\* Exit 1 comes only from the PG-fixture errors.

## Files changed this pass
- `services/api/routes_feedback.py` (245 LOC)
- `services/runtime/feedback/redaction.py` (137) and `store.py` (444)
- `services/tests/test_feedback_store.py` (463) and `test_feedback_api.py` (498)
- `contracts/openapi/agentos-core.yaml` and `contracts/generated/{python/openapi_models.py,ts/openapi.ts}`
- `docs/specs/platform-feedback.html`
- Deleted: the 3 scope files. Reverted: `infra/keycloak/_optional_scope.py`.

## Still open
- Finding 4 (reply-form kill-switch vitest): FE agent.
- PG tests, including the new service-refusal and `note` ⇒ 422 cases: run `scripts/test-eks.sh services/tests/test_feedback_api.py services/tests/test_feedback_store.py` once EKS is reachable.
- Owner decisions: OQ-8 to OQ-11.
