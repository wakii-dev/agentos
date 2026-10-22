# kb-v2-port — Stage S4 done (2026-10-22) · T-19 · T-20 · T-21 on kind `agentos`

Per-slice detail: `kb-v2-port-s4-etl-succession.md` (ETL rounds 1–9), `-s4-rerank-tei.md`, `-s4-anchor.md`,
`-s4-lanes.md`, `-s4-api-504.md`, `-s4-feedback-lane.md`; review `kb-v2-port-s5-t22.md` (passes 1–3).
Evidence dirs (gitignored): `tmp/kb-v2-port-s4/` and `tmp/e2e-local/`. Autonomous decisions: spec §Design-12 AD-S4-1…8.

## T-20 — ETL v2 local → v3 local ✅
- Final pass (`tmp/kb-v2-port-s4/20261022-020151-39869/etl-reports/`): dry-run **PASS** → write **CERTIFIABLE** →
  re-run **0 rows written** → `reembed --check` **PASS** → `verify_kb_migration.py` **PASS** (69/69 checks).
- Moved: 317 documents, 3242 chunks, 3363 FAQs, 2292 variants, 4237 intent examples, 7223 unanswered,
  62 203 conversations / 169 025 messages (90-day window), 1171 table rows, 5644 gate-log rows, guard events 3555.
- Archived (soft, `--retire-missing`): rows a pre-T-9b local pass had left that v2 has since rebuilt —
  1657 chunks, 966 sections, 431 FAQs, 350 facts, 510 intent examples, 1314 applicability, 90 conflicts, 13 audience.
- Generic fixes found by the real data (each with red-when-reverted tests): natural-key identity (succession,
  re-key on permutation; AD-S4-3), soft-retire for every entity v2 rebuilds + one serving predicate per table
  (AD-S4-4), dangling refs skipped and reported, dry-run = write divergence closed, failed pass still writes its
  report, numeric CHECK vocabulary (`IN (-1, 1)`), unreadable-table error names the grant, one vector rule (AD-S4-5).
- v2 source: primary pod read-only as v2 `postgres` (AD-S4-1); tenant `tool_calc_lane` residue (AD-S4-2).
- **`docker stop ho-agentops-control-plane` done 2026-10-22 02:03:58 +07** (B's order; data kept, not deleted).

## T-19 — embedding bake-off: SKIPPED
No bge-m3 / Qwen3-0.6B endpoint on H100 card #2 (`scripts/kb-v2-port-s4.sh --only bakeoff` finds none) — TD-0704.
e5-base stays (OQ-2 default).

## T-21 — E2E + golden on kind (H100 LLM, TEI rerank on the dev host) — gate NOT met
| Run | s11 | s23 | v2 (s11/s23) | Gate |
|---|---|---|---|---|
| strict overall (corpus A, warm) | **0.9127** | **0.9211** | 0.9600 / 0.9699 | ≥ 0.95 / 0.9599 ✗ |
| strict excl_qa_sheet | 0.9213 | 0.9302 | 0.9770 / 0.9756 | ≥ 0.9656 ✗ |
| multiturn (by_kind, corpus A) | 0.8879 | 0.9082 | 0.9346 / 0.9388 | ✗ |
| paraphrase | 0.8438 | 0.875 | 0.875 / 0.9375 | ✗ |
| multiturn file (60 conv) | 0.8069 | 0.7551 | — | ≥ 0.88 ✗ |
| leaks · infra rate · errors | 0 · 0 · 0 | 0 · 0 · 0 | 0 | ✓ |
| citation on answered | 0.9826 | 0.988 | 1.0 | ✗ (3 intent cards, TD-0717) |
| guard R-7 held-out / golden (H100 E4B) | PASS (in 100 %/fb 0 %, out 100 %/0 %) | PASS | — | ✓ |
| tool_calc | 1.0 / 0 fabricated | 1.0 / 0 | — | ✓ |
| feedback lane | 0.75 (2 regressed) → **8/8 after fix** | same | — | ✓ after fix |
| kb-smoke (12-turn dialog) | 2 answered (floor 4) | 2 | — | ✗ (same root as below) |

**Root of the gap (grouped, §13.3):** the dominant failure group is the KB evidence gate on the `decision` path
refusing answerable turns (`T1_gate`, p(YES) < τ = 0.5 on the H100 decision model): 16/275 + 12/266 single-turn
and 32/202 + 36/196 multiturn turns. v2 ran KB with the decision tier off; v3 turns it on via
`LLM_DECISION_ENABLED` for the Intent Gateway. Removing that group alone gives strict ≈ 0.971 (s11). Not "fixed"
by lowering τ (AD-S4-7) → **TD-0716, B decides**. Other groups: 3 out-of-scope questions answered by Intent
Gateway cards (v3-only, TD-0717); 4 clarify-instead-of-abstain; 2–3 verify_failed on T2.
Infra/harness groups fixed along the way: expired token never refreshed (108/275 turns 401), login without retry,
kindnet throttling → 504 (AD-S4-8, bootstrap step), blocking DNS outside the rerank timeout.

**Lanes (post-ETL, before pass-3 redeploy):** intent_chat PASS · teach 19/19 · sso 10/10 · kb 13/15 (tests 3, 4:
TD-0723) · kb_admin 32/33 (1 login flake while kindnet was starved) · golden2 48/50 (b0 counts 3 MCP servers left by
the MCP branch's lane — shared-cluster residue, not KB).
baseline_v1 corpus (informational, no cold run): strict 0.8659 / 0.8797, excl_qa 0.9205 / 0.931, leaks 0, infra 0 (s11 / s23).

## Environment notes
- Rerank: the Marketplace key returns 403 for `bge-reranker-v2-m3` (TD-0715) → TEI `bge-reranker-base` on the host
  (`docker start tei-reranker`, `infra/kind/host-reranker.yaml`), as v2 local.
- `agentos.test` is not in `/etc/hosts`; the Python runners used a local `sitecustomize` shim outside the repo (TD-0726).
- Realm: 3 hr.* users created; the seeder's "exactly 10 users" verify fails on the shared realm (TD-0725).
