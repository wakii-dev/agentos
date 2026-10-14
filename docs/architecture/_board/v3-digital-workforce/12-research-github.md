# Research team B — new GitHub innovation (last ~12 months) relevant to v3 Digital Workforce

Date: 2026-10-14. Stars / licence / last-push read live from the GitHub API today. "Unverified" = README or secondary-source claim only. Excludes projects the v3 ADRs already cite (Open Cowork, Eigent, OpenWork, OpenClaw, Goose, Higress, ContextForge, agentgateway). Verdicts: **ADOPT** (dependency/base) · **EXTRACT** (copy a pattern, not the project) · **LEARN** · **AVOID**.

---

## The 5 you really should look at

1. **temporal-community/temporal-agent-harness** (MIT, 96★, pushed 2026-10-13) — every agent is a Temporal workflow, tools are activities, **any tool call can be approval-gated inside the workflow**, with a "jev" auto-approver that escalates to a human on decline. This is v3's Governance+Orchestration slice (D-2, §7 JEV tier). Its *callback tools* (a client on another machine runs the tool, returns a typed result) are exactly the RAI Cowork edge-gateway pattern (ADR-0066). → **EXTRACT** (policy engine, callback-tool, payload-offload converter); not ADOPT (pre-1.0, "main may break").
2. **lahfir/agent-desktop** (Apache-2.0, 1,789★, pushed 2026-10-06) — Rust CLI over the OS accessibility tree with **snapshot-qualified deterministic refs** (`@s8f3k2p9:e1`), `STALE_REF`/`AMBIGUOUS_TARGET` contract, headless-by-default (no focus/cursor/clipboard side effects), JSONL traces, C-ABI bindings. macOS only (Win/Linux "planned"). → **EXTRACT** the ref/stale/ambiguous contract + trace format into v3's desktop-automation skill.
3. **agentic-community/mcp-gateway-registry** (Apache-2.0, 980★, pushed 2026-10-13, releases to 1.32) — MCP gateway + registry that inventories **agents and skills** as entity types, routes **A2A by capability**, per-user egress OAuth (tokens server-side), per-tool blocking, fail-closed scan admission, Keycloak/Entra OIDC. nginx + FastAPI + MongoDB. Overlaps ADR-0060/0061 and the worker/skill registry (D-4). → **LEARN/EXTRACT** (entity model + admission gate); AVOID as dependency (MongoDB, AWS packaging; conflicts with PG-only §5.1).
4. **vllm-project/semantic-router** (Apache-2.0, 6,155★, pushed today) — "programmable decision layer for models and compute"; v0.4 Sep-2026; ships open **Decision/Vela routing foundation models** (22-Sep-2026). Closest OSS analogue to the Intent Gateway + decision tier (§7, ADR-0063/0064), sits in front of vLLM (ADR-0057). → **LEARN** now, **EXTRACT** if the JEV logprob readout on Gemma 4 underperforms. Calibration features undocumented (unverified).
5. **OpenAdaptAI/OpenAdapt** (MIT, 1,775★, pushed today) — 2026 pivot: **compile a demonstration into a program; report VERIFIED only if an independent check against the system of record agrees; fail-closed outcomes** (halted-before-effect / reconciliation-required / policy-rejected). No LLM in the routine loop; web, native Win/mac/Linux, RDP, Citrix. The best external articulation of teach-once→deterministic-replay and of §0 "fail-loud or degrade-to-resolvable". Evidence self-reported, small-N. → **LEARN**; EXTRACT the independent-verifier contract into the Validation component.

---

## (1) Desktop / cowork clients & local runtimes

| Repo | License · ★ · last push | Relevance to v3 | Verdict |
|---|---|---|---|
| kuse-ai/kuse_cowork | MIT · 758 · 2026-09-07 | Rust+Tauri "Claude Cowork alternative", SolidJS UI, Docker-isolated tool exec, ~10 MB binary. No computer-use. v0.0.x. | LEARN (Tauri 2 + Rust agent-loop layout; Docker isolation of tool exec) |
| EDEAI/OpenFlux | MIT · 236 · 2026-09-17 | Tauri v2 agent desktop client: multi-LLM, long-term memory, browser automation. Small, slow cadence. | AVOID (too thin vs Open Cowork already reviewed) |
| trycua/cua | MIT core; Spaces & Driver-Bench FSL-1.1-MIT; perception ext AGPL · 29,697★ · today | "Computer-Use 2.0": Cua Driver (inspect/operate native apps + browsers on mac/Win/Linux via CLI/MCP/typed SDKs, can act in background without stealing focus), Lume local VMs, Cua Bench (tasks, eval, trajectory export), CUA-S1 small "System-1" models. | LEARN/EXTRACT (Driver's background-operation API shape, Bench trajectory format). AVOID bundling: mixed licences (FSL/AGPL) would need legal review and it is cloud-pull. |
| bytedance/UI-TARS-desktop | Apache-2.0 · 39,274★ · 2026-10-09 | Vision-first stack; conflicts with "no on-device LLM" + a11y-first. | AVOID phase 1 |

Net: nothing here beats the already-reviewed Open Cowork (2,207★, pushed yesterday) as a shell.

## (2) Accessibility-tree desktop automation + record/replay determinism

| Repo | License · ★ · push | Notes | Verdict |
|---|---|---|---|
| lahfir/agent-desktop | Apache-2.0 · 1,789 · 2026-10-06 | See top-5 #2. macOS only. | EXTRACT |
| mediar-ai/terminator | MIT · 1,655 · **2026-06-02** | "Playwright for Windows computer use" over UIA; README says Windows-only, no push for 4 months. Blog claims of cross-platform are stale. | LEARN (UIA selector grammar); AVOID as dep (stalled) |
| CursorTouch/Windows-MCP | MIT · 8,951 · today | MCP server for Windows computer use, no CV/fine-tuned model (UIA-based). Very active; "2M users via Claude Desktop extensions" unverified. | EXTRACT (Windows UIA tool surface for the edge gateway) |
| OpenAdaptAI/OpenAdapt | MIT · 1,775 · today | See top-5 #5. | LEARN/EXTRACT |
| microsoft/OmniParser (CC-BY, vision-only); telekinesis/uia-x/AutoGUI (0–3★, telekinesis AGPL) | — | Vision-only or toy. | AVOID |

Gap finding: **no mature OSS project covers all three a11y stacks (UIA + AX + AT-SPI) today.** agent-desktop (AX) + Windows-MCP (UIA) are the best-of-breed per OS; Linux AT-SPI has no credible candidate. v3 spec D-2b should state this explicitly and budget the AT-SPI adapter as net-new (or defer Linux desktop automation).

## (3) Local-first Markdown "second brain" / memory

| Repo | License · ★ · push | Notes | Verdict |
|---|---|---|---|
| tigerless-labs/agent-memory | MIT · 3,577 · 2026-10-13 | **Markdown files are the truth, SQLite index is a rebuildable cache**; BM25 FTS5 + optional local ONNX vectors (RRF); `mem sleep` consolidation where *deletions become proposals a human accepts* (`mem decide`); `recall --as-of` time-travel; stdio MCP. No cross-machine sync (relies on git). 0.1.0, no PyPI. | **EXTRACT** — this is the Personal Notebook (ADR-0065 "markdown local-first, server SoT") model almost verbatim; copy the file layout + proposal ledger, keep v3 server as SoT |
| basicmachines-co/basic-memory | **AGPL-3.0** · 4,172 · 2026-10-12 | Markdown + wikilink knowledge graph, SQLite *or Postgres* index, MCP (stdio/https), cloud bisync (rclone, paid). | LEARN only — AGPL is incompatible with shipping inside RAI Cowork; PG-index design is worth reading |
| sqliteai/sqlite-memory | non-standard licence · 129 · 2026-07-21 | Only one with real **offline-first CRDT sync** (block-level LWW); vendor-tied. | LEARN sync design; AVOID dep |

## (4) Lifecycle, registries, catalogs, skill versioning

| Repo | License · ★ · push | Notes | Verdict |
|---|---|---|---|
| agentskills/agentskills (spec) | Apache-2.0 · 26,131 · 2026-08-09 | The open SKILL.md standard: required `name`,`description`; optional `license`,`compatibility`,`metadata`, experimental `allowed-tools`; **no `version` field in core** — versions live in `metadata` or registry. Validator `skills-ref`. | **ADOPT** the format for v3 "Skill = workflow node" packaging (ADR-0058) — but note it is a *prompt/procedure* skill, not an executable DAG node; v3 needs a manifest superset |
| anthropics/skills (181k★) · vercel-labs/skills `npx skills` (MIT, 34.8k★) | both pushed 2026-10-09 | Reference content + cross-agent installer. | LEARN (install UX) |
| iflytek/skillhub | Apache-2.0 · 5,207 · today | **Self-hosted enterprise skill registry**: semver + tags (`beta`/`stable`/`latest`), namespaces (team/global), Owner/Admin/Member RBAC, promotion review, audit log, scanner, scoped API tokens; Spring Boot/Java 21 + PG16 + Redis + S3/MinIO, Helm chart. | EXTRACT the governance model (namespace→promotion→global, audit, token scopes) into v3's skill catalog; AVOID running a Java stack beside FastAPI |
| tech-leads-club/agent-skills (7,056★) · modelcontextprotocol/registry (7,356★) | both active Oct-2026 | Lockfile + content-hash integrity; official MCP `server.json` registry. | LEARN |
| a2aproject/A2A + a2a-python + a2a-inspector | Apache-2.0 · 26,142 / 2,200 / 501 · this month | Discovery is `/.well-known/agent-card.json`; **no official registry**; a2a-inspector validates cards. OpenAgora (Noxr3/openagora, 6★) is the only "A2A registry" and is not credible. | ADOPT SDK (already in ADR-0062); build the registry yourself — nothing to reuse |

Risk flag for B: three 2026 papers (arXiv 2605.11418, 2603.00195, 2608.08453) document **semantic supply-chain attacks via skill registries**. The v3 skill catalog needs a fail-closed admission gate (hash + scanner) from day one; mcp-gateway-registry and skillhub both already do this.

## (5) Intent routing / typed decisions / calibration

| Repo | License · ★ · push | Notes | Verdict |
|---|---|---|---|
| vllm-project/semantic-router | Apache-2.0 · 6,155 · today | See top-5 #4. | LEARN → EXTRACT |
| ulab-uiuc/LLMRouter | MIT · 3,006 · 2026-10-09 | Routing as a sequential decision process; 16+ routing methods; xRouteBench. Research-grade. | LEARN (benchmark harness for the JEV tier) |
| aurelio-labs/semantic-router | MIT · 3,946 · 2026-09-29 | Embedding routes from example utterances; returns `None` on no-match. | EXTRACT as the **cheap first-stage** of the Intent Gateway on pgvector (ADR-0064 already "build on pgvector") — it is ~200 lines of logic, do not add the dep |
| RouteLLM (lm-sys) | — | No commits since 2024-08 (secondary source). | AVOID |

No OSS project ships "typed decision + logprob calibration". arXiv 2606.24420 reports raw logprob-mean at 0.705 ROC-AUC vs 0.928 with multi-signal fusion. **For ADR-0063:** plan a post-hoc calibrator (Platt/isotonic on `(decision, was_correct)` from HITL outcomes) as a deterministic Validation component, not a prompt change.

## (6) MCP gateways / A2A tooling newer than Higress/ContextForge/agentgateway

| Repo | License · ★ · push | Notes | Verdict |
|---|---|---|---|
| agentic-community/mcp-gateway-registry | Apache-2.0 · 980 · 2026-10-13 | See top-5 #3. | LEARN/EXTRACT |
| microsoft/mcp-gateway | MIT · 878 · today | Kubernetes reverse proxy + session-aware routing for MCP servers. | LEARN (session routing on k8s) |
| docker/mcp-gateway | MIT · 1,600 · 2026-09-23 | Each MCP server in its own container; `docker mcp` plugin. | LEARN (per-server isolation for untrusted skills) |
| AmoyLab/Unla | MIT · 2,240 · 2026-10-13 | Config-only wrapping of REST APIs as MCP; Go; mgmt UI. | EXTRACT pattern for wrapping company REST systems (ADR-0061) |
| obot-platform/obot (MIT, 1,106★) · MikkoParkkola/mcp-gateway (82★) | today | Governance gateway (SSO in EE only); Rust binary with fixed ~15-tool surface + RFC 8693 token exchange (token-saving claim unverified). | LEARN (token-exchange identity propagation) |
| lasso-security/mcp-gateway (push Jan-2026), hyprmcp/mcp-gateway (archived Apr-2026) | — | Stalled. | AVOID |

## (7) Durable execution + HITL on Temporal

| Repo | License · ★ · push | Notes | Verdict |
|---|---|---|---|
| temporal-community/temporal-agent-harness | MIT · 96 · 2026-10-13 | See top-5 #1. | EXTRACT |
| temporal-community/temporal-ai-hitl-adk-langgraph | MIT · 5 · 2026-10-02 | Demo: `ask_human` suspends graph on a durable Signal; proves "framework-agnostic HITL lives in Temporal, not the agent framework". | LEARN |
| temporalio.contrib.openai_agents | GA 2026-03-23 (secondary source) | Official OpenAI-Agents-SDK ↔ Temporal integration. | LEARN (how they split model call = activity, tool = activity) |
| microsoft/agent-framework (14.1k★) · pydantic/pydantic-ai (20.6k★) | MIT · today | Both carry Temporal integrations + skills support. | LEARN |
| restate (4,557★) · dbos-transact-py (1,626★) · inngest/agent-kit (946★, push Apr-2026) | — | Temporal alternatives; v3 already runs a Temporal frontier scheduler. | AVOID |

Pattern worth copying: large LLM payloads must go through a payload-offload codec or they saturate workflow history. Checked: the repo already has `services/runtime/perf/payload_codec.py::SafeSizePayloadCodec` wired into worker/workflow/activate_flow — v3 only needs to point its offload at S3 (not MinIO-only) and say so in the SDD.

## (8) Evaluation harnesses for agent workflows

| Repo | License · ★ · push | Notes | Verdict |
|---|---|---|---|
| harbor-framework/harbor (+ terminal-bench) | Apache-2.0 · 6,104 · today | Container-based agent eval; runs Claude Code/OpenHands/Codex; parallel sandboxes (Daytona/Modal); RL rollout export. | LEARN (task/trajectory schema) — v3 goldens must run through ingress (§7.1), not sandboxes |
| UKGovernmentBEIS/inspect_ai | MIT · 3,003 · today | Solver/scorer/sandbox framework; strong log viewer; used by AISI. | EXTRACT (eval-log format + scorer abstraction) for `services/runtime/ai/eval` |
| confident-ai/deepeval (Apache, 18.9k★) · langchain-ai/agentevals (MIT, 749★, slow) | — | pytest-native agent metrics; trajectory-match evaluators. Would open a second eval path (§6.4 DRY). | LEARN |
| promptfoo/promptfoo | MIT · 25,997 · today | Eval + red-team (prompt injection, tool misuse). | EXTRACT red-team probe sets for guard bake-off (§7.4) |
| ai-boost/awesome-harness-engineering | 4,828 · today | Curated "harness engineering" list — maps 1:1 onto rules.md §0 vocabulary. | LEARN |

---

## Cross-cutting observations for the board

- **Licensing traps:** basic-memory, telekinesis, cua perception (AGPL); cua Spaces/Driver-Bench (FSL); OmniParser (CC-BY). Anything bundled into the RAI Cowork binary must be MIT/Apache — add a licence column to the ADR reuse table (§12).
- **OSS convergence validates three v3 bets:** accessibility-tree + deterministic refs over vision; Markdown-as-truth with a rebuildable index; HITL as a durable signal inside the workflow engine, not the agent framework.
- **v3 ahead of OSS:** HO cross-tenant read, Keycloak-bound tenancy, PG-RLS, guard-policy-as-data — no surveyed registry models tenancy.
- **OSS ahead of v3:** skill supply-chain admission (hash+scan, fail-closed), per-tool blocking, per-user egress token custody. Cheap now, expensive after go-live.
