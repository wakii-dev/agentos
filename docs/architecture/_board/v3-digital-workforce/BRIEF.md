# v3 Digital Workforce — Review Board brief (shared by every reviewer)

WORKING DIR: /Users/koi/Documents/workspaces/frt-aix-bo (read-only for you; do NOT edit repo files).

## What you are reviewing (read in this order; all Vietnamese, product names are English)
1. docs/specs/v3-digital-workforce.html — requirements R-0…R-28, design D-1…D-6 (+D-4b rename map), tasks T-0…T-32, open questions OQ-1…OQ-22 with B's decisions.
2. docs/architecture/v3-digital-workforce-architecture.html — §1 hierarchy (real org chart), §2 layered architecture (D2/D2a/D2b), §3 integration flows, §7 Intent Gateway (+ JEV decision tier), §8 Personal Notebook, §9–§10 golden use cases, §11 A2A, §12 ADR/reuse table.
3. docs/design/v3-digital-workforce-sdd.html — 10 chapters of detailed design (lifecycle per role with 16 use cases, workforce model + full core rename, intent gateway, RAI Cowork client, edge gateway/placement, notebook, MCP, A2A + HO tenant, golden E2E, DAG/plan).
4. docs/roadmap/decisions/0058-*.md … 0066-*.md — ADRs with ADOPT/FORK/EXTRACT/LEARN/AVOID reuse decisions.
5. Context: .kiro/steering/rules.md §0 (harness-first north star), §3, §4, §5; CLAUDE.md (what the platform is). Code exists under services/ (FastAPI api, Temporal runtime, ui-v2 React) — grep when you need evidence; the SDD cites file:line.

## Decisions already made by B (the Builder/owner) — do not re-litigate, but DO flag risks of them
Agent = Digital Worker (identity, owns many workflows); workflow node = Skill; org chart = real company org; FULL core rename `agent*`→`worker*`/`skill*` in v3 (no debt); platform name AgentOS, client RAI Cowork; Tauri 2 (desktop now, mobile later); all 3 OSes + code signing; desktop app automation (UIA/AX/COM) in phase 1; no on-device LLM; no Agent Loop Core in v3; object store = S3 (MinIO local only); Kong is OSS ⇒ IBM ContextForge / agentgateway for MCP integration; HO (Head Office) tenant reads across FPTShop + Long Châu; self-hosted LLM only (ADR-0057); Jev-class decision tier built as logprob readout on existing Gemma 4.

## Your output (write to the file named in your prompt, Markdown, ≤ 1800 words, English)
```
# <Role> review — v3 Digital Workforce
## Verdict: GO | CONDITIONAL GO | NO-GO (from your lens) — one paragraph why
## Scores (1–5): Fit-to-user-need · Architecture soundness · Feasibility (team/timeline) · Risk posture · Measurability
## Top strengths (≤5, cite doc + section)
## Findings
| ID | Sev (P0 blocker / P1 must-fix before build / P2 should / P3 nice) | Area | Finding (what is wrong/missing/over-built) | Evidence (doc §/file:line) | Recommendation (concrete, who/where) |
## Questions for B (≤5)
## What I would cut or defer (scope discipline)
```
Rules: be concrete and evidence-based; prefer fewer, sharper findings; mark anything you could not verify as "unverified"; no generic advice; do not propose "add more prompt/examples to the LLM" (harness-first rule §0). Finish with a 10-line summary in your reply.
