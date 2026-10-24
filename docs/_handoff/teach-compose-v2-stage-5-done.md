# teach-compose-v2 — Stage 5 done (aggregate · s5i closes T-16 / T-17a / T-17b requests)

> Spec `docs/specs/teach-compose-v2.html` (R-17…R-27, D-21…D-31). Worktree `tmp/wt-golden`,
> branch `feat/v3-teach-compose-golden`. Not committed, no kind. Agent handoffs:
> `teach-compose-v2-stage-5-{t16,t17a,t17b}.md` (shapes, AD-T16-*, AD-T17A-*, AD-T17B-*).

## Scope

| Task | Verdict | Evidence |
|---|---|---|
| T-16 contracts (IR 2.1, LoopView, enums, D-28 metrics, `upgrade_ir`) | ✅ | t16 handoff; R1–R3 closed below; `test_process_ir_*.py` + loop schema 487 passed |
| T-17a golden v3 `cases_v3.json` (23 cases, 107 skills) | ✅ | `python -I tools/build_cases_v3.py --check` → `OK: 23 cases, 107 skills …` exit 0 (re-run after the guardrail fix: output byte-identical, "up to date") |
| T-17b held-out v3 `heldout_v3.json` (24 cases, 93 skills) | ✅ | t17b handoff exit gate; README section added (R below) |

## Files changed by s5i (closing the requests)

| File | Change | Request |
|---|---|---|
| `services/tests/test_process_ir_compose.py` | `ir_version == IR_VERSION` (imported from `process_ir.enums`, not a literal) | t16 R1 |
| `services/runtime/ai/process_ir/prompts.py` | new `PLATFORM_OWNED_FIELDS = ("letter", "review")`, popped from every `element_schema` (so also `clarify.reextract`'s); exported | t16 R2 (P1) |
| `services/tests/test_process_ir_extract.py` | `test_no_request_schema_lets_the_model_write_platform_owned_fields` — no request schema has the keys or the `ProcessIrSkillReview/Letter` defs; the contract still has them; an answer with `review.state=locked` is a `schema_problems` hit. **Red when the pop is reverted (verified).** | t16 R2 |
| `services/runtime/ai/process_ir/clarify.py` | `answer_v2` reads `ir = upgrade_ir(state[IR])` before locate / reextract / apply_patch (unknown version ⇒ `IrInvalidError`, fail loud, before any model call) | t16 R3 |
| `services/tests/test_process_ir_clarify.py` | new `test_a_stored_2_0_ir_is_read_as_2_1_before_the_patch` (stored 2.0 without letters → persisted 2.1 with A/B/C in skill order; `9.9` raises, 0 model calls). **Red when the upgrade is reverted (verified).** Two byte-for-byte tests now compare against `upgrade_ir(before)` — the IR as every reader sees it (intended behaviour change: letters persist from the first patch). | t16 R3 |
| `services/tests/fixtures/teach_compose_golden/tools/build_cases_v3.py` | the banned-word regex moved to one constant `_LEGACY_WORD` with `# naming-ignore: <reason>` (the gate's documented escape hatch); message no longer spells the word. JSON output unchanged. | lint BLOCK ×2 |
| `services/tests/fixtures/teach_compose_golden/README.md` | file-table row + "v3 held-out — `heldout_v3.json`" section (author C, independence, `_meta.conventions` normative + the dialect differences vs `cases_v3.json`) | t17b |

### Readers of a persisted IR (R3 audit, grep `process_ir` in services/api, services/runtime)
- `clarify.answer_v2` — reads the IR body ⇒ **now upgrades** (above).
- `clarify.open_questions` / `platform_draft_tools._v2_open_questions` — read `ir.questions` only (version-free) ⇒ unchanged.
- `compose.propose_v2` cached path — returns the cached `team_proposal`, never reads the IR body ⇒ unchanged.
- services/api — no reader of `process_ir.ir` today. **New readers (T-19 `skill_loop.view`, T-22 lesson routes) must call `assemble.upgrade_ir` first** (carry-over).

### Decisions
- **AD-S5I-1** Element `id` stays in the request schema: the model proposes ids that step `inputs` reference; the platform only normalises their form (`prompts.mint_ids`). Only `letter` + `review` are platform-owned.
- **AD-S5I-2** Defence in depth: the narrowed element schemas are `additionalProperties: false`, so a model that still writes `letter`/`review` hits the repair round, then a question — never silently stored.
- **AD-S5I-3** Writers (`assemble_ir`) emit `ir_version 2.1` but no letters; letters appear on the first read through `upgrade_ir`. Whether `prepare_ir` should assign letters at write time is left to T-19 (it owns letter stability, D-22).

## Gates (run, real output)
- PG 5434 private template `agentos_v2_s5i_tmpl`, `-n 0`: `test_process_ir_*.py` + `test_teach_skill_loop_schema.py` → **487 passed** (42.5 s). Adjacent: `test_llm_json_schema_output.py test_teach_compose_outcome.py test_teach_compose_version.py test_routes_teams_chat.py test_chat_worker.py` → **106 passed**.
- `bash scripts/lint-guardrails.sh` (whole repo) → rc 0, **0 BLOCK**, T-20 "No v2 identifiers" PASS (325 pre-existing warnings).
- `ruff check` on process_ir/ + the 4 touched .py → clean.
- `bash scripts/secret-scan.sh services/tests/fixtures/teach_compose_golden` → BLOCK=0 WARN=0 INFO=0 CLEAN; same on the changed .py files.
- DBs dropped by exact name: `agentos_v2_s5i_tmpl`, `agentos_flip_v2_s5i`.
- Context7: no new library — `unverified` n/a.

## Carry-overs for Stage 6
1. **T-21 / exam (P2, t17a):** `services/api/_intake_golden.py::compute_golden_diff` silently skips expected columns the actual output lacks ⇒ for reconcile cases the real oracle is only the key set + whichever of `Kết quả`/amount columns exist. Decide: a missing expected column = fail (fail-loud, rules §0.4). Ledger candidate P2.
2. **T-20 wiring grammar:** must accept a list of 3 inputs — `khi có P, Q và R thì Z …` (tc11 of `cases_v3.json`).
3. **T-24 student/scorer — two dialects, both normative:**
   - `cases_v3.json` (README v3 section): `match.kind` IR words (`source|clean|merge_concat|join|aggregate|reconcile|output|notification`, may be a list); `{S1}…{Sk}` placeholders substituted with the matched skill's letter; edges in `wiring_edges` (`any_of` allowed); `expected_output.compare` ∈ `ordered|unordered|key_outcome`; reconcile outcome words lowercase `khớp|lệch|thiếu bên phải|thiếu bên trái`; `add_missing[].ref`; only listed columns compared.
   - `heldout_v3.json` (`_meta.conventions`): letters by `skills[]` topo order (map by matching, not position); kinds `source|clean|merge|reconcile|report|notify`; edges in `expected_edges`; reconcile `Kết quả` ∈ `Khớp|Lệch|Thiếu bên trái|Thiếu bên phải` + `Chênh lệch = left − right`; `answers` empty (use `corrections[when=pending]`); `notify_recipients`; `boundary_rows` unscored.
   - Both: Source is a skill, `budget.k = len(skills)`, N = min(k+4, 12). If the matcher does not count Source as a skill, recompute k. Report "split one stage into two skills" separately (t17a P3).
4. **T-19 / T-22:** every new reader of `process_ir.ir` calls `assemble.upgrade_ir`; digests (D-22) drop `letter` + `review`; enforce "locked ⇒ test_digest + locked_at + locked_by" in code (not in schema, AD-T16-4); letter high-water across removals (AD-T16-2).

## Debt (orchestrator → ledger)
- P2 compute_golden_diff missing-column silence (carry-over 1).
- P3 golden v3 vs held-out v3 use different kind/outcome vocabularies — scorer must normalise (carry-over 3); not a fixture bug (independence by design).
