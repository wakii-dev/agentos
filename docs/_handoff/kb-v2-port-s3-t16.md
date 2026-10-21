# kb-v2-port S3 · T-16: KB settings admin UI + tenant `parent_slug` (done, with reader wiring left)

> Spec `docs/specs/kb-v2-port.html` T-16 (R-23, R-19) · 2026-10-21 · not committed, not deployed.
> Harness components: Governance (typed config registry, audited admin writes) and Security (parent-graph check on the cross-tenant read edge).

## Files
| File | Change |
|---|---|
| `services/runtime/admin_settings.py` | **new** (113 LOC). `SettingDef`, the typed sibling of `FlagDef` (int, float, bool, enum or str, with range, choices or pattern; can be `read_only`). Also `SettingValueError`, `coerce_setting` (strict: `true`≠1, `"5"`≠5, `2.5`≠int, NaN refused), `parse_setting` and `serialize_setting`. It is split out because `admin_flags.py` would exceed its 500-line budget. |
| `services/runtime/admin_flags.py` | Re-exports the above (registry family keeps one import surface). Now 446 LOC. |
| `services/runtime/kb_settings_store.py` | **new** (226 LOC). Holds the `KB_SETTINGS` registry, the store and the runtime resolver `effective(key, store=None)`. Rows live in `tenant_config` under `PLATFORM_TENANT` (`__platform__`), the same canonical path as `sso_provider_store` and `governance_policy_store`, with cache invalidation on write. Also: `list_settings`, `describe`, `set_setting` (validate → cross-field check → upsert → returns before/after), and `bind_store(store)` for non-API processes. |
| `services/api/routes_admin_kb_settings.py` | **new** (98 LOC). `GET` and `PUT` routes, mounted through `routes_admin_flags.router`. |
| `services/api/routes_admin_flags.py` | `include_router` of the KB settings router (+5 lines). |
| `services/api/config_tunables.py` | +`env_source(name) -> "env" \| "default"`: one generic "which layer seeded it" probe, so the env read stays in a config module. 437 LOC. |
| `services/runtime/tenant_registry.py` | `parent_slug` is now in the public shape and in the in-memory seed (fptshop and long_chau point to frt, same as the migration). `update_tenant(parent_slug=…)` treats `""` as clear. New `check_parent_graph(parents, slug, parent)` refuses a parent that is unknown, is the tenant itself, closes a cycle of any length, or makes a chain deeper than `tenant_scope.MAX_DEPTH`. On the PG backend the check and the UPDATE run in **one transaction under `pg_advisory_xact_lock`**, so two racing saves (a→b and b→a) cannot both pass. |
| `services/api/routes_tenants.py` | `UpdateTenantBody.parent_slug`. A violation returns 422 `VALIDATION_ERROR`. The audit event `admin.tenant.updated` now carries `parent_slug: {before, after}`. |
| `services/ui-v2/src/lib/adminKbSettingsApi.ts` | **new** typed client + `settingInputError` (same rules as the server). **It is not named `kbSettingsApi.ts`**, because `lib/kb*.ts` belongs to T-17. |
| `services/ui-v2/src/components/admin/KbSettingsPanel.tsx` (101) + `KbSettingRow.tsx` (115) | **new** "Kho văn bản" panel. |
| `services/ui-v2/src/pages/admin/AdminSettings.tsx` | Mounts the panel after SSO; description updated. |
| `services/ui-v2/src/components/admin/TenantsPanel.tsx` | New "Chuỗi cha" column + select (excludes self; "Không có" clears it). 247 LOC. |
| `services/ui-v2/src/lib/adminApi.ts` | `TenantMeta.parent_slug: string \| null`, `UpdateTenantBody.parent_slug?: string`. |
| Tests | **new** `services/tests/test_kb_settings_admin.py`, `services/tests/test_tenant_parent_slug.py`, `ui-v2/src/components/admin/AdminKbSettings.test.tsx`. Two cases added to `AdminRegistries.test.tsx` (TenantsPanel). `parent_slug` added to the shape asserts in `test_routes_tenants.py` and `test_tenant_registry.py`, and to the fixtures in `AdminFlags`, `AdminRegistries` and `AdminUsers.test.tsx` (a deliberate shape change, not a loosened check). |

Files outside the T-16 list that I touched: `routes_tenants.py`, `tenant_registry.py`, `adminApi.ts` and `config_tunables.py`. The `parent_slug` write path and the source probe cannot exist without them, and no other S3 agent owns them (spec §Design 8).

## Registry: what is editable, and why
Editable rows are stored at platform scope, because every reader is a worker-process or platform bound with no tenant available.

| Key | Env seed | Type / bounds |
|---|---|---|
| `kb.ingest.max_concurrency` | `AGENTOS_KB_INGEST_MAX_CONCURRENCY` | int 1–32 |
| `kb.faq.max_per_section` | `AGENTOS_KB_FAQ_MAX_PER_SECTION` | int 1–50 |
| `kb.faq.near_dup_tau` | `AGENTOS_KB_FAQ_NEAR_DUP_TAU` | float (0, 1] |
| `kb.ocr.enabled` | `AGENTOS_KB_OCR_ENABLED` | bool |
| `kb.ocr.dpi` | `AGENTOS_KB_OCR_DPI` | int 36–400 (= `KB_OCR_DPI_MIN/MAX`) |
| `kb.ocr.max_pages` | `AGENTOS_KB_OCR_MAX_PAGES` | int 1–500 |
| `kb.ocr.jpeg_quality` | `AGENTOS_KB_OCR_JPEG_QUALITY` | int 1–100 |
| `kb.rerank.backend` | `AGENTOS_RERANK_BACKEND` | enum `off`, `vllm`. `mock` stays env-only (bench proxy). Saving a value other than `off` is refused while the deploy has no `AGENTOS_RERANK_BASE_URL`. |
| `kb.rerank.model` | `AGENTOS_RERANK_MODEL` | str ≤200, `[A-Za-z0-9._:/@-]*` |
| `kb.rerank.top_k` | `AGENTOS_RERANK_TOP_K` | int 1–200 |
| `kb.rerank.timeout_s` | `AGENTOS_RERANK_TIMEOUT_S` | float (0, 30] |
| `kb.rerank.max_doc_chars` | `AGENTOS_RERANK_MAX_DOC_CHARS` | int 100–8000 |
| `kb.answer.condition_audit` | `AGENTOS_KB_CONDITION_AUDIT` | bool |

**Read-only (shown, but a write returns 422):**
- `kb.rerank.base_url` and `kb.embedding.backend`. Both are deploy-time endpoints or backends, which also means there is no SSRF surface in the admin UI.

**Not registered at all:**
- `AGENTOS_RERANK_API_KEY` and `AGENTOS_KB_CHECK_PASSWORD` (secrets).
- `AGENTOS_KB_CLAIM_PRUNE` (waiting on L3 sign-off).
- v2 had no admin UI for any of these knobs (all env, checked at `a51e47ba`). This list follows R-23 and the T-3 handoff.

**How a value resolves:**
- Order: DB override → env seed (the existing `config_*` accessor, so there is still one parse) → code default.
- A corrupt stored row is **never served**. Readers log an error and use the seed. The admin GET shows `source:"invalid"` with `stored_raw` and `error`, and one save fixes it.

## API (for T-15: describe in OpenAPI; I did not touch `contracts/`)
- `GET /admin/kb-settings` → `{"settings": KbSetting[]}`. Permission `admin_flags.manage`.
  - `KbSetting` = `{key, env_key, group (ingest|ocr|rerank|answer|retrieval), kind (int|float|bool|enum|str), value, source (db|env|default|invalid), seed_value, seed_source (env|default), read_only, minimum|null, maximum|null, min_exclusive, choices[], max_len|null, unit, stored_raw|null, error|null}`
  - `value` / `seed_value` are number, boolean or string, depending on `kind`.
- `PUT /admin/kb-settings/{key}` with body `{"value": number|boolean|string}` (strict types, `extra=forbid`) → 200 `KbSetting`.
  - 400 `UNKNOWN_FLAG` for an unregistered key.
  - 422 `VALIDATION_ERROR` for a read-only key, wrong type, out of range, a bad choice or pattern, or rerank turned on without an endpoint.
  - 401/403 when the permission is missing.
  - Audit event `admin.kb_setting.set` with `{key, before, before_source, after}`.
- `PUT /admin/tenants/{slug}` now accepts `parent_slug` (string; `""` clears it). Responses from `GET /tenants`, `GET /admin/tenants`, POST and PUT now include `parent_slug: string|null`.
  - 422 `VALIDATION_ERROR` for an unknown parent, the tenant itself, a cycle, or depth > 8.
  - The audit payload adds `parent_slug: {before, after}`.

## Reader wiring still needed (not in my files)
Without these changes, an admin save is stored and shown but the runtime keeps reading env. **So R-23 "change DPI ⇒ next ingest uses it" is ❌ until these land.**

1. **Worker bind:** `services/runtime/worker_activities.py`, right after `_store_singleton = store or store_with_retry(...)`, add `from .kb_settings_store import bind_store; bind_store(_store_singleton)`. The API process needs no bind, because `effective()` finds the `services.api.app` store when that module is loaded.
2. **Call sites:** swap each to `from services.runtime.kb_settings_store import effective` → `effective("<key>")`.
   - `activity_slots.py:35-38` `get_kb_ingest_max_concurrency()` → `kb.ingest.max_concurrency`. The semaphore already rebuilds when the limit changes.
   - `knowledge/pdf_ocr.py:394-402` `kb_ocr_max_pages` / `kb_ocr_dpi` / `kb_ocr_jpeg_quality` → `kb.ocr.max_pages` / `.dpi` / `.jpeg_quality` (T-7 files).
   - `knowledge/source_parse.py:379` `kb_ocr_enabled()` → `kb.ocr.enabled` (T-7).
   - `knowledge/faq_gen.py:316` → `kb.faq.max_per_section`.
   - `knowledge/faq_derived.py:220` → `kb.faq.near_dup_tau` (T-12).
   - `ai/kb_condition_audit.py:211` → `kb.answer.condition_audit` (T-11).
   - `knowledge/rerank.py:225-236, 369-374` backend / model / top_k / max_doc_chars → `kb.rerank.*`. Keep `get_rerank_base_url()` on env. The provider cache is keyed `(backend, base_url, model)`, so a change rebuilds it (T-8).
   - `knowledge/rerank_adapters.py:250-262` `get_rerank_timeout_s()` → `kb.rerank.timeout_s`. The timeout is captured when the cached provider is built, so either add it to the cache key in `rerank.py` or read it per call. Leave `get_rerank_api_key` on env.
3. Once wired, add one red-when-reverted test per reader: set a DB override, then assert the reader returns it.

## Verification (PG `agentos-test-pg` :5434, `-n 0`)
- New and touched backend tests: `test_kb_settings_admin` + `test_tenant_parent_slug` + `test_routes_tenants` + `test_tenant_registry` + `test_sso_providers` + `test_kb_v2_port_config_metrics` + T-15's `test_kb_openapi_route_coverage`: **146 passed**.
- **Red-when-reverted:** with the body of `check_parent_graph` disabled, `test_tenant_parent_slug` goes **8 failed / 3 passed**. The file was then restored byte-identical (`diff -q`). The tenant tests ran on the **PG backend** (conftest sets `AGENTOS_DB_URL`), so the advisory-lock path was exercised.
- Broader regression (66 files: admin, rbac, permission, route, tenant, config, sot, guardrail): **1186 passed, 4 failed**. None of the 4 come from my change:
  - `test_config_owner_split_4p` headroom: pre-existing, see the T-3 handoff.
  - `test_config_sot_p5_clean` and `test_sot_guard` raw `os.environ`: in `ai/eval/kb_golden_run.py:431` (T-18, in progress).
  - `test_time_utils_sot`: `ai/eval/kb_release_check.py:454,477` (T-18).
- ui-v2: `npm run check:fe` rc 0 (eslint, tokens 0 violations, tsc, e2e tsc). `npm run test`: **102 files / 972 tests passed**. Admin suite: 67, of which 7 are new KB panel tests and 2 are new parent tests.
- ruff: clean on every touched Python file.
- `scripts/lint-guardrails.sh`: 0 findings in my files. Its 3 BLOCKs are T-20 legacy-name hits in `ai/eval/kb_golden_synth_split.py`, `test_kb_golden_run_password.py` and `test_kb_retrieval_bench.py` (T-18/T-10).
- Not done: kind deploy and E2E (S4), and a browser check of the panel (no deploy in S0–S3).

## User-guide paragraphs for T-17 to merge (do not edit `docs/guide/*` here)
**VN, `docs/guide/user-guide.html` → Quản trị › Cấu hình nền tảng:**
> **Kho văn bản.** Mục này gom các tham số vận hành của kho văn bản cho toàn nền tảng: số tài liệu nạp cùng lúc, số FAQ tối đa mỗi mục, ngưỡng FAQ gần trùng, đọc PDF scan bằng OCR (bật/tắt, độ phân giải, số trang tối đa, chất lượng ảnh), bộ xếp hạng lại kết quả tìm kiếm (bật/tắt, model, số kết quả, thời gian chờ, độ dài đoạn) và kiểm điều kiện bị bỏ sót trong câu trả lời. Sửa giá trị rồi bấm **Lưu**. Thay đổi có hiệu lực ở lần nạp hoặc lượt hỏi kế tiếp, không cần triển khai lại, và được ghi kiểm toán. Cột **Nguồn** cho biết giá trị đang lấy từ đâu: *Đã lưu trên Portal*, *Theo môi trường* hoặc *Mặc định*. Giá trị ngoài khoảng cho phép sẽ bị từ chối. Endpoint xếp hạng lại và bộ tạo vector chỉ hiển thị, vì chúng chỉ đổi khi triển khai. Khoá bí mật không hiện ở đây. Bộ xếp hạng lại chỉ bật được khi endpoint đã được cấu hình.

**VN, Quản trị › Chuỗi:**
> **Chuỗi cha.** Bấm **Sửa** trên một chuỗi rồi chọn **Chuỗi cha**. Chuỗi con sẽ đọc được các tài liệu kho văn bản đã xuất bản của chuỗi cha (ví dụ FPT Shop và Long Châu đọc tài liệu của FRT), còn chuỗi cha không thấy tài liệu của chuỗi con. Chọn **Không có** để bỏ chuỗi cha. Hệ thống từ chối nếu chuỗi cha không tồn tại, là chính chuỗi đó, tạo thành vòng (A là cha của B và B là cha của A) hoặc quá 8 cấp. Mỗi lần đổi đều được ghi kiểm toán, kèm chuỗi cha trước và sau khi đổi.

**EN, `docs/guide/agentops-user-guide.html` → Administration › Platform settings:**
> **Knowledge base.** This section collects the platform-wide operating parameters of the knowledge base: documents ingested at once, maximum FAQs per section, near-duplicate FAQ threshold, OCR for scanned PDFs (on/off, resolution, maximum pages, image quality), search re-ranking (on/off, model, candidates, timeout, passage length) and the missing-condition check on answers. Edit a value and click **Save**. A change applies to the next ingest or question without a redeploy, and it is audited. The **Source** column shows where the value comes from: *Saved in the Portal*, *Environment* or *Default*. A value outside the allowed range is refused. The re-ranking endpoint and the embedding backend are shown read-only, because they change only with a deploy. Secret keys are never shown. Re-ranking can be turned on only when its endpoint is configured.

**EN, Administration › Chains:**
> **Parent chain.** Click **Edit** on a chain and pick a **Parent chain**. The child chain can then read the parent's published knowledge-base documents (for example FPT Shop and Long Châu read FRT's), while the parent never sees the child's documents. Choose **None** to remove the parent. The system refuses a parent that does not exist, the chain itself, a loop (A parent of B and B parent of A) or a chain deeper than 8 levels. Every change is audited with the parent before and after.

## IA placement
- KB settings panel: `/admin/settings`, the third panel after the tenant flags and SSO panels. Capability `admin_flags.manage`. No new nav item.
- Parent column: the existing `/admin/tenants` screen. Capability `tenants.admin`.

## Debt / notes for the orchestrator's ledger
1. **P1, needed for R-23 acceptance:** the reader wiring and worker `bind_store` listed above (owners T-7, T-8, T-11, T-12; `activity_slots` and `worker_activities` have no S3 owner).
2. **P2:** the rerank timeout is captured when the cached provider is built. Once it reads the DB, put it in the cache key or read it per call.
3. **P3:** an unknown KB settings key reuses the `UNKNOWN_FLAG` code (400). A dedicated `UNKNOWN_SETTING` code would need an `error_registry.py` row.
4. **P3:** there is no "reset to env seed" action, because `tenant_config_store` has no delete. To revert, save the seed value again.
5. **AD-S0-1 carry-over (not done):** aligning `permissions._AUTHORING_GROUP` with the `kb.admin` / `kb.faq.edit` seed rows is not a T-16 file. It still needs an owner.
6. Spec §Tasks T-16 row and the tracker are not updated: both are single-writer (the orchestrator).
