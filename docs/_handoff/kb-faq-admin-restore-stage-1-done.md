# kb-faq-admin-restore — Stage 1 done (T-1…T-8, T-10)

> Spec `docs/specs/kb-faq-admin-restore.html` · execution prompt `docs/_handoff/kb-faq-admin-restore.md` ·
> branch `fix/v3-kb-faq-admin-restore` · 2026-10-22 · Owner KhoiPD@fpt.com
> Per-agent handoffs (detail, real output, decisions):
> [golden](kb-faq-admin-restore-stage-1-golden.md) · [faq](kb-faq-admin-restore-stage-1-faq.md) ·
> [etl](kb-faq-admin-restore-stage-1-etl.md) · [navbff](kb-faq-admin-restore-stage-1-navbff.md) ·
> [sod](kb-faq-admin-restore-stage-1-sod.md) · [ingest](kb-faq-admin-restore-stage-1-ingest.md)

Scope: T-1, T-2, T-3, T-4, T-5, T-6, T-7, T-8, T-10 ✅. T-15 OCR part ✅ on CI (coordinator); T-15 overall 🔄.

## 1. Files changed per agent

| Agent | T-x | Files |
|---|---|---|
| golden | T-1, T-2 | new `services/runtime/ai/eval/kb_faq_golden_{data,source,build,metrics,run,score,report}.py` · `ai/eval/thresholds.yaml` (top-level `kb_faq_golden:` only) · new `services/tests/fixtures/kb_faq_golden/{manifest,heldout_aspects}.json` · new `services/tests/test_kb_faq_golden_{build,score}.py` |
| faq | T-3, T-8 | new `knowledge/faq_gate_text.py`, `faq_qualifier.fixture.json`, `faq_gen_context.py`, `faq_gen_prompts.py` · `knowledge/faq_gate.py`, `faq_derived.py`, `faq_gen.py`, `faq_publish.py` · `runtime/kb_settings_store.py` · `ai/gateway.py` · `activities/kb_derive.py` (`document_title`) · `ui-v2/src/lib/kbFaqLabels.ts`, `components/admin/KbSettingsPanel.tsx` · tests: new `test_kb_faq_gate_quality.py`, `test_kb_faq_gen_context.py`, `test_kb_faq_gate_wiring.py`; `test_kb_settings_admin.py`, `test_kb_faq_aspects.py` (pinned `REVISABLE_REASONS`) |
| etl | T-4 | `etl_v2/plan_knowledge.py`, `plan.py` (+1 line), `reconcile.py` · new `etl_v2/value_map_check.py`, `repair_ocr_status.py` · `contracts/naming-map.json` · new `test_etl_v2_ocr_status.py` |
| navbff | T-5, T-6 | `ui-v2/src/lib/nav.ts`, `nav.test.ts` · `bff/src/authRoutes.ts`, `bff/test/passwordLogin.test.ts` |
| sod | T-7 | new `migrations/kb_sod_self_edit.py` + registry `migrations/__init__.py` · `knowledge/approval_chain.py`, `faq_approval.py` · `api/routes_kb_approval.py` (docstring) · `ui-v2/src/lib/kbApprovalTypes.ts`, `components/kb/ApprovalStagesTab.tsx`, new `StageSodSelect.tsx`, new `ApprovalStagesTab.test.tsx` · `test_kb_approval_chain_category.py`, `test_kb_faq_lifecycle_doors.py` · `contracts/openapi/agentos-core.yaml` + `contracts/generated/{python/openapi_models.py,ts/openapi.ts}` |
| ingest | T-10 | `knowledge/doc_quality.py`, `metrics_extra.py` · `activities/kb_derive.py` (import only) · `ui-v2/src/lib/kbLabels.ts`, `kbLabels.test.ts` · new `test_kb_doc_quality_stub.py` |
| docs (this) | §1.10 sync | `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html`, `docs/techdebt/TECHDEBT.md` (TD-1300…1320), `docs/project/tracker.md`, spec, this file |

`activities/kb_derive.py` was touched by two agents in sequence (ingest import, then faq integration pass) — no conflict.
Stage the OpenAPI yaml together with `contracts/generated/` (contracts-check compares to the index).

## 2. Contracts / shapes

**`knowledge/faq_gate_text`** (shared by the gate and the golden scorer — one detector):
```python
is_heading_only(answer: str, *, context_lines: Sequence[str] = (), min_words: int | None = None) -> bool
missing_qualifiers(question: str, context: str, *, scopes: Sequence[ScopeRow] = ()) -> list[str]
qualifiers_of(text: str, *, scopes: Sequence[ScopeRow] = ()) -> dict[str, dict[str, str]]
```
Context from `faq_gen_context.build_context` / `heading_lines` / `qualifier_context(ctx, text, spans, *, scopes=())`
(keeps only qualifier categories the document contrasts — D-9). Gate entry: `faq_gate.verify_proposal(conn, tenant_id,
sections, proposal, doc_scope_ids=())`, called twice in `faq_publish._gate_one_faq`. New reasons
`answer_heading_only`, `question_missing_qualifier` (in `REASONS` and `REVISABLE_REASONS`) → `kb_gate_log.reason_code`
→ FE `gateReasonLabel` (`lib/kbFaqLabels.ts`).
R-4: `faq_derived.hold_batch_duplicates(conn, tenant_id, doc, report, *, actor, version="")` after the FAQ loop of
`publish_derived`; held row = `candidate`, `approval_stage_id=NULL`, `needs_dup_review=TRUE`, journal `superseded` /
`duplicate`. Pairs whose questions name different qualifiers are not held.

**Settings** (`kb_settings_store`, group `ingest` = panel "Nạp tài liệu và FAQ", audited `admin.kb_setting.set`,
`env_key=""`):

| key | kind | default | validation |
|---|---|---|---|
| `kb.faq.prompt_variant` | enum | `A` | `A`, `B` |
| `kb.faq.reasoning_effort` | enum | `none` | `none`, `low`, `medium` |
| `kb.faq.max_tokens` | int | 4096 | 256–16384 |
| `kb.faq.context` | bool | `true` | — |
| `kb.faq.answer_min_words` | int | 2 | 1–20 |

**Gateway override (OQ-4):** `call_tool(..., extra_body: dict | None = None, max_tokens: int | None = None)`;
`with_extra_body(llm, extra)` = per-call subclass merging `extra` over `tier_cfg["extra_body"]` (tier/env never
mutated; reserved keys → `ValueError`). Only `kb_derive` (`faq_gen._llm_section`) passes them.
Metric `agentos_kb_derive_max_tokens_hit_total{feature}` via `metrics_extra.record_derive_max_tokens_hit(usage, *,
max_tokens, feature)` — counts `usage.output_tokens ≥ kb.faq.max_tokens`.

**`sod_mode`:** CHECK `sod_mode IN ('off','no_prev_actor','no_self_edit')` (owner `migrations/kb_sod_self_edit.py`,
`SOD_MODES`); default `off`. `POST /kb/approval/stages`, `PATCH /kb/approval/stages/{id}` accept it (unknown → 422);
`GET /kb/approval/stages` returns `sod_modes`. At a `no_self_edit` step, approve by `kb_faq.edited_by` → 403
`FORBIDDEN_SELF_APPROVAL`. Every change is audited by the existing `kb.approval_stage.write` → `audit_events`.

**Ingest:** `kb_document.status='incomplete'`, `error_code='incomplete_empty_text'` for a JS-stub page;
`quality_flags.stub_lines`, `quality_flags.empty_text` (additive).

**ETL:** `kb_document.status` carried 1:1 (no value map); `value_map_check.check_value_maps(PLAN)` at plan build
(`ValueMapError`); `reconcile.status_distribution` (raw v2 vs v3 per value) → mismatch fails the pass.

**Golden → T-12 contract:** `<run>/scores.json`: `verdict` ∈ {PASS, FAIL}; `gates[]` `{metric, limit, observed,
status}`; `overall` headline (`v2_coverage, heading_only_rate, self_contained_rate, intra_doc_duplicate_rate,
grounded_rate, max_tokens_hits, negative_rejected, section_coverage, faq_per_section, heldout_aspect_coverage,
v2_gemma_coverage`); limits in `thresholds.yaml: kb_faq_golden.gates` (`intra_doc_duplicate_rate_max: 0.05`, AD-9);
τ only from the run's `variant.json` (`kb.faq.near_dup_tau`), missing ⇒ NOT_CHECKABLE.

## 3. Repair CLI + runbook (OQ-2)

`python -m services.runtime.etl_v2.repair_ocr_status --dry-run | --apply` — selects v3 `processing`+`ocr` docs that are
in `etl_id_map` AND whose v2 source row is `ocr_review`; apply = guarded `UPDATE … AND status='processing'` + one
`kb_gate_log` row per doc (`decision='restored'`, `reason_code='etl_ocr_status_repair'`); idempotent.

Runbook: **runs from a VPN workstation with `AGENTOS_DB_URL` (v3) + `AGENTOS_ETL_SOURCE_DB_URL` (v2 read-only); no CI
image dependency** (`etl_v2` cannot be imported in the api/worker images, TD-1300). **dry-run → go → apply → dry-run = 0.**

Applied on CI 2026-10-22 by the coordinator: docs 236, 280–289, 291, 292, 294 (`long_chau`) `processing→ocr_review`,
14 `kb_gate_log` `restored`, re-run dry-run 0. UI already has the "Chờ duyệt OCR" filter and `/ocr-review` actions.

## 4. Tests (orchestrator rerun, PG `127.0.0.1:5434/agentos_test`, `-n 0`, chunked)

| Gate | Result |
|---|---|
| golden / gate suites | 81 passed |
| etl / doc-quality suites | 51 passed |
| approval suites | 71 passed + 1 pre-existing red (TD-1313) |
| `test_kb_faq*.py` | 441 passed |
| `test_kb_settings*.py` | 56 passed |
| `test_etl_v2*.py` | 113 passed |
| `test_kb_release_check*.py` | 60 passed |
| ui-v2 vitest | 1058 passed · `npm run check:fe` exit 0 |
| bff `npm run check` | exit 0 |
| `make contracts-check` (yaml + generated staged together) | OK |
| migrate twice (scratch DB on 5434) | exit 0 both, 2nd run no ALTER |

Pre-existing reds on clean `origin/ci` (separate worktree, removed): `test_kb_doc_link.py::TestRoutes::test_requires_kb_admin`,
`test_kb_approval_chain_category.py::test_the_stage_admin_surface_is_gated_by_kb_admin` → TD-1313. (The faq agent
also saw 7 `test_kb_chat_intent_routes.py` reds identical on `origin/ci`.) Branch adds no net-new failure.
secret-scan on every touched file: CLEAN.

## 5. v2-Sonnet baseline on the 20-document golden (from golden handoff §3)

Same scorer functions, embedding `intfloat/multilingual-e5-base`:

| Set | Docs | FAQ | Sections | FAQ/section | Section coverage | Heading-only | Self-contained | Held-out aspect cov. |
|---|---|---|---|---|---|---|---|---|
| v2-Sonnet | 13 | 219 | 103 | 2.1262 | 0.8058 | 0.0091 | 0.9361 (before OQ-8 fix) | 0.92 |
| v2-Gemma | 5 | 50 | 29 | 1.7241 | 0.5517 | 0.0 | 0.96 | 48/51 |
| v3-Gemma (doc 308) | 1 | 8 | 8 | 1.0 | 0.625 | 0.25 | 0.50 | — |

Gemma-era v2 FAQ vs Sonnet reference on the 4 Gemma pair docs: 41/60 = 0.683 (the `v2_coverage ≥ 0.90` gate would have
caught the model switch). After the OQ-8 fix the gate detectors flag **0/219** v2-Sonnet FAQ (was 16/219).
Smoke (doc 13, kind ingress, pre-stage-1 image): 7 FAQ, `v2_coverage` 0.2857 — expected, real measurement is T-11.

## 6. Decisions recorded in the spec (§Design-10)

AD-faq-1…8, AD-etl-1/2, AD-sod-1…5 (audit path was already canonical — the spec's "logger.info only" was wrong),
AD-ingest-1, AD-G1 (2nd level PDF = doc 8), AD-G7 (separate `kb_faq_golden` section), AD-9 (gate name
`intra_doc_duplicate_rate_max`, τ stays in KB settings; R-26 still holds for the cross-document suspicion flag).
§Design-1: D-5 decided (B, OQ-1 b), D-6 done, new D-9 (OQ-8 detector trade-off, needs B sign-off).

## 7. Security

CI PG passwords were printed into the session output of two sub-agents (golden, etl) while reading the layout of the
CI credentials file; not written to a file, not committed. Reported to the coordinator for B to decide rotation; the
common brief now forbids reading that file in any way.

## 8. Open items for Stage 2–4

- **Stage 2:** T-12 `kb_release_check_faq.py` reads the §2 golden contract (gate name `intra_doc_duplicate_rate_max`);
  T-9 regen CLI (only untouched machine FAQ, candidate into the chain, OQ-6).
- **Stage 3:** deploy the stage-1 images to kind first (smoke ran on the old image: new settings/metric absent);
  T-11 matrix V0–V5 on H100 through the ingress with `--worker-metrics-url`; record §Design-6; decide on TD-1303
  (revise vs `question_missing_qualifier`) with numbers; T-13 UAT pack + `kb-uat` lane (menu position 3, HR edits
  then sends on with `sod_mode=off`, OCR doc `ocr_review → ready`).
- **Stage 4:** T-14 regen on kind; T-15 rest (mirror chosen variant to CI, golden chat via CI ingress,
  `scripts/kb-uat-ready.sh`); T-16 E2E + senior review + scan; B sign-off for D-7/D-9.
- B: rotation of the CI PG passwords (§7); splitter fix TD-1316 (rebind blast radius) is a separate spec.
- `docs/project/tracker.html` is generated from `tracker.md` (`python3 docs/project/_tools/gen-tracker-html.py`) —
  regenerate at commit (outside this docs agent's file list).
