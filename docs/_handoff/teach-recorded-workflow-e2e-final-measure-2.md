# teach-recorded-workflow-e2e — final measurement 2 (after review passes 1–2) · agent `teach_meas2`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` @ **b51d655** (review pass 1 `4edb98c`,
pass 2 `5139d99`, held-out set `b51d655`). Measurement only: no product code edited, nothing committed.
Scratch: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/meas2/`
(`kind.sh`, `kind.log`, `runs/{g1,g2,h1}`, `report_{g1,g2,h1}.md`, `cmp_prev_g{1,2}.md`, `cmp_g1_g2.md`, `classify.py`,
`device1_rerun.log`). Previous baseline: `…/scratchpad/meas/runs/{g1,g2}` (@ d339ccd, final-measure handoff).

## 1. Deploy (kind lock 15:54:12 → 16:25:48, trap-released; re-taken 16:26:27 → 16:34:28 for the device1 rerun; `--context kind-agentos` only)
* Helm decision: `git diff d339ccd HEAD -- infra/helm` is **empty**, and the live releases are the ones the previous
  measurement installed from this tree (`agentos-api` rev 38 @ 12:52, `agentos-worker` rev 22 @ 12:57; no helm revision
  since) ⇒ values identical ⇒ plain `./scripts/deploy-fast.sh api worker ui-v2 bff edge-gateway` (build → kind load → rollout). ✓
* md5 local = api pod = worker pod — **OK** for all three: `_rule_params.py` 76bddfb8…, `run_stream_events.py` 2de325af…,
  `_analysis_consensus.py` 489ad04e….
* Redis (local kind only, tenant `long_chau`): before g1 `uploads=24` (no reset); before g2 `uploads=48 sessions=24` ⇒
  **`DEL ratelimit:long_chau:uploads`** (only key touched); before h1 `uploads=23 sessions=47` (no reset).

## 2. Golden — `teach_compose_run --user admin.platform --concurrency 1 --cleanup` → score → report (self-hosted tiers, $0)
All 68 sessions `status=ok` (g1 tc02 propose returned a fail-loud **422 WORKFLOW_CONTRACT_INVALID** ×3 retries). Gate ≥ 0.9: **not met** (score exit 1 on all three runs).

| Run | strict | lenient | map | no_map | clarify | injection |
|---|---|---|---|---|---|---|
| prev final g1 (d339ccd) | 0.6957 | 0.9091 | 1.0000 | 0.4444 | 0.75 | 0.00 |
| prev final g2 (d339ccd) | 0.6522 | 0.8946 | 0.8889 | 0.4444 | 0.75 | 0.00 |
| **g1 (b51d655)** | **0.3478** | 0.7452 | 0.1111 | 0.2222 | 1.00 | 1.00 |
| **g2 (b51d655)** | **0.3478** | 0.7640 | 0.1111 | 0.2222 | 1.00 | 1.00 |

Held-out (`heldout.json`, 22 cases, first run ever): **strict 0.2273 · lenient 0.7177** — ambiguous 3/3 = 1.00, injection 0/1,
map 0/6, server 1/5, single 1/5, write_gate 0/2. Passing: ho11, ho13, ho17, ho18, ho19.

* Variance g1↔g2: **0 flips** (failure causes nearly identical: device_single 3→1, roles 15→14).
* vs previous: ✅→❌ in both runs tc01, tc03, tc05, tc06, tc07, tc08, tc11, tc16, tc23 (+tc02 in g1, which g2 also failed);
  ❌→✅ tc18 (group R from the previous handoff fixed) and tc22 (injection: sample-as-source no longer composed).
  Still ❌: tc09, tc13, tc14, tc15, tc17.

### Failure groups (from `results.jsonl` via `classify.py`; reproductions are offline, deterministic, no kind)
| Group | Cases (g1 / g2 / h1) | Evidence | Root-cause layer · file:line | Confidence |
|---|---|---|---|---|
| **A1 — filter `keep` arrives as a string ⇒ rule asked** | tc06, tc07 (both); ho01, ho10, ho20, ho22; tc05 `"false"` | Model emits `"keep": "true"` (string) — 3/3 g1, 2/2 g2, 4/4 h1 of string-typed filters; openai_compat gets no `response_format`, so the schema's `boolean` (`_job_analyzer_schema_parts.py:341`) is not enforced. `_op_grounding._from_mapping` (`_op_grounding.py:208`) turns any non-bool to `None`, `_rule_params._filter` (`_rule_params.py:56`) returns `None` ⇒ `rule_not_executable`. **Repro:** `_from_mapping({...,"keep":"true"})` → `keep: None`; `rule_params("transform",{rule:{…keep:"true"}},["Luồng"])` → `None`; same with `True` → `keep_rows`. | Context/Validation boundary (pass 2 `5139d99`): the parse boundary does not normalise a JSON-string boolean; the strict check then asks for a direction the person did state ("chỉ giữ …"). | High |
| **A2 — rule kinds with no compiler (aggregate / derive / normalize) and transforms with no rule are now asked, not composed** | tc03, tc04*, tc08, tc11, tc16, tc23 (agg/derive); generic-lane T-1; h1: ho02, ho06, ho12, ho13*, ho14, ho15, ho11* (*case still passes) | `_rule_params._COMPILERS` = filter/dedupe/rename only (`_rule_params.py:89`); anything else ⇒ synthesizer scaffold ⇒ `is_uncompiled` ⇒ `unbuilt_question` (`team_compose.py:163`, `_compose_sources.py:151`, pass 1 `4edb98c`, review PA P1). The rule evidence schema has no group-by key, so "cộng … theo mã nhân viên" carries only `{type: aggregate, columns:[Giờ tăng ca]}`. **Previous "passes" of these slots were scaffold no-ops** (`drop_rows expr: False` + `dedupe`, seen in prev g1 tc03/tc04/tc16/tc23) — the old score over-counted. | Harness behaviour is now correct (fail toward the person); the gap is a missing generic compiler for aggregate (needs group-by in `RULE_EVIDENCE_SCHEMA`) and derive (expression). | High |
| **A3 — filter that is column-vs-column / multi-column is asked** | tc09 (Doanh thu < Chỉ tiêu), tc14 (two conditions as `between`), ho07, ho21 | `_filter` refuses ≠1 column or a value that is a column name (`_rule_params.py:59-61`). Previously composed as scaffold no-op. Correct refusal; scoring now honest. | Validation (intended) · compiler coverage gap (multi-condition `match: all`, column comparator) | High |
| **N1 — notify request without a verbatim quote is dropped** | g1: tc05, tc06, tc09, tc23 · g2: tc03, tc05, tc06, tc09 · h1: ho04, ho10, ho12, ho14, ho16, ho22 | `notify.requested=false`, `recipients=[]`, no `refused`, no notify node — all these texts say "gửi/nhắn … qua FPT Chat". Pass 1 rewrote `_ground_notify`: evidence = `quote_in_text(quote) or kept or carried` (`_analysis_grounding.py:298`); the d339ccd version also accepted a channel marker named in the instruction text (`NOTIFY_CHANNEL_MARKERS`). **Repro:** `_ground_notify({"requested":True,"recipients":[]}, "<tc06 text>", "", RecipientPolicy(domains=frozenset(), source="tenant_users"), {}, ev)` → `requested: False`, event "notify request not found in the person's words — dropped". | Governance grounding (pass 1 `4edb98c`): a missing/paraphrased model quote silently drops a requested step (event only, no question card) — silent loss, not degrade-to-resolvable. | High |
| **N2 — refused outside address still takes the owner notify** | tc15, tc17 (both); ho02, ho05, ho08, ho15 | `refused=1`, `requested=false`. Pass 1's docstring says the request stands on its own evidence, but with N1 the only remaining evidence is the exact quote ⇒ same outcome as the previous group N. | Same function as N1 (`_analysis_grounding.py:272-302`) | Medium-high (fields direct; which evidence failed not traced) |
| **O — model-asked open questions** | tc01 (2 transforms), tc13, ho04, ho09, ho17/18/19 (clarify — expected) | `open_question` from the model / gate; tc13 is the prior residual B. | Context (analyzer) | Medium |
| **P — propose 422** | tc02 g1 only (g2 composed 10 nodes — over-count, device_map 2 vs 1) | `WORKFLOW_CONTRACT_INVALID` "một số bước còn thiếu cấu hình"; api log has only the canonical-error line (trace `4c8bf986…`), no cause. | Compose contract gate; cause not attributable from logs | Low |

Net: the drop from 0.67 → 0.35 is **A (rule steps no longer composed as no-op scaffolds) + N1 (notify dropped)**; A2/A3 partly
correct an over-count in the old score, A1 and N1 are regressions introduced by passes 2 and 1.

## 3. Lanes — `bash scripts/e2e-local.sh --only teach_recorded,teach_recorded_generic,mcp_onboarding,device_recon,device2,device1`
Logs `tmp/e2e-local/20261022-160156-32842/` (wt-teach), LANES_EXIT 1:

| Lane | Result |
|---|---|
| teach_recorded | **55/55 PASS** (386 s) — Z-1 secret scan db/logs/payload = 0 |
| teach_recorded_generic | **54/55 FAIL** (419 s) — `T-1 mỗi luồng 1 bước làm sạch (D-2)`: got map `[['transform']]` want `['transform','transform']`. Fixture `services/tests/fixtures/teach_recorded/generic_warehouse/compose_analysis.json:32-34` has a transform "Cộng số lượng tồn theo kho và mã hàng" with **no `rule`** ⇒ group A2 (asked, not composed). Check at `scripts/e2e/teach_recorded_teach.py:180` still expects the pre-pass-1 scaffold step. Deterministic; every other check incl. P-6 awaiting_login, Z-1, Z-2 PASS. |
| mcp_onboarding | **50/50 PASS** (112 s) |
| device_recon | **26/26 PASS** (21 s) |
| device2 | **60/60 PASS** (11 s) |
| device1 | **29/35 FAIL** (483 s); **rerun** `tmp/e2e-local/20261022-162628-44129/` **29/35 FAIL** (480 s), same 6 checks (O-3, O-4, O-2d "mở máy", O-6a, O-8k; 4408 auth_timeout + 120/180 s waits). |

device1 root cause (test harness, known — S3K handoff §5 / P2 row): the lane's fresh device takes the FIRST job it leases.
Proof from the rerun: the job delivered at O-3 (`ej_7840609cb5b88dc0`, worker log "edge job queued … run=run_50b4b443… 16:25:47",
scope `finance.lead`) was created **before** the rerun started (16:26:28) — it is the queued job the previous device1 run's
own last check leaves behind ("O-1 job mới sau thu hồi … {'status': 'queued', 'device_id': ''}"). The lane's own job
(`ej_12ef6eebd99d0a2d`, run_f85f2dd8…) is never delivered ⇒ waits expire ⇒ later sections hit 4408. So device1 poisons
its own next run (consistent 29/35 at 06:42, 07:12, 16:01, 16:26; 48/48 only once at 07:28). Not a product regression;
not reproduced as a product bug. (DB cleanup not attempted: no DB credentials available to this agent — not probed.)

## 4. Secret / PII
Lane Z-1 in teach_recorded and teach_recorded_generic: `db_before=0 db_after=0 logs=0 payload=0`; Z-2 metrics missing=[].
This agent wrote only this handoff and scratch files; no credentials read or sent (one `psql` attempt inside the postgres pod
without a password was refused — no secret was looked up or tried).

## 5. Debt / follow-ups (orchestrator writes the ledger)
| Sev | Area | Description | Fix direction |
|---|---|---|---|
| P1 | ai/teach | A1: string booleans from openai_compat (`"keep":"true"`) are dropped at `_op_grounding._from_mapping` ⇒ stated filter direction asked (tc06, tc07, 4 held-out) | normalise JSON-string booleans at the one parse boundary (`_from_mapping`, or the shared lenient parser) — never in `_filter` |
| P1 | ai/teach | N1/N2: a requested notify without a verbatim model quote is silently dropped (6 golden + 10 held-out cases); pass 1 removed the channel-marker evidence | restore an evidence path from the person's own instruction text (channel/verb), or degrade to a question card — never a silent drop |
| P1 | test/e2e | teach_recorded_generic T-1 expects a scaffold step for a rule-less "cộng theo kho và mã hàng" transform (fixture `generic_warehouse/compose_analysis.json:32`) | give the fixture an executable rule once aggregate compiles, or assert the step is asked (rule_questions) per PA P1 |
| P2 | ai/teach | A2/A3: no compiler for aggregate (no group-by in `RULE_EVIDENCE_SCHEMA`), derive, normalize, multi-condition / column-vs-column filter ⇒ common steps always asked | add generic compilers + schema fields; score them via the golden |
| P2 | test/e2e | device1 takes the first leased job; its own O-1 leaves a queued job that poisons the next run (29/35 ×4) | lane: filter by its run_id and cancel its leftovers at start/teardown |
| P3 | ai/obs | propose 422 `WORKFLOW_CONTRACT_INVALID` logs no cause (tc02 g1) | log the contract issue list (no user text) with the trace id |

## 6. Files
`docs/_handoff/teach-recorded-workflow-e2e-final-measure-2.md` (this). Nothing committed; no product code changed.
