# digital-worker-factory W3-fix2 — redactor FP · raw-env guard · intent admin settings

Branch `feat/digital-worker-factory-w3` (worktree `tmp/wt-factory-w3`). Not committed. No kind.
`services/runtime/intent/**` and `worker.py` not touched.

## 1. Redactor NAME false positive (IR-R2b-2, P1) — rules §13.3

**Reproduce:** `Redactor().redact("keo du lieu ve xem nao", RedactionPolicy("platform","intent.gateway"))` → `«NAME_1»`.

**All false positives, grouped.** Corpus = intent golden/heldout/seed/factory/chat_routes + KB golden
(sanitised `conversations*.jsonl`, 7,944 turns). Masked turns per corpus:

| corpus | turns | before | after |
|---|---|---|---|
| intent golden | 330 | 13 | **0** |
| intent heldout | 135 | 0 | 0 |
| intent seed | 360 | 25 | **0** |
| intent chat_routes | 70 | 0 | 0 |
| intent factory | 192 | 16 | 12 (all group 2) |
| KB conversations | 5,050 | 171 | 104 (all group 2) |
| KB multiturn | 2,894 | 53 | 53 (all group 2) |

- **Group 1 — English NER (presidio `en_core_web_sm`) on Vietnamese typed without diacritics:**
  42 intent turns + 105 KB spans (89 lowercase, 16 capitalised policy words) before, **0 after**.
  - **Root:** in `redactor_ner.run_ner`, the Vietnamese rule was chosen by `_vn_lexicon.looks_vietnamese`. That function recognised unaccented Vietnamese only through a fixed 60-word list (`VN_PLAIN_WORDS`).
  - Any turn whose words were not on that list ("keo du lieu ve xem nao") took the English path, and there a PERSON hit needed no name signal at all.
  - **Why it was not caught before:** this was the third fix in the same region. The word list was itself the second fix (TD-0439 / intent golden 2026-10-20). Per the 2-attempt rule I changed approach instead of adding words.
- **Group 2 — regex layer `_RE_VN_NAME`, multi-word Title-Case places and brands** ("Long Châu", "Hà Nội", "Thủ Đức", "Sài Gòn", "Black Friday", "Confluence Jira", "Reset Password Email"). **Not changed.**
  - This is a different layer. At runtime the tenant gazetteer (R-4) removes places when a tenant is bound. The measurement ran with no tenant, so places still count here.
  - Tightening the regex (for example requiring a surname, or Vietnamese syllables only) would lower recall for given-name-only names and for the NER-off policies. → OQ-1.

**Fix (generic, structural, not a list):**
- `_vn_lexicon.is_vn_syllable` is a Vietnamese syllable-shape check (onset + 1–3 vowel nucleus + coda, accents folded).
- `looks_vietnamese` now returns true for an unaccented text when ≥50% of its (≥2) words are syllable-shaped. `VN_PLAIN_WORDS` is removed.
- On Vietnamese text, `run_ner` keeps a PERSON hit only when it has a real name signal:
  - a Title-Case Vietnamese full name led by a family name (unchanged), **or**
  - new: a Title-Case non-Vietnamese full name (≥2 proper Title-Case words, one of them not a Vietnamese syllable: "John Smith"). Acronyms ("Quỹ FRT") and one-word brands ("Bravo", "Myfpt") do not count.
- Redaction stays fail-closed: the `ner_required` and `NerUnavailableError` paths are untouched.

**Recall** (real presidio, 21 synthetic names: VN accented/unaccented, English, lowercase): **20/21 before → 20/21 after.** The same single miss, "nho nguyen van an chay giup", was lowercase with no signal before as well.
- New recall: a foreign full name in Vietnamese text ("Gửi hợp đồng cho John Smith") was dropped before and is now masked.

**Tests:** `services/tests/test_redactor_unaccented.py`, 18 tests. Red on revert: with the HEAD `redactor_ner.py` + `_vn_lexicon.py` restored, **11 failed, 7 passed**.
Related suites: `test_redactor.py`, `test_redactor_gazetteer.py`, `test_kb_persona.py`, `test_kb_golden_sanitise.py`, `test_log_redaction.py`, plus the new file → `339 passed`.

Scratch measurement scripts (untracked): `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/fix2/{measure_fp.py,recall.py,before.json,after.json,recall_before.txt,recall_after.txt}`.

## 2. Raw-env guard (`test_sot_guard`, `test_config_sot_p5_clean`)

- **`workflow_golden_run.py`** (new on this branch) is fixed. It now calls `resolve_password(..., get_kb_eval_auth_env())`, and `import os` is removed.
  - New config-home entry in `services/api/config_tunables.py`: `KB_EVAL_PASSWORD_ENV = "KB_CHECK_PASSWORD"` + `get_kb_eval_auth_env() -> {KB_CHECK_PASSWORD: str}`.
  - The env-var name is the same one the runbooks use (`kb_eval_auth.PASSWORD_ENV`, asserted equal).
  - Test: `services/tests/test_workflow_golden_run_env.py` (3). The two guard tests are its red-on-revert check: the file was listed as an offender before the fix.
- **`kb_faq_golden_run.py:339` and `kb_faq_golden_build.py:245` are PRE-EXISTING.** Proven on a clean `origin/ci` (7093f7d0) in a temporary detached worktree, since removed: both guards fail there with exactly these 2 offenders. Not fixed (out of scope).
  - After my change, both guards fail with only those 2 lines. Branch net-new offenders: 0.

## 3. TD-1964 — admin API + Portal panel (IR-R2b-1 + coordinator add-on `intent.effectful_margin`)

**API** `services/api/routes_admin_intent_settings.py` (a copy of `routes_admin_teach_lesson_settings`), mounted through `routes_admin_flags.router`, permission `admin_flags.manage`:
- `GET /admin/intent-settings?tenant_id=` → `{tenant_id, settings: KbSetting[]}`.
- `PUT /admin/intent-settings` body `{tenant_id, key, value: str|int|float|null}` (pydantic strict) → the same view.
- Errors: `KeyError` → 400 `UNKNOWN_FLAG`; `SettingValueError` → 422 `VALIDATION_ERROR`. Nothing is written on an error.
- Audit: `admin.intent_setting.set` with payload `{tenant_id, key, before, before_source, after, after_source}`.

**Data** `services/runtime/intent_admin_settings.py` (new, outside `intent/` because that tree is busy):
- `intent.card_language_mode` is **delegated** to `intent.card_language.list_settings/set_setting`. Its owner is unchanged and the file was not edited.
- `intent.effectful_margin` is a `SettingDef(kind="float", minimum=0.0, maximum=0.5)`. There is no env seed; the default is `intent.config.DEFAULT_EFFECTFUL_MARGIN` (0.02).
  - The read side is unchanged: `intent.config.load` → `_tenant_float`.
  - Autonomous decision: the range 0–0.5 on the balanced score. 0 means no extra margin; above 0.5 is effectively "always ask".

**Row shape (`KbSetting`, field by field):**
- `key`, `env_key` (`""`), `group` (`"intent"`), `kind` (`enum`|`float`)
- `value`, `source` (`db`|`default`|`invalid`)
- `seed_value`, `seed_source` (`"default"`), `read_only` (false)
- `minimum`, `maximum`, `min_exclusive`, `choices`, `max_len` (null), `unit`
- `stored_raw`, `error`

**Contract:**
- `contracts/openapi/agentos-core.yaml`: paths `/admin/intent-settings` plus schemas `IntentSettings` and `IntentSettingWrite`.
- Regenerated with `scripts/contracts/gen.sh`, which updated `contracts/generated/{ts/openapi.ts,python/openapi_models.py}`. Typecheck, import and rustfmt all passed.

**UI** (`services/ui-v2`):
- `src/lib/adminIntentSettingsApi.ts` (typed client).
- `src/components/admin/IntentSettingsPanel.tsx`: panel "Định tuyến ý định". It reuses `KbSettingRow` (the enum renders as `SelectInput` over `choices`; the float renders as a number input with range and early block).
- Copy:
  - card_language_mode: label "Ngôn ngữ thẻ năng lực cho mô hình quyết định" + the requested hint.
  - effectful_margin: label "Khoảng cách tối thiểu để tự chạy quy trình thay vì hỏi lại".
- Placed on `/admin/settings` (`pages/admin/AdminSettings.tsx`) after "Ngân sách bài dạy". The page description is updated. No nav or `App.tsx` change was needed.

**Guides:** VN `docs/guide/user-guide.html#admin-settings-intent` and EN `docs/guide/agentops-user-guide.html#s7-intent-settings`.

**Tests:**
- `services/tests/test_card_language_admin.py`: 11 tests. They cover defaults/shape, 403 non-admin, card-language round trip → `intent.config.load` + audit + null reset, margin round trip → reader, 6 bad values → 422 with no write and no audit, and unknown key → 400.
  - Result: `11 passed`.
  - Red on revert: mount removed → `11 failed`; range removed → collection error.
- `services/ui-v2/src/components/admin/IntentSettings.test.tsx`: 5 tests.
- `npm run check:fe && npm run test` → **160 files / 1406 tests passed, EXIT=0**.
- Also green: `test_api_route_prefixes`, `test_rbac_deny_envelope`, `test_kb_settings_admin`, `test_intent_card_language` (162 passed); `test_endpoint_auth`, `test_error_contract_inventory`, `test_error_contract_real_routes` (56 passed); error-contract baseline guard passed.
- ruff clean on every changed `.py` file.

## Files changed
- **Owned:**
  - `services/runtime/ai/redactor_ner.py`, `services/runtime/ai/_vn_lexicon.py` (the NER layer split out of `redactor.py`; `redactor.py` itself is unchanged).
  - `services/tests/test_redactor_unaccented.py`.
  - `services/runtime/ai/eval/workflow_golden_run.py`, `services/tests/test_workflow_golden_run_env.py`.
  - `services/api/routes_admin_intent_settings.py`, `services/runtime/intent_admin_settings.py`, `services/tests/test_card_language_admin.py`.
  - `services/ui-v2/src/lib/adminIntentSettingsApi.ts`, `src/components/admin/IntentSettingsPanel.tsx`, `src/components/admin/IntentSettings.test.tsx`.
  - Both user guides.
- **Minimal outside the list (report):**
  - `services/api/config_tunables.py` (+12 lines, config-home entry).
  - `services/api/routes_admin_flags.py` (+5 lines, mount).
  - `services/ui-v2/src/pages/admin/AdminSettings.tsx` (+1 panel, description).
  - `contracts/openapi/agentos-core.yaml` + 2 generated files.

## 4. OQ-1 decision (orchestrator) — non-PII entity gazetteer at the regex layer

**What changed.** One data-driven allowlist. `services/runtime/ai/redactor_entities.py::is_non_pii_entity` is hooked into `redactor._is_place_or_religion`, so the regex and the NER layer share one rule. It has three sources:
- `services/runtime/ai/redactor_non_pii_entities.json` (version `2026-10-25.1`):
  - `places`: the 34 province-level units (a test asserts this list ⊇ `entity_seed_admin_area.BOOTSTRAP_CATALOG`) + "Sài Gòn" and "Thủ Đức" from the corpora.
  - `programs_brands`: "Reset Password Email", "Điểm Fsell", "Black Friday".
  - `unit_prefixes`: "tỉnh", "thành phố", "tp".
- Tenant names from the tenant registry: `list_tenants` → `display_name` + the `·` parts of `sub_label` ("Long Châu", "FPT Shop", "Hội sở"). Cached in the SECURITY `redaction` namespace of `sot_cache`.

**Rule:**
- The WHOLE span must equal an entry with ≥2 words. One leading unit prefix is allowed.
- A span with diacritics is compared accent-sensitively ("Thu Đức" ≠ "Thủ Đức"). A span typed without diacritics is compared folded.
- Failure direction: an unreadable registry gives no tenant names, so MORE masking (with a warning). A broken data file raises.
- `ner_required` fail-closed is unchanged (test).

**Measured** (regex + NER, no tenant gazetteer; tenant rows = the canonical tenant seed). Masked turns: before = the start of this slice, mid = after fix 1, after = with the gazetteer.

| corpus | before | mid | after |
|---|---|---|---|
| intent golden/seed/heldout/chat_routes | 38 | 0 | 0 |
| intent factory | 16 | 12 | **2** |
| KB conversations | 171 | 104 | **15** |
| KB multiturn | 53 | 53 | **8** |

- Residual spans: "Báo Hồng" ×10 + "Bao Hong" ×1, "Trên Inside" ×9, "Thưởng Giao" ×3, "Long Châu Quận" ×1, "Confluence Jira" ×1.
- These are left on purpose. "Báo Hồng" folds onto the given name "Bảo Hồng". The other spans are only partial phrases, so listing them would be per-case entries.

**Recall:**
- Synthetic names: 20/21 → 20/21.
- Held-out PII fixture (`pii_heldout/places.json`): persons 50/50 masked, including the names that collide with a place word. Held-out places kept with no tenant DB: 0 → 6/40.

**Tests:**
- `services/tests/test_redactor_entities.py`: 18 passed. Red on revert (hook removed from `redactor.py`): **9 failed, 9 passed**.
  - It covers both directions: "Nguyễn Hà Nội", "Trần Long Châu" and "Hà Nội Minh" still mask.
- `test_redactor_gazetteer.py::test_the_gazetteer_measurably_stops_masking_covered_places` now switches the static layer off, so it still measures the DB layer alone (before 0/40 → after 5/40).
- Redaction-dependent suites (redactor×4, kb_persona, kb_golden_sanitise, log/job redaction, gateway unredact, kb_conversation, chat_worker, guard_engine): **454 passed** (1 failure before the test isolation, fixed).

Extra files: `redactor_entities.py`, `redactor_non_pii_entities.json`, `test_redactor_entities.py`, `redactor.py` (+7 lines, 485 LOC), `test_redactor_gazetteer.py` (isolation).

## Open questions (B)
- **OQ-1 decided** by the orchestrator (above). Still open:
  - **OQ-1a:** is "Báo Hồng" a program name that is safe to list? It folds onto the given name "Bảo Hồng", so an unaccented "Bao Hong" would also be un-masked.
  - **OQ-1b:** the remaining partial spans ("Trên Inside", "Thưởng Giao", "Long Châu Quận", "Confluence Jira"). A fix would trim leading prepositions and trailing unit words from the regex span. That is a regex change; it is not done.

## New debt (for the ledger)
- **P2:** `intent.effectful_margin`'s `SettingDef` lives in `runtime/intent_admin_settings.py` because `intent/` was busy. Fold it into `intent/card_language.INTENT_SETTINGS` (rename that module to `intent/admin_settings.py`) so one module owns every intent admin setting. **IR for the W3-router owner.**
- **P3:** the admin `describe()` row builder is now in 3 copies (`teach_lesson_settings`, `intent/card_language`, `intent_admin_settings`). Extract it to `admin_settings.describe_row(store, tenant, defn, seed_source)`.
- **P2 (pre-existing):** `kb_faq_golden_run.py:339` / `kb_faq_golden_build.py:245` raw `os.environ` already fail both guards on `origin/ci`. Fix: route them through `get_kb_eval_auth_env()` and an injected env.
- **P3:** two env names for the eval password: `KB_CHECK_PASSWORD` (`kb_eval_auth`, runbooks) and `AGENTOS_KB_CHECK_PASSWORD` (`config_tunables.get_kb_check_password`, which nothing uses). Pick one.
- **P3:** two place lists now exist: the data file `places` and `BOOTSTRAP_CATALOG`. A test asserts the data file ⊇ the catalogue. Better: make the catalogue read the data file.
- **P3:** the measurement found no turns in `fixtures/intent_golden/factory_scenario.json` (the file has no `text` fields), so that file was not measured.

## Versions
No new dependency. presidio-analyzer (installed) + spaCy 3.8.16 + `en_core_web_sm` used for measurement. Context7 not used ⇒ `unverified` vs latest.
