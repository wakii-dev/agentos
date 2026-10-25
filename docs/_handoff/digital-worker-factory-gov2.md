# digital-worker-factory — slice GOV2 (data-class LLM guard · artifact retention · DPIA/RAI 1.1) — 2026-10-25

> Worktree `tmp/wt-factory-gov`, branch `feat/digital-worker-factory-gov` @ `490d39fe`. Nothing committed. No kind.
> Harness: **Security** (personal data never leaves for an external LLM; data minimisation) ·
> **Governance** (publish gate + run-time check, retention as audited tenant DATA).

## 1. Data-class LLM guard (fail-closed)

**ONE classification** — `services/api/config_llm.py::tier_is_self_hosted(tier)` = provider `openai_compat`
AND `endpoint_is_internal(base_url)`: IP literal loopback/private (link-local excluded; IPv4-mapped IPv6
unwrapped), `localhost`, single-label host, `*.svc` / `*.cluster.local` / `*.localhost` / `*.test` (RFC 6761), or a host in
`LLM_SELF_HOSTED_HOSTS` (comma list, `.suffix` allowed). No DNS lookup. Anthropic is never self-hosted;
an explicit tier (`faq`) with incomplete env is not. The S2b OCR gate (`operations/_ref_document.py`) now
uses it too (was "provider == openai_compat" only — an external marketplace on openai_compat passed).

**Data classes** — `services/runtime/data_classes.py`: reviewed table class → category
(`sensitive` health/children/payroll/social insurance/CV…, `personal`, `business`, `unclassified` = none
declared). **Unknown class ⇒ personal.** Test pins that every class the shipped packs declare is in the table
(`employee_identifier` added for the S2 H4 pack).

**Where classes live** — new column `workflows.data_classes JSONB NOT NULL DEFAULT '[]'`
(`migrations/workflow_data_classes.py`, idempotent, registered after `pack_tables`), written by the pack
loader from `workflow.data_classes`. NOT in `definition_json` on purpose (would change the hash of every
published pack version ⇒ reseed refused). An optional `definition.data_classes` is unioned.

**Doors** (`services/runtime/ai/llm_data_class_guard.py`):
| Stage | Where | Behaviour |
|---|---|---|
| publish | pre-publish hook `llm_data_class` (loaded by `published._load_default_hooks`) | personal classes + any LLM op (`LLM_OPS`: `llm_generate` (author's feature/model_tier), `extract`→`extract_fields`, `agentic_enrich`→`narrative`, `read_ref` document→`vision`) whose tier(s) — explicit tier, `FEATURE_TIER`, tenant override `llm.feature_tier.<f>` read through the CALLER's cursor (no 2nd connection inside the publish txn), plus the opt-in tier of an ADR-0084 feature — are not all self-hosted ⇒ `PublishRefused("llm_data_class", "<VN reason naming classes, step/op, tier>")`. Seed path keeps the workflow `tested` with the reason (existing loader behaviour). |
| run | `specs/run_skill_spec_exec.execute_skill_spec_step_detailed` opens `run_scope(store, run_id, tenant)` (classes from `runs ⋈ workflows`); `LLMService.complete` + `llm_streaming.stream_completion` call `check_call(tier, feature)` right after tier resolution | refuses with `DataClassTierRefused` (RuntimeError, never retried) BEFORE anything is sent. Covers tiers changed after publish and workflows published before this gate. |
| outside a run | KB chat, FAQ `kb_derive` (ADR-0084), teach | no scope ⇒ untouched. |

Refusal ⇒ metric `agentos_llm_data_class_refused_total{stage,tier}` + audit `llm.data_class.refused`
`{stage, workflow_id, personal_classes, uses[{step_id,op_id,kind,tier}] | feature,tier}` on its own
connection (`_audit_store()`; a refused publish rolls back the caller). No data, no keys.

## 2. Retention of uploads and run outputs

`services/runtime/artifact_retention.py` — settings + the sweep; `workflow_ocr` now reuses its row shape and
listing helpers (no copy). Settings `workflow.artifacts.retention_days.<sensitive|personal|business|unclassified>`
(int 1–3650; seed `config_tunables.get_artifact_retention_days` ← `AGENTOS_ARTIFACT_RETENTION_DAYS_<CAT>`,
defaults 30/90/365/365), per tenant in `tenant_config`.
- Admin: same API `GET/PUT /admin/workflow-ocr-settings` (now lists OCR row + 4 category rows, shape
  unchanged `KbSetting`), same audit `admin.workflow_ocr_setting.set`, same Portal panel renamed
  **"Lưu giữ tệp của quy trình"** (`WorkflowOcrSettingsPanel.tsx`, copy for the 4 rows). OpenAPI description
  updated + `make contracts-gen` (ts doc comment only).
- Sweep `expire_all` = OCR images (`workflow_ocr.expire_page_images`) + `expire_artifacts`:
  `tenants/<t>/uploads/<id>/` (category = strictest of the runs whose `inputs_json` references it, else
  `unclassified`), `runs/<run>/` and `tenants/<t>/runs/<run>/` (category of the run's workflow).
  **Kept:** anything of a run with an approval `pending` (OCR images too); outputs of a run not in the DB
  (`orphans`, counted). Audit `workflow.artifacts {action: expire, deleted{area:{category:n}}}` per tenant;
  metric `agentos_artifact_expired_total{area,category}`.
- Job: the existing `job:workflow-ocr-expiry` (02:30 Asia/Ho_Chi_Minh) body is now `expire_all` — one job,
  one schedule; `worker.py` unchanged (already armed via `arm_daily_jobs`). Result shape keeps the OCR keys
  `{deleted, tenants_checked}` + `artifacts{deleted, by_area, kept_for_approval, orphans}`.

## 3. Governance records
- `docs/governance/dpia/hr-pilot-2026-10.md` → revision **1.1** (header line + new §11 history); §5 rows for
  uploads/outputs, §7 C-1 control note, §8 R1/R3, §9 C-1 "một phần đạt" (leak blocked in code; availability
  = CI tiers self-hosted still open), C-3 "đạt trong code" (CI after deploy; run-table metadata out of scope).
  Signature table §10 untouched.
- 5 RAI records: conditions that cite TD-0306/0307 get a "[Sửa đổi 1.1 …]" suffix; new `revisions[]` entry
  `{revision 1.1, date, source, signature: unchanged, changes[]}` incl. each workflow's retention category.
  `signed_by/signed_at/items/decision` unchanged (lint `_pack_lint_rai` ignores extra keys).
- User guides VN + EN: settings section renamed + paragraph on file/output retention.

## Files
New: `services/runtime/{data_classes,artifact_retention}.py`, `services/runtime/ai/llm_data_class_guard.py`,
`services/runtime/migrations/workflow_data_classes.py`, `services/tests/test_gov2_{llm_guard,retention}.py`, this handoff.
Changed (mine): `services/api/config_llm.py`, `services/api/config_tunables.py`,
`services/api/routes_admin_workflow_ocr_settings.py`, `services/runtime/workflow_ocr.py`,
`services/runtime/triggers/daily_jobs.py`, `services/runtime/workflow_versions/published.py` (+1 import),
`services/ui-v2/src/components/admin/WorkflowOcrSettings{Panel.tsx,.test.tsx}`, `docs/governance/**`,
`docs/guide/{user-guide,agentops-user-guide}.html`, `contracts/openapi/agentos-core.yaml` + `contracts/generated/ts/openapi.ts`.
**Outside the list (minimal, please review):** `ai/llm_service.py` (+2), `ai/llm_streaming.py` (+2),
`specs/run_skill_spec_exec.py` (scope wrap), `workforce_seed/loader.py` (writes the column; 498 LOC ≤ 500),
`migrations/__init__.py` (+2), `operations/_ref_document.py` (OCR gate → `tier_is_self_hosted`),
`services/tests/test_s2b_ocr_retention.py` (pinned row list → first row; deliberate: panel lists more rows),
`services/tests/test_s1_w1_seed.py` + `test_s1c_route_tenancy.py` (fixture sets LLM_PROVIDER_{LIGHT,STANDARD,VISION}=openai_compat: AMS w1 declares `ticket_content` (personal) + LLM steps ⇒ publishes only on self-hosted tiers — deliberate).

## Exit gate (real output, PG :5434, mutex, `-n 0`)
- `test_gov2_llm_guard.py` (31) + `test_gov2_retention.py` (10) → **`41 passed, 1 warning in 8.46s`**.
  Guard refuses a PII workflow on an external tier at publish (`PublishRefused('llm_data_class')`, metric +1,
  audit row) and at run (`DataClassTierRefused`, 0 calls sent, audit `stage: run`); allows on self-hosted;
  tenant override + opt-in tier seen at publish; default gate loaded in a fresh process. Retention deletes
  expired per category, keeps approval-referenced runs/uploads/OCR images until the approval closes, keeps
  orphans; daily job once a day; settings round-trip + audit + 422/403.
- Regression, 212 files (dwf/s1/s2/llm/publish/version/admin settings/ocr/migrations/skill_spec/executor/
  extract/tier/gateway/daily jobs/approvals/uploads/schema/pack/interpreter/golden/seed), 7 chunks:
  `468+1F · 636 · 596 · 839 (8 skipped) · 336 (1 skipped) · 612+1F · 31` = **3518 passed, 2 failed**.
  The 2 reds = `test_sot_guard` / `test_config_sot_p5_clean::test_no_raw_os_environ_outside_config_home`,
  offenders `ai/eval/kb_faq_golden_run.py:339`, `kb_faq_golden_build.py:245` — files this slice does not touch,
  same reds listed as pre-existing in the S2b handoff (not re-proved on a clean worktree here).
- First regression pass found 9 reds caused by this slice, all fixed: `test_s2b_document` ×6 (test double
  `http://vision.test/v1` ⇒ `.test` added to the internal rule), `test_s1_w1_seed` + `test_s1c_route_tenancy`
  (deliberate, see Files), plus an idle-in-transaction timeout (publish hook resolved the tenant override
  through a second connection ⇒ now via the caller's cursor).
- vitest `WorkflowOcrSettings.test.tsx` **5 passed**; `tsc --noEmit` + eslint clean; ruff clean;
  `make contracts-gen` ok (3 languages); `secret-scan.sh` on all changed files `BLOCK=0 WARN=0 INFO=0 CLEAN`;
  `lint-guardrails.sh` no finding on changed files. Sizes: guard 312, retention 312, loader 498, llm_service 484.

## Red-on-revert (probe → gov2 suite → restored → 41 passed)
gateway `check_call` removed → 1 failed · hook import removed from `published` → 1 · self-hosted = provider
only → 1 · unknown class ⇒ business → 1 · executor scope off → 1 · loader not writing the column → 8 ·
tenant override ignored → 1 · approval keep (runs) off → 1 · approval keep (OCR) off → 1 · upload category
not from its runs → 1 · category retention not used → 3.

## Autonomous decisions
- Retention is per **category** of data classes (4 rows), not per raw class name (free strings; a new class
  would need a new admin row). The class → category table is the per-class data.
- Upload category = strictest of the runs that used it; never-used upload = `unclassified`.
- Unknown run prefixes and run-table metadata are kept (no guessing, AIMS audit).
- One job: the existing `job:workflow-ocr-expiry` schedule/workflow/activity names are kept (not yet on CI;
  rename = churn in triggers/workflows.py outside this slice) — its body is the unified sweep.
- Same admin endpoint/panel extended (no new route, no OpenAPI shape change).
- Publish audit on its own connection (`Store()`); run audit likewise.

## Impact to know before merge (D / B)
- **CI behaviour change:** on reseed / publish, every workflow that declares personal classes and has an LLM
  step stays `tested` with reason `llm_data_class` unless its tiers are self-hosted by the rule above; already
  published ones fail the LLM step at run with the same reason. AMS w1/w6/w7 + HR H4/H6 all declare personal
  classes. If CI tiers point at a company endpoint with a public-looking DNS name, set
  `LLM_SELF_HOSTED_HOSTS` in env.ci (api + worker) — TD-0306/0307 decide which.
- First daily run on CI deletes uploads/outputs older than the defaults (unclassified 365 d — no v3 data that old).

## New debt (orchestrator to ledger)
- **P2** Run-table metadata (`runs.outputs_json`, `run_steps`, `artifacts` rows) has no retention; rows of
  deleted objects still list a download that now 404s.
- **P2** Publish tier rule (`_tiers_of`) mirrors `llm_service._resolve_tier` with a cursor read — a future
  routing rule must be added in both (pinned by tests, not by code).
- **P3** Job/panel names still say "OCR" (`job:workflow-ocr-expiry`, `/admin/workflow-ocr-settings`,
  `WorkflowOcrSettingsPanel`) though they now cover all workflow files.
- **P3** Data-class table is reviewed code data, not admin-editable (platform policy; OQ below).
- **P3** `estimate_cost_usd` still prices any `openai_compat` call at 0 (an external marketplace too).

## Open questions (B)
- **OQ-GOV2-1** Should the class → category table become admin data (with audit) or stay reviewed code?
- **OQ-GOV2-2** Default retention for `personal` (90 d) and `unclassified` (365 d) — confirm or set.

## Versions
No new dependency (prometheus_client, psycopg, pydantic as pinned). Context7 not used — `unverified`.

