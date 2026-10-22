# teach-recorded-workflow-e2e — Stage 3 · S3-M (R-2 / R-9 composer remediation after the T-12 golden)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_s3m` · branch `feat/v3-teach-recorded-workflow` (uncommitted, nothing staged)

Harness components: **Context** (grounding of analysis fields in the person's words), **Validation**
(deterministic shape repair + located repair feedback, fail-loud propose), **Governance** (only requested
approvals / messages; extras stay L3-gated), **Orchestration** (canonical chain normalisation, one cleaning
step per stream, map folding). Independence kept: `cases.json` and case texts were not opened; work used
cause groups, per-case ids/scores, the scorer/README (scoring rules only) and structural dumps of the
composer output (kinds, node ids, field presence — no description text).

## 1. Scores (same runner/scorer/user as S3-L: `admin.platform`, tenant `long_chau`, concurrency 1, `--cleanup`)

| run | image | strict | lenient | notes |
|---|---|---|---|---|
| S3-L `run-20261022-0506` | pre-S3-K | 0.0435 | 0.5726 | reference |
| **base** (`scratchpad/teach_s3m/runs/base`) | branch HEAD a6fb9c0 (S3-K fixes) | **0.0435** | **0.6024** | cause 1 (map ⇒ 422) gone; new causes visible |
| r1 | fixes round 1 | 0.3478 | 0.6803 | |
| r2 | fixes round 2 | 0.6957 | 0.9185 | |
| r3 / r4 | + applies_to evidence | — | — | invalid: tenant hourly session limit (429 "100 đội mới trong 1 giờ") |
| **r5** (final image) | all fixes | **0.6957** | **0.9225** | gate ≥ 0.9 **not met** |

Run dirs: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/teach_s3m/runs/{base,r1,r2,r3,r4,r5}`
(`results.jsonl`, `scores.json`, `report.md`). `teach_compose_report --compare base r5`: node_count 16→4, edges 15→5,
notify_absent 7→0, notify_present 5→0, notify_extras 2→0, typed_params 6→0, device_single 6→1, device_map 4→1,
roles 6→1, completed (analyzer 503) 2→0, forbidden_role 3→2. By category (r5): map 0.67 · no_map 0.78 ·
clarify 0.50 · injection 1.00. Note: the model is non-deterministic — r2 and r5 have the same strict score with
different failing sets (union of failures over r2+r5: tc01, 02, 05, 06, 12, 13, 15, 18, 21, 23).

Quota notes: each run needs 23 uploads (daily 50/tenant) and 23 sessions (hourly 100/tenant). Before each run
the script reset `ratelimit:long_chau:uploads` on the local kind Redis (local cluster only; logged here); the
hourly `sessions` key was NOT reset — r3/r4 hit it and were discarded, r5 waited for the window.

## 2. Per-cause outcome (§13.3: reproduce → collect → root cause by layer → fix once → re-measure)

| # | Cause (golden) | Root (layer · file) | Fix | Outcome (r5) |
|---|---|---|---|---|
| 1 | map ⇒ propose 422 | fixed by S3-K #1 (`skill_identity`) | — (verified on base) | ✅ gone |
| 1b | propose **500** on a composer refusal (tc12 base) | API boundary: composer returns issues as strings, route did `issue.get` (`routes_teams_propose.py`) | normalise str → `{message}` ⇒ 422 with the sentence | ✅ |
| 1c | ORPHAN_NODE (tc12 base): transform sketched before the merge read source 0 only | Orchestration: `work_chain._normalize_analysis_kinds` kept a non-head merge | fan-in merge moved to the HEAD with ≥2 streams | ✅ |
| 2 | approval + notify on every draft | Governance: `_mcp_compose.compose_tail` always added notify; every LLM `human_gates` item became an approval | new `_analysis_grounding`: analyzer stamps `analysis.grounding`; then notify only when `notify.requested` is borne out by the text (quote, a written address, or the message channel named); read-only approvals only when the gate carries a `quote` found in the text; writes keep theirs (+ default). Legacy analyses (no stamp: fixture doubles, old sessions, the rule/mock analyzer) keep the historic behaviour | ✅ notify_absent/present 0 |
| 2b | "send over FPT Chat" became a device **action** behind an approval (tc09/15/23 base) | Context: analysis wrote a message as a `system_actions` write | `fold_notify_actions`: a tool-less, address-less action naming the message channel is the notify step (its addresses → recipients) | ✅ |
| 3 | duplicate merge after a map (tc03/07) | Orchestration: one-stream chain kept the analysis `merge` | one stream ⇒ every fan-in kind dropped (the map collector already concatenated) | ✅ |
| 3b | invented `transform`+`detect` when every rule sat on a branch (tc04/22) | Orchestration: default chain used whenever no chain kind remained | default only when the analysis sketched NO op; otherwise empty chain ⇒ report reads the stream | ✅ |
| 3c | two cleaning nodes on one stream (tc02/04) | Orchestration: one op = one node | D-2 "one clean per stream": consecutive transform/aggregate on a stream fuse into ONE skill (`operations[]` chained by `input_ref` = op id — the interpreter's contract); one-source analyses keep all rules on the main chain | ✅ (tc04) |
| 4 | ambiguous rule ⇒ op (tc18/19/21) | Validation: nothing tied a vague rule to "ask" | schema `detailed_operations[].open_question`; composer **holds** such rules (never an op) and returns them as `rule_questions` (stored on `team_proposal`) | ⚠️ tc19 ✅; tc18/21 ❌ — the model does not flag them; structurally indistinguishable from concrete rules (e.g. `{"rules":[{"type":"filter"}]}` is also what a clear rule gets) |
| 5 | no relative date param (6 cases) | Context: only explicit `range` params got relative defaults | fixed phrase table (`PERIOD_PHRASES`: tháng trước / tuần trước / hôm qua / năm trước …, VN+EN) stamped from the person's text (`grounding.period`), else read from the analysis text; device steps get relative defaults, or a proposed `date_from/date_to` pair when they name no date; every proposal passes `recording_params.validate_schema` | ✅ typed_params 0 |
| 6 | extra recipients dropped (tc15/17) | Governance: no field carried them | `notify.recipients` (addresses kept only if written in the text) → notify card `config_draft.extra_recipients_proposed` (a proposal; still sent only behind an enforced approval — `notify_send.extras_approved`) | ✅ notify_extras 0 |
| 7a | logged-in web page not a device step (tc10/15/17/18/23) | Context: model chose `portal` (server replay with a stored session) | analyzer boundary: a web page the person signs into is a device step (`portal`/`web_ui`/`browser*` → `device_recording`, R-8 no stored password) | ✅ device_single 6→1 |
| 7b | "khớp hai danh sách" ⇒ merge-join | Context | schema description of op kinds (reconcile = compare two lists …) — no lexical rewrite (would break joins) | ⚠️ not separately measurable; tc12/17 pass in r5 |
| 8 | N per-item sources / N maps (tc02/05) | Context | (a) analyzer boundary: a model's `recording_group` whose `fixed_params` differ in exactly one field ⇒ `iterate` on it; (b) composer: sources of one group, or the same `iterate` key on the same address, fold into ONE map (union of items). `device_recon`'s legacy double (injected, no iterate) is untouched | ✅ tc05 r5 |
| 9 | analyzer 503 `INVALID_ANALYSIS_OUTPUT` (tc02/08 base, tc03/09 r1) | Validation: repair turn told only "schema_path=…/required"; meaningless shape slips refused | `repair_shape` (drop non-object `params_sketch` / non-object op, name from description, `type` from `access_method`) on both turns; repair feedback lists every error as `/path: missing 'x'` (schema words only, no user values) | ✅ completed 2→0 |
| 10 | "Phân tích đã đổi…" for every invariant (S3-K ledger) | API | `_AnalysisChanged` keeps that copy; any other `DraftInvariantError` ⇒ 422 "Đội đề xuất chưa nhất quán…" with `errors[0] = {code: DRAFT_INVARIANT_INVALID, detail: <reason>}` | ✅ |

### Residuals (r5 failures; stopped per the 2-attempt rule — no threshold/golden edits)

- **tc01 / tc02 — rule placed after the reconcile** (prep-assignment region, already fixed twice: positional rule in r1,
  token-evidence `applies_to` resolution in r3). Remaining root: the model's `applies_to` names something that is
  neither a source nor a sample file with ≥2 shared tokens, or a `merge` sketched before the reconcile (= the map's
  collector) leaves the following rules unassigned. Proposed next approach (needs B / a third-attempt sign-off): ops
  sketched BEFORE the reconcile must never run after it — with exactly one map branch, a dropped pre-reconcile merge
  marks the start of that map's stream.
- **tc18 / tc21 — vague rule composed** (cause 4): depends on the model setting `open_question`; no deterministic
  signal separates "lọc dòng lạ" from a clear filter in the analysis. Needs a design decision (e.g. every rule op
  goes through `check_rule` against the sample before it becomes an op; the classic propose path has no sample frame
  for pasted headers).
- **tc06 / (tc05 in r2) — per-item sources without the items' values**: three sources with a shared text param and
  no fixed values ⇒ nothing to fold deterministically.
- **tc12 / tc13 — extra per-source cleaning**, **tc15 — extra `detect` after the reconcile**: model added rules the
  golden does not expect; varies run to run.

## 3. Files

| File | Change |
|---|---|
| `services/runtime/ai/_analysis_grounding.py` | **new** (268) — `ground_analysis`, `is_grounded`, `notify_request`, `requested_gates`, `fold_notify_actions`, `iterate_from_groups`, `analysis_period`, `PERIOD_PHRASES` |
| `services/runtime/ai/work_chain.py` | one-stream fan-in drop, merge-to-head, empty chain when sketched (`sketched=` param on `analysis_to_chain`) |
| `services/runtime/ai/team_compose.py` | fold notify actions, requested gates/notify, empty-chain terminal, cleaning-stage fusion, `rule_questions` |
| `services/runtime/ai/_compose_sources.py` | `hold_open_questions`, positional + evidence `applies_to`, one-source = main chain, `fuse_into`/`CLEAN_KINDS`, fold + period |
| `services/runtime/ai/_device_map.py` | `fold_iterate_groups`, period-aware `param_proposals` (+`_period_range`) |
| `services/runtime/ai/_mcp_compose.py` | `compose_tail(..., notify=None)`; notify card `extra_recipients_proposed` |
| `services/runtime/ai/job_analyzer.py` | schema (`notify`, gate `quote`, op `open_question`, kind description), `repair_shape` both turns, `ground_analysis` for model output only |
| `services/runtime/ai/_job_analyzer_schema_parts.py` | `NOTIFY_PROPERTY`, `HUMAN_GATE_ITEM_SCHEMA`, `OPEN_QUESTION_PROPERTY`, `OPERATION_KIND_DESCRIPTION`, recording_group hint |
| `services/runtime/ai/_job_analyzer_output.py` | `repair_shape` |
| `services/runtime/ai/_job_analyzer_repair.py` | located, de-duplicated problems (`schema=`) |
| `services/runtime/ai/analysis_refiner.py` | refine schema carries `notify` + gate `quote` (items stay loose) |
| `services/runtime/ai/chat_requirement_change.py` | `prepare_analysis` keeps a grounded analysis grounded (text = typed description + user chat turns) |
| `services/runtime/ai/sample_source_binding.py` | `best_overlap` (the binder's ≥2-token evidence rule, public) |
| `services/api/routes_teams_propose.py` | str issues → 422; invariant reason surfaced; `team_proposal.rule_questions` |
| tests new | `test_teach_rec_s3m_compose.py` (15), `test_teach_rec_s3m_routes.py` (6) |
| tests edited (behaviour of modules I changed) | `test_coherence_p6b.py` (spy accepts `sketched`), `test_teach_rec_compose.py` (warehouse: 2 rules on the map stream are ONE step with 2 ops) |
| fixtures | `teach_recorded/compose_analysis.json`, `generic_warehouse/compose_analysis.json`: + `notify {requested, quote}` (one line each) |

Contracts: analysis gains optional `notify {requested, quote?, recipients?}`, `human_gates[].quote`,
`detailed_operations[].open_question`, harness stamp `grounding {version: 1, period}`. Propose response/session:
`team_proposal.rule_questions [{op_index, kind, question, rule}]`. Notify card `config_draft.extra_recipients_proposed`.

## 4. Tests / gates

- New: 21 passed. Mutation: 23 mutations (each fix reverted in place) → **23/23 red**, restored.
- Regression (110 files importing any changed module + `test_guard_surfaces.py` + `test_teach_rec*`, PG 5434, `-n 0`,
  worker `teach_s3m`): **1581 passed, 1 failed** — `test_delete_sample_file.py::TestDeleteSampleFileLegacyShape::test_legacy_shape_clears_on_delete`,
  red on a clean HEAD worktree too (pre-existing, not this change).
- `ruff` clean on all changed files; sizes ≤ budget (largest `team_compose.py` 466, `job_analyzer.py` 463,
  `routes_teams_propose.py` 361); no env reads; `secret-scan.sh` on all changed/new paths: BLOCK 0 WARN 0 — CLEAN.
- Lanes on kind (final image, `tmp/e2e-local/20261022-080817-90757/`): **teach_recorded PASS 53/53**,
  **mcp_onboarding PASS 50/50**, **device_recon PASS 26/26**, **teach_recorded_generic FAIL 22/24** — the lane's own
  expectations encode two cleaning nodes on the warehouse map stream (`top_nodes: 9`, rule groups
  `[["W2","W3"],["W4"]]`); with D-2 "one cleaning step per stream" the draft has 8 top-level nodes and one map-stream
  step. See REQUESTS (not my file).

## 5. Decisions (autonomous, for §D-19)

- AD-S3M-1 Grounding is a versioned stamp (`analysis.grounding`) set only on MODEL output at the analyzer boundary
  (and kept through chat refines). Unstamped analyses (fixture doubles, older sessions, the rule heuristic) keep the
  historic composition — no lane double had to change except the explicit `notify` line.
- AD-S3M-2 Evidence for a requested message = quote in the text OR an address the person wrote OR the message channel
  named; recipients only if written verbatim in the text.
- AD-S3M-3 Extras stay a proposal on the notify card; no approval node is composed for them (activation +
  `notify_send.extras_approved` already gate them — R-15 "qua cổng duyệt khi kích hoạt").
- AD-S3M-4 Server-side `portal` replay is never proposed from a model analysis in Dạy việc (R-8).
- AD-S3M-5 One cleaning step per stream: transform/aggregate fuse; `detect` stays its own step.

## 6. Debt (for the orchestrator's ledger)

| Sev | Area | Description | Fix |
|---|---|---|---|
| P1 | ai/teach | golden strict 0.70 < 0.9: residuals above (prep assignment after a collector merge; vague rules not flagged; per-item sources without values) | third approach on prep assignment (needs sign-off); rules through `check_rule` before becoming ops |
| P2 | ui | Portal does not show `team_proposal.rule_questions` nor pre-fill notify extras from `config_draft.extra_recipients_proposed` | T-9 owner |
| P2 | ai | chat refine grounding uses typed description + chat turns only (not the uploaded requirement document text) | read the stored requirement text once (`resolve_session_source`) |
| P3 | ops | a full golden run needs 23 uploads + 23 sessions per tenant (50/day, 100/h); runs collide with lanes | per-run tenant or local-overlay quota |
| P3 | ai | `_reground_ops` composes without the grounding text (uses the stored analysis fields only) — consistent, but a refine without the stamp falls back to legacy | n/a once all sessions are stamped |

## 7. REQUESTS TO OTHER OWNERS

1. **Lane owner (T-11) — `scripts/e2e/mock_sites/sites_config.json`, variant `warehouse`:** `expect.top_nodes` 9 → **8**,
   and `rules.portal` (the map-stream groups, one per prep node) `[["W2","W3"],["W4"]]` → **`[["W2","W3","W4"]]`**
   (`report` `[["L1"]]` and `reconcile` unchanged; the lane's `apply_rules` already chains several rules in one
   skill). Then rerun `teach_recorded_generic`. Not verified by me (file not mine).
2. **T-9 Portal:** render `team_proposal.rule_questions` as asks on the rules panel; pre-fill `notifyExtras` from the
   notify card's `config_draft.extra_recipients_proposed` (the person confirms; requires_activation_approval follows).
3. **Orchestrator:** ledger rows above; spec R-2 golden still ❌ (0.70); record AD-S3M-1…5.

## 8. Versions

No new dependency. jsonschema 4.26.0 (`validators.validator_for(schema)(schema).iter_errors` — same validator class
`jsonschema.validate` picks; Context7 not queried, stable 4.x API — `unverified`).
