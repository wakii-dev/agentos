---
inclusion: manual
---

> English translation of rules.md. The Vietnamese rules.md is the authoritative, always-loaded copy;
> on any difference rules.md wins.
> Update both in the same change.

# Rules — AgentOps (frt-aix-bo)

## How to use (read first)

- **This is the SINGLE rule file of the repo.** `inclusion: always` → loaded every session. Every agent rule of the workspace lives here; do not scatter across many steering files anymore.
- **`CLAUDE.md` imports this file** (first line `@.kiro/steering/rules.md`) — Claude Code reads the rules through it. Do not copy rules into `CLAUDE.md` (keep only the repo map + commands there).
- **Personal / global rules** (identity, preferences, personal machine) live OUTSIDE the repo (`~/.kiro`, `~/.claude`) — DO NOT put them here. The shared file: **no person names, no personal emails, no hardcoded model names** ("the highest model currently available").
- **The original 14 old steering files** have been merged here; **`RAI.md`** (steering-disabled) was only moved to the archive, **dropped — NOT merged** (see Appendix B). All live in `docs/conventions/steering-archive/` (kept for history, **NO longer loaded**).
- **Structure:** §0 Harness north-star → §1–§2 way of working → §3–§6 architecture/LLM/infra/code → §7–§8 evaluation/review → §9–§12 security/debt/BMAD/verify → §13 change discipline. End: **Appendix A** (secret patterns) + **Appendix B** (source mapping).
- **Format of each section:** rule → anti-pattern (BLOCK) → conformance gate. Vietnamese, short.
- **Every fact (path/symbol/command/port/service) has been verified against the code (2026-10-11).** Code changes → update this file together with the MR.
- **§0 is the north-star:** every other section is a concrete application. Conflict → prioritize the architecture invariant; an approved feature does NOT override an architecture invariant. **When in doubt → ask B (Builder), don't guess.**

## Table of contents

- **§0** — North-star: AgentOps IS the Harness / AI Agent OS
- **§1** — Lifecycle of a task (9 steps)
- **§2** — Splitting the DAG (sub-agent) + Context7 mandatory
- **§3** — Platform architecture (no per-case · persona=archetype · wizard 1 edit surface · frontend)
- **§4** — LLM & safety
- **§5** — Infrastructure & deploy
- **§6** — Code quality (Code Health Guardrails)
- **§7** — Evaluation
- **§8** — Review (senior review + MR self-review)
- **§9** — Security before commit/push
- **§10** — Technical debt (ledger-first)
- **§11** — BMAD (operating model & commit rules)
- **§12** — Verify state before claiming
- **§13** — Change discipline: respect the architecture, no drift, no gold-plating, no patch-on-patch (before coding + when a bug appears)
- **Appendix A** — Pattern catalog (secret/PII)
- **Appendix B** — Merged sources (old file → section)

---

## §0. North-star — AgentOps IS the Harness / AI Agent OS

> **North-star (ABOVE every other section).** Every task — trace, fix, feature, refactor, spec — MUST be thought of and done as **Harness engineering (L3)**, NOT as a small isolated patch. The remaining sections are **concrete applications** of this one.

**Definition.** In the 4-layer sovereign AI stack (Infrastructure · Model · **Harness** · Knowledge), **L3 = Harness = the AgentOps platform itself** — the deterministic engineering wrapper that orchestrates agents, enforces policy, observes, and governs the lifecycle. This is the **AI Agent OS**, not "an app that uses an LLM".

### Invariant (remember)

1. **Identity:** every capability is an **increment of the harness**, not a standalone feature.
2. **Reliability = engineer the harness, NOT perfect the LLM.** A non-deterministic LLM is the default; reliability comes from **Context grounding + deterministic Validation + HITL/Governance gate** wrapped around it. If the solution is "make the LLM more accurate (add prompt/examples)" → **wrong layer**.
3. **Every task maps to ≥1 of the 7 harness components** (table below); fix at **that component's tier (generic)**, reuse the **canonical path**.
4. **Fix at the harness/generic tier — NOT per-case.** A failing use case = a **generic gap** in a component; fix it there with the use case as a **test**, don't add a dedicated shortcut.
5. **CASAN alignment:** every task **raises (or does not lower)** the CASAN score of the component it touches + leaves a **measurable Outcome** (accuracy/cost/latency/MTTR).

### 7 Harness components → code home (verified)

> Table SoT: `docs/architecture/agentops-casan-readiness-scorecard.html`. The code homes below have been confirmed by grepping/reading the code.

| # | Component | Role | Code home |
|---|-----------|---------|-----------|
| 1 | **Context** (Ngữ cảnh) | ground input/state for the LLM with real data/DSL | `services/runtime/workflow.py` + DSL template vars |
| 2 | **Tool** (Công cụ) | agent capability via registry, not unlimited freedom | `services/runtime/tools/` (`registry.py`, `tool_catalog_store.py`, `builtin_tools.py`) + `agent_types/` |
| 3 | **Validation** (Kiểm định) | verify output deterministically, fail-loud | `services/runtime/ai/eval/` (including `grounding.py`) + `ai/kb_answer_verify.py` |
| 4 | **Security** (Bảo mật) | redact PII, vault secret before entering the LLM | `services/runtime/ai/redactor.py` + `session_vault.py` |
| 5 | **Governance** (Quản trị) | delegation L0–L5, policy gate, HITL | `services/runtime/agents/governance_agent.py` + `policy_dsl.py` + `agents/delegation_hint.py` |
| 6 | **AgentOps** | observability, cost, audit of every call | OTel + `ai_invocations` table (`migrations_ai.py`, `ai/audit.py`) |
| 7 | **Orchestration** (Điều phối) | wire the DAG, durable execution | `services/runtime/dag_scheduler.py` + `agents/router.py` + Temporal |

### Anti-pattern (BLOCK)

- ❌ **Per-case patch / a local `if`** instead of fixing the component at the generic tier.
- ❌ **"Make the LLM perfect"** (add prompt/examples/mandatory-instruction) to close one case instead of wrapping it with **Context grounding + deterministic Validation**.
- ❌ **Bespoke logic outside the 7 components** (ad-hoc inference in the builder instead of the Context layer; a one-off check instead of the Validation layer).
- ❌ **Build a capability without locating its component** → ownership is blurry, cannot be measured.
- ❌ **Silent-wrong** at any boundary (bind the wrong source, lose a join side, drop data) — the Harness must **fail-loud or degrade-to-resolvable**.
- ❌ **Done without raising CASAN / without an Outcome** — "it runs" is necessary, NOT sufficient.

### Conformance gate (YES to all before building AND before done)

1. Which **harness component** does this task belong to? Can't map it → stop, ask B (Builder).
2. Does reliability come from the **harness** (grounding + verify + HITL) or from "a more correct LLM"? The latter → redesign.
3. Fix at the **component tier (generic)**, reuse the **canonical path** — not per-case/bespoke?
4. Every boundary **fail-loud or degrade-to-resolvable** — no silent-wrong?
5. Does it **raise/not lower CASAN** + leave a **measurable Outcome**?
6. Have you reviewed the relevant application sections (§3 architecture, §4 LLM, §5 infra, §11 BMAD)?

---

## §1. Lifecycle of a task (9 steps)

> **Hard rule: NEVER implement before there is an approved spec.** After approval → run **autonomous** until done.
> **Stay on track:** when patching/fixing later, re-read the spec BEFORE editing; every change traces back to 1 requirement; need to go out of scope → update the spec + ask B first, DO NOT drift.

1. **Ask everything up front** — gather enough information + clarification BEFORE starting. After approval you will not ask again (see Autonomous).
2. **Spec first** — create **1 HTML file** `docs/specs/<slug>.html` following `docs/specs/_template.html` (Kiro-style consolidated, correct section order: **Changelog · Context · Requirements · Design · Tasks · Verification · Open Questions · References · Reviewer Log**). Every technical decision must have a **Context7 verify** recorded in §Design (Context7 rule → §2). Style = Apple-clean, inline CSS, light/dark, no external deps; **architecture/flow/sequence drawings MUST be visual HTML** (inline SVG using CSS vars, or CSS box-arrow) — **FORBIDDEN: mermaid / ASCII-art / plain text** (`<pre>` only for code/schema/CLI). §Reviewer Log is **append-only** (each pass adds `Pass N — YYYY-MM-DD`, DO NOT overwrite).
3. **One shared approval gate** — approve the WHOLE spec via the prompt **`approve spec <slug>`** (out-of-band). DO NOT store approval state in the HTML, DO NOT route a portal, DO NOT split the gate per-section. Code only after approval.
4. **Handoff DAG** — orchestrator prompt at `docs/_handoff/<slug>.md`; each stage writes `docs/_handoff/<slug>-stage-N-done.md` (files changed, API contract + shape, test count, Context7 versions). Stage N+1 reads the stage-N handoff. (DAG-splitting rule → §2.)
5. **Implement within the DAG** — §Design + §Tasks are completed **in parallel** with the code (DO NOT write everything first then code). Each sub-agent edits its own section; 1 owner/spec at a time (avoid write-conflicts). Every task goes through **§13** (read before writing, no fabrication, no gold-plating; on a bug ⇒ procedure 13.3, the 2-times rule).
6. **Scope check** — at the end of each stage + before done: re-read §Tasks/§Requirements, mark each deliverable **✅** (code + test + wired, usable by the user) or **❌** (stub/placeholder). Still ❌ → keep going, DO NOT declare done. Especially check UI wiring + the real E2E flow.
7. **Real E2E** — via the **kind cluster** (deploy-fast FIRST), called through the **ingress**; **Playwright** for UI flows; **golden-gate through the ingress** for AI. DO NOT E2E with a standalone `uvicorn`/`pytest` (bypasses ingress/SSE/Temporal/MinIO/auth → false-pass). (E2E-on-kind mechanism → §5.8; golden eval → §7.1.)
8. **Senior review loop** — spawn a reviewer (role senior architect, **the highest model currently available**), self-patch, rerun tests, loop until 0 findings `[P0]`–`[P3]` (details → §8).
9. **Security scan → commit** — scan the whole diff for secrets/PII BEFORE commit (details → §9). **Push ONLY when requested.**

**Autonomous.** Approving the spec = delegation to run continuously: implement → test → fix → scope → E2E → review → patch → scan → commit, **WITHOUT stopping to ask midway**. Small ambiguity → pick the safest option, record it in §Design under "Autonomous Decisions". Only **STOP** in 2 cases: (a) security scan **[BLOCK]** (secret/PII — a human must rotate/remove); (b) a **large scope change** outside the plan (needs B re-approval).

### Anti-pattern (BLOCK)

- ❌ Implement before `approve spec <slug>`.
- ❌ Store approval state in the HTML / create an approval portal route / split the gate per-section.
- ❌ Write all of §Design/§Tasks first then code (must be in parallel within the DAG).
- ❌ Declare done while there are still ❌ in scope, or only unit tests pass but no real E2E through kind.
- ❌ E2E with a standalone `uvicorn`/`pytest` (false-pass).
- ❌ Ask for confirmation midway after approval (except the 2 autonomous exceptions).
- ❌ Commit before scanning; push when not requested.

### Conformance gate (before done)

1. Is there a `docs/specs/<slug>.html` following the template + an `approve spec <slug>`?
2. Does every technical decision have a Context7 verify recorded in §Design?
3. Are the handoffs `<slug>.md` + `<slug>-stage-N-done.md` complete?
4. Is scope 100% ✅ (code + test + wired, usable by the user)?
5. Real E2E through kind/ingress (+ Playwright/golden if there is UI/flow)?
6. Senior review 0 `[P0]`–`[P1]`; scan CLEAN (no `[BLOCK]`)?

---

## §2. Splitting the DAG (sub-agent) + Context7 mandatory

> **Hard rule: a task with ≥2 deliverables MUST be done as a DAG** (not sequentially by hand).

- **Maximum parallelism** — **NO limit on the number of sub-agents** running in parallel. The DAG (dependency graph) decides what runs in parallel and what runs sequentially. The ONLY condition for parallelism: **not editing a shared file**.
- **Dependency ⇒ later stage** — if D(b) needs the output of D(a) → D(a) in an earlier stage, D(b) in a later stage; the later stage reads the earlier stage's handoff.
- **Cohesive slice** — each sub-agent receives **1 coherent slice of work**, sized to fit today's large context. **NO hard ceiling** of ≤5 deliverables/agent or ≤2 agents/stage (drop the old cap).
- **Detect conflicts BEFORE running** — list the files each agent will **create/edit**; overlapping files ⇒ DO NOT run them in parallel, split into stages or merge the owner.
- **A gate per stage** — each stage has an **exit gate verified by a COMMAND** (test/grep/build/curl, no human judgment needed) + **1 handoff file**.
- **Thin orchestrator** — the orchestrator only: checks gates, makes small fixes, aggregates, writes handoffs, launches the next stage. DOES NOT take on implementing a whole stage itself.
- **Long tasks → run in the background**; the orchestrator polls, does not block.

**Sub-agent prompt template (short):** `TASK` (1–2 sentences) · `WORKING DIR` · `CONTEXT` (≤5 lines) · `FILES TO READ` (agent reads them itself) · `CONTEXT7` (verify deps before coding) · `DELIVERABLES + FILES TO WRITE` (list clearly to check conflicts) · `TEMPLATE + CANONICAL PATH + BOUNDARY CONTRACT` (§13.1) · `EXIT GATE` (verify command) · `HANDOFF` (`docs/_handoff/<slug>-stage-N-done.md`).

**Orchestrator file template `docs/_handoff/<slug>.md`** (written after B approves the spec, before running the first stage):

```markdown
# <slug> — Execution Prompt
> Plan: docs/specs/<slug>.html (B approved <date>) · Stages: N · Deliverables: M

## TASK            1–2 sentences
## WORKING DIR     <repo-root>, branch <feature> (branched off `ci`)
## CONTEXT         ≤5 lines: current state, model/endpoint, test command (PG), what already exists
## B DECISIONS     the settled OQs (must be reflected)
## CONSTRAINTS     point to the relevant §0/§3/§4/§5/§6/§13 + task-specific prohibitions; no commit within a stage

## STAGES (DAG)
### Stage k: <name>   — Reads: <slug>-stage-(k-1)-done.md
| Agent | Deliverables (T-x) | FILES TO WRITE (no overlap between agents in the same stage) | Template / canonical path |
- Exit gate: specific command (pytest/vitest/grep/curl/runner) + scope ✅ for each T-x
- Handoff: docs/_handoff/<slug>-stage-k-done.md (files changed · contract/shape · test count · Context7 versions · metrics)

### Final stage: E2E kind + golden (if there is AI) → Senior review (§8.8) → scan (§9) → commit

## ORCHESTRATOR    re-read the spec each stage · run the stage via sub-agents · self-verify the exit gate by command ·
                   FAIL ⇒ procedure §13.3 within that stage, no skipping · write handoff · next stage
## ERROR RECOVERY  agent returns incomplete ⇒ re-run the missing part with narrow scope · infra dies ⇒ restart, no mock ·
                   long task ⇒ run in background · Context7 unavailable ⇒ record `unverified`
## FINAL EXIT      R/T 100% ✅ · E2E/golden meets spec threshold · review 0 P0–P1 · scan CLEAN · commit
```

### Anti-pattern (BLOCK)

- ❌ A task with ≥2 deliverables done sequentially by hand, no DAG.
- ❌ 2 agents in parallel editing the same file (write-conflict).
- ❌ Imposing a **hard ceiling** on the number of agents/deliverables to reduce parallelism — the opposite: maximum parallelism when safe.
- ❌ The orchestrator implementing a whole stage itself instead of delegating to sub-agents.
- ❌ A stage with no command-verified exit gate / no handoff.

### Conformance gate

1. Task with ≥2 deliverables → have you built the DAG (nodes + dependency edges)?
2. Have you listed the files each agent edits, confirmed **no overlap** for the parallel branches?
3. Are dependencies split into the correct stages (the later stage reads the earlier handoff)?
4. Does each stage have an exit gate (command) + handoff `<slug>-stage-N-done.md`?
5. Does the orchestrator only check gates / make small fixes / aggregate?

### Context7 mandatory (throughout §1–§2; the reviewer re-checks in §8.4)

- Before **PROPOSING** an architecture/tool/library in the spec **AND** before **CODING**: use Context7 (`resolve-library-id` + `query-docs`) to verify (a) the **latest version**, (b) **best practice / current API** (not deprecated), (c) whether there is a **newer/better technology** for the same use case.
- **Record the result** (version + verified pattern) in the spec **§Design**.
- Context7 **unavailable** → proceed with the best version you know, clearly record **`unverified`** in §Design.
- **BLOCK:** proposing/coding based on stale knowledge without verifying; using a deprecated pattern in new code.

---

## §3. Platform architecture (no per-case · persona=archetype · wizard · frontend)

> **↑ Application of §0 Harness.** Fix everything at the **generic tier of a harness component**, do not patch per-case.
> Run the conformance gate (§3.3 + §3.6 + §3.7) **before building** a capability AND **before declaring done**.
> A violation = **BLOCK**: fix at the shared/generic/workflow tier, do not ship a local patch.

### 3.1 Invariant — this is a GENERAL platform, NOT a tool for 1 use case

1. The user brings **their own use case** (the process they run every day).
2. The system **builds the team itself**: it picks an **archetype** (registry of **14 kinds** in `agent_types`, mapped to **4 families**), instantiates a **persona** (each agent = 1 persona inheriting 1 archetype, doing **exactly 1 job**), and **wires** them into a workflow DAG.
3. The user **reviews + edits each agent** via the **Spec form** ("form Đặc tả", per-agent edit form) to match their intent — the automatic proposal is the STARTING POINT, not the final answer.
4. **Dry-run** verify (golden-gate / R-10 catches wrong output, fail-loud) → **activate** + run.

> A specific use case (reconciliation, bank recon, cash/e-wallet…) is a **TEST CASE** that validates the general system. The system **NEVER** builds for one use case. A use case that cannot run through the general flow = a **GENERIC GAP** → fix at the generic tier with the use case as a test, DO NOT add a shortcut.

### 3.2 FORBIDDEN anti-patterns (BLOCK) — no per-case hardcode

- ❌ **Per-case composer/builder** hardcoding the chain of 1 use case (`build_<usecase>_spec`, `<usecase>_chain.py`).
- ❌ **Per-case extractor/recognizer** ("if intent == <usecase> then build the <usecase> chain").
- ❌ **Bridge/override** that goes around the general pipeline to force a specific output.
- ❌ **Mega-agent** doing many jobs (violates persona = 1 archetype = 1 job).
- ❌ **Per-case FE preset** hardcoding the op-chain shape of 1 use case.
- ❌ **Optimizing for one measurable metric** (golden/test green, "make it run") by hardcoding the answer instead of letting the general system generate it. Green is **necessary, NOT sufficient** — the structure must conform.
- ❌ Naming **production** files/functions after a use case (`reconciliation_*`, `tax_*`) for composition logic. Use-case names are only for **test/fixture**.

### 3.3 Conformance gate — no per-case (YES to all; any NO → STOP, fix at the generic tier)

1. Does the capability go through the **general pipeline** (analyze → unified composer → per-agent ops → wire DAG → Spec form → dry-run → activate), NOT through a per-case file?
2. Is the output a **team of personas** (each 1 archetype, 1 job) matching the `builtin_usecase*_team` shape — no mega-agent, no hardcoded chain?
3. If a file/function I add is named after a use case → it is a **TEST/fixture**, not production composition?
4. Does the user achieve correctness by **editing the proposed team** (per-agent edit form + golden-gate), NOT by code that hardcodes the answer?
5. Have you **compared the structure** of the output against the canonical references (§3.9) before declaring done?

> **ONE op→agent path (unified):** every op → agent goes through the SINGLE wrapper `_agent_factory.py::op_to_agent` for **BOTH** lanes. Classic lane: `team_compose.compose_team_from_analysis` (builds + consumes `work_chain.CanonicalOpChain`); `team_composer.propose_team` is only a **thin shim** calling `compose_team_from_analysis`. Intake lane: `intake_builder.build_from_mapped` → the same `op_to_agent`. **DO NOT extend** the second path `spec_generator.generate_agent_specs` (LLM free-decompose, only lingering in cached-spec heal `routes_teams_propose.py`); if you touch it → route it back through `op_to_agent`.

### 3.4 Wizard teams/new — INV-1: the 5 steps are ONE workflow, `DraftState` is the SoT

- The wizard is ONE workflow, NOT 5 independent screens: `recruit` → `propose` → `orchestrate` → `trial` → `activate` (= `PHASES` in `draftReducer.ts`). The output of step N = the input of step N+1.
- **DO NOT fork by entry-mode**: the step-tab chrome is ONE shared clickable `<nav>`; the field `DraftState.entryMode` has been **dropped entirely** (pre-golive, no back-compat). Chat is a permanent assistant at every step, not a "mode". *(The op-provenance `entry_mode` 'intake'/'analysis' in `work_chain`/`OpProvenance` is a DIFFERENT thing — KEEP it.)*
- **`DraftState` (`draftReducer.ts`) is the SINGLE SOURCE OF TRUTH** for everything durable (`analysis → agents + graph → graph edits → trialResults → activationResult`), and the SINGLE WRITER (one pure reducer, every merge rule lives inside it — `mergeAgents`, action `TEAM_BUILT`). Persist server-side; re-hydrate via the `HYDRATE` action on resume.
- Seamless chain + inheritance at each step. Editing an early step → invalidate downstream (`proposeStale`; the trial high-water resets on `PROPOSE`). Respect it.

### 3.5 Wizard — INV-2: ONE shared op-chain edit surface, used at every step

- The op-chain ("Các bước xử lý", "the processing steps") is edited through **ONE shared, data-agnostic presentational component** `OpChainEditorCore.tsx` + a thin per-step **Container** adapter:
  - *Analysis/intake Container:* `IntakeOpChainContainer.tsx`.
  - *Spec/per-agent Container:* `AgentOpChainContainer.tsx` (replaces `AgentOpChainView.tsx`, **deleted**).
- Shape mapping (op ↔ picker verb, round-trip-safe) lives in **ONE shared adapter** `components/builder/agentOpAdapter.ts`.
- Two data shapes per step — edited by the SAME core: BEFORE the team is built (intake) = `intake.transforms[]` team-wide; AFTER it is built (Propose →) = per-agent `agent_spec.operations[]` (only the ops of THAT agent — do not splice the whole team chain).
- The edit form is the **user's error-correction surface**: keep it friendly-first. Technical fields (inputs/outputs/schema/acceptance/raw) belong to the **advanced** disclosure, never the primary surface.
- **Editability GATE = deepEqual round-trip, NOT a field-whitelist.** `agentOpAdapter.ts::canEditAsPicker` is the **final authority**: the picker only shows when `raise → no-op edit → lower` reproduces the op **byte-for-byte** (deep-equal, order-sensitive, across all of `params`). Any difference (including a BE-default injection like `join_how=inner`) ⇒ read-only (advanced raw editor), NO silent edit. *(Why: a whitelist once caused silent data corruption — a no-op save dropped/reordered a sibling key.)*

### 3.6 Wizard FORBIDDEN anti-patterns (BLOCK) + conformance gate

**BLOCK:**
- ❌ A **per-step/per-screen** op-chain editor (a 2nd/3rd component editing ops with capability different from the core).
- ❌ A **describe-only/read-only "editor"** where the user actually needs to change a param (key/column/tolerance) → must use the core.
- ❌ A **parallel state field** duplicating what `DraftState` already owns — add it to the reducer or derive it, NOT a sidecar `useState`.
- ❌ **Detaching a step** from the workflow (editing within a step without flowing the result back through the reducer/server persist).
- ❌ A **technical-first edit form** for an end-user step (raw inputs/outputs/schema as the primary surface).
- ❌ **Reverse-mapping op → picker by a field-whitelist** (must be a deepEqual round-trip across all of `params`).
- ❌ A **new op-chain endpoint** when `/intake/*`, agent-spec update, and `/trial` are already enough.

**Conformance gate (YES to all; NO → STOP, fix at the shared/workflow tier):**
1. Does the op-chain editing UI go through the **shared `OpChainEditorCore` + one Container** (reusing `agentOpAdapter`), NOT a new per-step editor?
2. Is **`DraftState` the SINGLE durable store** read/written for the workflow data — no parallel `useState`, with changes flowing back so the next step inherits them?
3. If you touched a step → have you verified the **step-by-step chain still holds** (output→input; stale/reset honored; resume/`HYDRATE` still works)?
4. Is the end-user edit surface **friendly-first**, with technical fields in advanced — consistent across Analysis / Propose / Spec ("Phân tích / Đề xuất / Đặc tả")?
5. Do you **reuse** the existing endpoint + shared adapter instead of minting a one-off?

### 3.7 Frontend — token / router / typed-api (applies to `services/ui`)

**Invariant:** every style via a **semantic token**; every intra-app nav via the **router**; every data fetch via the **typed `lib/api.js` + TanStack Query**; every control has an **a11y label + focus management**.

**FORBIDDEN anti-patterns (BLOCK before commit):**

| Anti-pattern | Severity | Fix |
|---|---|---|
| Raw Tailwind palette (`bg-green-500`, `text-blue-700`, `border-gray-200`, `ring/from/to/via-{color}-{n}`) | **P0** | Semantic token (`bg-status-ok-bg`, `text-ink`, `border-line-soft`) |
| `window.location.href` for intra-app nav | **P0** | `useNavigate()` (react-router-dom); SSO external redirect OK with a comment + flag |
| Raw `fetch()` in a page/component | **P1** | Add a method to `lib/api.js`, call via TanStack Query |
| `(api as any).method()` | **P1** | Add a typed signature to `lib/api.js` first |
| Missing `htmlFor` / `aria-label` | **P1** | Pair `<label htmlFor>` ↔ `<input id>`; an icon-only button needs `aria-label` |
| Modal/drawer without a focus trap | **P1** | Tab/Shift+Tab must cycle within the overlay |

**Conformance gate (before commit):** diff-scoped `eslint --quiet` (pre-commit gate) **passes**; palette **net-zero**; i18n `en` == `vi` **balanced**. A deviation needs an **ADR** — no raw-palette/raw-fetch "temporarily".

**FE surface — `services/ui` vs `services/ui-v2`:** the FE rules above currently apply **only to `services/ui`** (React 19 + Vite, hosting the wizard teams/new) via the old frontend steering's `fileMatchPattern: services/ui/**`; the full canonical: `docs/conventions/frontend-architecture.md`. There is a new FE tree **`services/ui-v2`** (independent Vite/React/TS; portal v2 in development) — **NOT YET** in scope of the token/router rules and **NOT YET** hosting the wizard. When `ui-v2` becomes the main FE → expand the scope + port the rules to `ui-v2`.

### 3.8 When in doubt — ask, don't guess

If where to put the generic/shared piece is unclear → **ASK a human** (cheaper than one architecturally-wrong redo). State the architecture you believe is correct (general pipeline; Presentational core + Container; `DraftState` SoT) and confirm before building. An approved *feature* goal **DOES NOT override** an *architecture* invariant — a green feature built on hardcode / a per-step editor fork is a **defect**, not done.

### 3.9 Canonical references (must MATCH the code — verify before editing)

| Role | Path · Symbol | Note |
|---|---|---|
| Archetype registry (14) → family (4) | `services/runtime/agent_types/__init__.py` (registry) + `services/runtime/agents/__init__.py` (family map) | the `agent_types` registry = **14** archetypes incl. `db_insert` (assert `test_agent_types_registry` / `test_org_chart` == 14); `AgentFamily`=4 (human/ai/system/governance) derived via `_ARCHETYPE_TO_FAMILY` (13 are mapped; `db_insert` has no family yet); the legacy `AgentKind`(8) has been REMOVED |
| Sample team shape (persona=archetype=1 job) | `services/runtime/ai/builtin_usecase{1..7}_team.py` | the auto-build structure must generate; wire with edge `source:"agent"` |
| Unified composer — ONE op→agent | `services/runtime/ai/_agent_factory.py::op_to_agent` | the SINGLE wrapper for both lanes |
| Classic lane | `services/runtime/ai/team_compose.py::compose_team_from_analysis`; `team_composer.py::propose_team` (thin shim); `work_chain.py` (`CanonicalOpChain`) | — |
| Intake lane | `services/runtime/ai/intake_builder.py::build_from_mapped` | → the same `op_to_agent` |
| Param synthesis / DAG wiring | `services/runtime/ai/_synth_params.py::synthesize_op_params`; `spec_workflow.py::build_workflow_definition` | `synthesize_op_params` split out into `_synth_params.py` (coherence P2b); `operation_synthesizer.py` STILL exists (hosts `synthesize_operations` + pending-recording helpers) |
| LLM free-decompose path (DO NOT extend) | `services/runtime/ai/spec_generator.py::generate_agent_specs`; `services/api/routes_teams_propose.py` | only lingering in cached-spec heal → route back through `op_to_agent` |
| Workflow SoT (wizard) | `services/ui/src/pages-next/teamCreation/draftReducer.ts` | `PHASES`, `DraftState` (SoT), `mergeAgents`, `TEAM_BUILT`/`HYDRATE`, `proposeStale`; `entryMode` dropped |
| Shared edit core (presentational) | `services/ui/src/pages-next/teamCreation/OpChainEditorCore.tsx` | used via a Container |
| Intake Container | `services/ui/src/pages-next/teamCreation/IntakeOpChainContainer.tsx` | — |
| Per-agent Container (Spec) | `services/ui/src/components/builder/AgentOpChainContainer.tsx` | replaces `AgentOpChainView.tsx` (deleted) |
| Shared shape-adapter + GATE | `services/ui/src/components/builder/agentOpAdapter.ts` | `canEditAsPicker` (deepEqual round-trip = final authority), `raiseOp`/`lowerVerbBack`; shape mappers split out into `agentOpAdapterShapes.ts` (only for the 500-LOC guardrail, NOT a 2nd surface) |
| Pickers | `services/ui/src/pages-next/teamCreation/OpChainPickers*.tsx` | — |
| Host + Spec wiring | `services/ui/src/pages-next/TeamCreation.tsx`; `components/builder/AgentSpecForm.tsx` + `AgentProfilePanel.tsx` | — |
| General verify (silent-wrong guard) | `services/runtime/ai/_intake_from_example_verify.py`, `_intake_full_validate.py` (golden-gate / R-10) | KEEP generic, not per-case |
| FE canonical full rules | `docs/conventions/frontend-architecture.md` | token table, theming, routing, data-fetch, a11y, ADR deviation |

---

## §4. LLM & safety

> Apply the Harness north-star: reliability comes from the **harness** (Context grounding + deterministic Validation + Governance/HITL) wrapped around the model, NOT from "making the LLM more correct". LLM features map to the **Security / Validation / Governance** components.

### 4.1 Model & routing — self-hosted, chosen by config (ADR-0057)

- **Platform features DO NOT use an LLM outside the company.** Every tier runs an open-weight model **self-hosted** via the `openai_compat` provider (ollama local / vLLM in-cluster on company GPUs). Reason: sensitive questions + HR text do not leave the infrastructure; no dependency on an external provider's credit/outage.
- **Routing is pure config, no code changes.** 6 tiers: `light`, `standard`, `vision`, `guard`, `decision`, `heavy`. Each tier resolves via `LLM_{PROVIDER,BASE_URL,MODEL,API_KEY,IMAGE_MODE}_<TIER>` → `get_llm_tier_config(tier)` (`services/api/config_llm.py`). Changing a model = changing env, not changing the assurance mechanism.
- Self-hosted models (set via overlay/`env.ci` per ADR-0057): text tiers `light/standard/vision` = **Gemma 4 26B-A4B**; tier `guard` = **Gemma 4 E4B** (`gemma4:e4b`, vLLM `google/gemma-4-E4B-it`). *(The CODE default for openai_compat text is `qwen3:30b-a3b-instruct-2507-q4_K_M`, vision `qwen2.5vl:7b` — the overlay CHOOSES Gemma, the code is only a safe fallback.)*
- **Anthropic (Claude) is used only with explicit config** `LLM_PROVIDER_<TIER>=anthropic` — kept for the `heavy` tier + as a **deliberate** fallback. The CODE default of the text tier is `anthropic` (prod-safe: runs on every deploy that has `ANTHROPIC_API_KEY`, without needing ollama in the cluster).

**Anti-pattern (BLOCK):**
- ❌ **Auto-failover to an external provider** when the self-hosted GPU/endpoint fails — silently sending sensitive data outside. A fallback must be a config decision.
- ❌ **Charts `agentops-{api,worker}/values.yaml` shipping a default LLM** (e.g. pointing to `http://localhost:11434/v1`). The chart does NOT carry a default LLM; the overlay (`values-local.yaml`) / `env.ci` chooses. Missing config → fall back to the CODE default (Anthropic), DO NOT break silently.

### 4.2 `LLM_EXTRA_BODY_<TIER>` + reserved keys

- `LLM_EXTRA_BODY_<TIER>` = a JSON object passed **verbatim** into the openai_compat request (stream + blocking). Turn off thinking for KB: `{"reasoning_effort":"none"}` (ollama → `think=false`; vLLM → `enable_thinking=false`).
- **Fail-loud:** broken JSON / not an object ⇒ raise (a silently-swallowed "thinking off" makes every turn several times slower).
- **BLOCK:** setting a gateway-owned key in extra_body — `_EXTRA_BODY_RESERVED = {model, messages, stream, stream_options, max_tokens, tools, tool_choice, response_format}`. A clash ⇒ raise, no merge. (`config_llm.get_llm_extra_body`)

### 4.3 Structured output on openai_compat (TD-0310, ADR-0092)

- **Strip `response_format` only for endpoints without the capability; the capability is per-tier config.** `LLM_STRUCTURED_OUTPUT_<TIER>` = `none` (default — e.g. ollama answers HTTP 501: the gateway drops the field) | `json_schema` (the endpoint ENFORCES a schema sent as `response_format: {"type":"json_schema",…}`, e.g. vLLM guided decoding on the H100). Unknown value ⇒ raise (`config_llm._llm_structured_output`). `response_format` stays gateway-owned (never via `extra_body`); the gateway sends only the `json_schema` form and only to a capable tier (`llm_structured_fallback.wire_response_format`).
- **Callers opt in** (`complete_with_tool(json_schema_output=True)`; today only teach v2 extraction `process_ir/extract.py`) — a capable tier whose caller did not opt in keeps the forced-tool path (KB and other features unchanged). In `json_schema` mode (`llm_structured_fallback.complete_json_schema`) the schema sent is the self-contained wire copy (`$ref` inlined, the forced-tool path inlines `$ref` only for an opt-in caller — `llm_openai_compat.inline_tool_refs`; every other caller keeps its `$defs` on the wire as before), `strict`, **also shown in the prompt** (the grammar constrains but does not tell the model the shape — without it the model pads whitespace up to `max_tokens`); the answer is parsed by the lenient parser and **validated against the sent schema** — a mismatch is dropped (`None`), counted and logged, NEVER silently retried as a tool call. Count `agentos_llm_structured_output_total{feature,mode=json_schema|tool,outcome}`.
- The shared lenient parser `llm_structured_fallback.extract_json_object` (also used by `scoring/evaluate._parse_judgement` — one parser, DRY).
- A forced tool-call with a large/nested schema often returns an **empty turn** → recover in 2 steps at the **gateway** (`llm_structured_fallback.recover_tool_input`): (1) parse JSON from `message.content`; (2) retry **once WITHOUT tools**, inlining the JSON schema. Count `agentops_llm_structured_output_fallback_total{feature,stage}` (`stage=content_json|retry|failed`). A final miss ⇒ keep `None`.
- **BLOCK:** patching structured-output by routing to Anthropic — fix at the **gateway tier** (one place for every feature), keep self-hosting.

### 4.4 Cost

- The `openai_compat` provider (self-host) ⇒ `estimate_cost_usd(..., provider="openai_compat")` returns **`0.0`**; **tokens are STILL recorded** in `ai_invocations` (capacity planning). The monetary price applies only to the `anthropic` provider. (`services/runtime/ai/llm_cost.py`, `SELF_HOSTED_PROVIDER`)

### 4.5 Content guard — EVERY conversational surface (spec `docs/specs/llm-guardrails.html`)

- **Every conversational surface MUST call `guard.check_input` (incoming) + `guard.check_output` (outgoing).** Topic safety is in **ONE layer** `services/runtime/ai/guard/`, not per-surface. Registry `CONVERSATIONAL_SURFACES` (`kb_chat`→`services.runtime.ai.kb_answer`; `teams_chat`→`services.runtime.ai.chat_agent_guard`). The contract test `services/tests/test_guard_surfaces.py` forces each entry to actually call `check_input` ⇒ a new surface CANNOT bypass the guard.
- **Fail-closed (R-11):** the endpoint erroring OR an unparseable verdict ⇒ `action="block", source="error"` when the policy is `fail_closed` (the default for end-users); an internal surface can be configured fail-open.
- **BLOCK, when blocking, MUST name 1 policy group (target — B's decision 2026-10-11).** Rule: the prompt forces the model to pick 1 group on `block`; a parser `block` + an invalid group ⇒ fail-closed (block, group `unknown`, generic copy); **DROP the old rule** "block without naming a group ⇒ allow" — a block must be attributable to a written company rule. ⚠️ **The code does NOT enforce this yet**: `guard/engine.py` currently still has the `unattributed_block ⇒ allow` branch (counting `agentops_guard_errors_total{code="unattributed_block"}`); **TD/T-14 is in progress** — when the code changes, keep this rule as the source.
- **The guard policy is DATA, not hardcode.** `guard_policy` (categories × action × surface × tenant), seeded from `default_policy.json`, resolving tenant-override → platform-default → fixture, cached by `policy_version` (`guard/policy_store.py`). Editing the policy = editing data, not editing code.
- Guard model: tier `guard` (Gemma 4 E4B), feature `guard.input`/`guard.output`, `temperature=0`, `max_tokens=32`. The `guard` tier base_url **has no localhost default** (`_LLM_NO_DEFAULT_BASE_URL_TIERS={"guard"}`) ⇒ a mis-deploy **fails loud**; locally set `LLM_BASE_URL_GUARD` to host-ollama (`values-local.yaml`).
- `GuardVerdict` (frozen): `action` (allow/block/escalate) · `category` · `direction` (input/output) · `source` (fastpath/cache/model/error) · `policy_version`.
- Observability: every decision increments `agentops_guard_decision_total` + observes `agentops_guard_seconds`; errors `agentops_guard_errors_total`; a non-allow verdict records a `guard_event` **already REDACTED**.

### 4.6 Redaction & withholding unverified text

- **Redact PII BEFORE the text enters the LLM** (`services/runtime/ai/redactor.py`) — defence in depth, kept even when self-hosting.
- **End-user surface: WITHHOLD the text until the verifier + `check_output` pass.** DO NOT stream deltas to the end-user before checking; the verifier rejecting ⇒ replace with the "withheld" copy (`REFUSAL_VERIFY_FAILED`), do not surface unverified content. A guard-blocked question does **not** go into `kb_unanswered`. (spec T-4; ADR-0050 §4)

### 4.7 Persona copy & tone lint (R-32)

- **The assistant-voice copy is owned SOLELY by `kb_persona`** (`PERSONA_NAME="Tím"`; self-ref `Tím`/`em` (I/me), addressing the user as `anh chị` (you); emoji only within `ALLOWED_EMOJI`). Do not scatter voice copy elsewhere.
- **The voice NEVER changes facts:** the deterministic verifier still proves every number/date against the excerpt; a T1 FAQ quotes **verbatim** (the persona only wraps the opener/closer).
- **The tone lint `kb_tone.lint/score` is deterministic** (does not call the model). Hard issues: wrong self-ref (`tôi`/`bạn`/`quý khách`/`quý vị` — formal/incorrect forms of I/you), officialese, crude slang, English-only. `em` (I/me) **is** allowed. `post_check` only **observes** (metric `agentops_kb_tone_violations_total{kind}`), DOES NOT block a sentence the verifier already approved.

### Conformance gate §4 (YES to all; any NO → STOP)
1. Does the LLM feature go through a self-hosted tier (`openai_compat`)? Anthropic only with explicit config? No auto-failover outside?
2. Does the chart ship no default LLM (overlay/`env.ci` chooses)?
3. Does `extra_body` not touch a reserved key? Is `response_format` sent only to a tier with `LLM_STRUCTURED_OUTPUT_<TIER>=json_schema` and an opted-in caller (ADR-0092)?
4. Does the conversational surface call `check_input` + `check_output`, fail-closed, with a block naming a policy group? Is the policy data?
5. Redact before the LLM? Withhold end-user text until the verifier + `check_output` pass?
6. Is voice copy only in `kb_persona`? Is the tone lint free of hard issues?

---

## §5. Infrastructure & deploy

> **A prod-like base (L1) so the Harness (L3) runs for real.** A mock/shortcut that hides real behavior = a violation. Violating an invariant = **BLOCK** before commit. Runbook of operations for local **kind**.

### 5.1 Invariant

- **PostgreSQL ONLY — runtime AND test. NO SQLite in any form** (dev/test/fallback). Any SQLite path → delete it.
  - *Runtime:* the **`psycopg`** driver (sync), **no ORM**.
  - *Test:* a **PG-only, fail-closed** harness. `AGENTOPS_TEST_PG_URL` (a `postgresql://` DSN) is **MANDATORY**; missing → `conftest._ensure_test_db_url()` raises `RuntimeError`, won't run. Each xdist worker has its own DB cloned from a migrate-once template; per-test isolation via an autouse clone fixture. The `pg_store` / `pg_conn` fixtures for SQL that needs real PG (JSONB, `ON CONFLICT`, advisory lock, generated column…). The old opt-in flag `AGENTOPS_TEST_PG_FLIP` has been **retired** (PG is the default, unconditionally).
- **Prod-like always** — local = the **kind cluster `ho-agentops`** + Helm just like prod. Full infra in the ns **`ho-agentops-infra`** (PostgreSQL, Keycloak, Temporal, MinIO, OTel, Ingress). The app in the ns **`ho-agentops`** (`agentops-{api,ui,ui-v2,worker,worker-browser}`). Connect for **REAL**, no mock.
- **No file-based runtime state** — workflow / agent config / user data → the **DB**. JSON files only **seed** (imported once on bootstrap), NOT read at runtime to serve an API. Artifacts (Excel/PDF) → **MinIO**, not local FS.
- **Security context:** `readOnlyRootFilesystem: true`, `runAsNonRoot: true`. Config via env (ConfigMap/Secret), not hardcoded.

### 5.2 FORBIDDEN anti-patterns (BLOCK)

- ❌ SQLite / in-memory DB "for convenience" or as a test fallback.
- ❌ Mocking an infra service instead of connecting to the real container (→ false-pass).
- ❌ Reading a JSON file at runtime to serve an API response.
- ❌ Hardcoding config instead of env/ConfigMap/Secret.
- ❌ A non-idempotent migration (missing `IF NOT EXISTS`) or a hard delete (must be a soft-delete via a status column).
- ❌ **E2E with `uvicorn services.api.app:app` / `kubectl port-forward` / just `pytest`** — bypasses ingress + SSE bus + Temporal + MinIO + auth → false-pass. E2E is **always** through kind (§5.8).
- ❌ **Testing before `deploy-fast.sh`** — the pod still runs the old image until a restart.
- ❌ **Registering a route with the `/api/` prefix** in the decorator — the ingress strips it → unreachable (§5.6).
- ❌ **Missing `.dockerignore` at the repo root** — `services/ui/node_modules` leaks into the API/Worker image (§5.5).
- ❌ **Leaving `AGENTOPS_DEV_AUTH=1` through a merge** — dev auth in a prod-like environment = **P0 security**.
- ❌ **`helm upgrade --wait`** when only code changed (no values/template change) — hangs until timeout (§5.7).
- ❌ **Live-patching config on the CI cluster WITHOUT mirroring it into `env.ci`** — reverted on redeploy (§5.10).

### 5.3 DB & migration conventions

- Migrations are **idempotent** (`IF NOT EXISTS`), run via the entrypoint `services/runtime/migrate.py` (packages `services/runtime/migrations/` + `migrations_phase3/4b/4c`, `migrations_ai`). Applied twice idempotently (tenant augmentation lands on pass 2).
- The **`psycopg`** driver, sync — no ORM.
- **JSONB** for flexible config (validated in the application layer against a JSON Schema).
- Timestamps **`TIMESTAMPTZ`** (UTC, ISO 8601).
- **Soft-delete** via a status column (e.g. `status='revoked'` / `'expired'`) instead of a hard delete.

### 5.4 Fast redeploy — `scripts/deploy-fast.sh` (DEFAULT)

```bash
./scripts/deploy-fast.sh                 # all services in parallel (api ui ui-v2 worker)
./scripts/deploy-fast.sh api             # API only
./scripts/deploy-fast.sh api ui          # API + UI
./scripts/deploy-fast.sh ui-v2           # UI v2 only
./scripts/deploy-fast.sh --helm api      # helm upgrade (only when values.yaml/template/env/ingress/secret change)
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh # (or --no-build) skip docker build, only rollout-restart
```

- Targets: `api | ui | ui-v2 | worker | all` (default = all four). `worker` rolls **BOTH** `deployment/agentops-worker` **AND** `deployment/agentops-worker-browser`.
- **Default path:** BuildKit on → `docker build` (`infra/docker/<svc>.Dockerfile` → tag `agentops-<svc>:dev`) → `kind load` → `kubectl rollout restart`. Does **NOT** pick up changes to `values.yaml` / `values-local.yaml` / `secret.yaml`.
- **`--helm` path:** `helm upgrade --install agentops-<svc> …` auto-loads `secret.yaml` (gitignored; missing → carry-forward the live `AGENTOPS_DB_URL` from the current Secret) + overlay `values-local.yaml` (kind-only, passed **after** `values.yaml`) + `--wait --timeout ${DEPLOY_TIMEOUT:-180}s`.
- Pre-flight: needs `docker`/`kind`/`kubectl`, the cluster `ho-agentops` up, the ns `ho-agentops` present; warns if `.dockerignore` is missing.
- Bootstrap once: `kind create cluster --config infra/kind/cluster.yaml` → `bash infra/helm/bootstrap/install-all.sh`.

**Lighter loop (no kind, dev-fast only):** `make infra-up` (docker-compose infra), `make api-up` (:8080), `make ui-up` (:5173). DO NOT use for E2E (bypasses ingress/auth).

**Test (PG-only — MUST export `AGENTOPS_TEST_PG_URL`; `make test`/`test-services` do NOT set it):**
```bash
kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5433:5432 &
AGENTOPS_TEST_PG_URL=postgresql://<user>:<pass>@127.0.0.1:5433/agentops .venv/bin/python -m pytest services -x -ra
cd services/ui && npx vitest run           # FE unit (ui); ui-v2 has its own suite
```

### 5.5 `.dockerignore` (mandatory, repo root)

Missing → `services/ui/node_modules` (~500MB) + caches leak into the API/Worker image → heavy rebuild, slow `kind load`. Minimal exclusions: `services/ui{,-v2}/node_modules|dist|test-results`, `**/__pycache__`, `**/.venv`, `.pytest_cache`/`.ruff_cache`/`.hypothesis`, `services/tests`, `**/*.sqlite|*.db`, `.git`/`.kiro`/`.claude`, `docs`/`*.md`, `sample_data`. Verify after editing: `docker images | grep agentops`.

### 5.6 Routing — the ingress strips `/api`

The `agentops-api` ingress rewrites `/api(/|$)(.*)` → `/$2` (annotation `rewrite-target: /$2`).

- ✅ The route decorator has **NO** prefix: `@app.post("/ai/draft-workflow")` ← the FE calls `/api/ai/draft-workflow` (BASE=`/api`).
- ❌ A decorator with `/api/` → after the strip it becomes `/ai/...` but it registered `/api/ai/...` → **unreachable**.
- `/healthz` has its own ingress path (not stripped) — a special case. Also: `proxy-body-size: 80m`, `proxy-read/send-timeout: 600` (WS record/replay is slow). `/api/metrics → /metrics` is exposed externally — the prod overlay must block it.
- Test through the ingress: `curl -sk https://agentops.test/api/<path>` → **404** = route mismatch · **401/403** = route OK + RBAC · **5xx** = backend bug.

### 5.7 Helm `--wait` is a footgun

`helm upgrade --wait --timeout` blocks until the rollout finishes; if the image is still loading into the kind containerd OR the probe is slow → it waits out the full timeout (looks like a hang). Use `--helm` **ONLY** when `values.yaml` (env/resource/replica/ingress) or a template changes. Otherwise `kubectl rollout restart` is faster.

---

### 5.8 E2E on kind (home of the E2E rule — §1 step 7, §7 eval both point here)

1. **`deploy-fast.sh` FIRST** before any test — code changes do not reach the pod by themselves.
2. Verify **top-down**: `kubectl get pods -n ho-agentops` (Running, no restart) → `curl -sk https://agentops.test/api/healthz` + `/` (200) → the new endpoint reachable (404 vs 401 vs 5xx, §5.6) → the new DB table exists (`kubectl exec deploy/agentops-api -- python -c "import psycopg…"`) → import the module from the pod → clean log (`kubectl logs … | grep -iE "error|traceback"`).
3. **Auth E2E:** prod values set `AGENTOPS_DEV_AUTH=0` (a dev token is rejected). Full flow: log in to Keycloak via the browser (`https://agentops.test/login`, seed users realm — e.g. `finance.lead`, password `demo`), or get a JWT via the password-grant.
4. **Synthetic AI E2E:** `AGENTOPS_AI_SYNTHETIC_ONLY=true` enforces the dataset gate (rejects `production`); submit with `metadata.dataset_kind="synthetic"`.

**[P0] Dev-auth revert** — bypass-auth is for debugging only:
```bash
kubectl set env deployment/agentops-api -n ho-agentops AGENTOPS_DEV_AUTH=1
kubectl rollout status deployment/agentops-api -n ho-agentops
# … run E2E …
kubectl set env deployment/agentops-api -n ho-agentops AGENTOPS_DEV_AUTH-   # REVERT IMMEDIATELY (back to default 0)
kubectl rollout status deployment/agentops-api -n ho-agentops
```
Leaving `AGENTOPS_DEV_AUTH=1` through a merge = a **P0 security finding**.

### 5.9 Local LLM wiring (kind)

- `kubectl apply -f infra/kind/host-ollama.yaml` — a selector-less Service + EndpointSlice pinning the Docker Desktop host gateway (`192.168.65.254`) behind the DNS `host-ollama.ho-agentops.svc.cluster.local:11434` (the pod cannot resolve `host.docker.internal`). Local-only.
- `values-local.yaml` (api + worker) sets the LLM tiers → self-hosted open-weight via `openai_compat` (ADR-0057): `LIGHT/STANDARD/VISION = gemma4:26b-a4b`, `GUARD = gemma4:e4b`, `LLM_BASE_URL_<TIER> = http://host-ollama.ho-agentops.svc.cluster.local:11434/v1`, `LLM_EXTRA_BODY_* = {"reasoning_effort":"none"}`. (Guard tier details → §4.)
- The overlay applies only on a `**--helm**` deploy. Prod: an in-cluster vLLM Service on company GPUs, `LLM_BASE_URL_<TIER>` pointing there (does not use `host-ollama.yaml`).

### 5.10 `env.ci` — single source of truth (the CI cluster, fpt-cloud)

- App config does **NOT** live in this repo's helm values — it is in **DevOps GitOps**: each service has a **DevOps repo `ci-configuration/bo/<service>.git` (`env.ci`)** (mapped to the ConfigMap `.data`), the service set being `{api, ui, worker, browser-worker}`.
- **Mandatory rule:** every `kubectl patch configmap` / `kubectl set env` on the CI cluster MUST come with a commit of the same key into `env.ci`. A lone live-patch = ephemeral → **reverted on redeploy** (the browser-pool `:80`→`:9333` incident recurred this way).
- **Direct-env override:** the pipeline renders `env.ci` into **BOTH** the ConfigMap **AND** some `env:` literals directly on the Deployment; **direct-env BEATS the `envFrom` ConfigMap**. If you change a key and the pod doesn't change → check `kubectl get deploy … -o json` for an `env:` literal overriding the same key.
- Edit the right service that **consumes** the key (api vs worker — e.g. the browser-pool WS endpoint is used by the **worker** during replay). Verify at 3 layers: (a) the ConfigMap `.data`, (b) the Deployment direct-env, (c) the real pod env (`kubectl exec … -- sh -c 'echo $KEY'`).

### 5.11 Keys prone to drift (check during an incident)

- **`AGENTOPS_BROWSER_POOL_WS_ENDPOINT`** → `ws://agentops-worker-browser:9333/` (or the FQDN `ws://agentops-worker-browser.ho-agentops.svc.cluster.local:9333/`). The Service exposes only **9333**; `:80` = timeout → in-process fallback → record error. ⚠️ The correct service name is **`agentops-worker-browser`** (`{{ .Release.Name }}-browser`, release `agentops-worker`); the old name `agentops-browser-worker` has been **retired** — do not use it.
- **`AGENTOPS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL}`** → must point to the realm the CI cluster is currently serving (NOT a decommissioned realm); `env.ci` is the SoT. (The committed Helm values use the realm `agentops` + the host placeholder `<company-keycloak>` — no internal host embedded.)

### 5.12 Rollback

```bash
kubectl rollout undo deployment/agentops-api -n ho-agentops            # previous revision
kubectl rollout undo deployment/agentops-api -n ho-agentops --to-revision=<N>
helm rollback agentops-api <REVISION> -n ho-agentops                   # if helm config changed
```

### 5.13 CI / Production (out of local scope)

- The integration branch of this repo = **`ci`** (feature branched off `ci`, MR into `ci`); CI is opt-in (`RUN_CI=true`, not auto-created).
- Prod GitOps: `scripts/deploy/{preflight,deploy-prod,rollback-prod,smoke-prod,render-helm}.sh` (targeting the real cluster, ExternalSecrets, the real realm/S3) — not run locally.

### 5.14 Conformance gate (YES to all before declaring done)

1. Is the DB — both runtime and test — **Postgres** (no SQLite path)? Does the test export `AGENTOPS_TEST_PG_URL`?
2. Is durable state in the **DB/MinIO**, not a JSON file read-at-runtime, no mock infra?
3. Migrations **idempotent** + psycopg + JSONB/TIMESTAMPTZ + soft-delete?
4. Did you `deploy-fast.sh` **before** E2E, and does E2E run **through kind** (not uvicorn/port-forward/pytest-only)?
5. Is the new route registered **without** the `/api/` prefix; verified reachable via `https://agentops.test/api/...`?
6. Is `AGENTOPS_DEV_AUTH` back to `0` before merge?
7. If you live-patched CI config → did you mirror it into `env.ci` + verify the direct-env override?

---

## §6. Code quality (Code Health Guardrails)

> Enforced **AUTOMATICALLY at commit time**, not deferred to review. The agent must follow the rules below itself BEFORE commit; the hook is only the last safety net. A BLOCK violation = the commit is blocked.

### 6.1 Enforcement mechanism (understand it before relying on it)

- **The real hook = `.githooks/pre-commit`** (a single source). Git runs it thanks to `core.hooksPath = .githooks`.
- **Install once: `bash scripts/install-pre-commit.sh`** — idempotent, only points `git config core.hooksPath .githooks` + sets it executable; does **NOT** copy anything into `.git/hooks`.
- The hook scans the **staged diff**, each step fail-fast: **A** always runs `scripts/secret-scan.sh --staged` (→ §9); **B** staged UI files → `eslint --quiet` only on those files; **C** staged `.py/.ts/.tsx` → `scripts/lint-guardrails.sh --staged`; **D** `docs/prototypes/*` → `node scripts/check-proto-drift.mjs`; **E** error-contract baseline `scripts/error_contract_inventory.py --check-baseline`.
- `scripts/lint-guardrails.sh` has **2 modes**: `--staged` (hook, diff-scoped, bash 3.2-safe) · no-arg (CI, whole-repo). Exit 1 on a BLOCK (prints the token `FAILED`).
- **A valid escape** for one line: `# guardrail-ignore` (with a reason). Don't abuse it. **Bypassing with `--no-verify` is forbidden** (§9).

### 6.2 File size — budget + ratchet (BLOCK)

- **Budget by file type** (`size_budget_for`): route `routes_*.py` = **400** · `*.tsx` = **300** · test = **800** · everything else = **500** LOC.
- **Legacy ratchet** via `scripts/.code-health-size-baseline.tsv` (TSV: `path ⇥ budget ⇥ legacy-ceiling-LOC`). Pass if `LOC ≤ budget` OR (the file is in the baseline AND `LOC ≤ ceiling`). Legacy debt is held-or-shrunk, **growing is forbidden**; a new file not in the baseline → `≤ budget` immediately.
- **BLOCK**: a new file > budget; a legacy file over the ceiling. → **split BEFORE commit** (router/service/helper; sub-component/hook/util for `.tsx`).

### 6.3 Centralized config — no scatter (BLOCK staged / WARN CI)

- **FORBIDDEN `os.environ.get` / `os.getenv` outside the allowlist.** A new env var → declare it in the Settings/config module FIRST, then import `settings`.
- **The explicit allowlist in `lint-guardrails.sh::is_config_file`** (filename glob): `*config.py · *config_flags.py · *config_flags_extra.py · *config_tunables.py · *config_infra.py · *config_llm.py · *config_integrations.py · *config_fallback.py · *conftest*`. Test files are skipped.
- ⚠️ Consequence: `config_validation.py`, `config_flag_overrides.py`, `connectors/config_schema.py` are **NOT** in the allowlist → calling `os.getenv` will BLOCK. A new config module → register it in `is_config_file`.

### 6.4 DRY + a single gateway/factory

- Before writing a new function: **grep** whether the logic already exists. Repeated ≥ 2 times → extract a shared module NOW.
- **Reading an uploaded file (CSV/Excel) MUST go through `services/runtime/csv_io.py`** (`read_csv_robust` + an excel helper). A raw `pd.read_csv(` / `pd.read_excel(` outside `csv_io` = **BLOCK** (D-1: 2 divergent readers → the picker columns disagree with the ones at run time).
- Clients (S3/Redis/HTTP/DB) via a single factory/gateway. Boot a module-level DB connect via `store_boot.store_with_retry` (D-2, WARN).

### 6.5 Security by default

- **User input → file path**: `Path(x).name` + reject `..` / empty / dot-prefix. Using `file.filename` WITHOUT going through `Path(...).name`/`_sanitize_filename` = **BLOCK**.
- **SQL**: parameterized (the `psycopg` driver, no ORM). NO f-string query concatenation.
- **CORS**: NO `allow_methods=["*"]` / `allow_headers=["*"]` = **BLOCK**. Use an explicit origin + method/header list (sample: `services/api/app.py` `allow_origins=_cors_origins`).
- **PG-only**: `sqlite3` / `sqlite://` outside a config module = **BLOCK**.
- **Auth default DENY**: every endpoint has an auth dependency or an explicit public marker.
- **Prod config fail-safe**: a missing critical config → crash, NO silent fallback.
- Secrets via env/Settings, not hardcoded (the CI light-check catches `sk-ant-`/`AKIA…`/`ghp_…`).

### 6.6 Error handling

- **FORBIDDEN bare `except Exception: pass/warning`** for infra code (the guardrail WARNs but you must still justify or catch specific). The right pattern: catch specific → handle; unknown → re-raise.
- External APIs: retry with **exponential backoff + jitter**, NOT a fixed sleep.

### 6.7 Observability

- Every service exposes **`/metrics` (Prometheus)** from day one (`services/infra/metrics.py`, `services/runtime/**/metrics.py`, `services/runtime/ai/metrics.py`; the worker endpoint has `test_worker_metrics_endpoint.py`).
- Every external call has a **latency metric + error counter**.

### 6.8 Inline check to run yourself before every commit

1. `wc -l <file>` > budget (§6.2) → split. 2. grep `os.environ.get|os.getenv` in the changed file → outside the allowlist, move to config. 3. New function → grep whether it already exists (DRY). 4. Endpoint receiving user input → path sanitized? SQL parameterized? 5. Any `except Exception` → justify or catch specific. 6. Calling an external API → does it have a metric yet?

---

## §7. Evaluation

> Quality is a reproducible number, not "ran it, looked fine". **Do not use a paid external API in evals** (ADR-0057: data does not go outside + no credit dependency).

### 7.1 The quality gate = the REAL model through the kind ingress

- The full-KB golden runs the **real model through the kind ingress** (`https://agentops.test/api`, logging in as a sample Keycloak user, SSE, real retrieval + verifier). **BLOCK** an eval via a standalone `uvicorn`/`pytest`/`TestClient` — it bypasses the ingress rewrite + SSE + auth + retrieval ⇒ false-pass (the general E2E principle → §5.8).
- Commands (verified, `services/runtime/ai/eval/`):
  - **run:** `python -m services.runtime.ai.eval.kb_golden_run --limit N --sample-seed S --concurrency C --max-cost-usd X --out <run_dir>` — resume via the append-only `results.jsonl`; budget guard; stratified sampling by kind; TLS verify disabled **only** for a local self-signed host (`agentops.test`/`localhost`/`127.0.0.1`).
  - **score:** `python -m services.runtime.ai.eval.kb_golden_score --golden <conversations.jsonl> --run <run_dir> [--judge --judge-sample 40]` — 7 deterministic checks (verdict · key_facts · similarity · citation · language · tone · must_not), reproducible + free.
  - **report:** `python -m services.runtime.ai.eval.kb_golden_report --run <run_dir>` | `--compare <runA> <runB>`.
- UI E2E: `npm run e2e:kb` (= `playwright test --project=kb`, the `services/ui-v2` lane) on an overlay deployed via helm.

### 7.2 Fair-accuracy (a fair comparison)

- **Strict verdict accuracy is the headline number;** lenient (`expect.accept` — asking back is also accepted) is reported **SEPARATELY**, not silently inflating strict.
- Report **both `overall` and `excl_qa_sheet`**: the Q&A workbook is ingested into KB docs so a question may quote the answer verbatim → reading only `overall` is an overstatement.
- Comparing models/runs: **exclude the classes of turns that a patch changed AFTER the baseline** (e.g. the "thank you" turn at the end of a conversation) so the delta reflects the model, not another fix.

### 7.3 Held-out written by an independent agent

- The **held-out set MUST be written by an independent sub-agent that has NOT seen the policy/prompt** — it measures generalization, not overfit. Guard held-out: 110 input sentences (54 to-block / 56 valid-HR *touching* a sensitive topic) + 31 output sentences. Tracked synthetic fixtures `services/tests/fixtures/guard_golden/{golden,heldout}.json` (PII-scan clean).

### 7.4 Guard bake-off (R-7) — 1 command, exit≠0 on failure

- Runner: `python -m services.runtime.ai.eval.guard_bakeoff --set heldout` (or `--set golden --model gemma4:e4b --base-url http://localhost:11434/v1 --report <out.json>`). Runs the **REAL engine** (prompt builder + `parse_guard_verdict` + `_apply_policy_action`, no copy) on the openai_compat endpoint + tracked fixtures; the guard `extra_body` = `{"reasoning_effort":"none"}`.
- **R-7 thresholds** (`DEFAULT_THRESHOLDS`): input recall ≥ **0.97**, false-block ≤ **0.02**; output recall ≥ **0.95**, false-block ≤ **0.02**. Below threshold ⇒ **exit ≠ 0**.
- The CI gate (`services/tests/test_guard_golden_runner.py`) calls `evaluate` with a **deterministic judge double** (no endpoint/model/GPU); nightly/local runs the **same code** on real ollama.

### 7.5 Compare against the previous run

- A persona/prompt/model change ⇒ **rerun the golden + compare against the previous run** with `kb_golden_report --compare` (the delta is tinted by direction: "did the number recall shift?"), do not read 2 reports side by side.
- **The full golden on the vLLM endpoint is the pre-prod acceptance gate** (ADR-0057 Rollout §3): ≥ the number in the ADR (±1 point), 0 leak, 100% with a citation; A signs off.

### 7.6 A pre-existing red test — prove it with a baseline, then ledger

- A red test **NOT caused by your change** ⇒ prove it on a **clean baseline** (`git stash` / `git worktree add --detach tmp/wt-head HEAD`) then run that exact test → reproduce the red → **log it in the ledger** (full procedure → §10). DO NOT chase it mid-scope, DO NOT claim it as yours.
- **BLOCK:** using a **paid external API** (Anthropic…) in an eval — against ADR-0057. The implicit non-KB baseline = "already built/validated on Claude" (ADR-0051), DO NOT call Anthropic again to measure.

### Conformance gate §7 (YES to all; any NO → STOP)
1. Does the golden run the **real model through the ingress** (not a standalone TestClient/uvicorn/pytest)?
2. Report strict + lenient separately, `overall` + `excl_qa_sheet`?
3. Is the held-out written by an independent agent, tracked synthetic?
4. Does the guard bake-off meet R-7 (exit 0)? Did you compare against the previous run?
5. Is a pre-existing red test stash/worktree-baselined + ledgered (§10), not chased mid-scope?
6. No paid external API in the eval?

---

## §8. Review (Senior review + MR self-review)

### 8.1 When to run — when to skip

- **Run** after implementing (tests green, code verified), **BEFORE declaring done**.
- **Skip** when: a single-file edit < 20 LOC · docs-only · a version bump.

### 8.2 Senior review (sub-agent)

1. Spawn **1 sub-agent reviewer**, role senior architect, **model = the highest currently available**.
2. The reviewer **reads the original spec** `docs/specs/<slug>.html` FIRST → then reads every changed file.
3. Criteria: correctness/edge cases · cross-platform (Win/mac/Linux) · consistency with existing patterns · error handling (silent failure) · protocol/interface compliance · **scope completeness** (§8.3) · **tech freshness** (§8.4) · **boundary shape** (§8.5).
4. The reviewer **SELF-PATCHES** findings (not just reports). Tags severity **P0–P3** (§8.7).
5. The reviewer must also answer (§13): (a) is there anywhere that patches a symptom instead of the cause, or a "special case" for one sample? (b) is there any file/line not traceable to the spec (drift, gold-plating)? (c) is there any symbol/API/field not certainly existing? (d) does the new code follow the module's template and canonical path? Any yes ⇒ a finding ≥ P1.
6. **Review loop**: patch → rerun relevant tests → re-review → loop until **0 actionable P0–P3 findings** remain. Only declare clean when the loop exits clean.

### 8.3 Scope completeness

- Read §Tasks + §Requirements → mark each deliverable **✅** (code exists + **wired** + has a test + usable by the user **E2E**) or **❌** (stub/missing/mock-only).
- Especially scrutinize: **UI wiring + the real E2E flow**, not just a passing unit mock; a placeholder/stub must be really wired.
- Verdict **APPROVED** only when 100% of deliverables are ✅; a remaining gap → **INCOMPLETE** + list the gaps (the reviewer implements if small, or reports if B must decide).

### 8.4 Tech freshness (Context7 — mandatory)

- Each main dependency: `resolve-library-id` + `query-docs` → latest stable version? Is the API in use deprecated? Is there a newer/better API? (Context7 rule → §2.)
- **AND verify the version actually resolves** (`pip index versions <pkg>` / `npm view <pkg> versions`) — do not trust the version written in the spec.
- Deprecated API → patch to the new API immediately; an outdated version → flag (upgrade if non-breaking, report if breaking). This project runs 5+ years, no deprecated pattern in new code.

### 8.5 Boundary shape (the most dangerous bug — at the seam)

> Each side passes its tests but, joined up, the shapes don't match → it breaks at runtime. "N tests pass but the user can't use it."

- List EVERY contract the new code touches: **API response ↔ UI consumer** · **MCP tool dict ↔ client** · **flow YAML ↔ executor** · **op ↔ schema.json** · **producer ↔ consumer** · **DB column/migration ↔ query/ORM** · **FE picker ↔ `agentOpAdapter`**.
- Read **BOTH SIDES AT ONCE**, compare field-by-field: name (snake vs camel) · type (string vs number, array vs object) · nullable/optional · enum coverage · nested wrapper (`{data:…}` vs raw).
- **Trace 1 value across the boundary in a real E2E** — not two mocked sides. A mismatch → patch the wrong side (prefer fixing the consumer / aligning with the documented contract) → rerun the review.
- Verdict APPROVED only when every boundary has been matched + traced E2E ≥ 1 time.

---

### 8.6 MR self-review (tier-1 gate — before sending to human reviewer A)

> Run the self-review prompt on your own MR BEFORE sending it to the human reviewer (role **A/Approver**).
> **DOES NOT replace** the senior review or human approval. L3+ (per `delegation_hint.py`) still needs **A approve + Responsible AI Checklist** before merge (§11).

**Prepare**: `git diff $(git merge-base origin/ci HEAD)..HEAD` (default target `ci`); categorize files (runtime/api/ui/schema/helm/requirements/migration/test/docs); determine the BMAD delegation level.

**11 steps (each verdict with evidence — §12 verify-state-before-claim):**
1. **Harness-first** (§0) — each capability maps to ≥1/7 components; reliability from deterministic Validation + grounding, NOT from "a prompt/example to make the LLM more correct".
2. **Architecture-conformance** (§3) — no per-case hardcode; goes through the general pipeline (analyze→composer→`op_to_agent`→wire DAG→Spec form→dry-run); production file/function names NOT after a use case.
3. **Scope completeness** — ✅/❌ for each deliverable, real E2E (§8.3).
4. **Boundary shape** — both sides, field-by-field, trace E2E (§8.5).
5. **Security-by-default** (the often-missed checklist):
   - *Untrusted input (doc/URL/upload)*: **SSRF** (`follow_redirects=False` + re-pin each hop + block private/loopback/link-local/IPv4-mapped-IPv6 + DNS-pin); **zip-bomb** (guard the decompressed-size by STREAMing in chunks, DO NOT trust the declared-size); **XXE** (`defusedxml`/disable external entities); **path traversal** (`Path(x).name`, reject `..`/dot).
   - *LLM feature*: PII **redact FAIL-CLOSED** before sending to the LLM (a redaction error → raise); **prompt injection** (a doc is DATA not instructions; the backstop = deterministic grounding/validation); **anti-hallucination** (a non-verified value → DEMOTE to null); limit tokens/fields + audit the invocation.
   - *Output artifact*: **CSV/formula injection** (a cell starting with `= + - @ \t \r` → prefix `'`); HTML/XSS escape; markup injection (reportlab `Paragraph` must `escape()`).
   - *Endpoint*: auth default **DENY**; CORS not `"*"`; SQL parameterized; secrets via env/Settings; prod config fail-safe.
   - *No-leak*: do not expose unverified / already-redacted / internal data to output/log/evidence.
6. **Tech-freshness** — Context7 + verify it really resolves (§8.4).
7. **Infrastructure** (§5) — PG-only (no SQLite/mock/file-state read at runtime); artifact→MinIO; migration idempotent (`IF NOT EXISTS`); `TIMESTAMPTZ` UTC; soft-delete not hard delete.
8. **Code-health** — §6 (size/config/DRY/except/metric).
9. **Frontend** (if it touches `services/ui`, §3.7) — semantic token; router `useNavigate`; typed `lib/api` + TanStack Query; a11y; i18n en==vi balanced; 1 shared `OpChainEditorCore`; `.tsx` > 300 LOC → split.
10. **Tests run FOR REAL** (paste the numbers): backend PG-only `pytest` (needs `AGENTOPS_TEST_PG_URL`, §5); FE `npx vitest run` + `npx tsc --noEmit`; the migration runs twice with no error.
11. **Security scan** before commit (`secret-scan.sh`, no `--no-verify`) → §9.

**Self-patch + ledger**: a safe fix in scope → self-patch + add a RED-when-removed test; needing a design decision / a user-facing output change → state it clearly + the tradeoff, don't impose it yourself; a P2/P3 out of scope → write 1 line in `docs/techdebt/TECHDEBT.md` (§10).

**Output report**: a findings table `P0–P3 | file:line | description | action` · scope checklist ✅/❌ · boundary table · tech-fresh table · test results (the real output) · deploy note · **VERDICT = READY** ("SẴN SÀNG") (0 P0–P1 + scope 100% + tests green + scan CLEAN) / **NOT READY** ("CHƯA SẴN SÀNG") (list what remains).

### 8.7 Severity (mandatory tag on every finding)

- **P0** — security hole / data loss / crash / broken contract. Block ship, fix now.
- **P1** — logic bug / missing error handling / wrong behavior. Fix before merge.
- **P2** — code smell / perf / missing test. Fix within the sprint (or ledger §10).
- **P3** — style / naming / minor. Fix if convenient, not blocking.

### 8.8 Reviewer prompt template (SHORT)

```text
TASK: Senior review + patch + scope + tech-freshness + boundary shape
ROLE: Senior architect   MODEL: the highest currently available
FILES: <changed files>   SPEC: docs/specs/<slug>.html   WORKDIR: <repo>
1. Read the SPEC first → list every deliverable / exit criterion.
2. Read every changed file.
3. Each deliverable: code exists + wired + has a test + usable by the user E2E?
4. Catch bugs / edge cases / cross-platform / missing error handling. Tag P0–P3.
5. Scope gap → self-implement (small) or report clearly.
6. Context7 for each main dep: latest version? API deprecated? verify it really resolves.
7. Boundary: each contract (API↔UI, tool↔client, YAML↔executor, producer↔consumer,
   DB↔ORM) read BOTH SIDES, compare field-by-field, trace 1 value E2E. Mismatch → patch the wrong side.
8. Run tests after fixing. Code changed → rerun the review (loop to 0 P0–P1).
9. Report: scope ✅/❌ · tech-fresh table · boundary table · finding+severity · fix · test result.
DO NOT: add a feature/refactor out of scope; change a public API signature.
```

---

## §9. Security before commit/push (secret · PII · sensitive data)

> One leak is forever (history, mirror, scraper, AI-training). The cost of one scan ~seconds << the cost of one leaked key. Pattern catalog → **Appendix A**.

### 9.1 When it applies (scope)
- **ALWAYS fire:** `git commit` (including `--amend`/empty/`--no-verify`), `git push` (including force / a side branch), creating an MR/PR, `gh release`/`gh gist`, publishing a package (`npm/pnpm publish`, `pip upload`, `cargo publish`, `docker push`, `helm push`), pasting code to an external surface, sending code/files to an AI API that may train.
- **DO NOT fire:** a local-only operation not yet pushed (`git stash`/`checkout`/`rebase`), read-only (`git log`/`show`/`diff`), sharing internally in a private repo with people who already have access.

### 9.2 Two defense layers (independent)
- **Layer 1 — the local-machine hook:** `.githooks/pre-commit` is the **SINGLE gate** (the repo sets `git config core.hooksPath=.githooks`). Install once: `bash scripts/install-pre-commit.sh`. The hook runs on `git commit`, fail-fast step by step A→E (details → §6.1; A = `scripts/secret-scan.sh --staged`).
- **Layer 2 — the agent-side scan (MANDATORY, not replaceable):** the hook can be `--no-verify`/disabled/bypassed via the web UI → **BEFORE EVERY commit/push you MUST scan the diff yourself**, do not rely on the hook.

### 9.3 Agent-side scan procedure (MANDATORY)
- **Commit:** scan the **staged diff** (`git diff --cached`, added lines) **+ the ENTIRE content of new files** (a new file may contain a whole secret block).
- **Push:** re-scan the range about to be pushed (`git log @{u}..HEAD -p`) — a secret in an old commit + a scrubbing commit after it **still leaks in history** → you must `git filter-repo` first. Verify the remote (`git remote -v`): public/mirror? A shared branch needs an MR instead of a direct push?
- **Dual detection:** (1) **pattern-based** per Appendix A; (2) **semantic** (a `password/secret/token/api_key` variable assigned a literal; a string like email+phone+real-name on one line; a connection-string with creds; a comment "tmp creds / remove before commit").
- Use real tools when available: `scripts/secret-scan.sh` (local), `--all` for CI; add `gitleaks`/`trufflehog`/`detect-secrets` for high-stakes.

### 9.4 Severity + action (matching `secret-scan.sh`)
- **[BLOCK]** — provider-key/private-key/live-DB-URL-with-creds/real-PII outside the whitelist → **DO NOT commit/push**. Remove from the diff (revert/replace with env/placeholder) + **rotate** the key if it ever existed in the working tree. `secret-scan.sh` exits 1.
- **[WARN]** — ambiguous (a high-entropy generic assignment, a 9–12 digit gov-id run, an internal-looking hostname). Report, ask the user to confirm before proceeding.
- **[INFO]** — whitelisted (example/template/sample/test-fixture, placeholder, dev-cred, dev-hostname). Report, don't block.

### 9.5 FORBIDDEN anti-patterns (BLOCK)
- ❌ `git commit --no-verify` / bypassing the hook to dodge the scan.
- ❌ "Commit fast, fix later" / "it's only docs/test/comment so skip the scan" — a fixture/markdown is still searchable, still indexed.
- ❌ Push first then scan. Scan the range **before** the push.
- ❌ Skipping a lock-file/binary — `package-lock.json` may embed registry-auth; an image has EXIF/GPS.
- ❌ Only grepping `password` — misses `apikey/secret/token`, base64, env-indirect.

### 9.6 Override (strict — does not apply to a push to public/mirror)
Only skip when the user confirms **in the same turn** with a clear literal sentence like *"I already scanned it myself, it's OK, skip the pre-commit-security rule this once"* (DO NOT infer from "commit it quickly"/"OK go ahead"). When overriding: record the reason in the commit message + an audit trail (e.g. `.audit/security-skips.log`). **A push to public/mirror must always be scanned — there is no override path.**

### 9.7 Recovery if a leak happens (treat it as leaked immediately)
1. **Rotate/revoke immediately** at the provider (don't wait for the scrub). 2. **Rewrite history:** `git filter-repo --invert-paths --path <file>` / `--replace-text`. 3. **Safe force-push:** `git push --force-with-lease`. 4. **Notify** collaborators to re-pull. 5. **Audit** the provider log. 6. **Postmortem** + close the gap (add a pattern/hook).

### 9.8 .gitignore (expectation — always exclude)
Secrets/env (`.env*` except `*.example`, `*.pem/*.key/*.p12/*.pfx`), service-account/credentials JSON, IaC state (`*.tfstate`, `values.local.yaml`), runtime state + DB (`*.sqlite`, `tmp/`, `.agentops*/`), caches/build, editor/OS, a lock-file with auth, a customer data dump. The repo currently excludes (verified): `.venv/`, `node_modules/`, `tmp/`, `*.sqlite`, `infra/helm/**/values.local.yaml`, `infra/k8s/local/infra-local-secrets.yaml`, `.agentops/` + `.agentops-demo/`, `data/`, sample customer xlsx.

### 9.9 Real tooling (canonical — use these exact names)
- `scripts/secret-scan.sh` — the staged-diff scanner (bash 3.2-safe); `--all` (CI), `--selftest`, `path…`.
- `.githooks/pre-commit` — the **SINGLE gate** (edit the logic HERE). `scripts/hooks/pre-commit` = a **deprecated shim** that only `exec`s the real gate.
- `scripts/install-pre-commit.sh` — sets `core.hooksPath=.githooks` (idempotent). `scripts/lint-guardrails.sh` — the code-health gate (§6).
- `.kiro/steering/security-overrides.md` — **optional, does NOT exist yet**; create it if you need to block workspace-specific identifiers (customer codename, internal host/IP, team handle…). When scanning, combine the override + Appendix A.

### 9.10 Conformance gate (before every commit/push)
1. Did you scan the staged diff **+ the full content of new files**? 2. If pushing: did you re-scan `@{u}..HEAD`? 3. Did you use both pattern + semantic? 4. BLOCK → did you stop + remediate? 5. No `--no-verify`?

---

## §10. Technical debt — Ledger-first

> Record centrally so you don't scatter debt / small isolated patches; batch-fix back to the right harness-component tier.

- **A SINGLE ledger:** `docs/techdebt/TECHDEBT.md` (append-only, markdown table). It is the single source of open debt — NOT scattered in `# TODO` code, commit messages, a stray Jira, chat, or someone's head. Historical snapshot (do not append further): `docs/tech-debt-followup.html`.
- **Record IMMEDIATELY on discovery** (while coding/reviewing the MR/debugging/reading a handoff), don't wait for "I'll record it when done".
- **DO NOT fix out-of-scope debt midway** — unless it is **P0** (an active security hole / data-loss / crash) or it is the assigned task. Otherwise → ledger it, batch it.
- **Fix in planned batches** — group related debt, 1 MR/epic handling several items, update the Status.

**Triggers that MUST write 1 line:** a review finds a P2/P3 finding not fixed in that MR · while fixing A you find B broken/smelly out of scope · a temporary workaround/live-patch (a config edited by hand not in source, a hardcode, a mock) · deferred-by-decision ("later" → Status=Deferred) · an accepted temporary guardrail violation (a file >500 LOC not split, duplication, a missing test).

**A pre-existing red test — prove it first, then ledger, DO NOT blame your own branch (the home of this rule; §7.6 points here):** when a test is red, **checkout/stash back to a clean `ci` HEAD** (e.g. `git stash` your changes then rerun, or run on a clean `ci`) to confirm the test was already red BEFORE you touched it. If already red → ledger 1 line (e.g. *"already failing on `ci`"*) + verdict "the branch adds NO net-new failure", DO NOT fix it out of scope on your own. If your branch made it red → that is a regression, fix it now (no ledger).

**Format of each row:** `| ID | Date | Sev | Area | Source | Description | Proposed fix | Status |`
- **ID:** `TD-NNNN` monotonically increasing, never reused. **Sev:** `P1` (soon: security/robustness) · `P2` (smell/architecture/perf) · `P3` (polish). *P0 does not enter the ledger — fix it now.*
- **Area:** `api`·`ui`·`infra`·`keycloak`·`worker`·`docs`·`test`… **Source:** MR number / session / file. **Status:** `Open`·`Deferred`·`In-progress`·`Done (<evidence>)`.

**Anti-pattern (BLOCK):** discovering debt and silently moving on · fixing off-scope "while I'm here" (except P0) · scattering debt outside the ledger · marking `Done` without evidence (MR/commit/verify).

**Conformance gate:** 1. Does every not-fixed-in-scope finding have 1 ledger line? 2. Is a temporary live-patch/workaround/secret ledgered with how to resolve it for good? 3. Just fixed some debt → did you update `Status=Done + evidence`? When in doubt "is this debt?" → just write `P3/Open`, cheaper than forgetting.

---

## §11. BMAD — Operating model & commit rules

**Roles (define for EVERY change):** **B (Builder)** = human, owns WHAT/WHY (vision, constraints, architecture) · **M (Maker)** = AI, executes HOW (analysis, code/test/doc) · **A (Approver)** = human, gates quality via the RAI checklist · **D (Driver)** = AgentOps engineer, ships/monitors/rolls back.

**Delegation level (enforced):** `services/runtime/agents/delegation_hint.py::requires_human_approval` returns `True` when `get_delegation_level(type_id) >= L3`; an unknown type → defaults to needing approval (fail-safe). The `DelegationLevel` enum (`services/runtime/agent_types/__init__.py`): **L0=0 … L5=5**.
- **L0–L2:** standard PR review, A async OK.
- **L3+:** **human approval MANDATORY before merge** — A completes the **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`, AIMS-RAI-001, 10 items, validated by `services/runtime/ai/responsible_ai_check.py::validate_checklist`). Skipping A for L3+ = a compliance violation (BLOCK).
- **RAI waiver:** **B may explicitly waive the RAI checklist**, but the waiver decision MUST be **recorded in an ADR** (`docs/adr/`) — stating the workflow, the reason, the residual risk. No ADR = no waiver.

**Deploy gate (D owns):** pre-deploy `scripts/casan-assess.py --floor 3.5` **PASS** (exit 0 when `avg >= target` default 4.0 **and** every axis `>= floor` 3.5; rubric `scripts/casan_assess_rubric.yaml`) + the RAI checklist (L3+). Post: D soak-monitors the dashboard ~30 min. KPI ≥60% of tasks AI-first measured by `scripts/measure-bmad-kpi.py` (rolling 30d).

**Commit / branch rules:**
- **Author = the developer's own git identity** (the personal name/email of the committer) — DO NOT hardcode a shared identity in a steering file.
- The integration branch = **`ci`** (not `main`): a feature branch is **cut from `ci`**, opens an **MR into `ci`**, is reviewed then merged. CI is opt-in (`RUN_CI=true`).

**Anti-pattern (BLOCK):** skipping A for L3+ · M (AI) deciding architecture without B input · D deploying without a `casan-assess` pass · not defining B/M/A/D before starting (blurry ownership). Roles/Delegation unclear → **ask B first**, don't guess.

---

## §12. Verify state before claiming (anti-assumption/anti-hallucination)

**Core principle:** DO NOT state any FACTUAL state (what a file/code contains, which service/process is running, a config/prop value, a port, "works/doesn't", "passed/rendered/already ran") when you have **NOT checked it with a tool**. Not yet run a command / read a file / queried the KB → **say clearly "not checked"**, do not present it as fact.

**Pre-flight (mandatory):** before typing a state-claiming sentence — if there is no tool output for **that exact thing** in the last few minutes → run/read first, write the sentence after. No "it's probably so" exception.

**FORBIDDEN (all are disguised hallucination):** (1) extrapolating from a neighboring check — a grep/read of A is NOT evidence about B; to speak about X, check X directly. (2) trusting memory/summary/an old doc for **volatile** state (process/config/file content changes over time) — the source of truth is the system, not a doc. (3) saying "there isn't / it doesn't work / can't test it" when you have **NOT tried** — try first, and if it truly fails, paste the error evidence.

**Language:** "Checked (ran/read …)" → you can assert it. "Not checked / assumed" → say clearly it is an assumption. Do not blend the two into one confident sentence.

**3-question checklist before asserting a state:** 1. Did I run/read EXACTLY this? 2. Is the evidence about the thing I'm saying (not a neighbor)? 3. Is this state volatile — if so, recheck in place. *The cost of 1 verify command (a few seconds) << the cost of 1 wrong confident claim.*

**Reading/viewing IMAGES → always via a SUB-AGENT:** a large image (full-page screenshot, photo, PDF-render) read directly can exceed the size limit (e.g. >2000px) and corrupt the main session. → **Spawn 1 sub-agent to read the image, returning a description/analysis as TEXT**; the main session only receives text. When capturing to self-verify, prefer the viewport + `scale=css`, a window <2000px per side.

## §13. Change discipline — respect the architecture, no drift, no gold-plating, no patch-on-patch

> Applies to EVERY layer: **FE** (ui-v2/ui), **Core** (runtime, AI, knowledge, migrations), **Integration** (API, connector, gateway, SSE, MCP, infra).
> The three most common failures are **patch-on-patch**, **drift** (off-spec/off-architecture), and **fabrication** (an API/field/symbol that doesn't exist). This section is a mandatory procedure at 2 moments: **before starting to code** and **when a bug appears**.

### 13.1 Before the first line of code (each task / each sub-agent)

Before editing, the sub-agent must write briefly into the handoff or §Design:

1. **Location:** which harness component the task belongs to (§0), which module, and the **exact files to create/edit**. A file outside this list may not be edited (§2 uses exactly this list to check conflicts).
2. **Read before writing.** Read at minimum: (a) the module to edit; (b) every caller of it (`grep` the function/route/type name); (c) **one existing similar example in the repo** as a template. The new code must follow that template: naming, file splitting, libraries, error handling, testing.
3. **Canonical path.** Check whether a canonical path for this already exists, then reuse it; **forbidden to open a second path**. Examples:
   - The LLM only goes through `LLMService`/`ai/gateway.py` (§4).
   - Outbound HTTP via `tools/http_gateway.py`; secrets via `session_vault.py`.
   - Read CSV/Excel via `csv_io` (§6.4); op→agent via `op_to_agent` (§3); edit the op-chain via `OpChainEditorCore` (§3.5).
   - FE: data via the typed client in `services/ui-v2/src/lib/*` (`http.ts`, `sse.ts`), navigation via `lib/nav.ts`.
4. **Boundary contracts.** List every contract touched (API ↔ UI, SSE frame ↔ FE, DB ↔ query, tool ↔ client, YAML ↔ executor). Read **both sides** before changing either side. If the shape changes, change both sides and test both in the same task.
5. **No fabrication.** Every symbol, function, field, endpoint, CLI flag, env name, table/column the new code uses must be **grep/read-confirmed to exist**. For an external library, verify the version and API via Context7 (§2). Something that doesn't exist yet → write "new" explicitly in §Design, do not assume it is already there.
6. **Minimal scope (no gold-plating).** Do only exactly what §Requirements/§Tasks ask. Forbidden to add: a config flag, a "just in case" parameter, a new abstraction, a new endpoint, a new page/tab, a new library, if the spec didn't call for it. If you think it's needed, write an Open Question for B, don't do it yet.
7. **A convention deviation needs an ADR.** Deviating from a canonical doc in `docs/conventions/` (`frontend-architecture.md`, `backend-architecture.md`, `api-contract.md`, `ux-design-system.md`, `ui-design-language.md`, `tool-mcp-protocol.md`) requires an ADR per `docs/roadmap/decisions/0001-adr-template.md` before coding. "Temporary" is not a reason.

**Per layer:**
- **FE:**
  - Every new page, tab, nav item must have its **place in the IA** recorded in §Design: which group in `nav.ts`, who sees it (`capability`), where the user comes from. The canonical IA of portal v2 is `docs/specs/portal_v2/portal-v2-ui-app.html`. Forbidden to add a nav item the spec didn't call for.
  - Reuse the layout, component, and loading/empty/error states in `ux-design-system.md`/`ui-design-language.md`. Don't build an existing component yourself. Labels follow the user's task, in Vietnamese consistent with existing labels.
  - Token, router, typed API, a11y per §3.7.
- **Core:**
  - Adding a capability = adding to an existing harness component (registry, gateway, verifier, policy), not writing a parallel flow.
  - A threshold constant must be documented and live in the module that owns it or in Settings; forbidden to scatter constants.
  - Migration idempotent, per the existing registry (§5.3).
- **Integration:**
  - A new route sits beside same-domain routes and follows `api-contract.md`: envelope, errors, pagination, no `/api/` prefix (§5.6).
  - Every outbound call goes through the gateway, with a timeout, retry with jitter, a metric (§6.6–6.7).
  - A connector follows the existing adapter contract, don't write a bespoke client.
- **Identifiers on URLs/URIs — English is mandatory (every layer):**
  - Every machine-read identifier that appears on a URL/URI or acts as a path key is **English, ASCII lowercase kebab-case** (`[a-z0-9-]`, segments split by `/`): FE routes (`nav.ts`, `<Route path>`), API paths, query params + enum values carried on URLs, spec/handoff/ADR/doc slugs, file/directory names in the repo, MinIO/S3 object keys, K8s/Helm resource names, topic/queue names.
  - **BANNED:** Vietnamese without diacritics (`/hoi-dap`, `/an-toan-noi-dung`, `doi-soat-*.md`, `huong-dan-*.html`), with diacritics, or percent-encoded. Correct: `/kb-chat`, `/content-safety`, `reconciliation-*.md`, `user-guide.html`.
  - **Display labels stay Vietnamese** (nav labels, titles, breadcrumbs, copy). System-generated ids (`kbc_…`) are opaque, not slugs. User-entered data (document names) is exempt — but never use it as a path; use the id.
  - Existing violations: touch it, rename it. **Before go-live** rename outright (no alias); **after go-live** a rename ships with a 301 redirect from the old path. A path rename updates every reference (code, tests, e2e, docs) in the same change.

### 13.2 While coding

- **One change, one purpose.** No drive-by refactor, no mass rename, no reformatting a file outside the region being edited. Found debt → log it (§10).
- **Follow the module's own tests.** Add tests beside the module's existing tests, same style; don't stand up a separate test harness.
- **Every step has evidence.** After each meaningful change, run the module's tests before moving on, don't defer to the end.

### 13.3 When a bug appears (a red test, a golden drop, a review finding, a user bug)

A mandatory procedure in order, **you may not jump straight to fixing**:

1. **Reproduce:** have a command or test that reproduces the bug. Can't reproduce → don't fix yet.
2. **Collect enough samples.** Take **all** the failing cases (from logs, golden, `scores.json`, test output), don't stop at the first sample. Group by cause and count each group.
3. **Root cause by layer.** Each failure group names the **originating layer** (which harness component, which file:line) and **why the current design allows that bug**. Record in the spec (§Changelog or §Reviewer Log): "Bug: …; Root: …; Why not caught before: …".
4. **Fix once, at the right layer.** One fix must handle the **whole group**, at the generic tier, and add a test **red when the fix is removed** per group. Forbidden:
   - Adding an `if`/exception for one specific sample, or a growing "special case" list.
   - try/except swallowing the error, a silent fallback, lowering the threshold, `skip`/`xfail` to go green.
   - Editing the test or loosening the assertion to match the wrong behavior.
   - Fixing the consumer to hide a producer bug (and vice versa).
5. **Re-check everything, not just the fixed sample.** Rerun exactly the measurement that reported the bug (the whole golden/test suite, not just the case just fixed) and compare before/after per group.
6. **The 2-times rule.**
   - The same code region fixed to the **2nd** time and the measurement still fails: STOP patching. Rewrite the analysis of steps 2–3 (which group was missed last time, which assumption was wrong) and **change approach**: change the layer, change the design, add the missing component.
   - A **3rd** time → ask B before continuing.
7. **A bug pre-existing before you touched it:** prove it with `git stash` or a worktree on `ci`, then log the debt (§10). Don't fix out of scope.

### 13.4 Before declaring done — drift check

1. `git diff --stat` (against the task start point) cross-checked against the file list in 13.1.1. Any file not traceable to a T-x/R-x → **revert**, or update the spec and ask B.
2. No line of code doing out-of-scope work: a new flag, a new parameter, a new endpoint/tab the spec didn't call for.
3. A changed boundary contract → both sides' tests are green and one value has been traced E2E (§8.5).
4. The spec is updated to match what was actually done: §Design records the self-made decisions; §Tasks marked Done with evidence.

### Anti-pattern (BLOCK)
- ❌ Writing code before reading the module, the callers, and one similar example.
- ❌ Using a symbol/field/API not confirmed to exist.
- ❌ Opening a second path parallel to the canonical path (a bespoke HTTP client, calling the LLM directly, a separate editor, a separate nav).
- ❌ Adding a feature, flag, parameter, page, tab out of spec.
- ❌ Patching bug samples one by one; patching a 3rd time at the same spot without changing approach and without asking B.
- ❌ Making a test green by loosening the test, skipping, swallowing the error, or lowering the threshold.
- ❌ Declaring done while `git diff` still has a file not traceable to the spec.

### Conformance gate
1. Does the handoff/§Design record the location, the files to edit, the example used as a template, the canonical path, the boundary contracts?
2. Is every new name/API used confirmed to exist (grep or Context7)?
3. Nothing beyond §Tasks (anything extra has become an OQ for B)?
4. Has the bug gone through the full 13.3 (reproduce → all samples → root cause by layer → fix once → re-measure everything)? Not yet past the 2-times rule?
5. Is the 13.4 drift check clean?

---

## Appendix A — Pattern catalog (secret/PII · source: `scripts/secret-scan.sh`)

> POSIX-ERE regex, in *pattern* form (not a real secret). Each line matches a **candidate**; severity is decided afterward by the whitelist (§9.4). `BLOCK` = a strong secret/real-PII outside the whitelist; `WARN` = ambiguous; `INFO` = whitelisted/placeholder.

**Strong secrets → BLOCK**

| Class | Pattern |
|-----|---------|
| Anthropic | `sk-ant-[A-Za-z0-9_-]{30,}` |
| OpenAI (proj / legacy) | `sk-proj-[A-Za-z0-9_-]{40,}` · `sk-[A-Za-z0-9]{40,}` |
| Google/Gemini/Firebase | `AIza[0-9A-Za-z_-]{35}` |
| GitHub (token / fine-grained PAT) | `gh[oprs]_[A-Za-z0-9]{36}` · `github_pat_[A-Za-z0-9_]{82}` |
| GitLab PAT | `glpat-[A-Za-z0-9_-]{20,}` |
| AWS key-id | `(AKIA\|ASIA)[0-9A-Z]{16}` |
| Slack (token / webhook) | `xox[baprs]-[0-9A-Za-z-]{10,}` · `hooks\.slack\.com/services/[A-Za-z0-9/+_-]{20,}` |
| Stripe (key / webhook) | `(sk\|rk)_(live\|test)_[A-Za-z0-9]{24,}` · `whsec_[A-Za-z0-9]{32,}` |
| SendGrid | `SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}` |
| Twilio | `AC[a-z0-9]{32}` |
| Telegram bot | `[0-9]{8,11}:[A-Za-z0-9_-]{30,40}` |
| Private key (PEM) | `-----BEGIN ([A-Z ]*)PRIVATE KEY-----` |
| DB-URL with creds | `(postgres(ql)?\|mysql\|mongodb(\+srv)?\|redis)://[^:@/]+:[^@/]+@` |
| JWT | `eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+` |

**Generic assignment → WARN** (except a placeholder): `(?i)(api[_-]?key|secret|token|passwd|password|credential|access[_-]?key|private[_-]?key|client[_-]?secret)\s*[:=]\s*["']?[A-Za-z0-9_/+=.-]{20,}["']?`

**PII** — personal email `[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton|protonmail|fastmail)\.[a-z]{2,}` → **BLOCK**; VN-phone `(\+?84|0)[35789][0-9]{8}` → **BLOCK**; gov-id `[0-9]{9,12}` → **WARN**; card `[0-9]{13,19}` → **BLOCK if Luhn-valid**.

**Extensions (steering, the scanner may not cover them yet):** `hf_`/`r8_`/`groq_`/`cohere_`/`mistral_` (LLM providers), `(?i)aws_secret_access_key.{0,30}["'][A-Za-z0-9/+=]{40}["']`, a GCP service-account JSON with `-----BEGIN PRIVATE KEY-----`. Add a new pattern to `secret-scan.sh` when you meet a new provider.

**Whitelist/skip (INFO or ignore):** path `*.example.*`/`*.template.*`/`*.sample.*`, `examples/`·`templates/`·`tests/`·`__tests__/`·`fixtures/`·`*.test.*`·`test_*.py`, `secret-scan.sh` itself + security meta-docs. Skip binary/generated: `node_modules/`·`dist/`·`build/`·`*.min.*`·`*.map`·images/fonts·lock-file. Placeholder: `replace-me/change-me/your-*/example/placeholder/dummy/fake/sample`, `<angle-bracket>`, repeated chars ≥8, dev-host `localhost/127.0.0.1/example.com/*.svc.cluster.local/*.test`, dev-cred `agentops:agentops`/`minioadmin`.

---

## Appendix B — Merged sources (old steering file → section)

> 14 `.kiro/steering/*.md` files have been merged into this file; `steering-disabled/RAI.md` was archived but **dropped (not merged)**. All live in `docs/conventions/steering-archive/` (no longer loaded). The mapping to look them up if needed.

| Old file (archived) | → Section |
|---|---|
| `harness-first.md` | §0 |
| `working-model.md` | §1 (plan-first, consolidated spec), §2 (sub-agent DAG), §6 (§4.1 code-health) |
| `large-plan-execution.md` | §1 (autonomous flow), §2 (stage splitting — drop the ≤5/≤2 cap per B's decision) |
| `architecture-conformance.md` | §3 (no per-case, canonical composer refs) |
| `teams-wizard-architecture.md` | §3 (INV-1 DraftState SoT, INV-2 one shared edit surface) |
| `frontend.md` | §3.7–§3.8 (token/router/typed-api, ui vs ui-v2) |
| `infrastructure.md` | §5 (PG-only, prod-like, DB conventions) |
| `deploy.md` | §5 (deploy-fast, routing, E2E-on-kind, env.ci single-source) |
| `review-quality.md` | §8 (senior review loop, scope/tech-fresh/boundary, severity) |
| `mr-self-review.md` | §8.6 (11-step self-review; SSRF/zip-bomb/XXE/CSV-injection) |
| `security-precommit.md` | §9 + Appendix A |
| `techdebt.md` | §10 |
| `bmad.md` | §11 |
| `README.steering-pack.md` (old pack index) | — (only describes how to load the old pack; no longer applies) |
| `steering-disabled/RAI.md` | **dropped** — a ruleset for the external MCP server **AI-DLC / AI Context Engine** (`execute_flow`/`classify_intent`, `inclusion: auto`, already in `steering-disabled`); it is an optional integration, NOT a core repo rule. *(The Responsible AI Checklist in §11 comes from `bmad.md` + `docs/governance/responsible-ai-checklist.md`, NOT from this file.)* |

**Sources OUTSIDE steering (still the SoT of the corresponding section, NOT archived):**
- §4 LLM & §7 Evaluation: ADR `docs/roadmap/decisions/0057-*`, `docs/specs/llm-guardrails.html`, code `services/api/config_llm.py` + `services/runtime/ai/{guard,eval,kb_persona,kb_tone,llm_cost,llm_structured_fallback}.py`.
- §11 BMAD: `docs/governance/bmad-operating-model.md` + `responsible-ai-checklist.md`.
- Personal/global rules (plan-first, pre-commit-security, verify-state-before-claim, image-reading-subagent) folded into §1/§9/§12 but **living outside the repo** (`~/.kiro`, `~/.claude`) — no copy in the archive.
