# kb-v2-port — Execution Prompt
> Plan: docs/specs/kb-v2-port.html (B approved 2026-10-21, "OK các đề xuất, approve spec kb-v2-port") · Stages: S0–S5 · Tasks: T-1…T-26 + T-4b

## TASK
Converge the KB chatbot: port all v2 (`frt-aix-bo` @ `a51e47ba`) KB code and data into v3 so v3 is the only KB; v2 KB frozen afterwards.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-kb`, branch `feat/v3-kb-v2-port` cut from `origin/fix/v3-local-llm-h100`
(MR !11, H100 overlay + DevOps doc; it lands in `ci` first). `.venv` and `services/ui-v2/node_modules` are symlinks, never committed.
v2 source (read only): `/Users/koi/Documents/workspaces/frt-aix-bo` at `origin/ci` `a51e47ba` — read with `git show a51e47ba:<path>`.

## CONTEXT
- Diff reports: `docs/_handoff/kb-v2-v3-diff-code.md`, `docs/_handoff/kb-v2-v3-diff-data.md`.
- Port through `contracts/naming-map.json` (agentops→agentos, agents/→workers/, …); the T-20 legacy-name gate stays green.
- Tests: pytest on test PG **5434 only, `-n 0`** (5433 = live v2, FORBIDDEN); ui-v2 `npm run check:fe && npm run test`; `make contracts-check`.
- Kind (`--context kind-agentos`) is shared with the MCP branch: S0–S3 do **not** deploy; S4 deploys only after MCP has finished its kind run.

## B DECISIONS (all spec OQ recommendations accepted)
- OQ-1: reranker on card #2 (`BAAI/bge-reranker-v2-m3`); card #2 = guard + reranker + embedding, several vLLM processes per card.
- OQ-2: keep `multilingual-e5-base` unless the bake-off (bge-m3, Qwen3-Embedding-0.6B) clearly beats it on strict golden + recall.
- OQ-3: freeze v2 KB code now; cutover after the v3 CI gate (short read-only window, final ETL, retire v2 after 14 days).
- OQ-4: golden 3,074 conversations → sanitise + PII scan + A signs a sample; commit only after the repo is confirmed private.
- OQ-5: **ADR numbers shift**: MCP took 0073 (`0073-action-owns-tool-call-op-kind`), B's local CASAN ADR is 0072 ⇒ KB ports use **0074–0081**, convergence ADR **0082**. Re-check the free numbers in both worktrees right before writing.
- OQ-6: `tenants.parent_slug`. OQ-7: chat history last 90 days. OQ-8: migrate v2 CI KB data after a read-only count.
- OQ-9: gate `excl_qa_sheet` at v2 − 1 point. OQ-10: ETL `--retire-missing` approved (soft-delete only).
- LLM: every tier on the company H100 (no FPT Cloud, no Anthropic).

## PORT PRINCIPLE (B 2026-10-21)
v2 KB behaviour is already shaped by user feedback, so it is the reference: **port the behaviour as v2 does it, built the v3 way** (v3 architecture, canonical paths, contracts, naming). When v2 and v3 behaviour differ, v2 wins unless a v3 architecture rule forbids it; record those cases. AD-S0-1 (HR roles in `kb.admin` / `kb.faq.edit`) confirmed by B.

## RERANK FALLBACK (B 2026-10-21)
Until DevOps serves `BAAI/bge-reranker-v2-m3` on H100 card #2, the reranker temporarily uses the **FPT AI Marketplace (FCI) endpoint, same as v2 CI**:
`AGENTOS_RERANK_BACKEND=vllm`, `AGENTOS_RERANK_BASE_URL=https://mkp-api.fptcloud.com/v1`, `AGENTOS_RERANK_MODEL=bge-reranker-v2-m3`, `AGENTOS_RERANK_TIMEOUT_S=2.0`.
`AGENTOS_RERANK_API_KEY` is a SECRET: local = the gitignored chart `secret.yaml` (reuse the existing Marketplace key; never print it); CI = Vault/ESO, never `env.ci`.
Only the reranker goes external; every LLM tier stays on H100. Switch to the H100 URL as soon as DevOps reports it (TD-0709).

## V2 LOCAL CLUSTER (B 2026-10-21)
v2 kind `ho-agentops` is needed ONLY as the read-only ETL source for T-20. Right after T-20's verify passes, stop it to free RAM/CPU: `docker stop ho-agentops-control-plane` (data kept; `docker start` brings it back). Do not delete the cluster.

## CONSTRAINTS
rules §0 (harness component per change), §3 (no per-case, canonical paths), §4 (self-hosted, guard in+out), §5 (PG-only, idempotent
migrations, soft-delete), §6 (size budgets, config only in config modules), §13 (read before write, no hallucinated symbols,
red-when-reverted tests). Every configurable value gets a Portal admin UI (DB is SoT, env only seeds). English kebab-case slugs.
Out of scope: v2's leave card in chat. No commit inside a stage; the orchestrator commits at stage boundaries.
Ledger (`docs/techdebt/TECHDEBT.md`) and tracker are single-writer: the orchestrator. Agents list debt in their handoff.

## STAGES (spec §Design 7–8 has the per-agent file ownership)
- **S0 Foundations** (parallel): T-1 guard fingerprint · T-2 schema (11 migrations + `tenants.parent_slug`, conftest owner) ·
  T-3 names + config + metrics + deps · T-4/T-4b/T-5 card #2 Helm + values-local URLs + DevOps doc + ADRs.
  Gate: pytest of touched modules green, migrations run twice, `scripts/lint-guardrails.sh`, helm template renders.
- **S1 Core**: T-6 retrieval merge · T-7 ingest/OCR/tables · T-8 embed + rerank · T-9 ETL hardening · T-10 golden fixtures.
- **S2 Serve + govern**: T-11 answer path · T-12 FAQ + approval · T-13 dictionary + re-ask · T-14 docs/feedback/unanswered API.
- **S3 Boundary + UI**: T-15 OpenAPI · T-16 settings UI · T-17 KbAdmin 11 tabs · T-18 eval gates.
- **S4 Measure (kind)**: T-19 bake-off · T-20 ETL local · T-21 E2E + golden.
- **S5 Release**: T-22 review loop · T-23 scan + MR · T-24 CI ETL + gates · T-25 cutover · T-26 ledger/docs.
Handoff per agent: `docs/_handoff/kb-v2-port-s<N>-<task>.md`; per stage: `docs/_handoff/kb-v2-port-stage-<N>-done.md`.

## ORCHESTRATOR
Re-read the spec each stage · run stages via sub-agents · verify exit gates by command · FAIL ⇒ rules §13.3 inside the stage ·
write the stage handoff · commit at the stage boundary · launch the next stage.

## FINAL EXIT
R/T 100 % ✅ · golden on H100 through kind ingress ≥ spec thresholds · review 0 P0–P1 · scan CLEAN · MR into `ci`.
