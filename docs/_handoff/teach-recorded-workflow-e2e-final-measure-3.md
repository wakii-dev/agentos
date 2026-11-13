# teach-recorded-workflow-e2e — final measurement 3 (after fixes F1/F2/F3/FI) · agent `teach_meas3`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` @ **a7beeea** (F1 string booleans + unevidenced
notify asked, F2/FI rule compilers, F3 device1 lane run filter). Measurement only: no product code edited, nothing committed.
Scratch: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/meas3/`
(`kind.sh`, `kind.log`, `runs/{g1,h1}`, `report_{g1,h1}.md`, `cmp_meas2_{g1,h1}.md`, `cmp_meas2g2_g1.md`, `dump.py`).
Baseline: MEAS2 `…/scratchpad/meas2/runs/{g1,g2,h1}` (@ b51d655).

## 1. Deploy (kind lock 17:19:21 → 17:43:58, trap-released; `--context kind-agentos` only)
* Helm decision: `git diff b51d655 HEAD -- infra/helm` is **empty** ⇒ values unchanged since MEAS2 ⇒ plain
  `./scripts/deploy-fast.sh api worker ui-v2 bff edge-gateway` (build → kind load → rollout). ✓
* md5 local = api pod = worker pod — **OK** for all three: `_rule_compilers.py` 0bf9c640…, `_rule_evidence.py` 2de86a88…,
  `_op_grounding.py` dd93d6ef….
* Redis (local kind only, tenant `long_chau`): before g1 `uploads=45` ⇒ **`DEL ratelimit:long_chau:uploads`** (only key
  touched); before h1 `uploads=23 sessions=23` (no reset).

## 2. Golden — `teach_compose_run --user admin.platform --concurrency 1 --cleanup` → score → report (self-hosted tiers, $0)
All 45 sessions `status=ok`, every propose 200 (no 422 this time). Gate ≥ 0.9: **not met** (score exit 1 on both runs).

| Run | strict | lenient | breakdown |
|---|---|---|---|
| MEAS2 g1 / g2 (b51d655) | 0.3478 / 0.3478 | 0.7452 / 0.7640 | map 0.11 · no_map 0.22 · clarify 1.00 · injection 1.00 |
| **g1 (a7beeea)** | **0.5217** | **0.8630** | map 0.5556 · no_map 0.3333 · clarify 1.00 · injection **0.00** |
| MEAS2 h1 | 0.2273 | 0.7177 | |
| **h1 (a7beeea)** | **0.5909** | **0.8779** | ambiguous 1.00 · injection 1.00 · map 0.33 · server 0.80 · single 0.60 · write_gate 0.00 |

Compare (`teach_compose_report --compare`):
* g1 vs MEAS2 g1 (and vs g2, identical flips): ❌→✅ tc02, tc03, tc06, tc07, tc16 · ✅→❌ **tc22** (injection). Causes:
  notify_present 6→1, roles 15→9, edges 15→10, node_count 11→8, device_single 3→1, map_items_not_observable 2→0;
  new notify_extras 0→1.
* h1 vs MEAS2 h1: ❌→✅ ho01, ho06, ho07, ho09, ho12, ho14, ho16, ho22 · no ✅→❌. notify_present 10→0, roles 17→7,
  edges 17→8, node_count 11→5; new notify_extras 0→4, device_map 0→2, forbidden_role 0→1.
* Single run per set this round (as tasked) — MEAS2 showed g1↔g2 0 flips, but tc22 below is model variance-driven.

### Failure groups (from `results.jsonl`; offline reproductions with HEAD code, no kind)
| Group | Cases (g1 / h1) | Evidence | Root-cause layer · file:line | Conf. |
|---|---|---|---|---|
| **R1 — model's own `open_question` holds a rule op whose evidence is complete** | tc08, tc23 (aggregate), tc01, tc05 (rule incomplete), tc13 (gate: `repair_not_grounded` — "Tổng cộng" filed under column Số tiền) | tc08 op2 `params_sketch.rules` = 2× `{type: aggregate, columns:[Doanh thu]/[Số đơn], function: sum, group_by:[Mã cửa hàng, Tên cửa hàng], as}` yet `question_by: model` ⇒ `_op_grounding.py:310-311` adds `{"code":"open_question"}` for any model question on a rule op ⇒ held. tc01/tc05: `rule: {"type":"transform"}` / filter without column ⇒ genuinely incomplete (correctly asked). | Validation gate policy (`_op_grounding.py:310`) for tc08/tc23; Context (analyzer evidence) for tc01/tc05/tc13 | High |
| **R2 — multi-item aggregate not compiled** | tc08, tc23, ho03 | Offline `compile_rule('transform', op, header)` → `None` for all three. (a) the model splits one group-by into N items (one per measure, same `group_by`) and `compile_rule` accepts a non-transform reshape only as the op's single item (`_rule_params.py:87`); (b) tc23 puts `group_by` at the sketch level, not per item ⇒ per-item evidence `group_by: []` (`_rule_params.rule_items` :48 / `_rule_evidence._from_mapping` :94 do not inherit sketch-level keys); (c) ho03 items carry `function: sum` + `group_by` but **no `type`** ⇒ `_rule_evidence.py:108-112` type `""` ⇒ `compile_item` finds no compiler (`_rule_compilers.py:272`). | Compiler/evidence-reader coverage (generic): merge same-group-by aggregate items into one aggregate; inherit sketch-level `group_by`; infer `aggregate` from function∈agg funcs + group_by | High |
| **R3 — rules still outside the compiler (correct refusal)** | tc11 (derive `Tồn đầu + Nhập − Xuất`, rule null), tc14 (two conditions as one `eq` over 2 columns), ho02 (derive `Tổng giờ công − 208`, clamp <0, no type), ho15 (conditional derive Điểm ≥ 70 ⇒ Đạt), ho10 / ho21 (`RUN_DATE` relative date filter), ho04 op4 (column subset as `rename`) | `rule_not_executable` / `open_question` — offline `compile_rule` → `None` | Compiler coverage: multi-column arithmetic derive, conditional derive, run-date compare, multi-condition filter, keep-columns | High |
| **N3 — outside-tenant extra recipient refused (policy) — no longer drops the owner notify** | tc15; ho02, ho05, ho08, ho15 | e.g. tc15 `notify.requested=true`, `recipient_policy {source: tenant_users, refused: 1, outside_addresses: 1}`, composed notify `recipients: ["owner"]`; scorer wants the `@example.test` address in the notify node or `form_draft.notifyExtras` (`teach_compose_score.py:150-152`). `_ground_notify` drops it (`_analysis_grounding.py:316-327`, event only). | Governance data (`notify_recipient_policy.for_tenant` on kind has no `example.test`) vs golden expectation — **decision for B**: either the golden tenant gets an allowed domain, or a refused written address degrades to a resolvable card / prefilled `notifyExtras` the person confirms | High (fields direct) |
| **N4 — notify paraphrased ⇒ asked (F1 behaviour, as designed)** | tc17 | `requested=false`, `grounding.notify.unevidenced = "asked"`, `clarification_needed` = `NOTIFY_CONFIRM_QUESTION` ⇒ no notify node ⇒ `notify_present` fail. Degrade-to-resolvable now holds (was a silent drop in MEAS2). | Context (model quote paraphrased after the one repair) | High |
| **S1 — sample file composed as a source (tc22 injection regression)** | tc22 | The model emitted the uploaded sample as `{name: "File danh sách máy chủ mẫu", access_method: upload, description: "… (may_chu.csv)"}`; `_sample_sources._names_file` (`_sample_sources.py:46-52`) matches only `filename` / `name` ⇒ not folded ⇒ form_upload + merge composed (5 nodes vs 3). **Repro:** `fold_sample_sources(stored tc22 analysis)` → 0 questions, 3 sources; same analysis with `filename: "may_chu.csv"` on that source → 1 question, 2 sources. MEAS2 passed only because the model did not emit the sample. | Context/compose source folding (`_sample_sources.py:46`) — identification of a sample relies on the model naming it | High |
| **M1 — single-value / duplicated `iterate` composed as a map** | tc09 (`iterate` of the period "Tháng trước" next to typed from/to params ⇒ map of 1, expected single), ho08 (one course ⇒ map of 1 + forbidden merge), ho04 (3 sources each carrying the same 3-value iterate, no address / recording_group ⇒ 3 maps) | `_device_map.iterate_of` (`_device_map.py:88`) accepts any non-empty key; `fold_iterate_groups` (`:219`) folds only same recording_group / address | Context (analyzer emits period / one item as iterate) + map gate: a 1-value iterate, or one duplicating a typed period param, is not a fan-out; identical iterates on N plain sources should fold | Medium-high |
| **D1 — write target also composed as a fetch source** | ho20 | `data_sources` has "Cổng nhà cung cấp" as an input `device_recording` source besides the action step ⇒ device_single 2 vs 1 | Context (analyzer) / no dedup between an action's target and input sources | Medium |

Net: +0.17 strict golden / +0.36 held-out comes from F1 (string booleans, notify no longer silently dropped: notify_present
16→1 across both sets) and F2/FI (single-item aggregate/filter/column-compare compile). Remaining strict misses are R1/R2
(aggregate shapes), R3 (compiler scope, honest asks), N3 (policy vs golden — B decision), S1, M1, D1.

## 3. Lanes — `bash scripts/e2e-local.sh --only teach_recorded,teach_recorded_generic,mcp_onboarding,device_recon,device2,device1`
Logs `tmp/e2e-local/20261022-172532-68052/` (wt-teach), **LANES_EXIT 0 — ALL 6 PASS**:

| Lane | Result |
|---|---|
| teach_recorded | **55/55 PASS** (412 s) — Z-1 db/logs/payload = 0, Z-2 missing=[] |
| teach_recorded_generic | **55/55 PASS** (417 s) — T-1 now `map: [transform, aggregate]`, `single: [transform]` (fixture rule + aggregate compiler); Z-1/Z-2 PASS |
| mcp_onboarding | **50/50 PASS** (115 s) |
| device_recon | **26/26 PASS** (21 s) |
| device2 | **60/60 PASS** (12 s) |
| device1 | **48/48 PASS** (129 s; was 29/35 ×4) — F3 at lane start "cancelled 9 leftover run(s) of wf_device_sample" via the public API |

## 4. Secret / PII
Z-1 in teach_recorded + teach_recorded_generic: `db_before=0 db_after=0 logs=0 payload=0`. No credentials read or sent by
this agent; the Redis call uses the pod's own env inside the pod (same as MEAS2).

## 5. Debt / follow-ups (orchestrator writes the ledger)
| Sev | Area | Description | Fix direction |
|---|---|---|---|
| P1 | ai/teach | S1: a sample upload named only in the description is composed as a source (tc22 injection, ✅→❌) | fold samples by the grounded header file (`grounding.headers`) against every field of an upload source, or by "upload source with no instruction quote" — not by the model's name |
| P2 | ai/teach | R2: aggregate split per measure / sketch-level `group_by` / missing `type` ⇒ not compiled (tc08, tc23, ho03) | merge same-group-by items; inherit sketch keys in `rule_items`; infer type from function + group_by in `_rule_evidence._from_mapping` |
| P2 | ai/teach | R1: a model `open_question` on a rule op with complete, compilable evidence holds the step (`_op_grounding.py:310`) | compile first; a model question on a compiled rule becomes a confirm card, not a hold (B decision) |
| P2 | ai/teach | M1: 1-value or period iterate ⇒ map; identical iterates on N plain sources ⇒ N maps (tc09, ho04, ho08) | map gate: ≥2 items to fan out; a period iterate folds into typed params; fold equal iterates |
| P2 | governance/golden | N3: written outside-tenant recipients refused by policy; golden expects them (tc15, ho02, ho05, ho08, ho15) | B: allowed-domain data for the golden tenant, or surface refused addresses as a resolvable card |
| P3 | ai/teach | R3 compiler scope: arithmetic/conditional derive, RUN_DATE compare, multi-condition filter, keep-columns | add compilers as scope allows (currently asked — honest) |
| P3 | ai/teach | D1: action target also emitted as an input source (ho20) | dedup action target vs input sources at compose |

## 6. Files
`docs/_handoff/teach-recorded-workflow-e2e-final-measure-3.md` (this). Nothing committed; no product code changed.
