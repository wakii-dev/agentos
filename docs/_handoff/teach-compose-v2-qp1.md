# teach-compose-v2 — qp1: lesson turns off the chat quota (OQ-RF1-1)

> Agent qp1 · 2026-10-23 · worktree `tmp/wt-golden` (`feat/v3-teach-compose-golden`) · not committed.
> Decision B 2026-10-23 (via the coordinator): lesson sessions must NOT be throttled by the
> 30-turns-per-hour chat quota. Fix it at the generic tier, with a per-session token budget and an
> idle timeout as admin data.

## What changed

The quota of `POST /teach/{id}/chat` is now chosen by what the session is (Governance component).

| Session | Budget |
|---|---|
| plain chat (v1 / v2 / unstamped) | **Unchanged.** AC-8.3 turn quota: `teams_chat_session_limit_per_hour` (30) per session and `teams_chat_user_limit_per_hour` (120) per user. Errors are `429 RATE_LIMITED`, same body as before. |
| v3 lesson (`version.is_lesson`, **every phase, plan included**) | No turn quota (R-28). Instead there is a **token budget per sitting**: model tokens (input + output) counted at the gateway's one door, `llm_metrics_obs._observe_call` → `usage_scope`, and summed in the shared limiter store with an **idle window**. A spent budget gives `429 LESSON_TOKEN_BUDGET_EXCEEDED` with a Vietnamese `message_vi` and stores nothing. |

### Flow

1. `check_chat_quota` is called before the user row is stored:
   - a lesson session checks `peek_tenant_usage(...) >= budget`, and refuses with a 429 if so;
   - plain chat runs the old two `check_tenant_limit` calls.
2. The route wraps a lesson's event generator in `metered(...)`. Each `next()` runs in its own `usage_scope` (the route drives the generator through `asyncio.to_thread(next)`, so the scope is set and reset in one frame).
3. When the stream ends, closes or errors, `_charge` calls `add_tenant_usage(tokens, idle_s)`. This also restarts the idle window.

## Files

| File | Change |
|---|---|
| `services/api/_teach_lesson_quota.py` | **New** (141 LOC). `check_chat_quota`, `metered`, `_charge`, the named 429, and 3 metrics. |
| `services/api/routes_teams_chat.py` | The limit block is replaced by `check_chat_quota` and the `metered` wrap (398 LOC, ≤ 400). |
| `services/api/_teams_rate_limit.py` | `peek_tenant_usage` / `add_tenant_usage`: an idle-windowed running total. Redis `INCRBY` + `EXPIRE` when available, in-memory fallback otherwise. Adds a `_now()` clock seam; `_reset_rate_limits` clears the totals. |
| `services/runtime/ai/llm_metrics_obs.py` | `UsageMeter`, a `usage_scope` ContextVar, and `_observe_call` filling the active meter. Best-effort: it never breaks a call. |
| `services/runtime/teach_lesson_settings.py` | **New.** Per-tenant typed registry built on `admin_settings.SettingDef`: `teach.lesson.token_budget` (int, 10 000 … 1e9 tokens) and `teach.lesson.idle_timeout_min` (int, 5 … 10 080 min). Resolution: tenant `tenant_config` → env seed → code default. A corrupt row is logged and the seed wins. `value=None` resets. |
| `services/api/config_tunables.py` | Env seeds `AGENTOS_TEACH_LESSON_TOKEN_BUDGET` (default **3 000 000**) and `AGENTOS_TEACH_LESSON_IDLE_TIMEOUT_MIN` (default **60**). |
| `services/api/routes_admin_teach_lesson_settings.py` | **New.** `GET /admin/teach-lesson-settings?tenant_id=` and `PUT /admin/teach-lesson-settings` `{tenant_id, key, value:int\|null}`. Requires `admin_flags.manage`. Unknown key ⇒ 400 `UNKNOWN_FLAG`; bad value ⇒ 422. Audit event `admin.teach_lesson_setting.set` (before/after + sources). |
| `services/api/routes_admin_flags.py` | Mounts the new router (same family as notify-domains and kb-settings). |
| `contracts/openapi/agentos-core.yaml` + `contracts/generated/**` | Two paths, schemas `TeachLessonSettings` / `TeachLessonSettingWrite` (rows = `KbSetting`), tag `admin-teach-lesson`. Regenerated with `make contracts-gen`. |
| `services/ui-v2/src/lib/adminTeachLessonSettingsApi.ts` | **New.** Typed client. |
| `services/ui-v2/src/components/admin/TeachLessonSettingsPanel.tsx` | **New** (103 LOC). "Ngân sách bài dạy" panel: tenant picker + the reused `KbSettingRow`. |
| `services/ui-v2/src/pages/admin/AdminSettings.tsx` | Mounts the panel under the notify-domains panel. |
| `services/ui-v2/src/lib/teachErrors.ts` | `formatApiError`: a 429 that carries `detail.message_vi` shows that text. Other 429s keep the generic sentence, because the plain-chat 429 detail is English. |
| `services/ui-v2/e2e/sso.spec.ts` | The Keycloak host is derived from `E2E_KEYCLOAK_ISSUER` (default `https://agentos.test:8443/auth/realms/agentos`), no longer hardcoded `agentos.localhost`. Cookie and page filters are path-aware (`/auth…`), so the spec still separates Keycloak from Portal cookies when both are on `agentos.test`. |
| `docs/guide/user-guide.html` (VN) · `docs/guide/agentops-user-guide.html` (EN) | Lesson budget paragraph in the teach-lesson section; new admin section `#admin-settings-teach-lesson` / `#s7-teach-lesson-budget`. |
| `services/tests/test_teach_lesson_quota.py` | **New**, 8 tests. |
| `services/tests/test_teach_lesson_api.py` | The `llm` fixture no longer bypasses `check_tenant_limit`. The 150-turn test now proves that lessons are off the quota. |

## Contracts

- **Lesson budget 429.** `detail = {error: code: "LESSON_TOKEN_BUDGET_EXCEEDED", message_vi, detail (= message_vi), used_tokens, budget_tokens, idle_timeout_min}`.
- **Plain-chat 429.** `detail = {error: "RATE_LIMITED", detail}` (unchanged).
- **Admin response.** `{tenant_id, settings: KbSetting[]}`, the same row shape as `/admin/kb-settings`.
- **Metrics:**
  - `agentos_teach_lesson_budget_tokens_total` (Counter)
  - `agentos_teach_lesson_budget_exceeded_total` (Counter)
  - `agentos_teach_lesson_budget_used_ratio` (Histogram, buckets .1 … 1.5)

## Tests (real numbers)

- **PG 5434, private template `agentos_v2_qp1_tmpl`, `-n 0`:**
  - `test_teach_lesson_quota.py`: **8 passed**.
  - `test_teach_lesson_api.py` + `test_guard_surfaces.py` + `test_routes_teams_chat.py` + `test_rate_limit_redis.py` + `test_kb_settings_admin.py` + `test_teach_rec_r6b_recipient_policy.py`: **111 passed**.
  - `test_llm_cost.py` + `test_llm_service*.py` (3 files) + `test_rate_limiter_tenant_config.py`: **46 passed**.
- **Red when reverted** (each checked by hand, then restored):

  | Reverted piece | Tests that go red |
  |---|---|
  | lesson branch | 5 quota tests + `test_teach_lesson_api::test_a_150_turn_lesson…` |
  | budget check | 3 |
  | `metered` wrap | the charge test |
  | idle window | the idle test |
  | meter fill in `_observe_call` | 2 |
  | audit call | the admin test |

  Plain chat still being limited is checked by `test_plain_chat_keeps_its_turn_quota` and the existing `test_routes_teams_chat::test_rate_limit_per_session_429`.
- **ui-v2:**
  - `npm run check:fe`: exit 0 (lint, tokens 0 violations, tsc, tsc e2e).
  - `npm run test`: **151 files / 1331 passed**. New: `TeachLessonSettings.test.tsx` 4 tests, plus 1 test in `teachErrors.test.ts`.
- **Other checks:**
  - ruff: clean.
  - `scripts/lint-guardrails.sh` (whole repo): exit 0, 0 BLOCK.
  - `secret-scan.sh` on the new files: CLEAN.
- **Contracts:**
  - `make contracts-gen` is idempotent: the diff hash is the same after a second run.
  - `make contracts-check` reports drift **only** because it diffs against the index, and `contracts/generated` is uncommitted in this worktree (other agents' changes as well as mine). It passes once contracts and generated files are staged or committed together.
- **Cleanup:** dropped exactly `agentos_v2_qp1_tmpl` and `agentos_flip_v2_qp1`.
- **Not run:** kind / ingress E2E (no kind per brief), so the BFF pass-through of the 429 body was not checked live. `sso.spec.ts` was only type-checked, not run.

## Decisions (AD-QP1-*)

- **AD-QP1-1: a "lesson" is any v3 session (`is_lesson`), plan phase included.**
  - The plan phase's clarify turns are part of a long lesson; the k9b 429s happened there too.
  - v1/v2 sessions keep the chat quota.
- **AD-QP1-2: idle timeout = end of a sitting, not end of the lesson.**
  - The budget is per sitting. After `idle_timeout_min` without a lesson turn, the next turn starts with the whole budget.
  - This keeps R-28 ("no turn or time ceiling, pause and resume"). A runaway bot never idles, so it hits the budget. **OQ for B:** confirm this reading of "idle timeout".
- **AD-QP1-3: tokens are counted at the gateway door (`_observe_call`), not from `ai_invocations`.**
  - `ai_invocations` has no session column, and lesson calls don't tag one.
  - The meter covers every successful gateway call made in the turn's thread, including guard calls if they go through the gateway.
- **AD-QP1-4: check before the turn, charge after it.** One turn can overrun the budget by at most its own spend. This is documented in the module docstring.
- **AD-QP1-5: storage.**
  - Usage totals live in the shared limiter store: Redis when available, otherwise in-memory per process (same caveat as the existing limiter, replicas=1 / W7).
  - Settings are per tenant in `tenant_config`, like notify-domains.
  - The panel reuses `KbSettingRow` / the `KbSetting` shape instead of a second row component.
- **AD-QP1-6: the generic 429 sentence stays for other 429s.** Only a 429 that carries `message_vi` shows the backend text, because the plain-chat detail is English.
- **AD-QP1-7: no UI reset button.** The API supports `value: null`; the panel does not offer it (no gold-plating).

## Debt (for the ledger)

- **P2 — no request-rate guard on zero-token lesson turns.** A lesson turn that reaches no model (navigation, questions answered from the IR) costs 0 tokens, so a client could hammer such turns without hitting the budget (CPU/DB only). Fix if needed: a high per-session turn ceiling for lessons (e.g. 600/h), as data.
- **P3 — usage is not carried into worker threads.** `teach_rule_check.py:96` runs work in a `ThreadPoolExecutor`, which does not copy the ContextVar. A model call made there (if any, during a lesson turn) would not be charged. Fix: submit with `contextvars.copy_context().run`.
- **P3 — the in-memory usage fallback is per process.** Same as the existing limiter.

## Requests

- **R1 (orchestrator):** record AD-QP1-1…7 and the OQ in spec §Design / §Open Questions; add the ledger rows above.
- **R2:** the separate issuer MR (helm `values-local`) should export `E2E_KEYCLOAK_ISSUER` in the e2e lane, or keep the new default `https://agentos.test:8443/auth/realms/agentos`.
- **R3:** an E2E on kind should confirm the BFF forwards the 429 JSON body unchanged, so the teach chat shows `message_vi`.
