# Research team A — Big-tech / enterprise-vendor patterns vs. v3 Digital Workforce

Scope: Microsoft, Google, AWS, Salesforce, ServiceNow, UiPath, OpenAI, Anthropic, as of 2026-10-14. Web-verified today unless marked *unverified* (secondary press only). Compared against `docs/specs/v3-digital-workforce.html` (R-0…R-28), the architecture doc, SDD ch.1 (state machine §1.4, pinning §1.5) and ADR-0058…0066.

## Verdict from this lens
v3 is **directionally aligned** with where the market converged in 2026: agent = durable identity; workflow nodes = versioned skills; scoped registry/catalog; deny-by-default policy at the tool boundary; approval gates; device-side execution; A2A for cross-boundary delegation. v3 is **ahead** of most vendors on immutable pinned versions + run-level pinning + deprecate/archive lineage (SDD §1.4–1.5) — Copilot Studio still has no rollback. The gaps are **operational**: known-good baseline + staged rollout, continuous evaluation of live runs, per-worker non-human identity, an adopted skill-manifest format, and a quarantine kill-switch. None block; five are cheap enough for M2c.

---

## Per-vendor

### 1. Microsoft (Copilot Studio · Agent Framework · Windows ODR)
**They do:** draft → publish; admin **Agent inventory** exposes owner, lastPublishedAt, channels, orchestration mode, model, per-connector operations (`requiresEndUserConsent`, `connectionProvider=User|Maker`) and an **`isQuarantined`** flag; agents carry an **Entra Agent ID** (non-human identity) [MS-1]. No version rollback (MS Q&A, May 2026) [MS-2]. Agent Framework: per-superstep checkpoint; HITL = `request_info` events persisted in the checkpoint, re-emitted on resume [MS-3]. Windows **On-device Agent Registry**: local MCP servers contained by default, per-agent access via Settings/Intune, consent + audit; prerelease [MS-4].

**Adopt:** (a) **non-human identity per Digital Worker** — Keycloak client per `worker_id` so MCP/A2A/http calls carry worker identity (SDD ch.8 uses `client_credentials` platform-wide, not per worker); (b) **`ops_status=quarantined`** orthogonal to lifecycle state, enforced in `RunWorkflow`, visible in `/workforce` (v3 has only "tạm dừng" in prose); (c) per-tool consent metadata (`requires_end_user_consent`, `connection_provider`) in the tool descriptor, reused by the Local Policy Enforcer overlay (R-9).

**v3 better:** immutable versions + run pinning; device policy is the **same server-signed pack** as cluster policy (R-9) rather than a separate Intune plane. ODR containment is worth LEARNing for the sidecar; ODR itself is Windows-only and prerelease — ignore as dependency.

### 2. Google (Gemini Enterprise Agent Platform · ADK · A2A)
**They do:** Agent Registry = inventory for **agents, MCP servers, tools, standalone skills (Preview), endpoints**, auto-registered from runtimes [G-1]. Agent Gateway = single ingress/egress enforcement point with per-agent **Agent Identity** (mTLS) and Model Armor [G-2][G-3]. ADK handles the A2A Agent Card handshake (`RemoteA2aAgent`) [G-4].

**Adopt:** **one registry index across kinds** (worker · skill · MCP server · endpoint · A2A card). v3 has `/catalog` (R-27), a separate card registry (ADR-0062) and an MCP Client Hub (SDD 7.5) — three discovery paths; one table with `kind` gives one RBAC/scope/usage/audit path (§0 "one component"). Register **endpoints** as owned objects (auth mode, egress policy), not only an allowlist in `http_gateway`.

**v3 better:** tenant-scoped policy-as-data with HO cross-tenant audit (R-19) fits two legal entities better than project-IAM; JWS-signed cards (ADR-0062) are stricter than Google's docs expose.

### 3. AWS (Bedrock AgentCore · Agentic AI Lens)
**They do:** Runtime (microVM/session), Gateway (APIs/MCP → tools, semantic tool search, **per-user limits on requests/tokens/connection time**), Identity (inbound IdP + **outbound OAuth token vault**), Memory, Browser (VM-isolated, replay), Code Interpreter, **Policy** (GA 2026-03-03: Cedar, NL→policy with automated reasoning, **temporal policies over session history** — ordering, cumulative limits, recorded approvals; deny-by-default), **Evaluations** (GA 2026-03-31: continuously samples live interactions, 13 evaluators), **Agent Registry** (preview 2026-04-09: agents/tools/MCP/skills with publish-approval workflow) [AWS-1][AWS-2]. Lens AGENTOPS02-BP03: version *all* behavioural config; designate a **known-good baseline distinct from "previous"**; automated rollback <5 min, rehearsed; **staged rollout at 5–10%**; correlate deploy timestamps with metric shifts [AWS-3].

**Adopt (highest value):** (a) **baseline + staged rollout** — SDD §1.5 has `pin_policy=latest_published|fixed(vN)` but no baseline tag or partial rollout (0 hits for canary/staged/baseline-as-tag); add `workflow_versions.is_baseline` and schedule-level `rollout{canary_pct, promote_after_n_ok}` in `_run_start_service`; rollback = repoint to baseline via existing `upgrade_proposals`. (b) **Continuous sampled evaluation of production runs** using the deterministic verifiers + decision-tier score (ADR-0063), writing `run_scores`, drift alert → auto-open `issue`; makes R-23 proactive instead of user-driven. (c) **Stateful predicates in `policy_dsl`** ("L3 write only after approval recorded in this run", "≤X outbound writes/run") — v3 budgets cover tokens, not effect sequencing.

**v3 better:** self-hosted LLM, no egress (ADR-0057); device replay with the user's own browser profile (AgentCore Browser is cloud-only, cannot use user SSO/OTP); one Temporal executor instead of separately billed Runtime/Gateway/Policy.

### 4. Salesforce Agentforce
**They do:** agent = topics × actions; **draft → Commit Version (locked snapshot) → Activate; exactly one live version; activating vN auto-deactivates vN-1**; version dropdown to test any version [SF-1]. **Testing Center**: synthetic cases generated from topics/actions, context variables (profile/channel), batch CSV with API names, blank expectation = fail [SF-2].

**Adopt:** (a) make "committed hash == published payload" a hard test (SDD §1.4 implies it via `gate_signature` + `definition_hash`); (b) **deterministic synthetic test-case generation** for the intent golden (R-14 ≥300 utterances) from `intent_example × job_roles × context`, owner approves — not hand-written.

**v3 better:** several published versions can be pinned by different schedules (Agentforce allows one live); deprecate/archive with lineage and reference-blocking (R-25).

### 5. ServiceNow (AI Agent Studio · AI Control Tower · Zurich)
**They do:** Control Tower registry tracks each AI asset's provider, lifecycle phase, state, **risk classification**, maps use cases to regulations; inventory of models, prompts, MCP servers, datasets; auto-discovery from logs [SN-1]. Zurich **agentic evaluations**: datasets + LLM-judge metrics (task completeness, tool use), results with issue tracing and suggested fixes, **compare behaviour across versions** [SN-2].

**Adopt:** `risk_class` + `regulations[]` on worker/skill read by the approver gate and RAI checklist (rules §11) — v3 has L0–L5 but no regulatory tag for CASAN/EU-AI-Act evidence; expose `kb_golden_report --compare`-style **version-to-version diff** on the profile page (T-32).

**v3 better:** deterministic-first evaluation with judge as observer (§4/§7); ServiceNow is judge-first.

### 6. UiPath (Maestro · Agents · Action Center · Autopilot)
**They do:** BPMN + DMN versioned together; **Maestro Case** (2026-06, event-sourced, replayable) and **Maestro Flow** (2026-08, single Git-versioned `.flow` TypeScript artifact authored by Claude Code/Cursor/Copilot) on one engine [UP-1][UP-2]. Agents **escalate to humans via escalation apps declared in the agent's guardrails** (low confidence, compliance checkpoints) [UP-3]; coding agent inserts HITL steps (GA 2026-09) [UP-4]. LLM-as-judge guardrail + BYO guardrail provider with fallback [UP-5]. Autopilot spans discover→build→debug→publish→monitor [UP-6].

**Adopt:** (a) **confidence-triggered escalation declared on the skill guardrail** (`escalate_to`, threshold) using the calibrated decision-tier score (R-14 already requires ECE) wired to `human_tasks`; v3 only escalates by L-level today. (b) **Git-friendly text export/diff** of `workflow_versions.definition` for T-28 "versions diff" and coding-agent authoring.

**v3 better:** one executor for DAG + device steps + A2A; "worker owns workflows, skills are nodes" is simpler for business users than Robot/Agent/Action products.

### 7. OpenAI (Agents SDK · AgentKit · Workspace Agents)
**They do:** **Agent Builder and Evals are being wound down** (official update 2026-06-03; gone 2026-11-30; Evals read-only 2026-10-31 *secondary*) — code → Agents SDK, NL → **Workspace Agents** (research preview 2026-04: persistent cloud agents, admin permissions on data/tools/actions, approval for sensitive tasks) [OA-1][OA-2]. Agents SDK 2026-04 adds a model-native harness with sandboxed execution [OA-3]. Computer-use status *unverified*.

**Adopt:** nothing technical; the lesson is that a visual multi-agent canvas died in 8 months while SDK + governed workspace agents survived — consistent with v3's "no Agent Loop Core, intent → typed JobPlan → Temporal" (ADR-0064, OQ-5).

**v3 better:** no vendor-hosted builder; in-repo deterministic evals.

### 8. Anthropic (Claude Cowork · Managed Agents · Agent Skills · MCP)
**They do:** **Agent Skills open spec**: `SKILL.md` frontmatter `name` (kebab ≤64 = dir name), `description` (≤1024, what + when), optional `license`, `compatibility`, `metadata`, experimental `allowed-tools`; `scripts/ references/ assets/`; **progressive disclosure** (~100-token metadata at startup → <5k-token body on activation → resources on demand); `skills-ref validate` [AN-1]. Cowork: folder-permission model, VM sandbox, **plugins + admin private marketplaces** (2026-02) [AN-2][AN-3 *secondary*]. Managed Agents (beta `managed-agents-2026-04-01`): agent definition vs **session**; **vaults** keep credentials out of definitions, matched to MCP servers by normalized URL, **real key injected only at the network boundary for allowed domains**; scheduled deployments [AN-4][AN-5].

**Adopt:** (a) **Agent Skills manifest as the portable form of a skill version** (0 hits for SKILL.md/allowed-tools in v3 docs): gives description-only loading for the intent router (R-14 kNN), portability to Claude Code/Cowork/Goose, and a validator; keep `skill_spec.schema.json` as the executable schema. (b) **Network-boundary secret injection for the device sidecar** — placeholder in-process, Edge Gateway/`http_gateway` attach the secret only for allow-listed hosts (extends `session_vault`, strengthens R-8/R-9 and SSRF posture). (c) Admin private marketplace shows **R-28/OQ-20 is lifecycle, not v3.1 polish** — install/uninstall/upgrade must materialize.

**v3 better:** server-signed policy identical on cluster and device (Cowork grants are local-only); no on-device LLM; Personal Notebook (ADR-0065) has a tenant-encrypted server SoT with owner-only audit — Cowork has none.

---

## Prioritised list

**Adopt now (M2c, T-25…T-32, no new infra)**
1. Known-good **baseline + staged rollout + rehearsed rollback** on `workflow_versions`/schedules (AWS BP03) — `lifecycle_v3.py`, `_run_start_service`.
2. **Agent Skills manifest** for skill versions + progressive disclosure in `ai/intent/` (Anthropic) — `skill_spec.schema.json`, `routes_skills.py`.
3. **Per-worker non-human identity** (Keycloak client per `worker_id`) for MCP/A2A/http calls + audit (Microsoft, Google) — `provision-keycloak.sh`, `a2a/`, `http_gateway.py`.
4. **`ops_status=quarantined`** on workers/skills, enforced in `RunWorkflow`, shown in `/workforce` (Copilot Studio) — `routes_v3_workers.py`, `workflow.py`.
5. **Continuous sampled evaluation** of live runs with deterministic verifiers + decision tier, drift → auto-issue (AgentCore, ServiceNow) — `ai/eval/`, `routes_issues.py`.

**Consider (M3 / v3.1, small ADR each)**
6. Stateful/temporal predicates in `policy_dsl` (AgentCore Policy) — after golden 2 MCP writes are live.
7. Unified registry index over catalog + MCP hub + A2A cards (Google/AWS Agent Registry).
8. Confidence-triggered escalation declared on skill guardrails (UiPath).
9. Git-friendly text export/diff of workflow definitions (Maestro Flow).
10. Synthetic test-case generation for the intent golden (Agentforce Testing Center).
11. `risk_class` + regulation tags per asset feeding RAI checklist (ServiceNow).
12. Network-boundary secret injection for the sidecar (Managed Agents vaults).

**Ignore for v3**
- Visual multi-agent canvases / Agent Loop Core (OpenAI retired Agent Builder; B already excluded).
- Cloud-hosted browser/computer-use (AgentCore Browser, OpenAI) — device-side replay with the user's profile is the better fit for OTP/SSO portals.
- Windows ODR as a dependency (Windows-only, prerelease) — LEARN containment only.
- Judge-first evaluation or BYO external guardrail providers (ServiceNow, UiPath) — conflicts with §4/§7 and ADR-0057.

## Risks of B's fixed decisions (this lens)
- **Full core rename** has no market analogue: vendors rename product surfaces, keep internals. Schedule risk only; hold T-20 to its 4 layered MRs.
- **UIA/AX/COM on 3 OSes in phase 1**: no vendor ships deterministic a11y replay across three OSes in one release; Microsoft's own agentic Windows surface is prerelease. Expect Linux + Office COM to slip out of the phase-1 gate.
- **Tauri 2 + Python sidecar with user privileges**: Cowork/Managed Agents run the runtime in a VM/sandbox; v3's Local Policy Enforcer (R-9) carries the whole safety burden — test adversarially (path traversal, allowlist bypass, overlay spoofing).

## Citations
- [MS-1] https://learn.microsoft.com/en-us/microsoft-copilot-studio/admin-agent-inventory (updated 2026-10-07)
- [MS-2] https://learn.microsoft.com/en-us/answers/questions/5894938/agent-no-longer-visible-in-ms-365-copilot
- [MS-3] https://learn.microsoft.com/agent-framework/user-guide/workflows/requests-and-responses · https://ravichaganti.com/blog/visualizing-and-checkpointing-workflows-in-microsoft-agent-framework/
- [MS-4] https://learn.microsoft.com/en-us/windows/ai/mcp/overview
- [G-1] https://docs.cloud.google.com/gemini-enterprise-agent-platform/govern/agent-registry
- [G-2] https://docs.cloud.google.com/gemini-enterprise-agent-platform/govern/gateways/agent-gateway-overview
- [G-3] https://codelabs.developers.google.com/cloudnet-agent-gateway
- [G-4] https://nexu.io/blog/google-adk-multi-agent-mcp-a2a (secondary)
- [AWS-1] https://aws.amazon.com/bedrock/agentcore/faqs/
- [AWS-2] https://dev.to/akaranjkar08/amazon-bedrock-agentcore-guide-production-ai-agents-2026-2gl (secondary, GA dates)
- [AWS-3] https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentops02-bp03.html
- [SF-1] https://trailhead.salesforce.com/content/learn/modules/new-agentforce-builder-quick-look/explore-the-new-agentforce-builder
- [SF-2] https://testdino.com/blog/ai-agents-salesforce (secondary)
- [SN-1] https://www.servicenow.com/community/now-assist-forum/ai-control-tower-the-one-central-hub-to-govern-every-ai-in-your/m-p/3569187
- [SN-2] https://www.servicenow.com/docs/r/zurich/intelligent-experiences/aia-eval-metrics-d27885e10395.html · https://www.servicenow.com/docs/r/zurich/delta-yokohama-zurich/zurich-yokohama-nowassistaiagents-release-notes.html
- [UP-1] https://uipath.com/product/maestro · https://docs.uipath.com/maestro/automation-suite/2.2510/user-guide/value-proposition
- [UP-2] https://www.nasdaq.com/press-release/uipath-introduces-uipath-maestro-flow-delivering-developer-first-orchestration-coding
- [UP-3] https://docs.uipath.com/action-center/automation-suite/2.2510/release-notes/2-2510-2
- [UP-4] https://docs.uipath.com/action-center/automation-cloud/latest/release-notes/september-2026
- [UP-5] https://docs.uipath.com/agents/automation-cloud/latest/release-notes/september-2026
- [UP-6] https://docs.uipath.com/autopilot/other/latest/user-guide/autopilot-faq
- [OA-1] https://openai.com/index/introducing-agentkit/ (2026-06-03 update) · https://mcp.directory/blog/openai-agentkit-deprecation-2026 (secondary)
- [OA-2] https://venturebeat.com/orchestration/openai-unveils-workspace-agents-a-successor-to-custom-gpts-for-enterprises-that-can-plug-directly-into-slack-salesforce-and-more
- [OA-3] https://openai.com/index/the-next-evolution-of-the-agents-sdk/
- [AN-1] https://agentskills.io/specification
- [AN-2] https://claude.com/resources/articles/cowork-plugins-across-enterprise
- [AN-3] https://pasqualepillitteri.it/en/news/755/anthropic-managed-agents-cowork-ga-april-9-2026 (secondary)
- [AN-4] https://platform.claude.com/docs/managed-agents/vaults · https://platform.claude.com/docs/managed-agents/mcp-connector
- [AN-5] https://claude.com/blog/whats-new-in-claude-managed-agents
