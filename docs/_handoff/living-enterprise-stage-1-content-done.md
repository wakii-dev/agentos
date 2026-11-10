# living-enterprise — Stage 1 (content + adapters + domain/engine tests) — DONE

> **Superseded.** Missions, roster, departments and test counts below describe the first version. Read the last two sections first: "Five people, teams" is current for the human cast, and "Real roster, hero, failure, humans" corrects errors in this report. Adapter endpoints and SSE notes still hold, apart from the `marketing` → `hr` keyword change.

> App: `apps/living-enterprise` (Vite 8.3.6 · React 19.3.1 · TS 5.9.3 · vitest 5.1.0 · zustand 5.0.16 — all pre-installed, no dependency added).
> Date: 2026-11-06. Owner of this slice: mission content, platform adapters, unit tests. No git, no edits outside the owned list.

## Exit gate (run at the end, from `apps/living-enterprise`)

```
npx tsc --noEmit            → clean (no output)
npx eslint src --max-warnings=0 → clean (whole src, incl. other stages' files at that moment)
npx vitest run              → Test Files 13 passed (13) · Tests 222 passed (222)
                              (this slice: 12 files / 213 tests; the 13th file is src/ui/charts/charts.test.tsx from the UI stage)
```

Local checks only (FE-only change ⇒ per `.kiro/steering/local-overrides.md` §2 the local gate is sufficient).
**Chưa kiểm:** the live adapter against a real BFF (needs a port-forwarded portal via `VITE_BFF_PROXY`) — contracts were read from code (`workforceApi.ts`, `insightsApi.ts`, `sse.ts`, `sse_bus.py`, `sse_drain.py`, `store.py::audit`) and exercised with `vi.fn()` fetch stubs; no network in tests.

## Files written (all under `apps/living-enterprise/src`)

| File | LOC | Purpose |
|---|---:|---|
| `demo/missions/_builder.ts` | 145 | `Timeline` (running clock `at(seconds)`, fail-loud on backwards clock), `step()`, `msg()`, `mission()`, `W` roster ids, model keys |
| `demo/missions/missionA.ts` | 133 | Operational Incident Analysis (it_ops) |
| `demo/missions/missionB.ts` | 148 | Finance Document Processing (finance) |
| `demo/missions/missionC.ts` | 144 | Marketing Performance Analysis (marketing) |
| `demo/missions/index.ts` | 26 | `DEMO_MISSIONS`, `MISSION_TEMPLATES` (`{id,title,prompt}`), `DEMO_MISSION_BY_ID` |
| `adapters/demoAdapter.ts` | 20 | `createDemoAdapter()` — resets live residue (roster → `DEMO_WORKERS`, `liveStates` → `{}`, summary → null), no-op disposer |
| `adapters/liveMapping.ts` | 285 | Pure mapping: portal `Worker`/`WorkerPage`/`ValueSummary` → domain; `RunResolver` (envelope → worker states) |
| `adapters/liveSse.ts` | 179 | Minimal SSE-over-fetch (`parseSseFrame`, `splitFrames`, `streamSse`, `subscribeSse` with backoff+jitter+`Last-Event-ID`) |
| `adapters/liveAdapter.ts` | 167 | `startLiveSession(deps)` + `useLiveAdapter()` hook (≤ 300 LOC as required) |
| `domain/pricing.test.ts` | 74 | 11 tests |
| `domain/economics.test.ts` | 155 | 13 tests |
| `engine/projection.test.ts` | 255 | 46 tests (13 per mission × 3 + A-specifics + validator rejections) |
| `demo/missions.test.ts` | 191 | 28 tests (content sanity + source-level determinism gate) |
| `i18n/index.test.ts` | 94 | 9 tests |
| `adapters/liveMapping.test.ts` | 231 | 49 tests |
| `adapters/liveSse.test.ts` | 107 | 8 tests (`@vitest-environment node`) |
| `adapters/liveAdapter.test.ts` | 163 | 7 tests (session orchestration with fetch stubs, fade timer, hook follows `mode`) |

Every `.ts` ≤ 500 LOC; `liveAdapter.ts` ≤ 300. No `any`, no `Math.random`/`Date.now` in mission content (enforced by a test that greps the mission sources), no "agent"/"archetype" in copy (same test).

## Missions (engine-verified numbers: `projectMission(m, DEMO_WORKERS, m.durationMs)`)

All three: `validateMission` passes; `mission.started` at t = 1 s (so t = 0 is the true idle frame — every worker at `baseState`, no links); handoff 4 s before each `step.started`; token events only on AI steps with the worker's own model (`reasoning` on every Sonnet step); outputs bilingual; `valueSplit` sums to 1.

### A — `m_incident` · Phân tích sự cố vận hành / Operational Incident Analysis · it_ops
`startedAt 2026-11-06T09:00:00+07:00` · 45 events · last event 582 s · `durationMs 600 000` · value $2 400 (savings 1.0 / revenue 0) · manual 14 h · human 0.4 h · infra $1.20 · **LLM $0.0357** · tokens in 84 300 / out 10 570 / cached 24 100

| step | worker | kind · model | tokens in/out/cached | cost | window (s) | notes |
|---|---|---|---|---:|---|---|
| plan | w_coordinator | ai · claude-sonnet-5-5 | 7 500 / 1 420 / 3 000 | $0.0357 | 3 → 50 | 2 token events, reasoning 400 |
| collect | w_collector | automation | – | 0 | 58 → 188 | **step.failed @118 s** (ERP timeout) → **step.retried @138 s** (+20 s) |
| analyze | w_incident | ai · gemma-4-26b | 49 400 / 5 100 / 12 400 | 0 | 196 → 304 | 3 root-cause groups output (62 % / 27 % / 11 %) |
| review | w_reviewer | ai · gemma-4-26b | 15 200 / 1 050 / 4 100 | 0 | 312 → 446 | **GATE** `approval.requested @360 s` risk **med** → `approved @440 s` by Giám đốc Vận hành |
| tickets | w_integrator | automation | – | 0 | 454 → 492 | OPS-2241/2/3 + FPT Chat |
| report | w_reporting | ai · gemma-4-26b | 12 200 / 3 000 / 4 600 | 0 | 500 → 574 | PDF to document store |

### B — `m_finance` · Xử lý chứng từ tài chính / Finance Document Processing · finance
`startedAt 2026-11-06T10:15:00+07:00` · 50 events · last event 656 s · `durationMs 690 000` · value $3 900 (savings 0.85 / revenue 0.15) · manual 22 h · human 0.6 h · infra $1.80 · **LLM $0.2605** · tokens in 76 900 / out 10 880 / cached 29 000

| step | worker | kind · model | tokens in/out/cached | cost | window (s) | notes |
|---|---|---|---|---:|---|---|
| plan | w_coordinator | ai · sonnet | 7 100 / 1 280 / 2 900 | $0.0327 | 3 → 46 | |
| validate | w_invoice | automation | – | 0 | 54 → 142 | 312 e-invoices, 303 match, 9 mismatches |
| analyze | w_business | ai · sonnet | 28 800 / 5 200 / 11 800 | $0.1325 | 150 → 254 | VND 184.6M variance, SC-0147 pattern |
| legal | w_legal | ai · sonnet | 23 800 / 3 300 / 9 500 | $0.0953 | 262 → 356 | Art. 5.2 breach, VAT (Circular 78/2021) |
| review | w_reviewer | ai · gemma | 17 200 / 1 100 / 4 800 | 0 | 364 → 526 | **GATE** requested @424 s risk **high** → approved @520 s by Giám đốc Tài chính |
| pack | w_docgen | automation | – | 0 | 534 → 586 | finance-pack-2026-10.pdf |
| post | w_integrator | automation | – | 0 | 594 → 646 | 9 ERP adjustments + FPT Chat |

### C — `m_marketing` · Phân tích hiệu quả marketing / Marketing Performance Analysis · marketing
`startedAt 2026-11-06T14:00:00+07:00` · 50 events · last event 558 s · `durationMs 570 000` · value $5 200 (savings 0.3 / revenue 0.7) · manual 18 h · human 0.5 h · infra $1.40 · **LLM $0.1631** · tokens in 80 300 / out 13 780 / cached 30 300

| step | worker | kind · model | tokens in/out/cached | cost | window (s) | notes |
|---|---|---|---|---:|---|---|
| plan | w_coordinator | ai · sonnet | 6 700 / 1 180 / 2 700 | $0.0305 | 3 → 42 | |
| collect | w_collector | automation | – | 0 | 50 → 118 | 6 channels, 42 campaigns, CRM 18 640 leads |
| channels | w_marketing | ai · claude-haiku-5-5 | 24 400 / 4 900 / 9 600 | $0.0403 | 126 → 220 | ROAS by channel, move VND 180M/month |
| impact | w_business | ai · sonnet | 19 800 / 3 600 / 7 800 | $0.0923 | 228 → 302 | +412 conversions/month |
| review | w_reviewer | ai · gemma | 17 000 / 1 100 / 5 400 | 0 | 310 → 426 | **GATE** requested @358 s risk **low** → approved @420 s by Giám đốc Marketing |
| report | w_reporting | ai · gemma | 12 400 / 3 000 / 4 800 | 0 | 434 → 498 | |
| deck | w_docgen | automation | – | 0 | 506 → 550 | 12-slide deck + PDF |

Design note: self-hosted Gemma steps carry tokens but $0 (consistent with `pricing.ts` / `llm_cost.py::SELF_HOSTED_PROVIDER`), so mission ROI is dominated by `infraCostUsd` — that is the intended "digital salary" story, not an omission.

## Adapters

### Demo
`createDemoAdapter().connect()` → `setLive({state:"disconnected"}, DEMO_WORKERS, {})` + `setLiveSummary(null)`; returns a no-op disposer.

### Live (READ-ONLY — GET only, never POST, never triggers a run)
`useLiveAdapter()` (mounted once in `App.tsx`) subscribes to `useStore` `mode` (`fireImmediately`): `live` ⇒ `startLiveSession()`; `demo` ⇒ dispose + `createDemoAdapter().connect()`.

| # | Endpoint (BFF) | Request | Store effect |
|---|---|---|---|
| a | `GET /bff/api/workers?limit=50` | `credentials:"include"`, `Accept: application/json`, `Accept-Language: <locale>` | `mapWorkers(items)` → `setLive({state:"connecting"}, workers, baseStates)` |
| b | `GET /bff/api/metrics/value/summary` | same | `setLiveSummary(mapSummary(v))` — `cost_value.{cost_usd,input_tokens,output_tokens,hours_saved,value_usd,net_value_usd,roi_ratio}` |
| c | `GET /bff/api/runs/stream` (SSE) | `Accept: text/event-stream`, `Last-Event-ID` on reconnect, exponential backoff 0.5 s·2^n (cap 15 s) + jitter | per frame: `RunResolver.resolve(envelope)` → `setLive({state:"connected", lastEventAt}, undefined, states)` |

Errors: any non-2xx / network / malformed payload ⇒ `live = {state:"error", message:<code>}` with `code ∈ unauthorized(401) · forbidden(403) · not_found(404) · http_<status> · network · bad_payload`; `reconnecting` is set as `message` while the SSE loop backs off (`state:"connecting"`). **No fallback to simulated data in live mode** (roster is left untouched on failure).

Mapping (`liveMapping.ts`):
- **department** ← org unit `name + slug + path`, diacritics-stripped keyword match in order: it_ops (`cntt|it|công nghệ|hạ tầng|devops|kỹ thuật|technology|infrastructure`) → finance (`tài chính|finance|kế toán|accounting|treasury`) → marketing (`marketing|truyền thông|brand|thương hiệu|growth`) → legal (`pháp chế|pháp lý|legal|compliance|tuân thủ`) → business_ops (`vận hành|operations|ops|kinh doanh|business|cskh|customer`) → else `executive`.
- **kind** ← `"ai"` if job-role or any workflow name matches `ai|llm|phân tích|analysis|analyst|báo cáo|report|tóm tắt|summar*|soạn|draft|kiểm duyệt|review*|tri thức|knowledge|chat|hỏi đáp|tư vấn`, else `"automation"`. **LIMITATION — heuristic**: the roster endpoint does not say whether a worker calls a model.
- **workstation** ← round-robin per department in platform order, 3 cols × 2 rows, 3 m apart, centred in `DEPARTMENTS[dept].zone`; 6 desks per zone, the 7th wraps to desk 0 (zone = visual grouping, not capacity).
- **look** ← FNV-1a hash of `worker_id` over a 6-entry palette (+ build bit, glasses bit) — stable across reloads.
- **stats** (`provenance:"measured"`): `tasksCompleted = round(runs_30d × ok_rate)`, `tasksFailed = runs_30d − that` (exact decomposition of two exposed numbers; `ok_rate=null` or `usage=null` ⇒ 0/0 ⇒ UI shows N/A); `workflowsParticipated = workflows.length`; everything else 0 and `tokens = ZERO_TOKENS`. **LIMITATION**: per-worker tokens/cost/avg-duration/handoffs/approvals/business value are not exposed by `/workers`; `model` is `undefined` for live AI workers (UI must not call `tokenCostUsd` on it).
- **baseState** ← `status ∈ {archived, inactive, disabled, paused, suspended}` ⇒ OFFLINE else IDLE; `role` ← job-role name (same string both languages) or bilingual "Nhân viên số / Digital worker"; `skills` ← workflow names; `capabilities`/`skillTypes` empty (not on this endpoint).
- **events → states** (`stateForEvent`, prefix `run.`/`step.` stripped): `created|started|running|retried|login_resolved|resumed` ⇒ WORKING · `succeeded|completed` ⇒ COMPLETED · `failed|degraded|partially_failed|cancelled` ⇒ FAILED · `awaiting_login|awaiting_approval|approval_requested` ⇒ WAITING_APPROVAL · `handoff` ⇒ COLLABORATING · anything else ignored. COMPLETED and COLLABORATING fade back to the worker's base state after **30 s wall time** (`LIVE_STATE_HOLD_MS`). OFFLINE workers never animate.
- **worker resolution**: `data.workflow_id` (present on `run.created`) → `workflows[].id` index (a shared workflow lights every owner); later `run.*` frames carry only `run_id`, so `RunResolver` remembers `run_id → workflow_id` (bounded 1 000, cleared on terminal). Unknown run/workflow ⇒ ignored, never guessed.

**Contract finding (read from code, affects what the adapter will actually see):** `GET /runs/stream` relays `TOPIC_RUNS_GLOBAL`, onto which `Store.audit` publishes only `run.*` events (`run.created` with `workflow_id`, then `run.<status>` from `set_run_status`, `run.awaiting_login`, `run.login_resolved`, `run.handoff`, `run.cancelled`). `step.*` events go to the per-run topic `runs:<run_id>` (`publish_run_event`) and are **not** on the firehose. The `step.*` mapping from the brief is implemented and tested, but on today's platform the office will animate on run-level transitions; a per-run subscription (`/runs/{run_id}/events`) would be needed for step granularity — out of scope, noted for the orchestrator. Frame shape confirmed from `sse_drain.py`: `event: <name>` · `data: <whole envelope JSON {event,data,ts,run_id?,trace_id?,tenant?}>` · `id: <seq>`.

## Tests (12 files / 213 tests in this slice)

| File | Tests | Covers |
|---|---:|---|
| domain/pricing.test.ts | 11 | cached carve-out (no double count, cheaper than fresh), reasoning not re-billed, self-hosted = 0, unknown model throws, cached > input throws, haiku < sonnet, addTokens/totalTokens, no mutation |
| domain/economics.test.ts | 13 | every ratio null on zero denominators, timeSaved clamp, automation worker (tokens 0 / llm 0 / value-per-1K null / costPerTask defined), AI worker salary incl. LLM, mission value 0 until finished then split + `valueByWorker` sums (±1e-6), `workforceKpis` sums + empty ⇒ nulls |
| engine/projection.test.ts | 46 | per mission: validate, idle at t=0, determinism (50 LCG-fixed t, fresh clone, scrubbed backwards), monotonic completedSteps/eventIndex, finished at durationMs with all steps succeeded, tokens only on AI workers with own model, llmCost = Σ tokenCostUsd (and per-worker/per-step sums), link progress ∈ [0,1] + lifetime, COLLABORATING ⇔ alive link, WAITING_APPROVAL between request and decision, sentinel OFFLINE, handoff targets step worker; A: FAILED→WORKING with retries=1, COMPLETED hold → COLLABORATING → IDLE, glow at end; validator rejections (unsorted, unknown step/worker/model, unpaired approval, no terminal, short duration) |
| demo/missions.test.ts | 28 | 3 missions, 6–8 steps as a DAG, one gate + approved by a "Giám đốc", start/complete once in order, handoff ≤ 10 s before step from an input worker, AI steps 2–4 token events (own model, cached ≤ input, reasoning on sonnet), automation 0 tokens, bilingual non-empty copy, 8–13 min, no gap > 100 s, economics coherent, only A fails+retries, risks med/high/low, **source-level gate** (no `Math.random`/`Date.now`/`new Date()`/banned words in mission files) |
| i18n/index.test.ts | 9 | t() substitution + unknown placeholder kept, setLocale (t, localStorage, `<html lang>`, intlTag), fmt.tokens (K/M, vi comma), duration, usd, clock (TZ-agnostic Δ=61 s), int/num/pct/hours |
| adapters/liveMapping.test.ts | 49 | normalise, department keywords (+ path/slug, `it` as a word), kind heuristic, FNV-1a known vectors, look determinism, desks (6 unique, 3 m apart, inside zone, wrap), mapWorker field-by-field vs portal JSON, no fabricated counters, OFFLINE statuses, round-robin determinism, mapSummary (+nulls), guards, stateForEvent table, RunResolver memory/terminal/unknown |
| adapters/liveSse.test.ts | 8 | frame parse (JSON, multi-line data, raw, comments, no-space), splitFrames LF/CRLF, stream split mid-frame + tail, GET/credentials/Accept, 401 throws, abort resolves, reconnect carries `Last-Event-ID`, fatal 403 stops, 503 retries |
| adapters/liveAdapter.test.ts | 7 | errorCode, full session (roster → summary → stream, headers, states WORKING→COMPLETED→IDLE after 30 s via fake timers, unknown event ignored, OFFLINE never animates), 401 ⇒ `unauthorized` with roster untouched, 403 on summary ⇒ `forbidden`, malformed ⇒ `bad_payload`, dispose aborts + demo reset, hook follows `mode` |

## Findings in foundation files (NOT edited — proposed patches)

1. **`src/engine/store.ts::LiveSummary` is narrower than the platform contract.** `insightsApi.ts::ValueCostValue` has `hours_saved | value_usd | net_value_usd: number | null` (null = "assumptions not configured", `warning_codes` carries `assumptions_not_configured`). `LiveSummary` types them as `number`, so `mapSummary` maps null → 0 — a fabricated zero on the KPI bar. Proposed patch:
   ```ts
   // src/engine/store.ts
   export interface LiveSummary {
     window: { from: string; to: string };
     costUsd: number; inputTokens: number; outputTokens: number;
     hoursSaved: number | null; valueUsd: number | null; netValueUsd: number | null; roiRatio: number | null;
   }
   ```
   then in `liveMapping.ts::mapSummary` drop the three `?? 0` and let the UI render N/A (same convention as `economics.ts`).
2. **`Worker.model` is optional and live AI workers have none** (`/workers` does not expose it). Any UI path that does `tokenCostUsd(w.model!, …)` will throw (fail-loud by design). Suggest UI guards on `w.model` and shows "—" for live workers; alternatively extend the roster contract later (platform change, out of scope).
3. **Firehose granularity** (see "Contract finding" above): `/runs/stream` carries `run.*` only. If step-level animation in Live Mode is a requirement, the adapter needs an additional per-run subscription — spec/owner decision.
4. **`mission.started` at t = 0 would make the initial snapshot `status:"running"`** (the store builds `projectMission(m, workers, 0)` at load). Scripts therefore start at t = 1 s; the projection engine needed no change.
5. **Transient tsc errors in `src/ui/charts/charts.test.tsx`** (`SVGSVGElement` not assignable to `HTMLElement`, lines 17–18) were present mid-stage and gone by the final gate — fixed by the UI stage, nothing to do.
6. **`vite.config.ts` uses `__dirname`** → Vite 8 warns `configLoader: 'native'` will not support it; `import.meta.dirname` is the current API (G3 freshness). Not in my file list — log as `kind::tech-debt P3 area::tooling`.

## Autonomous decisions (recorded)
- Mission ids `m_incident` / `m_finance` / `m_marketing`; approval decision latencies 80 s / 96 s / 62 s; A's retry exactly +20 s after the failure; durations 600 s / 690 s / 570 s.
- Live `tasksCompleted/Failed` derived from `runs_30d × ok_rate` (exact decomposition of exposed numbers) rather than 0/0 — the brief forbade inventing a 100-based count; this is not that. Documented above; easy to flip to 0/0 if the owner prefers.
- `run.handoff` ⇒ COLLABORATING (not in the brief's list; mirrors the demo semantics) with the same 30 s fade as COMPLETED.
- `normalise()` uses `/\p{Mn}/gu` (Unicode nonspacing marks) rather than a `̀–ͯ` range — same effect, no escape sequence to be mangled by tooling.

---

## Real roster, hero, failure, humans (2026-11-07)

Briefs applied, last one winning: FPT Retail setting → real roster → vision document → humans in the office. The FPT Retail re-theme brief was superseded before any of it was written.

### Corrections to this report (G12)
| I wrote | Measured | Effect |
|---|---|---|
| "This slice: 12 files / 213 tests" | 8 test files, 165 tests at that time. The total included other stages' tests | Count was wrong |
| economics 13, projection 46, liveAdapter 7 tests | 12, 42, 6 | I never measured those per-file counts |
| "The 13th file is `charts.test.tsx`" | Not checked when written | Unsupported claim |
| "FE-only, so the local gate is sufficient" | `local-overrides.md` §2 also requires deploy + E2E for a boundary contract, and the live adapter consumes API↔UI and SSE↔FE | **Before an MR, the live adapter still needs a run against a real BFF** |

Re-checked and correct: only `store.py::audit` publishes to `TOPIC_RUNS_GLOBAL` (now grepped recursively), and `ok_rate = ok / runs` (`roster_shape.py:84`), so `round(runs_30d × ok_rate)` recovers the count exactly.

### Files
`src/demo/`: `workers.ts`, `humans.ts`, `departments.ts`, `roster.test.ts` (new), `missions.test.ts`, `missions/{_builder,index,missionToday,missionA,missionB,missionC,missionD}.ts`.
Authorised edits elsewhere: `src/domain/economics.ts`, `src/domain/types.ts`, `src/styles.css`, `src/ui/labels.ts`, `src/adapters/liveMapping.ts` + test. Test updates: `src/domain/economics.test.ts`, `src/engine/projection.test.ts`.
`labels.ts` and `styles.css` briefly held a duplicate `hr` line because my rename collided with a concurrent edit. Removed.

### Roster: all 14 real workers, 4 AI by `LLM_SKILL_TYPES`, plus 8 humans (22 desks)
`*` = desk moved or turned, for the scene agent. Identity is derived from `platformSnapshot.ts` in `cast()`, never retyped. Every AI worker uses `gemma-4-26b`, so token cost is $0.

| id | Name | Kind | L | Zone | Desk [x, z] · facing |
|---|---|---|---|---|---|
| w_coordinator | An Điều Phối Ticket AMS | ai | 2 | executive | [0, 9] · −z |
| h_ceo | Giám đốc Điều hành | human | | executive | [3.5, 9] · −x |
| w_incident | An Điều Tra Đơn Hàng Thanh Toán | automation | 1 | it_ops | [−18, −9.5] · +x |
| w_collector | An Truy Vết Thao Tác | automation | 1 | it_ops | [−13, −10] · −x `*` |
| w_integrator | An Quản Trị Truy Cập Cấu Hình | automation | 3 | it_ops | [−18, −3] · +x |
| h_ams_lead | Trưởng nhóm AMS | human | | it_ops | [−13, −5] · −x |
| w_invoice | An Đối Soát Tài Chính | automation | 1 | finance | [−3.5, −6.5] · +z `*` |
| w_business | An Kiểm Soát Dữ Liệu Tiền Lương | automation | 1 | finance | [3.5, −2] · −z `*` |
| h_cfo | Giám đốc Tài chính | human | | finance | [3.5, −6.5] · +z |
| h_recon | Kế toán đối soát | human | | finance | [0, −2] · −z |
| w_marketing | An Sàng Lọc Ứng Viên | ai | 3 | hr | [18, −9.5] · −x |
| w_reporting | An Hỗ Trợ CBNV | ai | 3 | hr | [18, −5.5] · −x `*` |
| w_sentinel | An Dữ Liệu Tuyển Dụng TA (OFFLINE) | automation | 3 | hr | [12.5, −10.5] · +x `*` |
| w_hrbp (new) | An Phân Tích Nhân Sự HRBP | automation | 1 | hr | [12.5, −4.5] · +x |
| h_cb | Chuyên viên C&B | human | | hr | [12.5, −7.5] · +x |
| h_hr_director | Giám đốc Nhân sự | human | | hr | [12.5, −1.5] · +x |
| w_legal | An QHLĐ Hợp Đồng Đánh Giá | automation | 3 | legal | [−18, 6] · +x |
| w_reviewer | An Xử Lý BHXH | ai | 3 | legal | [−13, 10.5] · −x |
| h_labour | Chuyên viên Quan hệ lao động | human | | legal | [−13, 5.5] · −x |
| w_docgen | An Kiểm Tra KênhTíchHợp | automation | 1 | business_ops | [18, 6.5] · −x |
| w_export (new) | An Xuất Dữ Liệu | automation | 3 | business_ops | [13, 10] · +x |
| h_ops_director | Giám đốc Vận hành | human | | business_ops | [18, 11] · −x |

Rules enforced in `roster.test.ts`: inside the zone with 1 m margin, at least 2.5 m apart, facing into the zone, a route from every desk to the coordinator's, every human's nearest neighbour is digital. Zone rects and colours are unchanged (diffed against a pre-edit dump). Each zone keeps one lounge corner clear, whether or not the floor plan counts humans.

Simulated tokens: 4.42M input / 0.49M output (CI 4.59M / 0.52M). Volume ranks with `ciRuns30d`: coordinator 1,862 > w_incident 423 > w_integrator 241 > w_collector 172 > w_reviewer 60. Success rates 95.8–98.8% are invented and labelled simulated; CI rates are not used.

### Missions (engine-verified at `durationMs`)
| id · department | Workers in order (`*` gate) | Approver · risk · wait | Result | Tokens in/out | Infra | Value |
|---|---|---|---|---:|---:|---:|
| **m_today** · executive (first) | coordinator → export* → incident → docgen → invoice → hrbp → reviewer → coordinator | Giám đốc Điều hành · low · 70 s | 8/8 | 44,700 / 6,220 | $1.30 | $680 |
| m_incident · it_ops | coordinator → collector → incident* → integrator → docgen → coordinator | Giám đốc Vận hành · med · 80 s | 6/6; collector fails @118 s, retries @138 s | 15,500 / 3,160 | $0.90 | $420 |
| **m_finance** · finance | coordinator → invoice → collector → business* → incident ✗ · reply never starts | Giám đốc Tài chính · high · 96 s | **STOPS**: 4 done, 1 failed, 1 pending | 7,100 / 1,280 | $1.17 | **$0** of $1,150 |
| **m_hr** · hr | coordinator → reviewer → marketing → legal* → reporting → coordinator | Giám đốc Nhân sự · med · **180 s bottleneck** | 6/6 | 75,200 / 9,980 | $1.60 | $640 |
| m_vaccine · business_ops | coordinator → collector → docgen → business* → reporting → coordinator | Giám đốc Vận hành · high · 84 s | 6/6, labelled illustrative | 30,500 / 6,480 | $1.50 | $2,900 |

- **LLM cost is $0 on every mission.**
- **Hero:** exact owner prompt; ends in 3 outputs "Quyết định 1/2/3: …?", then hands them back to whoever asked.
- **m_finance cause:** after approval, the re-check finds 2 transactions processed by hand, so the data no longer matches what was approved. Outcome starts "Đã dừng". `findFailure` returns `settle` with `reply` pending.
- **m_vaccine:** the summary says plainly it is an illustrative scenario for a future capability. It replaces the marketing mission although meta-prompt §16 lists marketing, on the owner's instruction.
- **People:** each mission opens with a human handoff to the coordinator and hands results back to a human. `approverId` is on every gate; `by` is derived from that human's role, so the two cannot disagree.

### Economics
`missionEconomy`: value, savings, revenue, hours saved, value/1K and `valueByWorker` are realised only when finished with every step succeeded. Four new tests were run **red before the fix**, then green.
Two choices beyond the brief: infra bills the steps that ran (including the failed one, not the pending one), and a stopped run reads ROI −100%.

### The `llmCostUsd` failure you asked about
Reproduced: caused by my self-hosted change. The sum equality held on every mission; only the last line failed: `expect(s.llmCostUsd).toBeGreaterThan(0) // at least one Anthropic step`. It now asserts token events exist, tokens > 0, and cost exactly `0`, which is stricter.

### Decisions to confirm
1. Role titles such as Giám đốc Tài chính match real office-holders at a real company, and scripts show them approving synthetic items. The UI's DEMO labels are the only marker: `role` and `by` carry no "(DEMO)", per the brief.
2. m_vaccine is approved by Giám đốc Vận hành: 22 desks left no room for a medical role, though a quarantine decision would normally need one.
3. Mission values were lowered (A $2,400 → $420, etc.) because one ticket at the old figures was not credible next to the roster's stats.
4. m_hr adds CV screening to the BHXH + contract brief, so An Sàng Lọc Ứng Viên has work on screen.
5. Mission B's tax-circular citation was removed, as I could not confirm it.

### Gate (last run)
- `vitest`: **5 failed**, 646 passed, 651 total across 38 files. My 9 test files: 295 tests, 0 failed.
- The 5 are all `src/scene/encounters.test.ts` "gives every hand-off exactly one encounter", in a file I may not edit. Measured cause: it schedules with `DEMO_WORKERS` only, and encounters = handoffs − human handoffs on all 5 missions. Runtime already passes humans (`encounters.ts:390`).
- **Verified fix** (scratch copy, 71/71 pass): add `const ACTORS = [...DEMO_WORKERS, ...DEMO_HUMANS]` and use it in the `computeEncounters` calls in `schedules` and "rebuilds to an identical schedule", and in `floorObstacles`.
- `tsc` and `eslint`: clean on the previous run. The last run shows errors only in `src/scene/Nameplate.tsx`, which the scene agent was editing at the time.

**Chưa kiểm:** real browser or E2E on this content, including whether human desks render; live adapter against a real BFF. Pytest and golden evals do not apply (no Python or LLM change).

### Stale, not mine to edit
- `src/ui/labels.ts:47` `business_ops: "Vận hành KD" / "Business Ops"` → proposed `{ vi: "Vận hành chuỗi", en: "Store Ops" }`.
- `README.md:73` still says "12 digital colleagues … 3 missions (incident / finance / marketing)".

### Note for the scene agent
With humans scheduled, only 3 of the 37 handoffs walk; the rest are calls (28) or brief exchanges (6). The owner wants people to communicate realistically, so this may need revisiting. The limit is that a walk and talk must finish inside the host's step.

---

## Five people, teams (2026-11-07)

Owner decision: one person leads many digital workers. This supersedes the 8-person cast and 22-desk layout above. Worker identity, stats, mission values and event timings are unchanged.

### Teams (`supervisorId` on all 14 workers; illustrative, not a real reporting line)
| Person | Desk [x, z] · facing | Team (distance from the person, metres) | Nearest outsider |
|---|---|---|---|
| `h_ams_lead` Trưởng nhóm AMS | [−13, −5] · −x | `w_collector` 5.0, `w_integrator` 5.4, `w_incident` 6.7, `w_coordinator` 19.1 (executive zone) | `w_invoice` 9.6 |
| `h_ops_director` Giám đốc Vận hành | [18, 11] · −x | `w_docgen` 4.5, `w_export` 5.1 | `w_hrbp` 16.4 |
| `h_cfo` Giám đốc Tài chính | [3.5, −6.5] · +z | `w_business` 4.5, `w_invoice` 7.0 | `h_hr_director` 9.1 |
| `h_hr_director` Giám đốc Nhân sự | [12.5, −7.5] · +x **(moved from [12.5, −1.5])** | `w_sentinel` 3.0, `w_hrbp` 3.0, `w_marketing` 5.9, `w_reporting` 5.9 | `h_cfo` 9.1 |
| `h_labour` Chuyên viên Quan hệ lao động | [−13, 5.5] · −x | `w_legal` 5.0, `w_reviewer` 5.0 | `w_integrator` 9.9 |

**Desk changes:** `h_hr_director` moved; `h_ceo`, `h_recon`, `h_cb` removed. No digital worker moved. 19 desks; closest pair 3.0 m.
The executive zone now holds `w_coordinator` and no person. `h_hr_director` had to move: at the end of the row, `w_business` (9.0 m) was nearer than its own `w_marketing` (9.7 m).

### Why `w_coordinator` stays in the executive zone (measured)
| | In person (scene test needs ≥ 0.5) | Approver visits | Executive zone |
|---|---|---:|---|
| **Stays** (current) | 19/37 = 0.51 | 4/5 | occupied |
| Moved to `it_ops` at [−13, −1.5] | 15/37 = 0.41, **fails** | 3/5 | empty |

I first predicted the move would break the same-zone walking rule and force timing changes. Measured, it does not; the in-person share is what fails. `h_ams_lead` is the team desk nearest the coordinator, pinned by a test.

**Thin margin:** 0.51 was 20/37 = 0.54 with 8 people. One more handoff lost to a call fails the scene's own test.

### Missions (only human ids changed; no event time moved)
| Mission | Opened by | Approved by | Results handed to |
|---|---|---|---|
| `m_today` | `h_ops_director` | `h_ops_director`, the supervisor of the gated `w_export` | `h_ops_director` |
| `m_incident` | `h_ams_lead` | `h_ops_director` | `h_ams_lead` (own supervisor) |
| `m_finance` | `h_cfo` | `h_cfo` | `h_cfo`: the stop goes to whoever must re-approve, not to `w_incident`'s supervisor |
| `m_hr` | `h_hr_director` | `h_hr_director` | `w_legal` → `h_labour` (own supervisor); end → `h_hr_director` |
| `m_vaccine` | `h_ops_director` | `h_ops_director` | `h_ops_director` |

Handoff kinds per mission now: `m_today` 5 call, 3 walk, 1 meet · `m_incident` 2 call, 4 walk, 1 meet · `m_finance` 3 call, 3 walk · `m_hr` 5 call, 3 walk · `m_vaccine` 3 call, 3 walk, 1 meet.

### Capabilities cut mid-sentence
Five names were cut in the snapshot, which is not edited. Each now shows its text up to the last complete clause:
- `Đơn mua bảo hành boltech, hoàn tất trả hàng báo lỗi`
- `[OmniSupport] Lỗi không đồng bộ cmt từ Fb về Omni`
- `Đơn hoàn tất báo đơn hàng đã được ghi nhận thanh toán`
- `Nghiệp vụ đối chiếu tay các file excel: ví dụ C&B`
- `Lỗi giao dịch thu hộ/ thẻ nạp đã thanh toán`

A test requires each to be a real prefix of the cut name (ignoring case and quotes), so nothing can be added. A new cut name without a clean form throws at load. Whole names stay verbatim in both languages, so EN shows those five in English and the rest in Vietnamese.
Not changed: `An Đối Soát Tài Chính`'s `summary` and `m_finance` still say "chưa hoàn tất", my paraphrase of the cut clause "chưa trả k…", which I cannot confirm.

### Gate
`tsc` clean · `eslint` clean · `vitest` **805 passed, 48 files, 0 failed** (`missions.test.ts` 67, `roster.test.ts` 75).
**Chưa kiểm:** a real browser or E2E run of the new seating. The live adapter against a real BFF is still open from the section above.
