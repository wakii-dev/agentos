# kb-faq-admin-restore — Stage 3 · agent `sonnet` (ADR-0084: Sonnet route for FAQ generation)

> B, 2026-10-22: "Thử đi, nếu do model có thể set luôn faq thì sonnet cũng ko sao, tốn tý lúc gen faq thôi".
> This is a scoped exception to ADR-0057 / rules §4.1, for `kb_derive` only.
>
> Harness components:
> - **Governance**: the per-tenant switch, which is audited.
> - **Security**: redaction before the call, which fails closed.
> - **Observability**: `ai_invocations.provider`, model, tokens and cost.
> - **Orchestration**: routing purely by config.

## 1. Files

| File | Change | LOC |
|---|---|---|
| `services/api/config_llm.py` | `_LLM_EXPLICIT_TIERS={"faq"}`, `LLMTierNotConfiguredError(ValueError)`, `_explicit_tier_config()`; `get_llm_tier_config("faq")` uses it | 379 |
| `services/runtime/ai/llm_feature_tier.py` | `FEATURE_OPT_IN_TIER={"kb_derive": ("faq", "kb.faq.faq_tier_tenants")}`, `opt_in_tier(feature, tenant)` | 63 |
| `services/runtime/ai/llm_service.py` | `"faq"` added to `_VALID_TIERS`; `_feature_tier_for` checks the opt-in first (outside the fail-safe `try`); both `_audit` calls stamp `metadata["provider"]` | 500 (net 0, budget 500) |
| `services/runtime/kb_settings_store.py` | new setting `kb.faq.faq_tier_tenants` (str, group `ingest`, `env_key=""`, default `""`, pattern = comma-separated ids, max 500); `tenant_list()`; cross-field refusal while the `faq` tier is not configured | 284 |
| `infra/helm/agentos-worker/values-local.yaml` | `LLM_PROVIDER_FAQ: "anthropic"`, `LLM_MODEL_FAQ: "claude-sonnet-4-6"` | +7 |
| `infra/helm/agentos-api/values-local.yaml` | same two keys; the api needs them only so the admin save can check the tier (the api never derives, and no key goes to the api) | +8 |
| `docs/roadmap/decisions/0084-kb-derive-sonnet-exception.md` | **new** ADR | — |
| `.kiro/steering/rules.md` | §4.1: a one-line pointer to ADR-0084 | +1 |
| `services/tests/test_kb_derive_faq_tier.py` | **new**, 12 tests | 240 |

Not touched: the golden eval files, `faq_derived`, `faq_publish`, `faq_gen`, `config_tunables`, the routes and the FE.

## 2. Contract / shape

### Routing

The `kb_derive` call path is `LLMService.complete(model_tier='auto')` → `_resolve_tier` → `_feature_tier_for(feature, default, tenant)`:

1. `opt_in_tier(feature, tenant)`:
   - looks up `FEATURE_OPT_IN_TIER[feature]`, which gives `("faq", key)`;
   - checks `tenant ∈ tenant_list(kb_settings_store.effective(key))`;
   - returns `"faq"` when both hold.
2. Otherwise the existing `llm.feature_tier.<f>` override applies, then the code default (`light`).

- A real tenant only: `None` and `__default__` never opt in.
- Other features never consult the opt-in.

### `faq` tier

- `get_llm_tier_config("faq")` reads `LLM_PROVIDER_FAQ` ∈ {`anthropic`, `openai_compat`} and `LLM_MODEL_FAQ`. Both are required.
- `LLM_BASE_URL_FAQ` is required for openai_compat.
- `LLM_EXTRA_BODY_FAQ` combined with `anthropic` is refused.
- Anything missing raises `LLMTierNotConfiguredError` (a `ValueError`).
- In `faq_gen.propose_for_sections` the error lands in `errors` for each section and is logged with a warning. **No fallback.**
- `LLMService` raises it before any model call or breaker accounting.

### Admin

- `PUT /admin/kb-settings/kb.faq.faq_tier_tenants {"value": "t1,t2"}`. The existing route, auth (`admin_flags.manage`) and audit (`admin.kb_setting.set`, before/after) apply.
- 422 when the value is invalid, or when it is non-empty while the `faq` tier is unconfigured in the API process env.
- An empty value is always accepted, so rollback is never blocked.

### Call

`faq_gen._llm_section` → `gateway.call_tool`:
- `Redactor.redact(payload, capture_spec_policy, tenant_id)` runs for every provider; no exception is swallowed.
- Then the anthropic Messages call: forced `tool_choice` type `tool`, `max_tokens = kb.faq.max_tokens`.
- `with_extra_body` overrides `_invoke_openai_compat` only, so `reasoning_effort` never reaches Anthropic (tested).

### Audit

The `ai_invocations` row carries:
- `provider='anthropic'`, `model='claude-sonnet-4-6'`, the tokens, and `cost_usd` (`llm_cost` Sonnet: $3 / $15 per 1M);
- `redaction_applied`, `redaction_policy_key`.

`provider` was NULL for every call before this change; it is now filled for all providers.

## 3. Tests (real output, PG 5434, `-n 0`)

```
pytest services/tests/test_kb_derive_faq_tier.py                         → 12 passed in 7.37s
  same file with the opt-in + provider stamp reverted in llm_service.py → 4 failed, 8 passed
chunk A (ai_audit, ai_gateway, config_owner_split_4p, gateway_stream_unredact, kb_faq_gen_context,
         llm_concurrency, llm_cost, llm_decision, llm_extra_body)         → 279 passed, 2 failed*
chunk B (llm_generate_op, llm_openai_compat_tool_choice/_tool_stream, llm_service, llm_service_deadline,
         llm_service_stream, llm_sim, llm_stream_cost, llm_structured_fallback) → 127 passed
chunk C (llm_thinking_markers*, pure_llm_personas, scoring_llm_dispatch, sot_closeout_a1,
         sot_closeout_a1_tenant_config, kb_settings_admin, kb_settings_readers) → 453 passed, 2 failed**
test_kb_faq*.py (2 chunks)                                                → 239 passed · 222 passed
```

\* `test_config_owner_split_4p.py`:
- `::test_every_carved_name_is_re_exported_by_the_owner` (mcp getters in `config_integrations`) and `::test_the_owner_keeps_headroom_for_package_4a` (`config_infra.py` is 442 lines).
- **Pre-existing:** the same 2 fail on clean `origin/ci` d7620b4 (separate worktree, removed afterwards). Not caused by this branch. Proposed TD below.

\** `test_kb_settings_admin.py::TestRegistry::test_editable_and_read_only_sets` and `::TestAdminApi::test_list_shape_and_sources`:
- These tests pin the exact registry key set, so the new key makes them red **by design**. The file is outside my list, so I did not edit it.
- **Orchestrator one-line patch:** add `"kb.faq.faq_tier_tenants",` to the `_EDITABLE` set (after `"kb.faq.answer_min_words",`). Both tests then pass; the rest of that file is green.

Other gates:
- `ruff` on the 5 Python files: all checks passed.
- `lint-guardrails.sh` (whole repo): PASS. The size budgets are met (`llm_service.py` stays at exactly 500), and there are no new env reads outside config modules.
- `secret-scan.sh` on all 9 changed files: **CLEAN** (BLOCK=0, WARN=0, INFO=5, all `rules.md` examples that were already there).

## 4. Versions / Context7

- Model id `claude-sonnet-4-6`:
  - The repo already knows it (`config_llm._LLM_ANTHROPIC_MODEL["standard"]`, and `llm_cost` prices "sonnet" at $3/$15).
  - Verified with the claude-api skill (model table cached 2026-10-06): `claude-sonnet-4-6`, $3 / $15 per 1M, still listed.
- **Do NOT switch to `claude-sonnet-5-5`:**
  - Per the same reference, Sonnet 5.5 (and Opus 5.5, Fable 5.1) return a 400 for forced `tool_choice` `tool`/`any`, which `LLMService.complete_with_tool` always sends.
  - That model would need a gateway change (`auto` plus `strict`), which is out of scope here.
- Sonnet 4.6 accepts forced tool choice and temperature. `LLMService` sends no `thinking` parameter, so thinking is off on 4.6.
- Anthropic SDK: unchanged. This stage adds no code that calls a new SDK API.

## 5. Autonomous Decisions

- **AD-S1 — dedicated tier `faq`, with no code defaults.**
  - The tier is selected by config only (`LLM_{PROVIDER,MODEL,BASE_URL,API_KEY}_FAQ`), and there is no model id in code.
  - Unlike the other tiers it does not fall back to the Anthropic or localhost defaults: a half-set config raises. That keeps the "no silent provider" property.
- **AD-S2 — per-tenant switch = a tenant LIST inside a platform KB setting.**
  - The admin KB settings registry is platform-scoped by design, and per-tenant UI or routes are outside my files.
  - One setting, `kb.faq.faq_tier_tenants`, gives a per-tenant on/off in the existing panel, with the DB as the source of truth and with audit. No new store, route or FE component is needed.
  - The existing `tenant_config llm.feature_tier.kb_derive` was rejected (ADR A2): it has no UI or audit, and its reader swallows errors.
- **AD-S3 — the opt-in read is fail-loud.**
  - `opt_in_tier` sits outside the `try/except → default` in `_feature_tier_for`.
  - An unreadable setting therefore fails the derive section instead of silently running H100 for a tenant that chose Sonnet, or the reverse.
- **AD-S4 — the admin save is checked against the API process env.**
  - That is why the api overlay carries the same two keys. The api never calls the tier and holds no key.
  - An empty value is always accepted, so rollback can never be blocked.
- **AD-S5 — the provider stamp in `LLMService._audit` metadata** fills `ai_invocations.provider`, which was NULL for every call. It is a generic one-line fix at the single model door, needed to audit this route, and it keeps `llm_service.py` at 500 lines.
- **AD-S6 — `LLM_EXTRA_BODY_FAQ` with `anthropic` is a misconfiguration (raise).** The per-call `kb.faq.reasoning_effort` stays openai_compat-only through the existing gateway hook, and it is not an error when the tier is anthropic.

## 6. Deploy (orchestrator; kind only — not done by me)

1. **Secret**:
   - The worker needs `ANTHROPIC_API_KEY` in the gitignored `infra/helm/agentos-worker/secret.yaml` (`secrets.ANTHROPIC_API_KEY`, see `secret.yaml.example`). The api needs none.
   - I did not read that file, so I have not checked whether a real key is already there.
2. **Values**: `./scripts/deploy-fast.sh --helm worker api`. The overlay change needs `--helm`, and the code change needs a rebuild anyway. The keys this adds:
   ```
   LLM_PROVIDER_FAQ=anthropic
   LLM_MODEL_FAQ=claude-sonnet-4-6
   ```
   Verify in the pod:
   ```
   kubectl --context kind-agentos -n agentos exec deploy/agentos-worker -- sh -c 'echo $LLM_PROVIDER_FAQ $LLM_MODEL_FAQ; test -n "$ANTHROPIC_API_KEY" && echo key-set'
   ```
   Then repeat it for `deploy/agentos-api`, which must show both values (without the key).
3. **Which tenant the golden uses.**
   - `kb_faq_golden_run` uploads as `admin.platform`; in the kind realm that user has `chain=long_chau`. I have not verified that this attribute maps to tenant `long_chau`, so confirm before switching:
     ```
     kubectl --context kind-agentos -n agentos exec deploy/agentos-api -- python -c "from services.api.app import get_store; s=get_store(); c=s._conn().__enter__(); print(s._exec(c, \"SELECT DISTINCT tenant_id FROM kb_document WHERE collection LIKE 'eval-faq-golden%'\").fetchall())"
     ```
4. **Switch one tenant to Sonnet**, in the Portal or by API (audited):
   - **Portal**: Admin → Cài đặt → "Kho văn bản" → "Nạp tài liệu và FAQ" → `kb.faq.faq_tier_tenants` = `long_chau`.
   - **API**, through the ingress with an `admin.platform` bearer (the same login as `kb_faq_golden_run` / `kb_eval_auth`):
     ```
     curl -sk -X PUT https://agentos.test:8443/api/admin/kb-settings/kb.faq.faq_tier_tenants \
       -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"value":"long_chau"}'
     # → 200 {"value":"long_chau","source":"db",...}; 422 = faq tier not configured on the api pod
     ```
   - **Switch back to H100**: send the same call with `{"value":""}`. No redeploy is needed.
5. **After a V5 run**, check the provider in the audit table:
   ```
   SELECT provider, model, count(*), sum(input_tokens), sum(output_tokens), sum(cost_usd) FROM ai_invocations WHERE feature='kb_derive' AND created_at > '<run start>' GROUP BY 1,2;
   ```
   It must show `anthropic | claude-sonnet-4-6`, and that sum is the measured cost for the ADR.
6. **CI** (DevOps, not us):
   - Put the key into Vault `kv/agentos/llm` → `anthropic_api_key`; the worker ExternalSecret already maps it.
   - Add `LLM_PROVIDER_FAQ` and `LLM_MODEL_FAQ` to `env.ci` for the worker and the api.

## 7. User guide paragraphs (orchestrator applies them to `docs/guide/user-guide.html` and `agentops-user-guide.html`, KB settings section)

**VN.** *Tenant sinh FAQ bằng model riêng (`kb.faq.faq_tier_tenants`)*:
- Đây là danh sách mã tenant, cách nhau bằng dấu phẩy. Bước sinh FAQ của các tenant này dùng tier LLM `faq` (hiện là Claude Sonnet của Anthropic, theo ADR-0084).
- Để trống (mặc định) thì mọi tenant dùng model nội bộ H100.
- Văn bản chính sách của tenant có trong danh sách được gửi ra ngoài công ty sau khi đã che thông tin cá nhân. Chỉ bước sinh FAQ dùng model này; chat và các bước khác không đổi.
- Hệ thống không cho lưu nếu đợt triển khai chưa cấu hình tier `faq`.
- Mỗi lần thay đổi đều được ghi kiểm toán và có hiệu lực ở lần sinh FAQ kế tiếp, không cần triển khai lại. Muốn quay về H100 thì xoá danh sách.

**EN.** *Tenants that generate FAQ on the dedicated model (`kb.faq.faq_tier_tenants`)*:
- This is a comma-separated list of tenant ids. FAQ generation for these tenants uses the `faq` LLM tier (currently Anthropic Claude Sonnet, ADR-0084).
- Empty (the default) means every tenant uses the in-house H100 model.
- The policy text of listed tenants leaves the company, after personal data is masked. Only FAQ generation uses this model; chat and every other step are unchanged.
- Saving is refused while the deploy has no `faq` tier configured.
- Every change is audited and takes effect at the next FAQ generation, without a redeploy. Clear the list to switch back to H100.

**FE label (orchestrator, `services/ui-v2/src/components/admin/KbSettingsPanel.tsx` `COPY`; until it is added the panel shows the raw key):**
```ts
"kb.faq.faq_tier_tenants": { label: "Tenant sinh FAQ bằng model riêng (Sonnet)", hint: "Mã tenant, cách nhau dấu phẩy. Để trống = mọi tenant dùng H100. Văn bản gửi ra ngoài sau khi che PII (ADR-0084)." },
```

## 8. Proposed TD entries

- **P2 test** — `test_config_owner_split_4p.py` has 2 reds that already fail on `origin/ci` d7620b4:
  - `config_infra.py` is 442 lines against the 400 headroom check;
  - `get_mcp_gateway_url` and `get_mcp_transport` are not re-exported by `config_infra`.

  Fix: re-export the two getters in `config_infra`, and either split the file or re-baseline the headroom figure.
- **P3 api** — `kb_settings_store` has no per-tenant scope. The tenant list in `kb.faq.faq_tier_tenants` has the following limits:
  - a mistyped tenant id is not caught; that tenant stays on H100, which is the safe side;
  - there is no tenant picker.

  Fix: if more per-tenant KB knobs appear, add a tenant scope to the registry and the panel.
- **P3 worker** — `ai_invocations.model_tier` records the requested tier (`auto`), not the resolved one (`faq`/`light`). Only provider and model show the route.

## 9. Open issues

- **Orchestrator one-liners outside my list:**
  - the `_EDITABLE` set in `test_kb_settings_admin.py` (§3);
  - the FE `COPY` label (§7);
  - the user-guide paragraphs (§7).
- **Still unknown:**
  - whether the kind worker `secret.yaml` holds a valid Anthropic key (I did not read it);
  - which tenant id the golden uploads land in (check with the SQL in §6.3).
- **Cost:** the ADR figure is an estimate (≈ $2.3 per 20-document regeneration, worst case about $10). V5 must replace it with the `ai_invocations` sum.
