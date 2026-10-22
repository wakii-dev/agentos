# Teach a recorded multi-skill workflow end to end — gap analysis

> Input for a spec. Read-only analysis, 2026-10-21. Owner: KhoiPD@fpt.com.
> Code read: `origin/ci` @ `aa9f6bb` (includes MR `feat/v3-tax-recon-onboarding` → `8403570`) and
> `feat/v3-mcp-enablement` @ `c7d40a5` (= ci + 32 commits, unmerged; R-8 recorded submit steps,
> R-13 pre-submit confirmation; the working tree also holds uncommitted TD-0674/0675 files:
> `write_commit_point.py`, `TeachDeviceEffectField.tsx`). Line numbers below are from the MCP worktree
> unless marked `ci:`. "Missing" means: not found by grep or read. Nothing was executed.

## 0. One-paragraph verdict

Most of the **pipe** exists: chat-first teaching on both doors, the "on my machine" step as a `fetch`
skill variant, binding a Cowork recording to a teach step, compiling it to an `edge_dispatch` /
`replay_web` job, parking on `awaiting_login`, turning the downloaded file into a table, merge /
reconcile / report ops, Temporal schedules. The tax-reconciliation MR proved the pipe with a
**synthetic** lane (`device_recon` 24/24), but T-0 (real rules) and T-6 (real outcome with B) are still ⬜.
What is missing is the **teaching loop around a recording**: there is no replay-to-verify, no step list
in Dạy việc, no typed dynamic parameters, no fan-out over a parameter list, no notify that actually
sends, no session pre-check before a scheduled run, no end-of-run chat summary, and no shared live
session between Portal and Cowork. B's gap 4 ("record → replay is one step, not end to end") is
**mostly closed in the pipe** but **open in the UX**: the teach flow composes the DAG, but the person
cannot see, verify or parameterise the recorded steps inside that flow.

## 1. Summary table

| # | Item | Exists | Partial | Missing | Component | Size |
|---|---|---|---|---|---|---|
| G1 | Replay to check a recording is right (teach-time) | Run-time replay on the machine; server-side Mode-B trial for server recordings | Trial marks device steps "not run"; Recording Studio has review only | A one-off **device test replay** from the teach step, with a step-by-step verdict + file preview | Validation · Orchestration | M |
| G2 | List the steps so the user can remove noise | Recording Studio step editor (delete / reorder / login boundary) | Only for `/recording-studio/:skillId`, keyed by `skill_id`; teach-time recordings are provisional (`skill_id` NULL) and not linked | Step list inside the teach device card; noise pre-filter suggestions | Context · Validation | M |
| G3 | Mark a value as dynamic, with a type (date, datetime, enum, text) | Param modes `fixed/runtime/relative`; relative-date descriptors; chat form field types `text/integer/date/enum/boolean` | Studio can bind only `date_from`/`date_to`; teach card edits **fixed string** params; run form guesses date fields by name | A typed param schema per recording (`key, type, format, enum values, required, default/relative`) shared by studio, teach card, run form, schedule, chat form card | Context · Validation | M |
| G4 | Record → replay as one skill in a multi-skill DAG | Device op compiles to `<nid>__device` `edge_dispatch` step ahead of the skill; composer proposes device + merge + reconcile + report + notify | Verified only on a synthetic analysis fixture; UX does not show the device step in the DAG with its steps / params / test status | Teach loop that ends in a verified DAG (see §4) | Orchestration | L (sum of the rest) |
| U1 | Record a download on the e-invoice site | Cowork record from a teach deep link, extension recorder, bind by `teach_session_id + step_key`, read/write effect | Deep link not tried on an installed app (R-4 🟡) | — | Tool · Context | S |
| U2 | Run 3× for 3 localities, 3 logins, from–to dates, 3 files | 3 separate device steps reusing ONE recording with a fixed param each (B OQ-2) | Works only as N copies; dates via run input | **Fan-out (map) over a parameter list**; per-iteration login with **session reset** between accounts | Orchestration · Governance | L |
| U3 | Combine 3 files with filter | `merge` mode `concat` + `expected_parts` fail-closed; `transform`, `derive_column`, `aggregate` | Rules are synthetic until T-0 | Real rule table (T-0) | Tool · Validation | S |
| U4 | Record → replay BI sales detail report | Same as U1 | — | — | Tool | S |
| U5 | Filter / select / merge columns of the BI file | `transform`, `merge` join, `derive_column`, `_key_normalize` | Real rules pending T-0 | — | Tool | S |
| U6 | 1-1 match tax vs sales | `reconcile` (key, normalise, tolerance) + `GET /runs/{id}/reconciliation` | Proven on fixture only | — | Validation | S |
| U7 | Result file to user + summary in chat | `report` op writes csv/xlsx to MinIO; `/runs/:id` page; `run_status` card has `artifacts` | Card shows phase, not a result summary; nothing pushes it when a run ends | End-of-run **result summary** (deterministic numbers + optional narrative) pushed to the chat that started / owns the run | Observability · Context | M |
| U8 | Send summary via FPTChat | `notify` skill type (channel enum incl. `fptchat`); `services/notifications/service.py` FPTChat client; session-alert FPTChat | The composer adds `notify_0` **without a spec** → compiles to `noop`; no operation kind sends a message | A `notify` executor (activity) on the notifications service, with recipients = run owner by default | Tool · Governance | M |
| S1 | Schedule a run | Temporal Schedules (tz-aware cron), NL schedule parser, preview of relative dates, schedule from the activate panel | — | — | Orchestration | — |
| S2 | Check sessions are still alive before a scheduled run | Server-side session gate before `create_run` (vault sessions) + FPTChat alert de-dup; per-step `detectLogin` on the machine | The gate knows nothing about **device** steps; the machine only finds out mid-run | Pre-flight **device session probe** per (device, origin) ahead of the firing | Governance · Observability | M |
| S3 | Session expired → notify user | Cowork OS notification + `LoginPrompt` + "Tôi đã đăng nhập" resume; `awaiting_login` run phase | OS notice only on the Cowork host; no FPTChat / Portal notice for a parked device run | Notify fan-out on `awaiting_login` (FPTChat + Portal inbox), de-duplicated | Governance · Observability | S |
| S4 | Open the login page for the user | Replay opens an active tab and stops on the login page (tab is not closed) | Happens only once the job runs; no "open now" before the schedule | "Open login page" action on the probe result and on the notice | Tool · Governance | S |
| S5 | Concurrent session on AgentOS and Cowork | Same `/teach/*` routes and Intent Gateway on both doors | Cowork can only **create** a teach session; Portal polls recordings only while waiting | Open/resume one teach session on both doors with live sync of chat + draft | Context · Orchestration | M |

## 2. Details per item

### G1 — Replay to verify (dry-run)
- (a) Run-time device replay: `apps/cowork-extension/src/replay.ts:119` (`replay`, login phase skipped via
  `replayStartIndex`, per-step `detectLogin` at :205). Dispatch: `services/runtime/activities/edge_dispatch.py:279`.
  Teach trial: `services/runtime/ai/trial_runner.py:220 run_trial`, `:289 run_real_trial`; server-recording replay helper
  `services/runtime/ai/trial_recording.py:27`. Activation gate requires a trial:
  `services/ui-v2/src/components/teach/teachDraftModel.ts:267-277`.
- (b) No file under `services/runtime/ai/trial*.py` mentions `device`, `placement` or `edge_dispatch` (grep returned none), so
  a device step is never replayed in a trial.
- (c) Missing: a **test replay job** that is not tied to a production run: dispatch `replay_web` for the bound
  recording with sample params, return per-step outcome + the downloaded file + its parsed frame preview
  (`load_download_frame`), and feed it into the trial verdict as `real` evidence for that node.
  `edge_dispatch` needs a `run_id` (`(run_id, step_id)` unique, doc :47-60): either a trial run row or a
  trial-scoped job kind.
- (d) Validation (verdict) + Orchestration (dispatch). Generic: any device step, any recording.

### G2 — Step list / remove noise
- (a) `services/ui-v2/src/components/recording/StepEditorTable.tsx` + `stepEditorModel.ts` (seq renumbering,
  `__login_phase_end` boundary, keeps `_literal` when a date becomes a param) mounted at
  `App.tsx:102-104` (`/recording-studio/:skillId/...`), saved through `recordingApi.updateRecording`
  (versioned, `routes_recording_versions.py`). Device recordings are stored in the same `skill_recordings`
  table, provisional rows keyed by `source_key` (`routes_recording_versions.py:48-61`).
- (b) Nothing in `components/teach/` links to the studio (grep `recording-studio` → only studio pages,
  `RecordingLibraryTable.tsx:31`). The teach card shows "Đã ghi: N bước" only
  (`TeachDeviceStepCard.tsx`, `teachDeviceModel.ts`).
- (c) Missing: the step list inside the teach device card (or a link to the studio that works for a provisional
  recording), plus deterministic noise hints (repeated scroll/focus/hover, clicks without effect, steps after
  the download). Removal must keep the R-13 commit point valid (`write_commit_point.py` recomputes the pause
  point from steps; a removed submit step must re-validate, fail-loud `recording_invalid`).
- (d) Context (what the replay will do) + Validation (re-validate after edit).
- **INV-2 note:** this is a **recording step list**, not an op-chain editor. Op-chain = `skill_spec.operations[]`
  (rules §3.5, ADR `adr-v2-experience-layer-no-opchain-surface.html`). Recorded steps are data of the
  `skill_recordings` row the `fetch`/`tool_call` op points to by `recording_id`. The studio editor already
  exists in ui-v2 for that data. The spec must state this in §Design, reuse `StepEditorTable` (one editor, two
  hosts: studio page and teach card) and must not let it edit `operations[]`.

### G3 — Dynamic params with types
- (a) `services/runtime/recording_params.py:13` modes `fixed|runtime|relative`, relative aliases
  (`TODAY`, `MTD`…); resolution at dispatch `services/runtime/devices/replay_payload.py:110-130`
  (`param_missing` fail-loud); formats from steps `ai/spec_inputs.extract_recording_param_formats`.
  Chat form vocabulary `services/runtime/ai/chat_card_schema.py:84` `FIELD_TYPES = text|integer|date|enum|boolean`.
  Schedules resolve relative dates (`routes_workflows_schedule.py:261-337`). Spec `docs/specs/recording-dynamic-date-params.html`.
- (b) Studio binds only `DATE_PARAMS = ["date_from","date_to"]` (`stepEditorModel.ts:21`). Teach card edits
  `dynamic_params` as `{name: string}` (`device_step.py:122-131` rejects non-strings). The run form guesses
  dates by name (`pages/WorkflowRun.tsx:126-130`).
- (c) Missing: one **typed param declaration** per recording: `{key, type: text|integer|date|datetime|enum|boolean,
  format, enum_values, mode: fixed|runtime|relative|iterate, default}`, picked by "mark this step value as a
  parameter" in the step list, validated in `recording_params.py` (one validator), surfaced as workflow inputs
  with the same type to the run form, schedule and chat `form` card. `datetime` is not in `FIELD_TYPES` yet.
- (d) Context + Validation.

### G4 — record/replay is only one step
- (a) Device op predicate `services/runtime/ai/device_step.py:100`; compile `:135 compile_device_step`
  (`<nid>__device` → `edge_dispatch` `{kind: replay_web, recording_id, dynamic_params}`, steps loaded from DB at
  dispatch, R-5); wired by `ai/spec_workflow.py:695` / `:861 _attach_device_step`. Lane result: `ci:docs/_handoff/tax-reconciliation-onboarding-stage-3-done.md` §2.1.
- (b) The proposal in that lane came from a fixture analysis (`fixtures/device_recon/analysis.json`), not the
  model; golden intent 0.943 < 0.95 (R-2 ❌, TD-0613/0614); R-8/R-9/R-10 wait for T-0/T-6
  (`ci:docs/specs/tax-reconciliation-onboarding.html` Tasks T-0, T-6 ⬜).
- (c) The end-to-end teach loop of §4.
- (d) Orchestration.

### Use-case steps
- **U1/U4 record.** `TeachDeviceStepCard.tsx:42,92` (`coworkRecordLink` → `rai-cowork://record?teach_session_id&step_key`),
  `apps/cowork/src-tauri/src/ipc_links.rs:193`, `ipc_device.rs:557 record_start`, extension `record.ts`;
  bind `POST /devices/recordings` (`routes_device_recordings.py:220`), list per session `:310`, attach `:334`,
  effect `:362` (MCP branch). Read-only download = effect `read` (no pre-submit pause).
- **U2 fan-out.** No map/foreach in `dag_scheduler.py`, `workflow*.py`, `spec_workflow.py` (grep `for_each|fan_out|map_over`
  empty). Today: N device steps share one recording with a fixed param each (lane: `tep_cong_thue_mst_01..03` → one `rec_…`).
  Per-iteration login: `awaiting_login` is per job (`edge_dispatch.py:38`), resume by `POST /devices/jobs/{id}/retry`
  (`supervisor.rs:146-170`). **Risk:** the replay skips the recorded login phase and assumes the browser is
  already signed in; three different accounts on one site share one Chrome profile, so iteration 2 would reuse
  iteration 1's session. Needs an explicit per-iteration "sign out / require fresh login" policy on the param.
- **U3/U5 transform.** `operations/merge.py:4,85-108` (concat with `expected_parts`, join), `transform.py`,
  `derive_column.py`, `aggregate.py`, `_key_normalize.py`. Files from the machine become frames via
  `specs/artifact_data.py::load_download_frame` → `csv_io` (R-7 ✅; xml reader still an OQ).
- **U6 reconcile.** `operations/reconcile.py:1-30`; route `GET /runs/{id}/reconciliation` (lane check).
- **U7 result.** `operations/report.py:50 make_report_key`, `:95` csv/xlsx; `run_status` card
  `chat_card_schema.py:164` (`phase`, `artifacts`). No producer of a result summary pushed on completion found.
- **U8 FPTChat.** `ci:services/runtime/skill_types/__init__.py` `notify` (channel enum `fptchat|email|webhook`, L3);
  `services/notifications/service.py:61 notify`, `:107 notify_group` → `services/integrations/fptchat/client.py`.
  But `ai/_mcp_compose.py:210-215` appends `notify_0` with `config_draft: {}` and no spec;
  `specs/step_vocab.py:42-56` maps a spec-less `notify` to `noop` (`spec_workflow.py:737`); `operations/` has no
  send op; `builder_dsl.py:279` `_adapter_notify` is a preview (`would_send`). So the notify step does not send.
  The only runtime sender is `workers/router.py:27-50` (`FptChatNotifier`) and the session alert in `session_gate.py:124`.

### Scheduling, session check, notify, open login
- **Schedule** — `temporal_schedule.py:29` (tz-aware `ScheduleSpec`), `routes_workflows_schedule.py:182` create,
  `:258` preview dates, `ai/schedule_parser.py`; teach activate panel uses `components/wizard/schedule`
  (`TeachActivatePanel.tsx:11-21,152-163`). A device job of a scheduled run queues for the schedule owner's
  machine until it is online (`edge_dispatch.py:26-28`).
- **Session check** — `session_scheduled_gate.py:1-30,154` runs `session_run_gate.evaluate_session_gate` before
  `create_run` for **vault** sessions; grep `device` in both gate files → 0. On the machine, `detectLogin` runs
  per step (`replay.ts:205`). No probe before the firing.
- **Notify** — Cowork host OS notification + webview notice (`supervisor.rs:146-170`, `ui/LoginPrompt.tsx`);
  run phase `awaiting_login` (`migrations/run_awaiting_login.py`, `chat_card_schema.py:63`). No FPTChat/Portal
  notice for a parked device job found.
- **Open login** — replay creates an active tab (`cdp.ts:213`) and returns `login_required` without closing it, so
  the login page is left open **when the job runs**. Nothing opens it ahead of a schedule.

### Concurrent AgentOS + Cowork
- Cowork teach uses the same routes (`apps/cowork/src/ui/TeachPanel.tsx:1-15`: `/teach/from-requirement`, `/teach/{id}/chat`,
  `/teach/{id}/activate`) and the Intent Gateway (`services/runtime/intent/`). Cowork links back to the Portal
  session (`cards.ts:190-193`). Gaps: Cowork only **creates** a session (no open-by-id, `TeachPanel.tsx:42-158`);
  Portal refreshes device recordings only while waiting (`useTeachDeviceSteps.ts:51`); chat turns are not pushed
  to the other door. Needs: open the same `teach_session_id` on both, a session event stream (SSE) with the
  reducer (`teachReducer.ts`) as the only writer on the Portal side.

## 3. Generic modelling — "run a recorded skill N times with different parameters"

Not a tax feature. Model it as **one device skill + a parameter set + a map step**:

1. **Param declaration (Context).** The recording declares typed params (G3). A param can be bound per
   iteration: `mode: iterate`.
2. **Parameter set (Context, data).** A small table `[{locality: "Hà Nội", account_hint: "…"}, …]` held on the
   skill config (or a dataset), edited in the teach card / chat form card — never in code. Secrets are not part of
   it: login stays a human step (B OQ-3).
3. **Map step (Orchestration).** New generic step kind `map` in the workflow DSL: `{over: <param set ref>,
   body: <device step>, collect: concat|list, concurrency: 1}`. Compiled by `spec_workflow` into N child
   `edge_dispatch` jobs with stable ids `<nid>__device[i]` so `(run_id, step_id)` stays unique and retries are
   idempotent. Concurrency 1 by default for device steps (one browser, one person). Output = list of frames
   → `merge concat` with `expected_parts = len(set)` (fail-closed if an iteration is missing).
4. **Per-iteration login (Governance/HITL).** Param-set row may carry `login: fresh|reuse`. `fresh` → the job
   clears the origin's session (or uses a separate tab context) before replay and parks on `awaiting_login`
   with the row label ("Đăng nhập cho: Đà Nẵng"). Never stores credentials.
5. **Typed run-time values.** `date_from/date_to` are workflow inputs (type `date`, or `relative` for a schedule)
   shared by every iteration; per-row values come from the set.
6. Keep B's earlier OQ-2 ("3 separate steps, no loop") as the **fallback** that already works. The map step needs
   B re-approval because it reverses OQ-2.

## 4. Target flow (architecture sketch in words)

1. **Teach chat** (Portal or Cowork, one `teach_session_id`, Intent Gateway `teach`): the person describes the
   process; the composer proposes skills through `op_to_skill`: device steps (`fetch`, `source: recording`,
   `access_method: device_recording`), `merge`, `transform`, `reconcile`, `report`, `notify`.
2. **Record** each device step from the card → Cowork records in a new tab → binds by
   `teach_session_id + step_key`; reuse one recording across steps.
3. **Step review** in the same card: the recorded step list (shared `StepEditorTable`), noise hints, login boundary,
   read/write effect, delete/reorder → new recording version.
4. **Dynamic params**: mark a step value as a typed param (date/datetime/enum/text/integer); choose fixed,
   run-time, relative (schedule) or iterate (+ parameter set).
5. **Replay verify**: "Chạy thử bước này" dispatches a test replay on the person's machine with sample values →
   per-step result, downloaded file, parsed table preview → stored as trial evidence for that node.
6. **Compose DAG**: device step (or map over it) → merge → transform rules → reconcile → report → notify,
   edited through the existing business form (form Đặc tả), not an op-chain editor.
7. **Dry-run** the whole team: device nodes use their verified replay (or run live), the rest runs on real
   frames; the activation gate requires a pass.
8. **Activate** with owner + schedule (Temporal Schedule, relative dates).
9. **Before each firing**: device session probe per (device, origin); dead → notify (Cowork + FPTChat + Portal
   inbox), "open login page" on the machine, the run waits (`awaiting_login`) rather than failing.
10. **Run**: device jobs (login parks per iteration) → files → frames → merge/reconcile/report → result file in
    MinIO → `run_status` + result summary pushed to the owner's chat → `notify` sends the summary via FPTChat.

## 5. Risks

- **Per-case drift.** `services/runtime/activities/tax.py` + `services/domain/tax_reconciliation` (ChainRegistry,
  `_CHAIN_ALIASES`) is a legacy per-case domain. Rules §3.2: none of the work above may route through it; tax
  stays a test fixture.
- **Shared browser profile across accounts** (U2): silent wrong-account download. Needs fail-loud account check
  (e.g. a recorded `read_text` of the signed-in tax code compared with the row) — Validation.
- **Replay fragility** on real sites (selectors, captcha, slow pages); the synthetic lane does not prove it. T-6
  on a real machine is the only evidence.
- **Reversing B's OQ-2** (no loop) needs explicit re-approval.
- **Notify at L3** is a write: sending FPTChat to anyone but the run owner should go through the governance gate.
- **Two editors for recorded steps** if the teach card builds its own list instead of reusing `StepEditorTable` (DRY).
- **Intent golden below gate** (0.943, TD-0613/0614): "run / teach / status" from chat can still misroute.
- **Unmerged MCP branch** owns the device-step files (`teachDeviceModel.ts`, `TeachDeviceStepCard.tsx`,
  `write_approvals.py`, extension `record.ts`/`steps.ts`); a new spec must stack on it or wait for its merge.
- **Size budgets**: `TeachDeviceStepCard.tsx` is 167 LOC and `edge_dispatch.py` 454 LOC; adding the step list,
  params and test replay requires splitting (rules §6.2).

## 6. Proposed phasing

| Phase | Scope | Exit evidence |
|---|---|---|
| P0 | Finish tax-recon T-0 (real rules) + T-6 (real run with B) using the current 3-step model; merge MCP branch | T-6 minutes in the handoff; R-8/R-9/R-10 ✅ |
| P1 | G2 + G3: step list in the teach card (reuse `StepEditorTable`, provisional recordings), typed param schema (+ `datetime`) used by studio, teach card, run form, schedule, chat form | vitest + pytest on `recording_params`; Playwright teach lane edits a step and a date param |
| P2 | G1: device test replay + trial evidence; activation gate counts it | kind lane: test replay pass/fail per step, file preview |
| P3 | U8 + U7 + S3: `notify` activity on `services/notifications` (FPTChat), result summary to chat, `awaiting_login` notice fan-out | lane asserts one FPTChat send (stub receiver), summary card |
| P4 | S2 + S4: device session probe before a firing + "open login page" action | lane: expired session ⇒ notice before the run, run parks, resumes |
| P5 | U2: `map` step + parameter set + per-iteration fresh login (needs B to reverse OQ-2) | lane: 3 iterations, 3 logins, `expected_parts=3`, wrong-account check fails loud |
| P6 | S5: one teach session open on Portal and Cowork with live sync | two-door E2E on one `teach_session_id` |
