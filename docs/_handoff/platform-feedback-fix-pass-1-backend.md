# platform-feedback — fix pass 1 (Backend)

Spec `docs/specs/platform-feedback.html` · GitLab #1809 · branch `feat/1809-platform-feedback` · fixes for `platform-feedback-review-pass-1.md` findings 1, 2, 3, 4, 5, 6, 9, 10 · **not committed**, `services/ui-v2/**` not touched.

## For the FE agent — final shapes

`FeedbackPage.items` is now `FeedbackSummary[]` (TS: `components["schemas"]["FeedbackSummary"]`, alias `SchemaFeedbackSummary`). Lists (`/feedback/mine`, `/feedback/triage`) **no longer carry `context`**. Read it from `GET /feedback/{id}` → `FeedbackDetail.feedback` (still the full `Feedback`).

```yaml
FeedbackSummary:            # = Feedback minus `context`; additionalProperties: false
  required: [feedback_id, code, tenant_id, reporter_sub, category, severity, status,
             description, ai_category, ai_summary, jira_key, created_at, updated_at]
  properties:
    feedback_id: { type: string, pattern: '^fb_[0-9a-f]{16}$' }
    code: { type: string, pattern: '^FB-[0-9]{4,}$' }
    tenant_id: { type: string }
    reporter_sub: { type: string }
    category: FeedbackCategory · severity: FeedbackSeverity · status: FeedbackStatus
    description: { type: string, minLength: 1 }
    ai_category / ai_summary / jira_key: { type: [string, 'null'] }
    created_at / updated_at: { type: string, format: date-time }
FeedbackSettings.limits:    # additionalProperties: false; all required
  { max_files: int, max_total_bytes: int, max_description: int,
    max_reply: int,          # NEW — 4000 (= runtime/feedback.MAX_REPLY)
    max_recording_seconds: int, allowed_types: string[] }
```
Live response: `{"enabled": true, "limits": {"max_files": 5, "max_total_bytes": 52428800, "max_description": 4000, "max_reply": 4000, "max_recording_seconds": 60, "allowed_types": [...8 MIME..., ".log"]}}`. Use `max_reply` in place of the hardcoded `MAX_REPLY = 4000` in `FeedbackReplyForm.tsx` (finding 10).

Other behaviour the FE sees:
- `context.url/route/user_agent/app_build/locale/viewport` are now stored exactly as sent. `console[].message` and any other context string, plus the description and replies, are redacted for contact/identifier data only. Names and UI labels are kept.
- `PATCH {reply}` on a `closed` report now returns 409 `FEEDBACK_ILLEGAL_TRANSITION`, the same as `POST …/replies`. `PATCH {status:"triaging", reply}` (reopen + reply) is still 200.
- `lint-guardrails` (whole repo) fails on 3 FE lines, all in `services/ui-v2`: the legacy-name rule `[agent]` matches the words "user agent" at `components/feedback/FeedbackContextPreview.tsx:4` and `FeedbackPanel.test.tsx:148,152`. These are for the FE agent to fix.

## Per finding

### 1 [P1] Redactor over-masks feedback text
- **Reproduce (before)**, using `.venv/bin/python /tmp/fb_redact_demo.py` on the original `redaction.py`:
  ```text
  'Bấm Lưu thì Màn Hình Phê Duyệt Hóa Đơn treo' -> '«NAME_2» thì «NAME_1» treo'
  '… liên hệ <email> hoặc <phone>'              -> '«NAME_2» thì «NAME_1» treo, liên hệ «EMAIL_ADDRESS_1» hoặc «TAXID_1»'
  app_build 'v1.2 Build Alpha'                   -> 'v1.2 «NAME_1»'
  user_agent '…(Macintosh; Intel Mac OS X …) AppleWebKit/537.36 …' -> '…(Macintosh; «NAME_2» OS X …) «NAME_3» …'
  console 'TypeError at Workflow Detail Page for <email>' -> 'TypeError at «NAME_4» for «EMAIL_ADDRESS_1»'
  ```
- **Root cause (by layer)**: in the shared `Redactor`, `mask_identity` is one switch. It turns on every NAME rule (the Title-Case run `_RE_VN_NAME`, the ALL-CAPS and lower-case runs in `redactor_patterns._names`, and NER PERSON) together with the contact and ID rules. No policy could say "contacts yes, names no". On top of that, the feedback domain sent the client-generated context fields through the redactor as well. The old test missed it because it only asserted that the email and phone were gone.
- **Fix**:
  - Generic tier: a new policy field `RedactionPolicy.mask_names: bool = True` (`services/runtime/ai/redactor.py:55`). The default keeps every existing caller unchanged. It is passed through `_find_identities(…, names=)` (`redactor.py:264-271`, `:302`), `assert_no_leak` (`:369`), `_mask_identities` (`:381`, `:424-426`), `redactor_patterns.find_pattern_identities(…, names=)` (`redactor_patterns.py:235-243`) and `redactor_ner.run_ner(…, names=)`, which drops `PERSON` from the entity list (`redactor_ner.py:183-218`).
  - Domain: `FEEDBACK_REDACTION = RedactionPolicy(platform, feedback.intake, mask_identity=True, mask_names=False, use_presidio_ner=True, ner_required=False)` (`services/runtime/feedback/redaction.py:33-41`). `SYSTEM_CONTEXT_FIELDS = {url, route, user_agent, app_build, locale, viewport}` are stored as sent. Every other key (`console[].message`, unknown keys) is redacted (`redaction.py:44-62`).
  - Still fail-closed: there is no try/except, so a Redactor exception reaches the route as a 500 and nothing is stored.
- **After** (same script):
  ```text
  'Bấm Lưu thì Màn Hình Phê Duyệt Hóa Đơn treo' -> unchanged
  '… liên hệ <email> hoặc <phone>' -> 'Bấm Lưu thì Màn Hình Phê Duyệt Hóa Đơn treo, liên hệ «EMAIL_ADDRESS_1» hoặc «TAXID_1»'
  'Thẻ 4111 1111 1111 1111 bị lỗi' -> 'Thẻ «CREDIT_CARD_1» bị lỗi'      (NER layer)
  url / route / app_build 'v1.2 Build Alpha' / locale / viewport / user_agent -> unchanged
  console 'TypeError at Workflow Detail Page for <email>' -> 'TypeError at Workflow Detail Page for «EMAIL_ADDRESS_1»'
  ```
- **Tests** (red when reverted, see "Revert check" below):
  - `test_feedback_store.py::test_ui_labels_survive_while_contacts_are_masked`. Covers the Title-Case rule and NER PERSON ("Error in Hoang Anh Approval screen" is tagged PERSON by NER when `names=True`).
  - `::test_system_context_fields_are_kept_and_free_text_is_redacted`. Uses an id-shaped build/run stamp `2026110412`, which the free-text policy would turn into `«TAXID_1»`.
  - `::test_a_redactor_error_propagates`.
  - PG test: `test_feedback_api.py::TestCreate::test_the_description_and_context_are_stored_redacted`, extended with the UI-label description, an intact `user_agent` and a redacted console message.
  - Owner call (G4.1.6, for the orchestrator to record as an OQ): personal names typed into a description are no longer masked server-side. The review offered this as "pick a policy … or ask the owner". The client `redact.ts` and contact masking still apply.

### 6 [P3] NER "fail-loud" docstring
- **Root cause**: the docstring promised fail-loud, but `ner_required` defaulted to False.
- **Decision**: honest docstring, NER kept on, `ner_required=False` stated explicitly (`redaction.py:21-26`, `:40`). NER is not there only for names. In feedback it is the only layer that catches card numbers (regex has no card rule; verified in the "after" output) and non-VN phone/email formats, so turning it off would lose coverage. Making it mandatory would turn every report into a 500 whenever the optional model is missing, and the bug report itself would be lost. The regex layer (emails, VN phones, CCCD/MST/invoice numbers, employee codes, keyword-led account/national IDs/passports) always runs.

### 2 [P2] Worker runtime token = cross-tenant triage
- **Root cause**: `routes_feedback.require_triage` and `require_viewer` admitted any `p.is_service`, which means the shared `agentos-runtime` worker token.
- **Fix**: `TRIAGE_SCOPE = "feedback.triage"` plus `_is_triager(p)` (`services/api/routes_feedback.py:79-90`). A service principal is admitted only if `TRIAGE_SCOPE in p.scopes`; a human needs the `feedback.triage` permission. This is the same optional-client-scope pattern as `_kb_replay_principal.replay_principal` (`p.is_service and REPLAY_SCOPE in p.scopes`, kb-learning-loop R-3). Both gates use it: `require_triage` (`:93-97`) and `require_viewer` (`:100-109`). An unscoped service token gets 403 `PERMISSION_DENIED`, `permission=feedback.triage`. Ops note: the AI-team automation client needs the Keycloak optional client scope `feedback.triage` added to its token.
- **Tests**:
  - `test_feedback_api.py::TestGates::test_a_service_token_needs_the_triage_scope[require_triage|require_viewer]` (pure).
  - PG tests: `TestTriage::test_a_service_principal_with_the_triage_scope_may_triage` (list, PATCH, detail) and `TestTriage::test_a_service_principal_without_the_triage_scope_is_denied[()|('kb-regression-replay',)]` (list, PATCH and detail all 403).

### 3 [P2] Team reply on closed report is path-dependent
- **Root cause**: the closed check was inline in `add_reply` only. `patch` never checked it. `closed → triaging` is a legal move (`TRANSITIONS["closed"] == ("triaging",)`), so `closed` is not terminal.
- **Fix**: one shared helper, `_ensure_open(row, *, reopening=False)` (`services/runtime/feedback/store.py:184-188`). `add_reply` uses it before and inside the lock (`:354`, `:364`). `patch` uses it when `reply` is sent (`:415-416`, `reopening=moved`). So `PATCH {reply}` and `PATCH {status:"closed", reply}` on a closed report raise `FeedbackConflict` (409, rolled back, no event), while `{status:"triaging", reply}` still works.
- **Tests**: `test_feedback_store.py::test_a_patch_reply_to_closed_is_the_same_conflict_unless_it_reopens` (PG) and `test_feedback_api.py::TestReplies::test_a_team_patch_reply_on_a_closed_report_is_a_409_unless_it_reopens` (PG).

### 4 [P2] Triage detail requires `feedback.submit` + tenant
- **Root cause**: `require_viewer` checked `feedback.submit` and `tenant_of(p)` before triage.
- **Fix**: triage is checked first. `_is_triager(p)` returns `Viewer(sub, tenant_id=p.tenant_id, is_triage=True)`, with the tenant optional (`routes_feedback.py:103-104`). An unscoped service gets 403 `feedback.triage` (`:105-106`). Anyone else goes through the reporter gate, `feedback.submit` plus `tenant_of` (`:107-109`).
- **Tests**: `TestGates::test_the_viewer_gate_checks_triage_before_submit_and_tenant` (pure: triage-only permission, no tenant ⇒ triage viewer) and `TestTriage::test_a_triager_without_feedback_submit_or_tenant_can_read_any_detail` (PG, `_allowed` narrowed to `feedback.triage`, principal without a chain ⇒ 200).

### 5 [P3] Partial object-store failure leaves uncounted orphans
- **Root cause**: orphan accounting (`store._orphaned`) only covered a DB failure after `put_all` returned. `put_all` raised on file N with N-1 keys written and recorded nothing. `add_reply`'s late `FeedbackConflict` went through the generic `except Exception`, which logged "DB write failed".
- **Fix**: one owner, `attachments.record_orphans(feedback_id, keys, reason)`. It logs the reason and the keys, and moves `agentos_feedback_orphan_objects_total` (`services/runtime/feedback/attachments.py:138-150`). `put_all` records what was already written, then re-raises: `ObjectStoreWriteError` ⇒ `FeedbackStorageUnavailable`, anything else as-is, with reason `object store failed on file k of n` (`:153-183`). In `store.py`, `create` uses reason "DB write failed" (`:225`). `add_reply` uses `except FeedbackConflict` with reason "report closed before the reply was saved", then the generic case with "DB write failed" (`:379-385`). `store._orphaned` and the now-unused store logger were removed.
- **Tests**: `test_feedback_store.py::test_a_partial_object_store_failure_counts_the_written_objects_as_orphans` (pure: 3 files, the 3rd write fails ⇒ `FeedbackStorageUnavailable`, exactly 2 orphan increments = 2 written) and `::test_a_report_closed_under_a_reply_counts_orphans_not_a_db_failure` (pure: the locked re-read returns closed ⇒ `record_orphans(…, "report closed before the reply was saved")`).

### 9 [P3] Lists ship full `context`
- **Fix**:
  - Contract: `FeedbackSummary` (every `Feedback` property except `context`, same required list minus `context`, `additionalProperties: false`), and `FeedbackPage.items → FeedbackSummary` (`contracts/openapi/agentos-core.yaml`, `components.schemas.FeedbackSummary` / `FeedbackPage`). The `Feedback` description now states the system-field and redaction rule.
  - Store: `SUMMARY_COLUMNS` and `serialize_summary` (`store.py:60-69`). `serialize` = summary + `context` (`:72-78`). `_page` now runs `SELECT <SUMMARY_COLUMNS>` (the `context` column is never read) and returns summaries (`:281-288`).
  - `make contracts-gen` regenerated `contracts/generated/{python/openapi_models.py,ts/openapi.ts}`.
- **Tests**: `test_feedback_api.py::TestReadAndScope::test_mine_lists_only_the_callers_reports` and `TestTriage::test_platform_admin_sees_both_tenants_and_can_filter` (items key set == `SUMMARY_KEYS`), plus `test_feedback_store.py::test_the_reporter_sees_only_their_own_reports` (keys == `SUMMARY_COLUMNS`, no `context`). All PG.

### 10 [P3] Reply length duplicated on FE
- **Fix**: `max_reply` (`integer, minimum 1`, required) added to `FeedbackSettings.limits` in the contract. `GET /feedback/settings` returns `"max_reply": fb.MAX_REPLY` (`routes_feedback.py:136`).
- **Test**: `TestRouting::test_the_settings_shape_is_the_contract` (key set + `== 4000`, PG fixture).

## Verification (exact commands, real exit codes)
| Command | Exit | Result |
|---|---|---|
| `.venv/bin/ruff check services/runtime/feedback services/api/routes_feedback.py services/runtime/ai/redactor.py services/runtime/ai/redactor_ner.py services/runtime/ai/redactor_patterns.py services/tests/test_feedback_api.py services/tests/test_feedback_store.py` | 0 | All checks passed |
| `PYTHONPATH=. .venv/bin/python -c "import services.api.routes_feedback, services.runtime.feedback.store, services.runtime.feedback.attachments, services.runtime.feedback.redaction, services.runtime.ai.redactor"` | 0 | import ok |
| `make contracts-gen` | 0 | 3 languages generated; ts typecheck, py import and rs parse ok |
| `make contracts-check` with `GIT_INDEX_FILE=<copy of the real index>` + `git add` of the yaml and the 4 generated files | 0 | `[contracts/check] OK — contracts and generated clients are in sync.` The real index md5 was `87ca3d7d…` before and after (untouched). |
| `bash scripts/lint-guardrails.sh` | 1 | `FAILED: 3 error(s), 333 warning(s)`. All 3 are FE (`services/ui-v2/src/components/feedback/FeedbackContextPreview.tsx:4`, `FeedbackPanel.test.tsx:148,152`, legacy-name `[agent]` on the words "user agent"). On the first run my `redaction.py` docstring hit the same rule and I reworded it. 0 errors in backend files. |
| `PYTHONPATH=. .venv/bin/python -m pytest --noconftest services/tests/test_feedback_store.py services/tests/test_feedback_api.py -o addopts='' -k "<pure tests>"` | 0 | **36 passed** (the new pure tests + classification/name/transition tests). `--noconftest` is needed because `conftest.py` refuses to load without a PG DSN. |
| same, `--collect-only` | 0 | 125 tests collected (api + store) |
| `pytest --noconftest services/tests/test_redactor.py test_redactor_patterns.py test_redactor_links.py test_redactor_unaccented.py test_redactor_entities.py test_kb_golden_sanitise.py` | 0 | **201 passed**: no regression from `mask_names` (default True) |
| `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_feedback_api.py -o addopts=''` | 1 | ❌ not run: `✗ kube context eks-agentos-dev not found (KUBECONFIG=/Users/huyenduong/.kube/agentos-eks-dev.yaml)` |

**Revert check (G4.3.4)**: a scripted check (`/tmp/revert_check.py`, `/tmp/revert_ner.py`) reverted one fix at a time, ran the pure tests, then restored the file:
| Fix reverted | Tests that went red |
|---|---|
| `mask_names=False` → `True` | `test_ui_labels_survive…`, `test_system_context_fields…` |
| system-field exclusion → redact all of `context` | `test_system_context_fields…` |
| NER PERSON gate (`names`) ignored | `test_ui_labels_survive…` |
| service scope → `return True` | `TestGates::test_a_service_token_needs_the_triage_scope[both]` |
| triage-first → reporter-first for humans | `TestGates::test_the_viewer_gate_checks_triage_before_submit_and_tenant` |
| `put_all` orphan record removed | `test_a_partial_object_store_failure…` |
| `except FeedbackConflict` branch removed | `test_a_report_closed_under_a_reply…` (got `'DB write failed'`) |

Findings 3 and 9 (and the PG versions of 1, 2, 4 and 10) are covered only by PG tests, which have not been run (EKS unreachable).

## Files changed this pass
`services/runtime/ai/redactor.py` (474 LOC), `services/runtime/ai/redactor_ner.py` (282), `services/runtime/ai/redactor_patterns.py` (268): generic `mask_names`, default unchanged. `services/runtime/feedback/redaction.py` (65), `store.py` (446), `attachments.py` (237), `services/api/routes_feedback.py` (248 ≤ 400), `contracts/openapi/agentos-core.yaml` + `contracts/generated/{python/openapi_models.py,ts/openapi.ts}`, `services/tests/test_feedback_api.py` (487 ≤ 800), `services/tests/test_feedback_store.py` (369 ≤ 800). The shared-redactor files are outside the S1-A file list. They were changed because "contacts without names" is a policy capability the generic tier lacked (G4.3.4: fix at the generic tier). The orchestrator should record this in §Design.
