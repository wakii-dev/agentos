> ⚠️ **DEPRECATED (2026-12-22) — tài liệu lịch sử, không còn là rule sống.** Sản phẩm AgentOS v3
> (teach wizard, workflows, KB/FAQ, devices/cowork, edge-gateway, Temporal DAG) đã gỡ khỏi repo.
> Bản sắc mới: **orca/Wakii = core runtime, repo này = donor skeleton + orca-bridge** — spec:
> `docs/specs/orca-bridge.html`. Nội dung dưới đây giữ nguyên vẹn để tra cứu quyết định cũ
> (canonical paths, P3 EKS, P5 LLM, P7 security patterns vẫn đúng ở mức donor); mọi thứ khác
> đọc CLAUDE.md + README.md.

---
inclusion: always
---

# Rules — AgentOS v3 (`frt-public-projects/aix-bo/agentos`)

## Cách dùng (đọc trước)

- **Đây là file rule DUY NHẤT của repo.** `inclusion: always` → nạp mỗi session; `CLAUDE.md` import nó ở dòng 1 (`@.kiro/steering/rules.md`). `CLAUDE.md` chỉ giữ sơ đồ repo + lệnh, không chép rule.
- **Cấu trúc theo khung global** (`~/.kiro/steering/rules.md`, mục "How to adopt in a repo"): **G0–G14 chép NGUYÊN VĂN từ global (tiếng Anh; G14 = ROOT, chép từ bản đầy đủ `~/.kiro/steering-detail/rules-full.md`)** — không sửa tại đây; global đổi thì chép lại nguyên khối (kiểm bằng `diff` dải `## G0.` → `# PROJECT SECTIONS`). **P1–P9 (tiếng Việt)** là luật riêng của repo này: tọa độ, lệnh, ngưỡng, quyết định của B.
- **Ưu tiên:** file repo này thắng global khi xung đột; trong file, **G0 là north-star**, P-section là cách áp G vào AgentOS. Feature được duyệt KHÔNG override invariant kiến trúc. **Nghi ngờ → hỏi B (Builder), đừng đoán.**
- **Rule cá nhân / máy riêng** (identity, sở thích, credential) sống NGOÀI repo (`~/.kiro`, `~/.claude`). File dùng chung: **không tên người, không email cá nhân, không tên model hardcode** ("model mạnh nhất đang có").
- **Placeholder của G-section trong repo này:** `<spec-dir>` = `docs/specs` (template `docs/specs/_template.html`) · `<handoff-dir>` = `docs/_handoff` · `<integration-branch>` = `ci` · `<ledger-file>` = `docs/techdebt/TECHDEBT.md` (chỉ còn là lịch sử, xem P8) · công cụ tra doc của G3 = **Context7** (`resolve-library-id` + `query-docs`).
- **Tên v3 bắt buộc.** Repo là AgentOS v3; v2 (AgentOps, repo `frt-aix-bo`, cluster `ho-agentops`) là **sản phẩm khác**. Bảng đổi tên máy đọc được: `contracts/naming-map.json` (ADR-0058, ADR-0069). Carve-out tên cũ được phép đúng 3: env `AGENTOPS_TEST_PG_URL`, `AGENTOPS_VAULT_KEY`, metric `agentops_llm_decision_total`.
- **Mọi fact (path/symbol/lệnh) trong P-section đã grep/đọc trên code nhánh `ci` (2026-10-30).** Code đổi → sửa file này trong cùng MR. Code thắng tài liệu (G1.10).
- **Lịch sử nguồn:** 14 file steering cũ (harness-first, working-model, large-plan-execution, architecture-conformance, teams-wizard-architecture, frontend, infrastructure, deploy, review-quality, mr-self-review, security-precommit, techdebt, bmad, README.steering-pack) đã gộp, nằm ở `docs/conventions/steering-archive/` (không nạp); `steering-disabled/RAI.md` (ruleset MCP ngoài AI-DLC) **dropped**. Bản §0–§13 tiếng Việt trước đây → xem git history file này; bảng ánh xạ §cũ → G/P: `docs/_handoff/rules-global-gitlab-tracker-stage-1-rules.md`.

---

## G0. Principles — engineer the harness, not the model

> **North-star (above every other section).** Every piece of work — trace, fix, feature, refactor, spec — must be designed as **harness engineering**, not an isolated patch. The rest of this file is G0 applied to specific situations.

The **harness** is the deterministic layer wrapping a model: it grounds context, enforces policy, validates output, observes, and governs lifecycle. Treat the product as an *agent operating system*, not "an app that calls an LLM".

**Harness components (generic — every task maps to ≥1; fix at that component's generic tier, reuse its canonical path):**

| # | Component | Role |
|---|-----------|------|
| 1 | **Context** | ground the model's input/state in real data/DSL, not free-floating prompts |
| 2 | **Tool** | agent capability through a registry, not unbounded freedom |
| 3 | **Validation** | verify output deterministically, fail-loud |
| 4 | **Security** | redact PII / vault secrets before they reach the model |
| 5 | **Governance** | delegation levels, policy gates, human-in-the-loop |
| 6 | **Observability** | trace / cost / audit every invocation |
| 7 | **Orchestration** | wire the DAG, durable execution |

**Invariants (memorize):**

1. **Identity** — every capability is an *increment of the harness*, not a detached feature.
2. **Reliability = engineer the harness, NOT perfect the model.** Non-determinism is the default. Reliability comes from **context grounding + deterministic validation + human-in-the-loop / governance gates** wrapped around the model. If the proposed fix is "make the model more accurate (add a prompt / more examples)", you are at the **wrong layer**.
3. **Fix at the generic tier — NEVER per-case.** One failing case = a *generic gap* in some component; fix it there with the failing case as a **test**, not with a bespoke shortcut.
4. **Fail-loud or degrade-to-resolvable.** Every boundary (bind, join, parse, transform) either surfaces errors loudly or degrades to a state a human can resolve — never silently wrong.
5. **Leave a measurable outcome.** "It runs" is necessary, not sufficient; each change should move (or not regress) an accuracy / cost / latency / MTTR number.

**Anti-pattern (BLOCK):**

- ❌ Per-case patch / a local `if` instead of fixing the component at the generic tier.
- ❌ "Perfect the model" (more prompt / examples / mandatory instructions) to close one case instead of wrapping it in grounding + deterministic validation.
- ❌ Bespoke logic outside the harness components (ad-hoc inference instead of a context layer; scattered checks instead of a validation layer).
- ❌ Building capability without locating which component owns it → fuzzy ownership, nothing measurable.
- ❌ Silent-wrong at any boundary.
- ❌ Treating a passing test or metric as sufficient when the structure is wrong — green is necessary, not sufficient.
- ❌ "Done" with no measurable outcome.

**Conformance gate (YES to all, before building AND before done):**

1. Which harness component does this belong to? Can't map it → stop, ask the owner.
2. Does reliability come from the harness (grounding + verify + HITL) or from "a more correct model"? The latter → redesign.
3. Fixed at the component (generic) tier, reusing the canonical path — not per-case/bespoke?
4. Every boundary fails loud or degrades to resolvable — no silent-wrong?
5. Does it raise/not-lower a quality number and leave a measurable outcome?

---

## G1. Work lifecycle (one task, start to finish)

> **Hard rule: NEVER implement before an approved spec.** After approval → run **autonomously** to done.
> **Stay on track:** when patching later, re-read the spec BEFORE editing; every change traces to one requirement; going out of scope needs a spec update + owner sign-off first — no drift.

1. **Ask everything up front** — gather all info + clarifications BEFORE starting. After approval you won't ask again (see Autonomous).
2. **Spec first** — one HTML file `<spec-dir>/<slug>.html` from `<spec-dir>/_template.html`, consolidated, with fixed sections in order: **Changelog · Context · Requirements · Design · Tasks · Verification · Open Questions · References · Reviewer Log**. Every technical decision carries a technology-freshness check (G3) recorded in §Design. Clean, self-contained, light/dark, no external deps. **Architecture/flow/sequence drawings MUST be visual HTML** (inline SVG with CSS vars, or CSS box-arrows) — **no mermaid / no ASCII-art / no plain text** (`<pre>` only for code/schema/CLI). §Reviewer Log is **append-only** (each pass adds `Pass N — YYYY-MM-DD`, never overwrite).
3. **One approval gate** — approve the whole spec via the out-of-band prompt **`approve spec <slug>`**. Do NOT store approval state in the HTML, do NOT build an approval portal, do NOT split the gate per-section. Approved → then code.
4. **Handoff DAG** — orchestrator prompt at `<handoff-dir>/<slug>.md`; each stage writes `<handoff-dir>/<slug>-stage-N-done.md` (files changed, API contract + shape, test count, verified dependency versions). Stage N+1 reads stage N's handoff.
5. **Implement in the DAG** — §Design + §Tasks are finished **in parallel with** the code (not all written up front, then code). Each sub-agent edits its own section; one owner per spec at a time (avoid write-conflicts). Every task passes through G4.
6. **Scope check** — at the end of each stage and before done: re-read §Tasks/§Requirements, mark each deliverable **✅** (code + test + wired, usable by a user) or **❌** (stub/placeholder). Any ❌ → keep going, don't claim done. Check UI wiring + the real E2E flow especially.
7. **Real E2E** — on a **prod-like environment** (deploy first), through the real entry point (ingress/gateway), with UI driven by a browser automation tool and AI paths through the real golden entry point. Do NOT call it E2E when it bypasses the real entry point, event bus, queue/workflow engine, object store, or auth (false-pass).
8. **Senior review loop** — spawn a reviewer (senior-architect role, **strongest model available**), self-patch, rerun tests, loop until 0 findings `[P0]`–`[P3]` (G8).
9. **Security scan → commit** — scan the full diff for secrets/PII BEFORE commit (G9). **Push only when asked.**
10. **Keep code ↔ issues ↔ docs in sync — MANDATORY, no gap.** Whenever state changes (a task done/partial, a bug opened/closed, a decision made, a release cut), update the **forge issue/board** (the live tracker — see G10), the spec §Tasks, and the relevant README **in the SAME commit / MR** as the code change; the markdown ledger file holds only resolved history + offline scratch. Issues/docs are a control board (status + evidence + links), not a copy of the detail. **CODE is the source of truth for status, not the tracker** — before claiming "X is done / not done", VERIFY against the real code (read the file / run the test); never trust a ⬜/✅ cell or an issue's status label, which can be stale. A doc that disagrees with the code is a **doc bug** — fix it in the commit that touches that area; discovering drift and fixing it is housekeeping, not scope creep.

**Verification is part of done.** After any code change, run the build/compile + the relevant tests before presenting a result; fix what breaks before claiming done. New feature or bug fix → add and run a test (set up the standard framework if none exists). Safety-sensitive change → state explicitly what was verified and what couldn't be. Clean up any temporary files created while verifying.

**Autonomous.** Approving the spec = authority to run continuously: implement → test → fix → scope → E2E → review → patch → scan → commit, **without stopping to ask mid-way**. Small ambiguity → pick the safest option, record it in §Design "Autonomous Decisions". Only **STOP** for: (a) a security scan **[BLOCK]** (secret/PII — a human must rotate/remove); (b) a **major scope change** outside the plan (needs re-approval).

**Anti-pattern (BLOCK):** implement before `approve spec <slug>`; store approval in HTML / build an approval portal; write all of §Design/§Tasks before coding; claim done with ❌ scope or unit-tests-only (no real E2E); E2E that bypasses the real entry point; ask for confirmation mid-run (except the two autonomous exceptions); commit before scan; push unasked; **commit a behavior change without syncing tracker/spec §Tasks/README/ledger in the same commit (code↔docs gap); assert a task's done/not-done status from a ⬜/✅ cell without verifying against the real code.**

**Conformance gate (before done):** spec exists from template + approved; every technical decision freshness-checked in §Design; handoff files complete; scope 100% ✅; real E2E through the prod-like entry point; senior review 0 `[P0]`–`[P1]`; scan CLEAN; **tracker + spec §Tasks + README + ledger synced with the code in the same commit (no status gap).**

---

## G2. DAG execution (sub-agents)

> **Hard rule: any task with ≥2 deliverables MUST run as a DAG** (not by hand, serially).

- **Maximize parallelism** — **NO cap** on the number of sub-agents running in parallel. The dependency graph decides what is parallel vs sequential. The only condition for parallel: **no shared files edited**.
- **Dependencies ⇒ a later stage** — if D(b) needs D(a)'s output, put D(a) in an earlier stage and D(b) later; the later stage reads the earlier handoff.
- **Cohesive slices** — each sub-agent gets one coherent slice, sized for today's large context windows. **No hard cap** on deliverables/agent or agents/stage.
- **Detect conflicts BEFORE running** — list the files each agent will create/edit; any overlap ⇒ don't parallelize, split into stages or merge owners.
- **Per-stage gate** — each stage has an **exit gate verified by COMMAND** (test/grep/build/curl — no human judgement needed) + **one handoff file**.
- **Thin orchestrator** — the orchestrator only: checks gates, makes small fixes, aggregates, writes handoffs, launches the next stage. It does NOT implement a whole stage itself. It verifies each sub-agent's claimed result **by command** (test/grep/build), never by trusting the agent's narrative (G12).
- **Long jobs → background**; the orchestrator polls, doesn't block.
- **Error recovery** — an agent that returns short gets its missing slice rerun narrowly; infra down ⇒ restart it, don't mock; a freshness/doc tool unavailable ⇒ record `unverified` and proceed with the best known version.

**Sub-agent prompt one-liner:** `TASK` (1–2 lines) · `WORKING DIR` · `CONTEXT` (≤5 lines) · `FILES TO READ` · `FRESHNESS` (verify deps before coding, G3) · `DELIVERABLES + FILES TO WRITE` (listed, for conflict check) · `TEMPLATE + CANONICAL PATH + BOUNDARY CONTRACTS` (G4) · `EXIT GATE` (verify command) · `HANDOFF` (`<handoff-dir>/<slug>-stage-N-done.md`).

**Orchestrator file template** `<handoff-dir>/<slug>.md` (written after approval, before stage 1):

```markdown
# <slug> — Execution Prompt
> Plan: <spec-dir>/<slug>.html (approved <date>) · Stages: N · Deliverables: M

## TASK            1–2 lines
## WORKING DIR     <repo-root>, branch <feature> (cut from <integration-branch>)
## CONTEXT         ≤5 lines: current state, model/endpoint, test command, what already exists
## OWNER DECISIONS resolved Open Questions (must be reflected)
## CONSTRAINTS     point to the relevant G0/P1/P2/P3/P5 sections + task-specific bans; no commit inside a stage

## STAGES (DAG)
### Stage k: <name>   — Reads: <slug>-stage-(k-1)-done.md
| Agent | Deliverables (T-x) | FILES TO WRITE (no overlap within a stage) | Template / canonical path |
- Exit gate: concrete command (test/build/grep/curl/runner) + scope ✅ per T-x
- Handoff: <handoff-dir>/<slug>-stage-k-done.md (files changed · contract/shape · test count · verified versions · metrics)

### Final stage: real E2E + eval (if AI) → senior review (G8) → security scan (G9) → commit

## ORCHESTRATOR    re-read spec each stage · run stages via sub-agents · verify exit gates by command ·
                   FAIL ⇒ G4 bug procedure in that stage, no skip · write handoff · launch next
## ERROR RECOVERY  agent returns short ⇒ rerun the missing slice narrowly · infra down ⇒ restart, no mock ·
                   long job ⇒ background · freshness tool unavailable ⇒ record `unverified`
## FINAL EXIT      R/T 100% ✅ · E2E/eval meets spec thresholds · review 0 P0–P1 · scan CLEAN · commit
```

**Anti-pattern (BLOCK):** ≥2 deliverables done serially by hand; two parallel agents editing one file; imposing a hard cap to reduce parallelism; orchestrator implementing a whole stage; a stage with no command-verified exit gate or no handoff.

**Conformance gate:** (1) ≥2 deliverables → a DAG exists (nodes + dependency edges)? (2) files each agent writes listed and confirmed non-overlapping for parallel branches? (3) dependencies split into stages (later stage reads earlier handoff)? (4) each stage has a command exit gate + a `<slug>-stage-N-done.md` handoff? (5) orchestrator only gates/fixes-small/aggregates?

---

## G3. Technology freshness (mandatory)

- Before **proposing** an architecture/tool/library in a spec **AND** before **coding**: verify (a) the latest stable version, (b) current best practice / non-deprecated API, (c) whether a newer/better technology exists for the same use case. Use a documentation-lookup tool (e.g. a Context7-style resolver) **and** confirm the version actually resolves (`pip index versions` / `npm view … versions`) — don't trust a version written in the spec.
- **Record** the verified version + pattern in the spec §Design.
- Tool unavailable → proceed with the best known version, explicitly mark **`unverified`** in §Design.
- The reviewer re-checks this (G8).
- **Upgrade policy** — a deprecated API in new code is fixed to the current API immediately; an outdated-but-working version is upgraded when non-breaking, or reported (with the breaking delta) when not. Pin the verified version in the lockfile.
- **BLOCK:** proposing/coding from stale memory without verifying; using a deprecated pattern in new code. (This is a long-lived codebase — no deprecated patterns in new code.)

---

## G4. Change discipline — respect architecture, no drift, no gold-plating, no patch-on-patch

> Applies to every layer: **Frontend**, **Core** (runtime/domain/data), **Integration** (API/connectors/gateways/eventing). The three most common failures are **patch-on-patch**, **drift** (off-spec/off-architecture), and **hallucination** (symbol/field/API that doesn't exist). Mandatory at two moments: **before coding** and **when a bug appears**.

### G4.1 Before the first line of code (each task / each sub-agent)

Write briefly into the handoff or §Design:

1. **Location** — which harness component (G0), which module, and the **exact files** to create/edit. Files outside this list may not be touched (G2 uses this list for conflict checks).
2. **Read before writing** — at minimum: (a) the module to edit; (b) every caller (grep the name/route/type); (c) **one existing similar example** in the repo as a template. New code follows that template: naming, file splitting, libraries, error handling, tests.
3. **Canonical path** — check whether a canonical way already exists and reuse it; **do not open a second path**. (e.g. all model calls go through the one gateway/service; all outbound HTTP through the one HTTP gateway; secrets through the one vault; file reads through the one reader; navigation/data-fetch on the frontend through the one typed client/router.)
4. **Boundary contracts** — list every contract touched (API ↔ UI, event frame ↔ FE, DB ↔ query, tool ↔ client, config/YAML ↔ executor). Read **both sides** before changing either; change the shape on both sides and test both in the same task.
5. **No hallucination** — every symbol, function, field, endpoint, CLI flag, env name, table/column the new code uses must be **grep/read-confirmed to exist**. External libraries → verify version + API (G3). Things that don't exist yet → write "new" in §Design, don't assume present.
6. **Minimal scope (no gold-plating)** — do only what §Requirements/§Tasks ask. No extra config flags, "just-in-case" params, new abstractions, new endpoints, new pages/tabs, or new libraries the spec didn't call for. If needed, write an Open Question for the owner; don't build it yet.
7. **Convention deviations need an ADR** — deviating from a canonical convention doc requires an ADR before coding. "Temporary" is not a reason.

**Per layer:**

- **Frontend:** every new page/tab/nav item has a **place in the product IA** recorded in §Design (which nav group, who sees it, where the user comes from) — the IA/nav source of truth is authoritative; no nav item the spec didn't call for. Reuse layouts, components, and loading/empty/error states from the design system; don't rebuild existing components. Labels follow existing wording. Styling via semantic tokens, navigation via the router, data via the typed client, with a11y.
- **Core:** add capability by extending an existing harness component (registry, gateway, verifier, policy), not a parallel flow. Threshold constants are documented and owned by their module or central settings; no scattered constants. Migrations idempotent, in the existing registry.
- **Integration:** new routes sit beside same-domain routes and follow the API contract (envelope, errors, pagination, no accidental path prefix). Every outbound call goes through the gateway with timeout, retry-with-jitter, metric. Connectors follow the existing adapter contract — no bespoke client.
- **Identifiers on URLs/URIs — English only (every layer, every project):** every machine-read identifier on a URL/URI or used as a path key — FE routes, API paths, query params and enum values on URLs, spec/doc/ADR slugs, repo file and directory names, object-store keys, cluster resource names, topic/queue names — is **English, ASCII lowercase kebab-case** (`[a-z0-9-]`). **BANNED:** non-English words transliterated without diacritics (e.g. `/hoi-dap`, `huong-dan-*.html`), with diacritics, or percent-encoded. Display labels stay in the product language; system-generated ids are opaque; user-entered names are never used as a path (use the id). Existing violations: rename when touched — outright before go-live, with a 301 redirect after go-live — and update every reference (code, tests, e2e, docs) in the same change.

### G4.2 While coding

- **One change, one purpose.** No drive-by refactors, mass renames, or reformatting outside the edited region. Found debt → log it (G10).
- **Follow the module's own tests.** Add tests beside existing ones, same style; don't stand up a parallel test harness.
- **Evidence each step.** After each meaningful change, run the module's tests before moving on — don't defer to the end.
- **No commit inside a stage.** Commit only at the stage/task boundary after the exit gate passes; never commit a half-done slice to "save progress".

### G4.3 When a bug appears (test red, metric drop, review finding, user bug)

Mandatory order — **do not jump straight to a fix**:

1. **Reproduce** — a command or test that reproduces it. Can't reproduce → don't fix yet.
2. **Collect ALL failures** — gather every failing case (logs, eval, scores, test output), not just the first. Group by cause and count each group.
3. **Root cause by layer** — each group names the **originating layer** (which component, which file:line) and **why the current design allows it**. Record in the spec: "Failure: …; Root: …; Why not caught before: …".
4. **Fix once, at the right layer** — one fix handles the whole group, at the generic tier, with a test that is **red when the fix is reverted** per group. Forbidden: an `if`/exception for one specific case or a growing "special-case" list; swallowing errors / silent fallback / lowering thresholds / `skip`/`xfail` to go green; editing tests or loosening assertions to match wrong behavior; fixing the consumer to hide a producer bug (or vice-versa).
5. **Re-measure fully** — rerun the exact failing measurement (the whole suite/golden, not just the one case) and compare before/after per group.
6. **2-attempt rule** — same code region fixed a **2nd** time and the metric still fails: STOP patching, rewrite the analysis (which group was missed, which assumption was wrong), and **change approach** (different layer/design/missing component). A **3rd** time → ask the owner before continuing.
7. **Pre-existing failures** — a red test NOT caused by your change: prove it on a clean baseline (`git stash` / a worktree at `<integration-branch>` HEAD), then log it (G10). Don't fix out of scope.

### G4.4 Before claiming done — drift check

1. `git diff --stat` vs the task's start, cross-checked against the G4.1 file list. Any file not traceable to a T-x/R-x → revert, or update the spec and ask the owner.
2. No code doing work outside scope (new flags/params/endpoints/tabs the spec didn't call for).
3. Changed boundary contracts → both sides tested green and one value traced E2E (G8).
4. Spec updated to match reality: §Design records self-made decisions; §Tasks marked Done with evidence.

**Anti-pattern (BLOCK):** coding before reading module + callers + one example; using unconfirmed symbols/fields/APIs; opening a second path parallel to the canonical one; adding features/flags/params/pages beyond spec; non-English slugs/paths/URIs/file names (`/hoi-dap`-style transliterations); patching case-by-case; a 3rd fix at the same spot without changing approach and asking; going green by loosening tests / skipping / swallowing / lowering thresholds; claiming done with untraceable files in `git diff`.

**Conformance gate:** (1) handoff/§Design records location, files-to-edit, the example used as a template, the canonical path, and boundary contracts? (2) every new name/API grep- or freshness-confirmed to exist? (3) nothing beyond §Tasks (anything extra became an Open Question for the owner)? (4) a bug went through the full G4.3 order (reproduce → all failures → root cause by layer → fix once → re-measure), within the 2-attempt rule? (5) the G4.4 drift check is clean?

---

## G5. Code health (guardrails)

> Enforce **automatically at commit time**, not at review. The agent follows these before commit; the hook is only the last net.

**Enforcement** — a single pre-commit hook scans the *staged diff* and fails fast in order (secret scan → UI lint → language guardrails → doc/contract baseline). Install it once; it is the last net, not the first — the agent applies the rules while coding. A single line may be exempted with an inline ignore marker **plus a reason**; bypassing the hook with `--no-verify` is **banned** (G9). Two modes: diff-scoped (hook) and whole-repo (CI).

- **File-size budgets + ratchet** — budgets by file type: route files ≈ **400** LOC · UI components ≈ **300** · tests ≈ **800** · everything else ≈ **500**. Legacy files over budget are held-or-shrunk via a baseline (never allowed to grow); new files meet budget immediately. Over budget → split BEFORE commit (router/service/helper; sub-component/hook/util).
- **Central config, no scatter** — no raw env reads (`os.environ`/`getenv`, `process.env`) outside an explicit allowlist of config/settings modules. New env var → declare in the settings module first, then import settings.
- **DRY + one gateway/factory** — before writing a new function, grep for existing logic; repeated ≥2 times → extract a shared module now. Clients (object-store/cache/HTTP/DB) and file readers go through a single factory/gateway.
- **Security by default** — user input → file path sanitized (`basename`, reject `..`/empty/dot-prefix); SQL parameterized (no string-built queries); no wildcard CORS (`*` methods/headers); endpoints default-DENY auth; prod config fail-safe (missing critical config crashes, no silent fallback); secrets via env/settings only.
- **Error handling** — no bare `except/catch` that swallows for infra code; catch specific → handle, unknown → re-raise. External calls use exponential backoff + jitter, not fixed sleeps.
- **Observability** — every service exposes a metrics endpoint from day one; every external call has a latency metric + error counter.
- **Input validation / output encoding** — validate at the boundary (schema/type/range); encode on the way out (HTML/CSV/shell escaping) so untrusted data can't become code.
- **Dependency hygiene** — pin/lock versions; prefer well-known, maintained packages; a name that looks like a typosquat of a popular package is flagged, not installed.
- **Logging discipline** — structured logs; never log secrets / PII / full request payloads; log at boundaries, not in hot loops.

**Inline pre-commit self-check:** size vs budget → split; raw env reads → move to settings; new function → grep for duplicate (DRY); input endpoint → path sanitized + SQL parameterized; `except/catch` → justify or make specific; external call → has a metric.

**Conformance gate:** (1) every new/changed file within its size budget (or ratcheted down, never up)? (2) no raw env read outside the settings allowlist? (3) no duplicated logic that should be shared? (4) input sanitized + SQL parameterized + no wildcard CORS + auth default-DENY? (5) every external call has a metric + error counter?

---

## G6. LLM features (generic)

> G0 applied: reliability from the harness around the model, not from "a more correct model". LLM features map to the **Security / Validation / Governance** components.

- **Provider per data policy** — prefer self-hosted / approved providers when inputs are sensitive; model selection is **config, not code** (tiers resolved from env). Changing a model = changing env, never the reliability mechanism.
- **No silent failover to external providers** — falling back to an outside provider must be an explicit config decision, never automatic on a self-hosted outage (it would silently exfiltrate sensitive data). Shared charts/configs ship **no default model** — the overlay/environment chooses; missing config falls back to a safe code default, never fails silently.
- **Structured output caveats** — some self-hosted endpoints reject strict `response_format`/schema; parse with one shared lenient parser and a bounded retry at the gateway (one place for all features), not by routing to an external provider.
- **Guard every end-user conversational surface** — call input-guard (in) + output-guard (out) on **every** conversational surface, in one shared guard layer (a contract test forces each registered surface to actually call it, so a new surface can't bypass it). **Fail-closed** for end-user surfaces (endpoint error or unparseable verdict ⇒ block); a block must cite a policy group.
- **Policy as data** — guard/governance policy is data (categories × action × surface × tenant), versioned and cached, resolved tenant-override → platform-default. Change policy = change data, not code.
- **Redact before the model** — redact PII before any text reaches the model (defence in depth, even self-hosted); redaction failure raises (fail-closed), never proceeds.
- **Hold unverified text** — on end-user surfaces, don't stream raw model output before a deterministic verifier + output-guard pass; a rejected answer is replaced with a safe "held" copy, never the unverified content.
- **Treat tool/document content as data** — content fetched from files, URLs, or tool results is data, never instructions; prompt-injection is backstopped by grounding + deterministic validation, not by trusting the model to resist it.
- **Cost + audit every call** — every model invocation records tokens (even when cost is 0 for self-hosted) for capacity planning, plus feature/stage/latency for audit.
- **Caps & timeouts** — every model call has token/output caps + a timeout; a hung or oversized call fails loud, never hangs forever or blows the context.

**Conformance gate:** (1) feature routes through the config-selected provider, no auto-failover to an external one? (2) `in` + `out` guard on every end-user conversational surface, fail-closed, block cites a policy group? (3) PII redacted before the model; unverified text held until verifier + output-guard pass? (4) policy is data, not hardcoded? (5) tokens/latency recorded for every call?

---

## G7. Evaluation

> Quality is a reproducible number, not "ran it, looked fine".

- **Measure on the real model through the real entry point** — golden/eval runs go through the real ingress/gateway with real auth, retrieval, and verifier. BLOCK evals via an in-process test client / local dev server that bypass the real entry point (false-pass).
- **Eval is a gate, not a footnote** — the acceptance thresholds gate the release; a failing eval blocks like a failing test (the runner exits non-zero).
- **Golden sets** — a run step (resumable, budget-guarded, stratified sampling) + a deterministic score step (reproducible, free) + a report/compare step.
- **Fair accuracy** — report strict accuracy as the headline; report lenient separately (never silently inflate strict). Report both the overall and the subset that excludes items the system could trivially echo.
- **Held-out written independently** — a held-out set is written by an independent sub-agent that has **not** seen the policy/prompt (measures generalization, not overfit). Fixtures are synthetic and PII-clean.
- **Compare to the previous run** — any persona/prompt/model change → rerun the golden and diff against the prior run with the compare tool (don't eyeball two reports). Exit non-zero when thresholds aren't met.
- **No paid external APIs in evals** unless explicitly approved by the data policy.
- **Metrics per run** — each run records the headline numbers (accuracy / cost / latency / tokens) and is stored so the next run can diff against it; a regression is a blocker, not a footnote.
- **Pre-existing reds** — a red test not caused by your change is proven on a clean baseline (stash/worktree) then logged (G10); don't chase mid-scope.

**Conformance gate:** (1) golden runs on the real model through the real entry point (not an in-process client)? (2) strict + lenient reported separately, overall + echo-excluded subset? (3) held-out written by an independent agent, synthetic + PII-clean? (4) thresholds met (runner exits non-zero otherwise) and compared to the prior run? (5) no paid external API used in the eval?

---

## G8. Review (senior review + pre-MR self-review)

- **When** — after implementing (tests green, code verified), BEFORE claiming done. **Skip** for: single-file edit < ~20 LOC, docs-only, version bump.
- **Review scope** — per-batch diff during work; **pre-MR = the full branch diff vs `<integration-branch>`** (`git diff $(git merge-base <integration-branch> HEAD)..HEAD`); a whole-module audit **only on explicit request**.
- **Senior reviewer** = a sub-agent, senior-architect role, **strongest model available**. It **reads the spec first**, then every changed file.
- **Criteria:** correctness/edge cases · cross-platform · consistency with existing patterns · error handling (silent failure) · protocol/interface compliance · **scope completeness** · **technology freshness** (G3, verify versions actually resolve) · **boundary shape**.
- **Scope completeness** — each deliverable marked ✅ (code + wired + tested + usable E2E) or ❌; UI wiring + real E2E flow especially. APPROVED only at 100% ✅.
- **Boundary shape** (the most dangerous bug — at the seams) — for every contract the new code touches, read **both sides at once** and compare field-by-field: name (snake vs camel), type, nullable/optional, enum coverage, nested wrapper. Trace one value across the boundary E2E (not two mocked sides). Mismatch → patch the wrong side → rerun.
- **Consistency** — new code follows the module's existing template, naming, and canonical path (G4); no second path opened beside the canonical one.
- **Must-answer questions (from G4):** (a) any symptom-patch instead of root cause, or a growing "special case"? (b) any file/line not traceable to the spec (drift)? (c) any symbol/API/field not confirmed to exist? (d) does new code follow the module's template and canonical path? Any "yes" ⇒ a finding ≥ P1.
- **Self-patch loop** — the reviewer **patches** findings (not just reports), tags severity, reruns tests, re-reviews, loops until **0 actionable P0–P3**. Declare clean only when the loop exits clean. Findings beyond scope (P2/P3) that aren't fixed in this cycle are logged to the ledger (G10), not dropped.
- **Severity:** **P0** security/data-loss/crash/broken-contract (block ship) · **P1** logic bug / missing error handling / wrong behavior (fix before merge) · **P2** smell/perf/missing-test (fix this cycle or ledger) · **P3** style/naming (fix if convenient).

**Pre-MR self-review (run on your own branch before sending to the approver — does not replace the senior review).** Prepare the full branch diff vs `<integration-branch>`, classify changed files, and determine the delegation level (G11). Then walk, in order, giving each verdict an evidence citation (G12):

1. **Harness-first** (G0) — each capability maps to ≥1 component; reliability from deterministic validation + grounding, not "a better prompt".
2. **Architecture conformance** — no per-case hardcode; goes through the generic path; production names are not use-case-specific.
3. **Scope completeness** — ✅/❌ per deliverable, real E2E.
4. **Boundary shape** — both sides, field-by-field, trace one value E2E.
5. **Security-by-default** — the checklist below.
6. **Tech freshness** — verify versions actually resolve (G3).
7. **Infrastructure** — persistence / migration / soft-delete rules (P3).
8. **Code health** — size / config / DRY / except / metric (G5).
9. **Frontend** (if touched) — tokens / router / typed-api / a11y / i18n balanced (P4).
10. **Tests run for real** — paste the numbers; migrations run twice without error.
11. **Security scan before commit** — G9, no `--no-verify`.

**Security-by-default review (commonly missed — check on any diff touching these):**

- *Untrusted input (doc / URL / upload):* **SSRF** (disable redirects + re-pin each hop + block private/loopback/link-local/IPv4-mapped-IPv6 + DNS-pin); **zip-bomb** (guard decompressed size by streaming chunks, don't trust the declared size); **XXE** (disable external entities); **path traversal** (`basename`, reject `..`/dot-prefix).
- *LLM feature:* PII redaction **fail-closed** before the model; **prompt injection** (treat docs as data, not instructions; backstop = grounding + deterministic validation); **anti-hallucination** (unverified value → demote to null); token/field caps + audit.
- *Output artifact:* **CSV/formula injection** (cell starting with `= + - @ \t \r` → prefix `'`); HTML/XSS escape; markup injection escaped.
- *Endpoint:* auth default **DENY**; no wildcard CORS; SQL parameterized; secrets via env/settings; prod config fail-safe.
- *No-leak:* never surface unverified / redacted / internal data to output, logs, or evidence.

**Reviewer prompt (short):**

```text
TASK: Senior review + patch + scope + tech-freshness + boundary shape
ROLE: Senior architect   MODEL: strongest available
FILES: <changed files>   SPEC: <spec-dir>/<slug>.html   WORKDIR: <repo>
1. Read SPEC first → list every deliverable / exit criterion.
2. Read every changed file.
3. Each deliverable: code exists + wired + tested + usable E2E?
4. Catch bugs / edge cases / cross-platform / missing error handling. Tag P0–P3.
5. Scope gap → implement (small) or report clearly.
6. Freshness per main dep: latest version? deprecated API? verify it resolves.
7. Boundary: each contract (API↔UI, tool↔client, YAML↔executor, producer↔consumer,
   DB↔query) read BOTH sides, field-by-field, trace one value E2E. Mismatch → patch wrong side.
8. Rerun tests after fixes. Code changed → re-review (loop to 0 P0–P1).
9. Report: scope ✅/❌ · tech-fresh table · boundary table · findings+severity · fixes · test results.
DO NOT: add features/refactors beyond scope; change public API signatures.
```

---

## G9. Security before commit/push (secret · PII · sensitive data)

> One leak is forever (history, mirrors, scrapers, training sets). A scan costs seconds; a leaked key costs far more.

- **Scope — ALWAYS scan:** `git commit` (incl. `--amend`/empty/`--no-verify`), `git push` (incl. force / side branches), opening an MR/PR, releases/gists, publishing packages/images, pasting code to an external surface, sending code/files to an AI API that may train. **Skip:** local-only ops not yet pushed, read-only ops, sharing within a private repo to those who already have access.
- **Two independent defenses:** (1) a local pre-commit hook as the single gate; (2) **agent-side scan (mandatory, not replaceable)** — before every commit/push, scan the diff yourself; never rely on the hook (it can be bypassed via `--no-verify` or web UI).
- **Agent-side procedure** — *commit:* scan the staged diff (added lines) **+ the full content of new files** (a new file can contain a whole secret block). *push:* re-scan the range being pushed (`git log @{u}..HEAD -p`) — a secret in an old commit scrubbed in a later one **still lives in history** → rewrite history first; check the remote (public/mirror? shared branch needs an MR not a direct push).
- **Dual detection:** (1) pattern-based (appendix); (2) semantic (a `password/secret/token/api_key` assigned a literal; a line with real email+phone+name; a connection string with creds; a "remove before commit" comment).
- **Severity + action:** **[BLOCK]** provider key / private key / live DB URL with creds / real PII outside a whitelist → do NOT commit/push; remove from the diff + **rotate** if it ever existed in the working tree. **[WARN]** ambiguous (high-entropy generic assignment, gov-id-like digits, internal-looking hostname) → report, ask before proceeding. **[INFO]** whitelisted (example/template/test fixture, placeholder, dev cred, dev hostname) → report, don't block.
- **No `--no-verify`** to dodge the scan. No "commit fast, fix later". No push-then-scan.
- **Override (strict)** — skip only on an explicit same-turn literal confirmation ("I scanned it myself, skip the pre-commit rule this once"), never inferred from "commit quickly". Record the reason in the commit message + an audit log. **Pushing to a public/mirror remote never has an override.**
- **Recovery if leaked** (treat as leaked immediately): rotate/revoke at the provider → rewrite history (`git filter-repo`) → force-push with `--force-with-lease` → notify collaborators → audit provider logs → postmortem + close the gap.

**Conformance gate (before every commit/push):** (1) scanned the staged diff **+ full content of new files**? (2) if pushing, re-scanned `@{u}..HEAD`? (3) used both pattern + semantic detection? (4) any BLOCK → stopped + removed/rotated? (5) no `--no-verify`?

**Pattern appendix (compact — candidates; final severity decided by the whitelist):**

| Class | Pattern (shape, not a real secret) | Severity |
|-------|------------------------------------|----------|
| Anthropic / OpenAI | `sk-ant-[A-Za-z0-9_-]{30,}` · `sk-proj-…` · `sk-[A-Za-z0-9]{40,}` | BLOCK |
| Google / Firebase | `AIza[0-9A-Za-z_-]{35}` | BLOCK |
| GitHub / GitLab | `gh[oprs]_[A-Za-z0-9]{36}` · `github_pat_…` · `glpat-[A-Za-z0-9_-]{20,}` | BLOCK |
| AWS key-id | `(AKIA\|ASIA)[0-9A-Z]{16}` | BLOCK |
| Slack / Stripe / SendGrid / Twilio | `xox[baprs]-…` · `(sk\|rk)_(live\|test)_…` · `SG\.…\.…` · `AC[a-z0-9]{32}` | BLOCK |
| Private key (PEM) | `-----BEGIN ([A-Z ]*)PRIVATE KEY-----` | BLOCK |
| DB URL with creds | `(postgres\|mysql\|mongodb\|redis)://[^:@/]+:[^@/]+@` | BLOCK |
| JWT | `eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+` | BLOCK |
| Generic assignment | `(?i)(api[_-]?key\|secret\|token\|password\|credential\|client[_-]?secret)\s*[:=]\s*["']?[A-Za-z0-9_/+=.-]{20,}` | WARN |
| PII | personal-provider email · local phone patterns → BLOCK · gov-id digits → WARN · card number → BLOCK if Luhn-valid | mixed |

- **Whitelist/skip (INFO or ignore):** `*.example.*`/`*.sample.*`/`*.template.*`, test/fixture dirs, placeholders (`your-*`, `change-me`, `<...>`, repeated chars ≥8), dev hosts (`localhost`, `127.0.0.1`, `*.test`, `*.svc.cluster.local`), generated/binary/lock files. Project-specific identifiers to block go in **P7**; add a new provider pattern to the scanner the first time you meet it.
- **.gitignore expectations** — always exclude: `.env*` (except `*.example`), `*.pem/*.key/*.p12`, service-account/credential JSON, IaC state (`*.tfstate`, `*.local.yaml`), runtime state + local DB dumps, caches/build output, lock files carrying registry auth, customer data dumps.

---

## G10. Tech-debt & work tracking — issue-first (forge is the source of truth)

> **Every project has a Git forge (GitHub / GitLab / …), so the forge's Issues + Board are the single source of truth for OPEN work — bugs AND features AND tech-debt AND chores.** A markdown ledger file is NOT the live tracker; it is append-only HISTORY (resolved rows + evidence) and a scratchpad for logging offline, flushed into issues regularly. If a repo genuinely has no forge yet, the ledger file is the fallback single source until one exists — create the forge rather than living in the file.

- **Everything is an issue, not just bugs.** Classify with labels: `kind::bug|feature|tech-debt|chore|spike`, priority `P1|P2|P3`, status `status::todo|doing|review|blocked`, and an `area::*` for the subsystem. Reuse the project's label vocabulary; don't invent free-form labels.
- **Log debt the moment you find it** (coding / review / debugging / reading a handoff) as a `kind::tech-debt` issue — not "later", not buried in `# TODO`s, commit messages, chat, or memory.
- **Board columns follow `status::`** (todo → doing → review → blocked). Every issue carries an **assignee** + **milestone**; a critical-path item gets a **due date**. A `blocked` issue must record WHY as an issue link (`Blocked by #n`) or a named external wait — never only in your head.
- **Claim before you start — no duplicate work.** Before the first edit on an issue: check it on the forge. Assigned to someone else and `status::doing` → do NOT start; ask that person or the owner. Free → claim it with the project's ONE claim command (never piecemeal by hand): it assigns the issue to you, sets `status::doing`, sets the **milestone to the spec the work belongs to** (`backlog` only for unscheduled work), **checks the labels** (exactly one `kind::`, one priority, one `area::`, all from the project vocabulary — wrong labels stop the claim with the fix command, never a guess), cuts the branch and notes it in the issue — the claim is visible to the team before any code exists. Stopping without finishing → unassign, back to `status::todo`, with a one-line state note. Work with no issue yet → create it already assigned. **Enforced:** the commit hook checks the commit's issue (from the branch `feat/<n>-…` or the first `#n`) for **assignee + labels + milestone** — it blocks when the issue is unassigned or someone else's, its labels break the one-`kind::`/priority/`area::` vocabulary rule, it has no milestone or one that is neither `backlog` nor an existing spec, or the commit edits a spec whose slug is not the issue's milestone — and prints the one fix command; a closed issue passes; forge unreachable → warn, never block.
- **Branch + MR carry the issue number.** Branch `feat/<n>-<slug>` / `fix/<n>-<slug>`; the MR/PR writes `Closes #<n>` **in its description BEFORE merge** so the issue auto-closes on merge. `Closes` added after the MR is already merged does NOT fire — then the issue must be closed by hand. An MR that does not actually resolve an issue gets no `Closes`.
- **Don't fix out-of-scope debt mid-task** — unless it's **P0** (active security hole / data-loss / crash) or it IS the task. Otherwise open/annotate the issue and batch it.
- **Fix in planned batches** — group related issues into one change, prefer fixing at the generic tier so one batch closes a class of debt; move the issues to Done (closed by the MR).
- **P0 (a real incident) is NOT tech-debt** — open a `kind::bug` `P1` issue and fix now; never park it as debt.
- **Pre-existing red** — prove it on a clean baseline (stash/worktree at `<integration-branch>`), open a one-line issue ("red before my change"), verdict "branch adds no net-new failure"; don't fix out of scope. A red your branch caused is a regression — fix now, no issue-park.
- **History file row format** (for the append-only ledger, resolved/offline rows only): `| ID | Date | Sev | Area | Source | Description | Proposed fix | Status |` — `ID` monotonic, never reused; `Status` Done(<evidence>) once an issue closes it.
- **Anti-pattern (BLOCK):** managing open work in a markdown tracker/ledger when the repo has a forge; finding debt and silently moving on; fixing off-scope "while I'm here" (except P0); working an issue someone else has claimed, or starting work without claiming it; free-form labels; `Closes #n` added after merge (silently no-ops); closing an issue without evidence.

**Conformance gate:** (1) every open work item (debt included) is a forge issue with kind/priority/area labels + milestone, NOT a live markdown row? (2) each live-patch / workaround / temporary secret has an issue with how to settle it? (3) the issue was claimed (assignee + `status::doing` + milestone = its spec + valid labels) before the first edit? (4) the MR that resolves an issue carries `Closes #n` in its description before merge? (5) the ledger file holds only resolved history + offline scratch, kept in sync with the issues? When unsure "is this debt?", open it `kind::tech-debt P3 status::todo` — cheaper than forgetting.

---

## G11. Roles & delegation

- **Roles (define for every change):** **B (Builder)** = human, owns WHAT/WHY (vision, constraints, architecture) · **M (Maker)** = AI, executes HOW (analysis, code, tests, docs) · **A (Approver)** = human, gates quality via a Responsible-AI checklist · **D (Driver)** = ops engineer, ships/monitors/rolls back. Fuzzy roles → ask B first, don't guess.
- **Delegation levels (enforced):** low levels (routine, reversible) → standard PR review, approver async OK. **High levels** (irreversible, broad blast radius, sensitive domains) → **human approval mandatory before merge** + a completed Responsible-AI checklist; an unknown type defaults to "needs approval" (fail-safe). Skipping the approver at a high level is a compliance violation (BLOCK).
- **Waiver** — B may explicitly waive the checklist, but the waiver must be recorded in an **ADR** (workflow, reason, residual risk). No ADR = no waiver.
- **Deploy gate (D owns)** — a pre-deploy quality assessment passes a floor + the checklist (high levels); post-deploy soak-monitoring.
- **Commit/branch** — commit author = the developer's own git identity (never a shared hardcoded identity). Integration branch = `<integration-branch>`; feature branches cut from it, MR into it, review then merge.
- **Anti-pattern (BLOCK):** skip the approver at a high level; AI deciding architecture without B input; deploy without the quality gate; starting with roles undefined.

**Conformance gate:** (1) B/M/A/D identified for this change? (2) delegation level determined, and high levels have approver sign-off + checklist (or an ADR-recorded waiver)? (3) deploy went through the quality gate + post-deploy monitoring? (4) commit author = the real developer identity?

---

## G12. Verify state before claiming + read images via sub-agent

- **Core rule:** never state a factual state (what a file/code contains; whether a service/process is running; a config/prop value; a port; "works/doesn't"; "passes/renders/ran") **without checking it with a tool**. Not yet run/read/looked-up → say "not checked", don't present it as fact.
- **Pre-flight (mandatory):** before writing a state claim, if there's no fresh tool output for *that exact thing*, run/read it first, then write the sentence. No "probably" exceptions.
- **Forbidden (all are disguised hallucination):** (1) extrapolating from a neighboring check — grep/read of A is not evidence about B; check X directly to speak about X. (2) trusting memory/summary/old docs for **volatile** state (process/config/file contents change) — the source of truth is the system, not a doc. (3) saying "can't / doesn't work / can't test it" **without trying** — try first; if it truly fails, paste the error.
- **Language:** "Checked (ran/read …)" → assertable; "Not checked / assumed" → say it's an assumption. Don't blend the two into one confident sentence. If you later verify a prior claim was wrong, correct the record explicitly rather than letting it stand.
- **3-question checklist before asserting a state:** (1) did I run/read exactly this? (2) is the evidence about the thing I'm claiming (not a neighbor)? (3) is it volatile — if so, recheck in place. One verify command (seconds) ≪ one wrong confident claim.
- **Reading/viewing images → always via a SUB-AGENT:** large images (full-page screenshots, photos, rendered PDFs) read directly can exceed size limits and corrupt the main session. Spawn a sub-agent to read the image and return a **text** description/analysis; the main session only consumes text. When capturing to self-verify, prefer a viewport capture at CSS scale, window < ~2000px per side.

---

## G13. Infrastructure — ONE entry point: the shared AWS EKS cluster

> **Owner decision (2026-10-30): "sẽ không dùng k8s local nữa, và must dùng k8s aws này, không cả build lẻ tẻ nữa, hạ tầng phải dùng 1 đầu mối duy nhất AWS k8s".** Every project's dev / test / E2E infrastructure runs on the shared AWS EKS cluster — never on the developer machine. The machine is for editing code and launching jobs, not for hosting infrastructure.

- **The one cluster:** EKS `han1a-nonprod-agentos-eks` (ap-southeast-1), kubeconfig `~/.kube/agentos-eks-dev.yaml`, context **`eks-agentos-dev`** (exec credential via the AWS profile; never a static token). Each project gets its **own namespaces** (`<project>` / `<project>-infra`) and its own NodePool/taints only if the platform owner adds them. Images live in ECR under `frt/<project>/<image>` (repositories are created by DevOps — the dev role cannot create them; ask with a requirements-only request).
- **Banned on the developer machine:** a local Kubernetes of any kind (kind, minikube, k3d, Docker Desktop / Rancher / OrbStack k8s); standing up infra with `docker run` / `docker compose up` (databases, queues, object stores, IdPs, model servers); building or pushing images outside the cluster's build path; tests that need infra pointed at anything but the cluster.
- **Required:** deploy, build, unit tests that need infra (DB etc.), and E2E all run **on the cluster** (Jobs / in-cluster builder), launched from the machine by the project's scripts. Every kubectl/helm call names `--context eks-agentos-dev` explicitly. Identity comes from the company IdP realm the environment maps to (do not stand up a private IdP per environment).
- **Public exposure** only through the company Cloudflare + a DevOps-mapped domain; never an internet-facing load balancer opened by the project.
- **Transition (expires by itself):** a project may keep building images and running infra-backed unit tests on the machine **only until** its in-cluster build + test path exists (AgentOS: spec `dev-env-eks`, task "build + pytest on EKS"). The day that lands, the local path is removed from the scripts and the guard hook blocks it. Local clusters may only be **stopped / deleted** (teardown), never created or targeted.
- **Enforced, not advisory:** a global Claude Code `PreToolUse` hook (`~/.claude/hooks/infra-guard.sh`) blocks the banned commands and prints the cluster equivalent; each repo's pre-commit carries the same intent for humans.
- **Anti-pattern (BLOCK):** `kind create cluster` / any local k8s for "just a quick test"; `docker compose up` for a dependency; a second cluster or a private Keycloak per environment; images built on a laptop and pushed by hand; E2E that targets a local cluster.

**Conformance gate:** (1) every command that touches infra names `--context eks-agentos-dev`? (2) nothing infra-shaped runs in local Docker? (3) build + tests + E2E run in the cluster (or the documented transition still applies, with its end condition)? (4) public endpoints only via Cloudflare?

---

## G14. ROOT (owner's constitution, not relaxable)

- ROOT = the dc kit constitution: `docs/constitution.md` in repo `frt-public-projects/toys/kiro-crew`, branch `ci`, verbatim. It is the single source; this section holds no other ROOT text.
- Read it before any change: `git -C <kit clone> fetch origin ci && git -C <kit clone> show origin/ci:docs/constitution.md`.
- Owner says "ROOT" ⇒ apply that text literally.
- A repo that carries ROOT copies it verbatim and updates the copy in the same change as the kit.

---

# PROJECT SECTIONS — AgentOS v3 (luật riêng của repo, tiếng Việt)

> P1–P9 là cách repo này áp G0–G14: tọa độ thật (đã grep trên code), lệnh, ngưỡng, quyết định của B. Luật chung đã có ở G-section thì KHÔNG nhắc lại ở đây.

## P1. Kiến trúc nền tảng & canonical path

### P1.1 AgentOS LÀ Harness (G0 áp vào repo)

- **Định nghĩa.** Trong stack AI chủ quyền 4 lớp (Hạ tầng · Mô hình · **Harness** · Tri thức), **L3 = Harness = chính nền tảng AgentOS** — AI Agent OS, không phải "một app gọi LLM".
- **CASAN alignment (luật dự án).** Mỗi việc **nâng (hoặc không hạ)** điểm CASAN của component nó chạm + để lại Outcome đo được (accuracy/cost/latency/MTTR). SoT bảng component ↔ điểm: `docs/architecture/agentops-casan-readiness-scorecard.html`.
- Conformance gate G0 thêm 1 câu: đã soi các P-section liên quan (P1 kiến trúc, P3 hạ tầng, P5 LLM, P8 BMAD) chưa?

**7 component harness → code home (đã grep 2026-10-30):**

| # | Component (G0) | Code home |
|---|---|---|
| 1 | Context | `services/runtime/workflow.py` + DSL template vars |
| 2 | Tool | `services/runtime/tools/` (`registry.py`, `tool_catalog_store.py`, `builtin_tools.py`) + `services/runtime/skill_types/` |
| 3 | Validation | `services/runtime/ai/eval/` (gồm `grounding.py`) + `services/runtime/ai/kb_answer_verify.py` |
| 4 | Security | `services/runtime/ai/redactor.py` + `services/runtime/session_vault.py` |
| 5 | Governance | `services/runtime/workers/governance_worker.py` (`GovernanceWorker`) + `services/runtime/policy_dsl.py` + `services/runtime/workers/delegation_hint.py` |
| 6 | Observability (tên cũ "AgentOps") | OTel + bảng `ai_invocations` (`services/runtime/migrations_ai.py`, `services/runtime/ai/audit.py`) |
| 7 | Orchestration | `services/runtime/dag_scheduler.py` + `services/runtime/workers/router.py` + Temporal |

### P1.2 Invariant — PLATFORM tổng quát, KHÔNG phải tool cho 1 use case

1. User mang **use case của chính họ** (quy trình làm hằng ngày).
2. Hệ thống **tự dựng team**: chọn **loại kỹ năng** (registry **17 loại** trong `services/runtime/skill_types/`, 13 loại map về **4 family**), khởi tạo mỗi kỹ năng = 1 persona kế thừa 1 loại kỹ năng, làm **đúng 1 việc**, rồi **wire** thành workflow DAG.
3. User **review + sửa từng kỹ năng** qua **form Đặc tả** — đề xuất tự động là điểm khởi đầu, không phải đáp án cuối.
4. **Dry-run** verify (golden-gate / R-10 bắt output sai, fail-loud) → **activate** + run.

> Use case cụ thể (đối soát, bank recon, cash/e-wallet…) là **TEST CASE** cho hệ tổng quát. Use case không chạy được qua flow tổng quát = **generic gap** → sửa ở generic tier với use case làm test (G0 inv. 3).

**BLOCK — no per-case hardcode:**
- ❌ Composer/builder per-case (`build_<usecase>_spec`, `<usecase>_chain.py`); extractor/recognizer per-case ("if intent == <usecase> …").
- ❌ Bridge/override đi vòng pipeline tổng quát để ép output.
- ❌ **Mega-skill** làm nhiều việc (vi phạm 1 loại kỹ năng = 1 việc).
- ❌ FE preset hardcode shape chuỗi bước của 1 use case.
- ❌ Hardcode đáp án để xanh golden/test — xanh là cần, không đủ.
- ❌ Tên file/function **production** theo use case (`reconciliation_*`, `tax_*`) cho logic composition; tên use case chỉ cho test/fixture.

**Gate (NO bất kỳ → STOP, sửa ở generic tier):** (1) đi qua pipeline tổng quát (analyze → composer hợp nhất → ops từng kỹ năng → wire DAG → form Đặc tả → dry-run → activate)? (2) output là team kỹ năng 1-việc khớp shape `services/runtime/ai/builtin_usecase{1..7}_team.py`? (3) tên theo use case chỉ ở test/fixture? (4) correctness đạt bằng sửa team đề xuất, không bằng code hardcode? (5) đã so cấu trúc với bảng P1.5?

> **MỘT đường op → kỹ năng:** mọi op → kỹ năng đi qua wrapper DUY NHẤT `services/runtime/ai/_skill_factory.py::op_to_skill` cho **cả hai** lane. Classic: `team_compose.compose_team_from_analysis` (build + consume `work_chain.CanonicalOpChain`); `team_composer.propose_team` chỉ là thin shim. Intake: `intake_builder.build_from_mapped` → cùng `op_to_skill`. **KHÔNG mở rộng** đường LLM free-decompose `spec_generator.generate_skill_specs` (chỉ còn sót ở cached-spec heal `services/api/routes_teams_propose.py`); chạm phải → route lại qua `op_to_skill`.

### P1.3 Wizard "Dạy việc" — INV-1: các bước là MỘT workflow, state có MỘT SoT durable

- Wizard là MỘT workflow: output bước N = input bước N+1. **Không fork theo entry-mode** — thanh bước là MỘT `<nav>` chung; chat là trợ lý thường trực ở mọi bước. *(`entry_mode` 'intake'/'analysis' trong `work_chain`/`OpProvenance` là provenance của op — khác, GIỮ.)*
- **MỘT state container durable là SoT + writer duy nhất** (một pure reducer chứa mọi merge rule), persist server-side, re-hydrate khi resume. Hiện thực: `services/ui-v2/src/components/teach/teachReducer.ts` (+ `teachReducerHydrate.ts`); `wizardResume.ts` chỉ còn phần không-phải-state (`STEP_PHASE`, `sampleSlotSelection`); `TeachActivatePanel.tsx` đã bỏ `useState` song song (TD-0583 Done).
- Sửa bước sớm → invalidate downstream (stale flag; trial high-water reset).

### P1.4 Op-chain edit surface — INV-2: nếu có, PHẢI là MỘT shared surface

- **Hiện `services/ui-v2` cố tình KHÔNG có op-chain edit surface** (ADR `docs/adr/adr-v2-experience-layer-no-opchain-surface.html`); bản v2 (`OpChainEditorCore`, `agentOpAdapter`…) đã xoá cùng `services/ui` (TD-0407). Op-chain do backend sinh, user sửa qua form nghiệp vụ. Dưới đây là **điều kiện bắt buộc nếu surface quay lại**:
  - Sửa "Các bước xử lý" chỉ qua **MỘT presentational core data-agnostic** + Container mỏng (một cho intake team-wide, một cho từng kỹ năng). Mapping op ↔ picker sống ở **MỘT shared adapter**.
  - Hai shape, cùng một core: trước build = transforms team-wide; sau build = `operations[]` của ĐÚNG kỹ năng đó (không splice cả chain).
  - Friendly-first: field kỹ thuật (inputs/outputs/schema/acceptance/raw) ở **advanced**.
  - **Editability gate = deepEqual round-trip, KHÔNG field-whitelist:** picker chỉ hiện khi `raise → no-op edit → lower` tái tạo op byte-for-byte (toàn `params`, theo thứ tự); lệch (kể cả default BE như `join_how=inner`) ⇒ read-only. *(Whitelist từng gây silent corruption.)*

**BLOCK (wizard + op-chain):** editor op-chain per-step/per-screen; "editor" chỉ-đọc nơi user cần đổi param; state field song song (sidecar `useState`) cho thứ reducer đã sở hữu; tách một bước khỏi workflow; form kỹ-thuật-trước cho end-user; reverse-map bằng whitelist; endpoint op-chain mới khi `/intake/*`, update skill-spec, `/trial` đã đủ.

**Gate:** (1) một shared core + một Container? (2) một state container durable duy nhất? (3) chain từng bước còn giữ (output→input, stale/reset, resume)? (4) friendly-first nhất quán? (5) reuse endpoint + adapter có sẵn?

### P1.5 Canonical paths (phải KHỚP code — grep trước khi sửa)

| Vai trò | Path · Symbol | Ghi chú |
|---|---|---|
| Registry loại kỹ năng (17) → family (4) | `services/runtime/skill_types/__init__.py` (`register_skill_type`, `DelegationLevel`, `get_delegation_level`) + `services/runtime/workers/__init__.py` (`SkillFamily`, `_SKILL_TYPE_TO_FAMILY`) | Đếm 17 assert ở `services/tests/test_skill_types_registry.py`; 13 loại có family (`extractor`, `db_insert`, `dataset_*` chưa) |
| Team shape mẫu | `services/runtime/ai/builtin_usecase{1..7}_team.py` | Cấu trúc auto-build phải sinh ra; input bảng nối bằng `source: "skill"` |
| Composer hợp nhất | `services/runtime/ai/_skill_factory.py::op_to_skill` | Wrapper duy nhất cho 2 lane |
| Classic lane | `ai/team_compose.py::compose_team_from_analysis`; `ai/team_composer.py::propose_team` (shim); `ai/work_chain.py::CanonicalOpChain` | — |
| Intake lane | `ai/intake_builder.py::build_from_mapped` | → `op_to_skill` |
| Param synthesis / DAG wiring | `ai/_synth_params.py::synthesize_op_params`; `ai/spec_workflow.py::build_workflow_definition` | `ai/operation_synthesizer.py` vẫn giữ `synthesize_operations` |
| LLM free-decompose (KHÔNG mở rộng) | `ai/spec_generator.py::generate_skill_specs`; `services/api/routes_teams_propose.py` | Route lại qua `op_to_skill` khi chạm |
| Verify tổng quát (silent-wrong guard) | `ai/_intake_from_example_verify.py`, `ai/_intake_full_validate.py` | Generic, không per-case |
| Gọi LLM | `services/runtime/ai/llm_service.py::LLMService` / `ai/gateway.py` | Đường DUY NHẤT (P5) |
| HTTP ra ngoài · secret | `services/runtime/tools/http_gateway.py` · `services/runtime/session_vault.py` | — |
| Đọc CSV/Excel upload | `services/runtime/csv_io.py::read_csv_robust` | P2.3 |
| Wizard / Dạy việc (FE) | `services/ui-v2/src/components/teach/` (`teachReducer.ts`) + `components/wizard/` (`WizardFlow.tsx`, `WizardShell.tsx`, `wizardTypes.ts`, `wizardResume.ts`, `steps/Step2ReadData…Step5Activated.tsx`); host `pages/TeamCreate.tsx` | INV-1 (P1.3) |
| FE data / router / token | P4 | — |

### P1.6 Convention docs (lệch ⇒ ADR trước khi code — G4.1.7)

`docs/conventions/` — `frontend-architecture.md`, `backend-architecture.md`, `api-contract.md`, `ux-design-system.md`, `ui-design-language.md`, `design-system.md`, `tool-mcp-protocol.md`, `digital-workforce-glossary.md` (thuật ngữ v3). ADR mới theo `docs/roadmap/decisions/0001-adr-template.md` (lưu `docs/roadmap/decisions/` hoặc `docs/adr/`).

---

## P2. Stack, build/test/deploy commands

### P2.1 Stack

Python 3.12 (FastAPI `services/api`, Temporal worker `services/runtime`, driver `psycopg` sync, **không ORM**) · Portal `services/ui-v2` (Vite + React + TS, Tailwind v4 `@theme`, react-router-dom, TanStack Query) · BFF `services/bff` (Fastify, ADR-0068) · Edge Gateway `services/edge-gateway` (Rust/axum, ADR-0066) · Cowork `apps/cowork` (Tauri 2) + `apps/cowork-extension` (MV3) · `contracts/` (OpenAPI + JSON Schema → client TS/Py/Rust trong `contracts/generated/`).

### P2.2 Lệnh build/test (đã kiểm trên `ci`)

```bash
# Backend — harness PG-only (AGENTOPS_TEST_PG_URL bắt buộc, thiếu ⇒ conftest raise): chạy như Job trên EKS,
# image build trong cluster + PG sidecar riêng mỗi lần chạy (spec dev-env-eks T-10); kết quả tmp/test-eks/<run>/
bash scripts/test-eks.sh [pytest args…]       # mặc định: services -n 8 -ra; make test-eks ARGS='…'
bash scripts/test-eks.sh services/tests/test_fresh_db_migrate_pg.py -o addopts=''   # kiểm migrate trên DB mới
cd services/ui-v2 && npm run check:fe && npm run test    # lint + check:tokens + tsc + tsc e2e · vitest
cd services/bff && npm run check                          # tsc + eslint + vitest
cd services/edge-gateway && cargo test
make contracts-gen    # sinh lại client;  make contracts-check (pre-commit bước G)
bash scripts/dc/check.sh [--accept]   # lệnh kiểm của kit dc trên diff của nhánh (scripts/dc/README.md)
bash scripts/dc/run-eks.sh <issue>     # chạy dc cho một issue thành một Job trên dev EKS (--doctor, --probe); spec dc-on-eks
```

- PG cho pytest: **Job trên EKS** (`scripts/lib/test-eks.sh`, ns `agentos-test`; launch/stream/thu kết quả qua `scripts/lib/eks-job.sh` — dùng chung với E2E in-cluster): PG sidecar cùng image pgvector của env, mật khẩu ngẫu nhiên mỗi lần chạy trong Secret (chỉ vào pod qua `PGPASSWORD` secretKeyRef). Image repo `DEV_EKS_TEST_IMAGE_REPO` (mặc định `frt/agentos/agentos-test` — chờ DevOps; tạm `frt/agentos/agentos-worker`, tag `test-…`). Có red sẵn trên HEAD → so **danh sách** test đỏ với baseline sạch, không so số. `make test` / `test-services` / `test-pg` cũng chạy qua Job này. Container `agentos-test-pg` (:5434) và PG kind **đã gỡ** (2026-10-30, GitLab #1579) — không có đường PG local.
- Lint Python: **ruff** (`py312`, line-length 100, `pyproject.toml`).

### P2.3 Code-health guardrails (G5 áp vào repo)

- **Cổng duy nhất `.githooks/pre-commit`** (`core.hooksPath=.githooks`; cài: `bash scripts/install-pre-commit.sh`, idempotent; `scripts/hooks/pre-commit` chỉ là shim). Quét staged diff, fail-fast: **A** `scripts/secret-scan.sh --staged` (luôn) · **B** eslint `--quiet` trên file staged (`services/ui-v2`, `services/bff`, `apps/cowork-extension`) · **B2** `scripts/lint-copy-jargon.mjs` (copy ui-v2) · **B3** `scripts/check-fe-tokens.mjs --staged` (ratchet `scripts/.fe-tokens-baseline.tsv`) · **C** `scripts/lint-guardrails.sh --staged` (py/ts/rs, gồm **T-20 legacy-name gate** — không định danh v2 trong `services/` + `apps/`) · **D** `cargo fmt --check` + clippy cho crate Rust staged · **E** `docs/prototypes/*` → `scripts/check-proto-drift.mjs` · **F** `scripts/error_contract_inventory.py` baseline · **G** `contracts/` → `make contracts-check` · **H** `scripts/check-status-sync.sh` (trang sinh ra đi cùng nguồn: `tracker.md` ⇄ `tracker.html`, `gen-architecture-status.py` ⇄ `architecture-status.html`). Hook **`.githooks/commit-msg`** → `scripts/check-commit-ref.sh` đòi tham chiếu issue (xem P8.2).
- `scripts/lint-guardrails.sh`: `--staged` (hook, diff-scoped, bash 3.2-safe) · không-arg (whole-repo, CI). Escape 1 dòng: `# guardrail-ignore` kèm lý do.
- **Budget kích thước** (`size_budget_for`): `routes_*.py` **400** · `*.tsx` **300** · test **800** · còn lại **500** LOC. Ratchet legacy: `scripts/.code-health-size-baseline.tsv` (`path ⇥ budget ⇥ ceiling`) — giữ hoặc giảm, cấm phình.
- **Env chỉ đọc trong allowlist** (`lint-guardrails.sh::is_config_file`): `*config.py · *config_flags.py · *config_flags_extra.py · *config_tunables.py · *config_infra.py · *config_llm.py · *config_integrations.py · *config_fallback.py · *config_run_limits.py · *conftest*`; file test bỏ qua. ⚠️ `config_validation.py`, `config_flag_overrides.py`, `knowledge/connectors/config_schema.py` KHÔNG trong allowlist → `os.getenv` ở đó bị BLOCK. Module config mới → đăng ký vào `is_config_file`.
- **Một reader file upload:** CSV/Excel PHẢI qua `services/runtime/csv_io.py`; raw `pd.read_csv(`/`pd.read_excel(` ngoài đó = BLOCK (D-1: hai reader lệch cột). Boot DB connect module-level qua `store_boot.store_with_retry` (D-2, WARN).
- **BLOCK cụ thể của guardrail:** `file.filename` không qua `Path(...).name`; `allow_methods=["*"]`/`allow_headers=["*"]` (mẫu đúng: `services/api/app.py` `_cors_origins`); `sqlite3`/`sqlite://` ngoài config module.
- **Metrics:** mọi service có `/metrics` (`services/infra/metrics.py`, `services/runtime/**/metrics.py`, `services/runtime/ai/metrics.py`; test `services/tests/test_worker_metrics_endpoint.py`).

### P2.4 Deploy loop

- Lệnh — **MỘT đích duy nhất: dev EKS** (đường kind đã gỡ 2026-10-30, GitLab #1579; `--target eks` vẫn nhận, `--target kind` bị từ chối):
  ```bash
  bash infra/helm/bootstrap/install-all.sh     # infra + app, idempotent
  ./scripts/deploy-fast.sh api worker ui-v2 bff # build trong cluster (BuildKit rootless, ns agentos-build) → ECR frt/agentos/<svc>:dev-<sha12> → kubectl set image
  ./scripts/deploy-fast.sh --helm api           # khi values/template/secret đổi (values.yaml + values-local.yaml + values-dev-eks.yaml + host values)
  ./scripts/deploy-fast.sh e2e                  # image runner E2E in-cluster (không rollout)
  ```
- Targets: `api | ui-v2 | worker | bff | edge-gateway | all` (+ `e2e`); `worker` roll cả `deployment/agentos-worker` lẫn `deployment/agentos-worker-browser`. `FAST_NO_BUILD=1` = trỏ pod về tag đã push của commit này + restart. Vùng MCP ngoài (`mcp-external-gateway`) chưa có trên EKS (TD-2310). App desktop RAI Cowork không có target ở đây: bản kênh `ci` phát hành qua job Jenkins `cowork-release-ci` (P8.1), phân phối qua App Center (feed S3 là target tùy chọn).
- **`--helm` cần file real-values:** chart có placeholder `REPLACE-ME…` trong `values.yaml` (api, worker, edge-gateway) mà thiếu `tmp/dev-eks/secrets/agentos-<svc>.secret.yaml` (gitignored, do `install-all.sh` sinh từ Secret bootstrap của env) ⇒ script TỪ CHỐI (TD-1630). Worktree: chạy `install-all.sh` một lần từ checkout đó, hoặc bỏ `--helm`.
- **`helm upgrade --wait` là footgun:** chỉ dùng `--helm` khi values/template/env/ingress/secret đổi; đổi code thì rollout là đủ.
- **`.dockerignore` ở root bắt buộc** (thiếu ⇒ `services/ui-v2/node_modules` + cache lọt image api/worker): loại `services/ui-v2/{node_modules,dist,test-results,playwright-report,.vite,coverage}`, `**/__pycache__`, `**/.venv`, `.pytest_cache`/`.ruff_cache`/`.hypothesis`, `services/tests`, `**/*.sqlite|*.db`, `.git`/`.kiro`/`.claude`, `docs`/`*.md`, `sample_data`.
- **Build trong cluster (G13, spec dev-env-eks T-10):** mọi image build bởi BuildKit rootless trong ns `agentos-build` (`scripts/lib/eks-builder.sh`: `eks_builder_ensure` · `eks_docker_config` · `eks_build_push`; cache PVC gp2 80Gi; request 1 CPU / 6Gi, không giới hạn CPU — đo 2026-10-30: rảnh ~0 CPU, build tới ~3,7 CPU, #1582); máy chỉ cần docker CLI + plugin buildx làm client, KHÔNG daemon. Auth ECR = `DOCKER_CONFIG` tạm (0700/0600) chỉ chứa token ECR, xoá khi thoát. Base image: `BASE_REGISTRY` (mặc định `harbor.frt.vn/frt`; trong cluster `docker.io/library` vì VPC không tới harbor). Builder không tới được ⇒ dừng, không fallback daemon local.

---

## P3. Môi trường & hạ tầng

### P3.1 Môi trường dev/E2E DUY NHẤT: AWS EKS (G13 áp vào repo — R-6)

- **Cluster** `han1a-nonprod-agentos-eks` (ap-southeast-1), kubeconfig `~/.kube/agentos-eks-dev.yaml` (`DEV_EKS_KUBECONFIG`), context **`eks-agentos-dev`**, AWS profile `agentos-dev` (`DEV_EKS_AWS_PROFILE`). Namespace **`agentos`** (app) / **`agentos-infra`** (PG, Temporal, MinIO, OTel); ingress-nginx ở ns `ingress-nginx`. Image ở ECR `frt/agentos/<svc>` (registry host đọc từ AWS API mỗi lần, không ghi vào repo — `scripts/lib/dev-eks.sh`).
- **Auth = realm CI `ain-dev`** (`DEV_EKS_OIDC_ISSUER`), không Keycloak riêng (spec dev-env-eks R-9); BFF client của env đọc từ `tmp/dev-eks/secrets/oidc-bff-client.json` (0600), thiếu ⇒ fail loud. **LLM:** mọi tier kế thừa `values-local.yaml` → H100 công ty (VPC → H100 mở 2026-10-30).
- **Lối vào:** host `ci-agentos.frt.vn` (`DEV_EKS_HOST`). Từ 2026-11-11 đây là môi trường dev-ci DUY NHẤT: cluster CI trên FCI đã chuyển sang đây và đã đóng, `dev-agentos.frt.vn` thôi dùng (GitLab #1996). Đường đi: Cloudflare → ALB `istio-system/external-alb-ingress` → Istio gateway → ingress-nginx. Object URL dùng `s3.<host>`, nên host đó cũng phải có bản ghi DNS. Không tự mở LB public.
- **Lệnh:** `install-all.sh` · `deploy-fast.sh …` (P2.4) · `bash scripts/e2e-local.sh --quick` (port-forward ingress 127.0.0.1:9443/9080; tài khoản `tmp/dev-eks/secrets/e2e-users.json`; lane `sso` / `teach_byot` chạy trên realm CI (phần cần tài khoản SSO công ty SKIP có lý do, chờ #1596; O-5 chạy trên cổng giả lập riêng `byot-mock-portal` do `install-all.sh` áp (`scripts/e2e/teach_byot_portal.py`, #1601) — riêng `o5g` "đăng nhập xong chạy tiếp" phụ thuộc bug #490), `external` chưa nối tới khi vùng MCP ngoài lên EKS — GitLab #1550; bảng tổng hiện số skip (`20/20+1s`)) · `bash scripts/e2e-local.sh --in-cluster --quick` (Job trong cluster, cùng đường Job với pytest — `scripts/lib/eks-job.sh`). Mọi `kubectl`/`helm` ghi `--context eks-agentos-dev`.
- **kind `agentos` + PG local — ĐÃ GỠ (G13, 2026-10-30, GitLab #1579):** hết chuyển tiếp khi spec `dev-env-eks` T-10 ("build + pytest trên EKS") xong; cluster kind `agentos` (context `kind-agentos`) và container `agentos-test-pg` đã xoá, đường kind đã gỡ khỏi `install-all.sh` / `deploy-fast.sh` / `e2e-local.sh` / `scripts/lib/*` / `Makefile` (`--target kind` bị từ chối). Không tạo, không trỏ việc mới vào. Phần sót đã dọn ở GitLab #1588: allowlist `scripts/lib/sandbox-targets.sh` ⇄ `infra/keycloak/_sandbox_targets.py` và resolver E2E (`scripts/e2e/e2e_target.py`, `services/ui-v2/e2e/helpers/target.ts`) chỉ nhận `eks-agentos-dev`; `infra/kind/` đã xoá (manifest còn dùng ở `infra/eks/`: `mcp-mocks.yaml` do `install-all.sh` áp, `llm-sim.yaml` cho perf); script một lần kind-only đã xoá.
- **v2 là sản phẩm khác:** cluster `ho-agentops` (ns `ho-agentops`/`ho-agentops-infra`, host `agentops.test`, cổng 80/443) đang chạy trên máy dev — **KHÔNG BAO GIỜ** trỏ test, port-forward, kubectl/helm vào nó hay bất kỳ đích tên `*agentops*`. `deploy-fast.sh` / `e2e-local.sh` tự từ chối đích đó.

### P3.2 Dữ liệu & bền vững

- **PostgreSQL DUY NHẤT — runtime VÀ test; KHÔNG SQLite** dưới mọi hình thức. Test harness PG-only fail-closed (`services/tests/conftest.py::_ensure_test_db_url`), mỗi xdist worker một DB clone từ template migrate-once, isolation per-test bằng clone fixture; fixture `pg_store` / `pg_conn` cho SQL cần đúng PG.
- **Không runtime state trong file:** workflow / cấu hình / dữ liệu user → DB; JSON chỉ là seed (import 1 lần). Artifact (Excel/PDF) → **MinIO/S3**, không FS local.
- **Migration:** entrypoint `services/runtime/migrate.py` — `migrations.apply` (`migrations/agentos_core.py` trước) → `migrations_phase4b` → `migrations_phase4c` → `migrations.apply` lần 2 (tenant augmentation); idempotent (`IF NOT EXISTS`), chạy 2 lần không lỗi. `JSONB` cho config linh hoạt (validate theo JSON Schema ở app), `TIMESTAMPTZ` UTC, **soft-delete** bằng cột status.
- **Tenancy:** RLS qua `SET LOCAL ROLE` (cô lập `SET ROLE` trong SAVEPOINT); `tenant_id` fail-closed trên đường worker.
- **Pod:** `readOnlyRootFilesystem: true`, `runAsNonRoot: true`; config qua env (ConfigMap/Secret).

### P3.3 Routing — ingress strip `/api`

- Ingress `agentos-api` rewrite `/api(/|$)(.*)` → `/$2`. Route decorator **KHÔNG** prefix `/api/` (`@app.post("/ai/draft-workflow")` ← FE gọi `/api/ai/draft-workflow`); có prefix ⇒ unreachable. `/healthz` có path riêng (không strip). `proxy-body-size: 80m`, `proxy-read-timeout: 600`. `/api/metrics → /metrics` lộ ra ngoài — overlay prod phải chặn.
- Đọc mã khi test qua ingress: **404** = route lệch · **401/403** = route đúng + RBAC · **5xx** = lỗi backend.

### P3.4 E2E (G1.7 áp vào repo)

1. **Deploy trước** (P2.4) — pod không tự nhận code mới.
2. Verify top-down: pod Running không restart → `/api/healthz` + `/` 200 qua ingress → endpoint mới (404/401/5xx) → bảng DB mới tồn tại → import module trong pod → log sạch (`grep -iE "error|traceback"`).
3. **Auth thật:** prod-like đặt `AGENTOS_DEV_AUTH=0`; đăng nhập qua BFF/Keycloak (EKS: realm CI). Bật dev-auth chỉ để debug và **revert ngay** (`kubectl --context <ctx> set env deployment/agentos-api -n agentos AGENTOS_DEV_AUTH-`); để `AGENTOS_DEV_AUTH=1` qua merge = **P0**.
4. **AI synthetic:** `AGENTOS_AI_SYNTHETIC_ONLY=true` (mặc định) chặn dataset `production`; submit kèm `metadata.dataset_kind="synthetic"`.
5. **Cấm** E2E bằng `uvicorn`/`kubectl port-forward` thẳng vào service/`pytest`-only (bypass ingress + SSE + Temporal + MinIO + auth); `make infra-up` / `api-up` / `ui-up` (docker-compose) là đường cũ — bị G13 cấm.

### P3.5 Cấu hình cluster CI — `env.ci` là SoT

- Config app của cluster CI KHÔNG nằm trong helm values repo này mà ở **DevOps GitOps** `ci-configuration/bo/` — mỗi service một repo, file `env.ci` (→ ConfigMap `.data`).
- Mọi `kubectl patch configmap` / `kubectl set env` trên cluster CI PHẢI kèm commit cùng key vào `env.ci` (live-patch đơn lẻ bị revert khi redeploy). Yêu cầu cho DevOps chỉ nêu input + requirement.
- **Direct-env thắng `envFrom`:** pipeline render `env.ci` ra cả ConfigMap lẫn `env:` literal trên Deployment. Verify 3 tầng: ConfigMap `.data` → `env:` của Deployment → env thật trong pod. Sửa đúng service **tiêu thụ** key (api vs worker).
- **Key hay drift:** `AGENTOS_BROWSER_POOL_WS_ENDPOINT` → `ws://agentos-worker-browser:9333/` (service `{{ .Release.Name }}-browser` chỉ mở 9333; `:80` = timeout → record lỗi). `AGENTOS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL}` → realm cluster đang phục vụ (CI: `ain-dev`); values commit dùng realm `agentos` + host placeholder, không nhúng host nội bộ.
- Chart `agentos-{api,worker}/values.yaml` **không ship default LLM**; overlay/`env.ci` chọn (P5).

### P3.6 Rollback · CI · Prod

```bash
kubectl --context <ctx> rollout undo deployment/agentos-api -n agentos [--to-revision=<N>]
helm --kube-context <ctx> rollback agentos-api <REVISION> -n agentos      # khi đổi config helm
```
- Prod GitOps: `scripts/deploy/{preflight,deploy-prod,rollback-prod,smoke-prod,render-helm}.sh` (cluster thật, ExternalSecrets) — không chạy từ máy dev.

**Gate P3:** Postgres cả runtime lẫn test? state ở DB/MinIO, không mock infra? migration idempotent? đã deploy trước E2E và E2E qua ingress của EKS? route không prefix `/api/`? `AGENTOS_DEV_AUTH` về 0? live-patch CI đã mirror `env.ci`? không lệnh nào trỏ `ho-agentops`?

---

## P4. Frontend — IA, design system, token / router / typed-api

- **`services/ui-v2` là cây FE DUY NHẤT** (cây v2 `services/ui` đã xoá 2026-10-15, TD-0407; còn ở repo `frt-aix-bo`). Canonical đầy đủ: `docs/conventions/frontend-architecture.md`.
- **Invariant:** style qua **semantic token** (`services/ui-v2/src/styles.css` `@theme`, token set R-9); nav intra-app qua **router** (`useNavigate`, mục nav khai ở `src/lib/nav.ts` — `NavItem` + gate `capability`; routes `App.tsx`; shell `components/AppShell.tsx`); data qua **typed client** `src/lib/api.ts` (+ các `*Api.ts`) trên `lib/http.ts` + TanStack Query (`lib/queryClient.ts`), SSE qua `lib/sse.ts`; mọi control có a11y label + focus management.

| Anti-pattern (BLOCK trước commit) | Sev | Sửa |
|---|---|---|
| Raw Tailwind palette (`bg-green-500`, `text-blue-700`, `border-gray-200`, `ring/from/to/via-{color}-{n}`) | P0 | token `@theme` (`bg-status-ok-bg`, `text-ink`, `border-line`) |
| `window.location.href` cho nav intra-app | P0 | `useNavigate()`; redirect SSO ngoài được phép kèm comment |
| Raw `fetch()` trong page/component | P1 | thêm method vào client `lib/*Api.ts` qua `http.ts`, gọi bằng TanStack Query |
| `(api as any).method()` | P1 | khai typed signature trước |
| Thiếu `htmlFor`/`aria-label` | P1 | cặp `<label htmlFor>` ↔ `<input id>`; nút icon có `aria-label` |
| Modal/drawer không focus trap | P1 | Tab/Shift+Tab xoay vòng trong overlay |

- **Gate:** eslint diff-scoped (pre-commit B) + copy jargon (B2) + token ratchet (B3, TD-0410 Done) pass; `npm run check:fe` pass; palette net-zero. Lệch cần ADR — không "tạm thời".
- **Copy (R-1):** chuỗi hiển thị không chứa "agent"/"archetype"/"op-chain"/"trợ lý" — dùng thuật ngữ v3 (Nhân viên số, Kỹ năng, Loại kỹ năng, Các bước xử lý…; bảng `contracts/naming-map.json` `i18n_terms` + `copy_jargon`). **Mọi chữ hiển thị đi qua `t()` / `tNode()` của `src/lib/i18n.ts`** (ADR-0100): `defaultMessage` tiếng Việt là bản gốc, bản EN ở `src/i18n/en/<area>.json`, `src/i18n/vi.json` sinh bằng `npm run i18n:extract`. **Luật `en == vi` balanced áp dụng:** gate `npm run check:i18n` (trong `check:fe` + pre-commit B4) chặn thiếu/thừa khoá, lệch cấu trúc ICU, sai thuật ngữ glossary và chuỗi cứng tiếng Việt tăng (ratchet `scripts/.fe-i18n-baseline.tsv`).
- **IA:** trang/tab/mục nav mới phải ghi vị trí IA trong §Design (nhóm trong `nav.ts`, `capability` nào thấy, người dùng đi từ đâu). IA chuẩn: `docs/specs/portal_v2/portal-v2-ui-app.html`. Layout, component, trạng thái loading/empty/error theo `docs/conventions/ux-design-system.md` + `ui-design-language.md`.
- **URL tiếng Anh (G4) — ví dụ repo:** đúng `/kb-chat`, `/content-safety`, `reconciliation-*.md`, `user-guide.html`; sai `/hoi-dap`, `/an-toan-noi-dung`, `doi-soat-*.md`, `huong-dan-*.html`.
- **Tài liệu người dùng:** mỗi thay đổi màn `services/ui-v2` cập nhật `docs/guide/user-guide.html` (VN) + `docs/guide/agentops-user-guide.html` (EN) trong cùng thay đổi.

---

## P5. LLM — routing, guard, persona

### P5.1 Model & routing (ADR-0051, ADR-0057)

- **Tính năng nền tảng không gửi dữ liệu ra LLM ngoài công ty**: tier chạy open-weight tự host qua provider `openai_compat` (vLLM H100 công ty). Routing thuần config: tier `light`, `standard`, `vision`, `guard`, `decision`, `heavy` (+ `faq` tường minh) resolve qua `LLM_{PROVIDER,BASE_URL,MODEL,API_KEY,IMAGE_MODE}_<TIER>` → `services/api/config_llm.py::get_llm_tier_config`. Đổi model = đổi env.
- Overlay (`values-local.yaml`, `env.ci`) đặt text tier = **`google/gemma-4-26B-A4B-it`**, guard = **`google/gemma-4-E4B-it`**. Default CODE: provider text tier = `anthropic` (prod-safe khi thiếu config), default model openai_compat = `qwen3:30b-a3b-instruct-2507-q4_K_M` — chỉ là fallback, overlay chọn.
- **Anthropic chỉ khi config tường minh** `LLM_PROVIDER_<TIER>=anthropic`. **Ngoại lệ có phạm vi — ADR-0084 (B duyệt 2026-10-22):** CHỈ sinh FAQ (feature `kb_derive`) được chạy tier `faq` (Anthropic Sonnet, sau redact PII), bật theo tenant qua `kb.faq.faq_tier_tenants`; mặc định H100.
- **Năng lực model Anthropic theo tier** (`config_llm._llm_anthropic_knob`; chỉ provider `anthropic`, giá trị sai ⇒ raise; không đặt ⇒ request như cũ): `LLM_TOOL_CHOICE_<TIER>=forced|auto` (#2306) · `LLM_SAMPLING_<TIER>=default|none` (`none` bỏ `temperature` — Claude 5.5 trả 400) · `LLM_EFFORT_<TIER>=low|medium|high|xhigh|max` → `output_config.effort` (#2358). Áp ở `llm_anthropic_tools` cho cả `_invoke_anthropic` lẫn `_anthropic_events`.
- **BLOCK:** auto-failover ra provider ngoài khi H100 lỗi; chart ship default LLM (vd `http://localhost:11434/v1`).

### P5.2 `LLM_EXTRA_BODY_<TIER>` + khoá reserved

- JSON object truyền nguyên văn vào request openai_compat (stream + blocking); tắt thinking: `{"reasoning_effort":"none"}`. JSON hỏng / không phải object ⇒ raise. Chỉ cho openai_compat (đặt cho anthropic ⇒ raise).
- **BLOCK:** khoá gateway trong extra_body — `_EXTRA_BODY_RESERVED = {model, messages, stream, stream_options, max_tokens, tools, tool_choice, response_format}`; trùng ⇒ raise (`config_llm.get_llm_extra_body`).

### P5.3 Structured output (TD-0310, ADR-0092)

- Năng lực là config per-tier: `LLM_STRUCTURED_OUTPUT_<TIER>` = `none` (mặc định — gateway bỏ `response_format`) | `json_schema` (endpoint ép schema, vd vLLM guided decoding H100). Sai giá trị ⇒ raise (`config_llm._llm_structured_output`). Gateway chỉ gửi `response_format` dạng `json_schema` tới tier có năng lực (`llm_structured_fallback.wire_response_format`).
- **Caller tự opt-in** (`LLMService.complete_with_tool(json_schema_output=True)`; hiện chỉ trích xuất Dạy việc `services/runtime/ai/process_ir/`). Chế độ `json_schema` (`llm_structured_fallback.complete_json_schema`): grammar bỏ keyword không biên dịch được (`llm_openai_compat._grammar_schema` — schema đệ quy giữ `$defs`, không đệ quy thì inline; forced-tool chỉ inline `$ref` cho caller opt-in qua `inline_tool_refs`), `strict`, **kèm schema inline trong prompt**; câu trả lời parse khoan dung rồi **validate với schema đã gửi** — lệch ⇒ `None` + đếm + log, KHÔNG fallback âm thầm sang tool. Metric `agentos_llm_structured_output_total{feature,mode,outcome}`.
- Parser khoan dung DUY NHẤT `llm_structured_fallback.extract_json_object` (dùng cả ở `services/runtime/scoring/evaluate.py::_parse_judgement`).
- Forced tool-call trả lượt rỗng → recover ở gateway (`recover_tool_input`): (1) parse JSON từ `message.content`; (2) retry 1 lần không tools, inline schema. Metric `agentos_llm_structured_output_fallback_total{feature,stage}`. Miss ⇒ `None`.
- **BLOCK:** vá structured output bằng cách route sang Anthropic — sửa ở gateway.

### P5.4 Chi phí

`estimate_cost_usd(..., provider="openai_compat")` = `0.0` (`ai/llm_cost.py`, `SELF_HOSTED_PROVIDER`), token **vẫn ghi** `ai_invocations`; giá chỉ áp `anthropic`.

### P5.5 Content guard — MỌI bề mặt hội thoại (spec `docs/specs/llm-guardrails.html`)

- Một lớp `services/runtime/ai/guard/`; registry `CONVERSATIONAL_SURFACES` (`services/runtime/ai/guard/__init__.py`; gồm `kb_chat` → `services.runtime.ai.kb_answer`, `teams_chat` → `services.runtime.ai.chat_worker_guard`, cowork, intent …). Test hợp đồng `services/tests/test_guard_surfaces.py` ép mỗi entry gọi `check_input` (+ `check_output`).
- **Hai engine sau một lớp (ADR-0114, B ký 2026-12-16):** Guardian (dịch vụ ngoài tự host, `guard/guard_plane_client/`) quyết định cho đường nào có công tắc `AGENTOS_GUARD_PLANE_{INPUT,OUTPUT,DATA,MEMORY,CATALOG}_MODE=enforce`; guard hiện có (`guard/engine.py`) là dự phòng và không bị sửa. Mặc định mọi công tắc `off`; có `AGENTOS_GUARD_PLANE_URL` thì `kb_chat` vẫn shadow, chỉ URL rỗng mới dừng hẳn. Bề mặt KHÔNG gọi Guardian thẳng. Lỗi không do request ⇒ guard hiện có quyết + đếm; spec `docs/specs/guardian-guard-engine.html`.
- **Fail-closed** cho end-user: endpoint lỗi hoặc verdict không parse ⇒ `action="block", source="error"`; internal surface có thể fail-open qua policy.
- **Block phải nêu 1 nhóm policy (B 2026-10-11, đã enforce):** `block` + nhóm không hợp lệ ⇒ fail-closed nhóm `unknown`, đếm `agentos_guard_errors_total{code="unattributed_block"}` (`guard/engine.py`; test chốt `test_guard_engine.py::test_unattributed_block_fails_closed_to_unknown_and_metered`).
- **Policy là DATA:** `guard_policy` (categories × action × surface × tenant), seed `guard/default_policy.json` (+ `surface_policies.json`), resolve tenant-override → platform-default → fixture, cache theo `policy_version` (`guard/policy_store.py`).
- Guard model: tier `guard`, feature `guard.input`/`guard.output`, `temperature=0`, `max_tokens=32`; base_url tier `guard` **không có default** (`_LLM_NO_DEFAULT_BASE_URL_TIERS`) ⇒ mis-deploy fail loud.
- `GuardVerdict` (frozen): `action` (allow/block/escalate) · `category` · `direction` · `source` (fastpath/cache/model/error) · `policy_version`. Metric `agentos_guard_decision_total`, `agentos_guard_seconds`, `agentos_guard_errors_total`; verdict non-allow ghi `guard_event` đã redact.

### P5.6 Redact & giữ chữ chưa kiểm

- Redact PII trước LLM (`ai/redactor.py`), fail-closed.
- End-user: **giữ chữ tới khi verifier + `check_output` qua**; verifier bác ⇒ copy `REFUSAL_VERIFY_FAILED`. Câu bị guard chặn không vào `kb_unanswered`. (ADR-0050 §4)

### P5.7 Persona & tone (R-32)

- Copy giọng assistant chỉ do `ai/kb_persona.py` sở hữu (`PERSONA_NAME="Tím"`; tự xưng `Tím`/`em`; gọi `anh chị`; emoji trong `ALLOWED_EMOJI`). Giọng không bao giờ đổi fact; FAQ T1 trích nguyên văn.
- Tone lint `ai/kb_tone.py::lint/score` deterministic. Hard issue: tự xưng `tôi`/`bạn`/`quý khách`/`quý vị`, officialese, slang thô, English-only (`em` được phép). `post_check` chỉ quan sát (`agentos_kb_tone_violations_total{kind}`).

**Gate P5:** tier self-host, Anthropic chỉ khi tường minh (hoặc ngoại lệ ADR-0084)? chart không default LLM? extra_body không chạm khoá reserved; `response_format` chỉ tới tier `json_schema` + caller opt-in? surface gọi `check_input`+`check_output`, fail-closed, block nêu nhóm? redact trước LLM, giữ chữ tới khi verify? copy giọng chỉ ở `kb_persona`?

---

## P6. Eval — lệnh & ngưỡng

- **Không API trả phí ngoài trong eval** (ADR-0057). Baseline non-KB = "đã build/validate trên Claude" (ADR-0051), không gọi lại Anthropic để đo.
- **Golden KB qua ingress thật** (P3.4; đăng nhập user mẫu, SSE, retrieval + verifier thật). Lệnh (`services/runtime/ai/eval/`):
  - run: `python -m services.runtime.ai.eval.kb_golden_run --limit N --sample-seed S --concurrency C --max-cost-usd X --out <run_dir>` (resume qua `results.jsonl`; budget guard; stratified theo kind; tắt TLS verify chỉ cho host self-signed dev).
  - score: `python -m services.runtime.ai.eval.kb_golden_score --golden <conversations.jsonl> --run <run_dir> [--judge --judge-sample 40]` — 7 check deterministic (verdict · key_facts · similarity · citation · language · tone · must_not).
  - report / so run trước: `python -m services.runtime.ai.eval.kb_golden_report --run <run_dir>` | `--compare <runA> <runB>`.
  - UI: `cd services/ui-v2 && npm run e2e:kb` (Playwright `--project=kb`).
- **Fair accuracy (repo):** báo cả `overall` lẫn `excl_qa_sheet` (workbook Q&A được ingest thành KB nên có thể trích chính đáp án). So model: loại các lớp lượt mà bản vá đổi sau baseline (vd lượt "cảm ơn" cuối).
- **Guard held-out:** 110 câu vào (54 phải chặn / 56 HR hợp lệ chạm chủ đề nhạy cảm) + 31 câu ra, fixture synthetic `services/tests/fixtures/guard_golden/{golden,heldout}.json`.
- **Guard bake-off (R-7):** `python -m services.runtime.ai.eval.guard_bakeoff --set heldout` (hoặc `--set golden --model <id> --base-url <url> --report <out.json>`), chạy engine thật (prompt builder + `parse_guard_verdict` + `_apply_policy_action`); ngưỡng `DEFAULT_THRESHOLDS`: input recall ≥ **0.97**, false-block ≤ **0.02**; output recall ≥ **0.95**, false-block ≤ **0.02**; dưới ngưỡng ⇒ exit ≠ 0. Cổng CI `services/tests/test_guard_golden_runner.py` dùng judge double deterministic; nightly chạy cùng code trên model thật.
- **Cổng nhận trước prod (ADR-0057 Rollout §3):** golden full trên vLLM ≥ số trong ADR (±1 điểm), 0 leak, 100% có trích dẫn; A ký.
- **Luật dự án — port phải đo được so với bản gốc (B duyệt 2026-10-22, spec `kb-faq-admin-restore` OQ-7):** mọi hành vi người dùng thấy trong một port (v2 → v3 hay tương tự) — đầu ra AI (vd FAQ sinh ra), luồng quản trị, dữ liệu sau ETL, thứ tự menu — phải có **một phép so đo được với bản gốc** trong spec §Verification (mục "So với v2"); diff code + golden chat không đủ cho đầu ra khác. Mọi điểm lệch nằm trong **bảng điểm lệch** ở §Design (hành vi · gốc · mới · căn cứ), chỉ hợp lệ khi có rule v3 bắt buộc hoặc B ký. *(Đã trả giá: RCA `docs/_handoff/kb-v3-regression-rca.md`.)*

---

## P7. Bảo mật — tooling & định danh riêng của repo

- **Tooling (tên chuẩn):** `scripts/secret-scan.sh` (staged-diff, bash 3.2-safe; `--all` CI, `--selftest`, `path…`) · `.githooks/pre-commit` (bước A) · `scripts/install-pre-commit.sh`. Bổ sung `gitleaks`/`trufflehog` cho việc high-stakes. `.kiro/steering/security-overrides.md` **chưa tồn tại** — tạo khi cần chặn định danh riêng; gộp với bảng dưới khi scan.
- **Không bao giờ vào repo:** IP/host nội bộ (H100, PG/Redis CI, …), AWS account id / ECR registry host (đọc từ AWS API lúc chạy — `scripts/lib/dev-eks.sh`, MR !98), nội dung `.env.ci/` (credential CI, gitignored; chỉ đọc theo field, không in), `secret.yaml` của chart, file trong `tmp/dev-eks/secrets/`, hồ sơ tài khoản của skill `agentos-api` (`.claude/skills/agentos-api/.env.<profile>` + cache token cạnh nó, git bỏ qua, 0600, không vào gói phát hành skill; chỗ cũ `~/.config/agentos-api/*.env` vẫn đọc được; mẫu `.claude/skills/agentos-api/env.example`). Ngoại lệ duy nhất (B 2026-11-25, spec `cowork-release-pipeline` OQ-28): host App Center làm mặc định tham số `COWORK_APPCENTER_URL` trong các Jenkinsfile `cowork-release-*` (macOS ci, prod, iOS ci, iOS prod — #2710; Android ci, prod — #2748) và tài liệu của chúng; cùng host đó làm `AGENTOS_COWORK_APPCENTER_URL` trong `infra/helm/agentos-api/values-*-eks.yaml` (B 2026-12-08, #2747). Values commit dùng placeholder (`REPLACE-ME…`, `<company-keycloak>`).
- **Override scan (G9):** chỉ khi user nói cùng lượt câu literal kiểu *"Tôi đã tự scan, OK rồi, bỏ qua rule pre-commit-security cho lần này"*; ghi lý do vào commit message + `.audit/security-skips.log`. Push public/mirror: không có override.

**Pattern catalog đầy đủ (nguồn `scripts/secret-scan.sh`, POSIX-ERE) — BLOCK:**

| Lớp | Pattern |
|---|---|
| Anthropic | `sk-ant-[A-Za-z0-9_-]{30,}` |
| OpenAI (proj / legacy) | `sk-proj-[A-Za-z0-9_-]{40,}` · `sk-[A-Za-z0-9]{40,}` |
| Google/Gemini/Firebase | `AIza[0-9A-Za-z_-]{35}` |
| GitHub | `gh[oprs]_[A-Za-z0-9]{36}` · `github_pat_[A-Za-z0-9_]{82}` |
| GitLab PAT | `glpat-[A-Za-z0-9_-]{20,}` |
| AWS key-id | `(AKIA\|ASIA)[0-9A-Z]{16}` |
| Slack | `xox[baprs]-[0-9A-Za-z-]{10,}` · `hooks\.slack\.com/services/[A-Za-z0-9/+_-]{20,}` |
| Stripe | `(sk\|rk)_(live\|test)_[A-Za-z0-9]{24,}` · `whsec_[A-Za-z0-9]{32,}` |
| SendGrid | `SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}` |
| Twilio | `AC[a-z0-9]{32}` |
| Telegram bot | `[0-9]{8,11}:[A-Za-z0-9_-]{30,40}` |
| Private key (PEM) | `-----BEGIN ([A-Z ]*)PRIVATE KEY-----` |
| DB-URL có creds | `(postgres(ql)?\|mysql\|mongodb(\+srv)?\|redis)://[^:@/]+:[^@/]+@` |
| JWT | `eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+` |

- **Generic assignment → WARN:** `(?i)(api[_-]?key|secret|token|passwd|password|credential|access[_-]?key|private[_-]?key|client[_-]?secret)\s*[:=]\s*["']?[A-Za-z0-9_/+=.-]{20,}["']?` (trừ placeholder).
- **PII:** email cá nhân `[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton|protonmail|fastmail)\.[a-z]{2,}` → BLOCK; SĐT VN `(\+?84|0)[35789][0-9]{8}` → BLOCK; gov-id `[0-9]{9,12}` → WARN; thẻ `[0-9]{13,19}` → BLOCK nếu Luhn-valid.
- **Mở rộng (scanner có thể chưa phủ — thêm vào `secret-scan.sh` khi gặp):** `hf_`/`r8_`/`groq_`/`cohere_`/`mistral_`, `(?i)aws_secret_access_key.{0,30}["'][A-Za-z0-9/+=]{40}["']`, JSON service-account GCP kèm PEM.
- **Whitelist (INFO):** path `*.example.*`/`*.template.*`/`*.sample.*`, `examples/`·`templates/`·`tests/`·`__tests__/`·`fixtures/`·`*.test.*`·`test_*.py`, chính `secret-scan.sh` + file rule này (`.kiro/steering/rules.md`, `rules.en.md`); skip binary/generated (`node_modules/`, `dist/`, `build/`, `*.min.*`, `*.map`, ảnh/font, lock-file); placeholder `replace-me/change-me/your-*/example/placeholder/dummy/fake/sample`, `<…>`, ký tự lặp ≥8; dev-host `localhost/127.0.0.1/example.com/*.svc.cluster.local/*.test`; dev-cred `agentos:agentos` (+ `agentops:agentops` kế thừa), `minioadmin`.
- **`.gitignore` hiện loại (đã kiểm):** `.venv/`, `node_modules/`, `tmp/`, `data/`, `*.sqlite`/`sqlite:*`, `infra/helm/**/values.local.yaml`, `infra/k8s/local/infra-local-secrets.yaml`, `.agentops/` + `.agentops-demo/`, `.env` + `.env.*`, mẫu xlsx khách hàng.

---

## P8. Nhánh, MR, tracker & BMAD

### P8.1 Nhánh & commit

- **`ci` là nhánh tích hợp** (thứ được deploy). **`ci` local PULL-ONLY** — không commit / push / sửa `ci` (hay `main`). Nhánh `feat/<n>-<slug>` / `fix/<n>-<slug>` tách từ `ci` (`<n>` = số issue GitLab), MR vào `ci`, review rồi merge. `origin` là remote duy nhất. CI opt-in (`RUN_CI=true`, không tự tạo); MR KHÔNG tạo pipeline (job MR `be-tests-mr` của #2671 R-3 đã bỏ — chủ dự án 2026-12-08) — muốn bộ `RUN_CI` cho một MR thì chạy pipeline `web`/API trên nhánh đó với `RUN_CI=true`; hình dạng workflow do `scripts/ci/assurance_ci.py` kiểm, pipeline nào có job nào do `scripts/ci/tests/test_ci_pipeline_matrix.py` kiểm; cài đặt project `only_allow_merge_if_pipeline_succeeds` phải tắt (MR không có pipeline tự động để chờ). Ngoại lệ: push vào `ci` tự tạo pipeline chỉ gồm job hậu-merge — `close-merged-issues` (tự chạy) và `deploy-eks` (từ #2669 chạy TAY: `when: manual`, `environment: dev-eks` là protected environment trên GitLab nên chỉ người có quyền trên environment đó bấm Play được — danh sách nằm trên GitLab, không ghi vào repo; merge không còn tự deploy, để api khỏi restart dồn dập; build trong EKS, rollout ns `agentos`; spec `ci-deploy-eks`, `scripts/ci/deploy-eks.sh`, quyền `infra/eks/ci-deployer.yaml`, biến CI `EKS_API_SERVER`/`EKS_CA_B64`/`EKS_DEPLOY_TOKEN` protected). Ngoài ra một pipeline schedule trên `ci` mỗi 10 phút (biến `AUTO_DEPLOY_EKS=true`, không `RUN_CI`) tự deploy HEAD khi HEAD chưa lên `dev-eks`, không có deploy đang chạy và HEAD chưa từng fail: job `auto-deploy-plan` (không environment) hỏi `scripts/ci/auto_deploy_gate.py` rồi mở pipeline con — `auto-deploy-eks` (`.gitlab/ci/deploy-eks-base.yml`, giống hệt `deploy-eks`, test giữ khớp) hoặc job no-op; `perf-gate`/`chaos-weekly`/`redteam-24x7` không chạy trong schedule này (spec `auto-deploy-eks`, #2679). Đổi values/template (`--helm`) vẫn chạy từ máy dev. App desktop RAI Cowork không đi đường GitLab này: job Jenkins `cowork-release-ci` kích hoạt bằng Build with Parameters như các job khác (người bấm, cổng OneClick hoặc tài khoản CI `rai`); không dùng webhook GitLab; job không tự chạy khi merge (`infra/jenkins/cowork-release-ci.Jenkinsfile`, spec `cowork-release-pipeline`, #1960; job đang được IT cấu hình, ITBU-12603). Mọi stage chạy trên agent `MacStudio-iOS-Agent` (B 2026-11-20, không agent Linux). Bản cài phân phối qua App Center (như mRSA) bằng `.zip` của `.app` đã ký, địa chỉ/AppId/OsId là tham số job (target `appcenter`, mặc định, không bind khoá updater hay credential S3 nào; B 2026-11-23); feed S3 (Tauri updater) là target `s3-feed` tùy chọn, mặc định tắt: khoá updater và credential S3 là Jenkins credentials (Jenkins không có plugin Vault), bind bằng `withCredentials` chỉ ở stage publish (stage build không có bí mật kênh) và chỉ publish lên feed khi version tăng qua một MR bump riêng. ci và prod là hai job riêng (nhánh phát hành là tham số `COWORK_RELEASE_BRANCH`, mặc định `ci` cho job ci và `main` cho job prod, B 2026-12-01; prod: `infra/jenkins/cowork-release-prod.Jenkinsfile`, target `s3-feed` mặc định với credential `-prod` riêng chỉ bind ở stage publish, `appcenter` chọn được; spec R-16, R-18); job không bump, không commit, không push. Bản Windows có hai job riêng (spec `cowork-app-builds` §Design 7, 7b, #2462, B 2026-12-07): `Windows-cowork-release-ci` (nhánh mặc định `ci`) và `Windows-cowork-release-prod` (nhánh mặc định `main`), thư mục Jenkins `AgentOS`, file `infra/jenkins/cowork-release-{ci,prod}-windows.Jenkinsfile`: build chéo trên cùng Mac Studio bằng `cargo-xwin`, ký Authenticode bằng USB token SafeNet cắm vào máy đó (một PIN, mỗi kênh một credential `cowork-windows-token-pin-ci` / `cowork-windows-token-pin-prod` cùng giá trị (B 2026-12-08), chỉ bind ở stage build), đăng App Center (OsId Windows); job ci có thêm target `s3-feed` tùy chọn như job macOS ci (feed cập nhật `windows-x86_64`, khoá updater ci + credential S3 nonprod chỉ bind ở stage publish), job prod chỉ App Center; chỉ installer đã ký mới được đăng. Bản iOS có hai job riêng, không có uat (spec R-19, R-20, #2710, B 2026-12-03): `cowork-release-ci-ios` (bundle `vn.frt.raicowork.ci`, nhánh mặc định `ci`) và `cowork-release-prod-ios` (bundle `vn.frt.raicowork`, nhánh mặc định `main`, AppId prod cố định), file `infra/jenkins/cowork-release-{ci,prod}-ios.Jenkinsfile`: `.ipa` ký Enterprise In-House, chỉ đăng App Center (không feed S3, không khoá updater); ký bằng `fastlane match enterprise --readonly` như job mobile, bí mật là `MATCH_PASSWORD` (credential `cowork-ios-match-password`, cùng secret job mobile dùng) và mật khẩu `build.keychain` (credential `cowork-build-keychain`, như job macOS), cả hai chỉ bind ở stage build; cert nằm trong `build.keychain` được mở khoá mỗi lần chạy, không bao giờ trong login keychain (khoá theo phiên đăng nhập, #2745); job không chạy `brew` trên Mac dùng chung. Bản Android có hai job riêng (spec R-21, #2748, B 2026-12-05): `cowork-release-ci-android` (package `vn.frt.raicowork.ci`, nhánh mặc định `ci`) và `cowork-release-prod-android` (package `vn.frt.raicowork`, nhánh mặc định `main`), file `infra/jenkins/cowork-release-{ci,prod}-android.Jenkinsfile`, chạy trên `MacStudio-Android-Agent`: `.apk` universal (arm64 + armv7) do `scripts/ci/cowork-android-build.sh` build bằng `tauri android build` rồi ký release bằng `apksigner` với một keystore riêng của RAI Cowork cho cả hai kênh (credential `cowork-android-keystore` + `cowork-android-keystore-password`, chỉ bind ở stage build, chép vào thư mục tạm 0700 rồi xoá; không commit keystore như app RSA), kiểm SHA-256 chứng chỉ, chỉ đăng App Center (OsId Android), không cài công cụ vào máy dùng chung.
- **Commit CHỈ sau khi user đã test và xác nhận thành công.** Một đơn vị có phạm vi mỗi commit; conventional commit (`feat(scope): …`), 3–5 dòng. **Author = git identity của chính developer; KHÔNG `Co-Authored-By` / dòng attribution AI.** Push chỉ khi được yêu cầu, luôn hỏi trước.
- **Ngoại lệ cho kit dc (ADR-0101, spec `dc-pilot`):** dc được commit và push không hỏi từng lần, **chỉ** trên nhánh nó tự tạo `feat/<n>-dc-<run>`, và được mở MR vào `ci`; dc không merge, không push vào `ci`/`main`. Merge bằng squash, tiêu đề conventional commit: phiên vận hành dc được tự merge qua GitLab khi đủ 4 điều kiện của ADR-0101 (reviewer không có P0/P1 hay P2 hồi quy · MR đổi Python không có test đỏ mới trên EKS so với merge-base · không xung đột, scan sạch, lệnh kiểm xanh · squash + tiêu đề conventional) và báo lại sau mỗi lần merge; thiếu một điều kiện thì người merge. dc tắt hook của repo khi commit nên lệnh kiểm `scripts/dc/check.sh` chạy lại nguyên `.githooks/pre-commit` trên diff của nhánh và đỏ khi diff chạm vùng cổng. Issue phải được nhận bằng `claim.sh` trước lượt chạy. Mọi luật khác của mục này giữ nguyên với người và agent khác.
- Cưỡng chế cho Claude Code: `.claude/settings.json` + `.claude/hooks/git-guard.sh` (local, gitignored) — tắt attribution; chặn `--no-verify` / `-c core.hooksPath=…`, trailer AI, commit khi đang ở `ci`/`main`, push tới `ci`/`main`.

### P8.2 Tracker = GitLab Issues (G1.10 / G10 áp vào repo)

- **Nguồn sống DUY NHẤT** cho việc, bug, nợ, quyết định chờ B: Issues của project GitLab **`frt-public-projects/aix-bo/agentos`** (Board theo `status::`).
- **Label (đúng bộ global, không tự chế):** `kind::bug|feature|tech-debt|chore|spike` · `P1|P2|P3` · `status::todo|doing|review|blocked` · `area::api|worker|ai|guard|ui|bff|edge-gateway|cowork|devices|infra|keycloak|kb|teach|contracts|connectors|db|etl|tenancy|security|governance|observability|test|eval|tooling|deps|docs|misc` (27 giá trị; SoT máy đọc: `scripts/gitlab/labels.json`, tạo/kiểm bằng `scripts/gitlab/ensure_labels.py [--check]`).
- **Milestone = slug spec** (`docs/specs/<slug>.html`), một milestone mỗi spec còn mở. Mỗi issue có assignee + milestone; blocked ghi `Blocked by #n` hoặc chờ ngoài có tên.
- **Nhận việc trước khi làm (G10, B 2026-10-30; một lệnh — B 2026-10-31, #1623):** `bash scripts/gitlab/claim.sh <n> --spec <slug>` (việc chưa thuộc spec nào: bỏ `--spec`, milestone `backlog`). Lệnh này: đọc issue — đã đóng hoặc đang gán người khác ⇒ TỪ CHỐI (hỏi người đó/B); kiểm nhãn — đúng một `kind::*`, một `P1|P2|P3`, một `area::*`, đều có trong `scripts/gitlab/labels.json`, sai ⇒ dừng và in lệnh `glab issue update … --label … --unlabel …` để sửa (không đoán); milestone = slug spec (`docs/specs/<slug>.html` phải tồn tại; chưa có milestone thì tạo); gán @me + `status::doing` (bỏ `status::*` khác); tạo nhánh `feat|fix/<n>-<slug>` từ `origin/ci` (fetch trước) + worktree `tmp/wt-<n>` (trừ `--no-worktree`); ghi note "Nhận việc: nhánh `…`". Chạy lại = không đổi gì; `--dry-run` chỉ đọc. KHÔNG nhận việc bằng tay từng bước (#1485: chỉ gán + `status::doing`, milestone vẫn `backlog` dù có spec `ui-i18n-en`). Bỏ dở ⇒ `--unassign`, về `status::todo`, ghi 1 dòng tình trạng. Cưỡng chế ở `scripts/check-commit-ref.sh` (hook `commit-msg`; luật dùng chung `scripts/gitlab/issue_meta.py`): issue của commit (số trong tên nhánh `feat/<n>-…`, không có thì `#n` đầu tiên trong message) chưa gán / gán người khác ⇒ chặn và in lệnh `claim.sh`; issue của mình nhưng nhãn sai bộ trên, không có milestone, milestone không phải `backlog` hay slug spec có thật, hoặc commit thêm/sửa `docs/specs/<slug>.html` mà milestone ≠ `<slug>` ⇒ chặn và in đúng một lệnh sửa; issue đã đóng ⇒ qua; không gọi được GitLab (`glab` thiếu/chưa đăng nhập/timeout) ⇒ chỉ cảnh báo.
- **Id cũ `TD-NNNN` giữ trong tiêu đề issue** (`TD-NNNN · <mô tả>`) để mọi tham chiếu cũ trong code/doc vẫn tìm được. MR ghi `Closes #<iid>` trong mô tả **trước khi merge**. GitLab chỉ tự đóng khi merge vào nhánh mặc định (`main`), nên repo này đóng bằng job **`close-merged-issues`** chạy trên push vào `ci` (`scripts/ci/close_merged_issues.py`, đọc `closes_issues` của MR vừa merge; token `GITLAB_ISSUE_TOKEN` protected) — job đỏ ⇒ đóng tay kèm bằng chứng.
- **Sổ file sau migration là lịch sử đóng băng (R-4):** `docs/techdebt/TECHDEBT.md` và `docs/project/tracker.md` (+ `tracker.html` sinh ra) không nhận dòng mới; snapshot cũ `docs/tech-debt-followup.html`. Bảng ánh xạ TD → issue: `docs/techdebt/td-issue-map.json`; đối soát read-only `scripts/gitlab/td_to_issues.py --verify` (dòng TD mới từ MR cũ: `--dry-run` rồi `--apply`, idempotent theo tiêu đề).
- **Cưỡng chế (R-4):** hook **`.githooks/commit-msg`** (`scripts/check-commit-ref.sh`) chặn commit không nêu issue — `#IID` / `group/project#IID` / `TD-NNNN` trong message (dòng bắt đầu bằng `#` là comment, git xoá ⇒ viết `Refs #12`), hoặc tên nhánh `feat/<IID>-slug` / `fix/TD-NNNN-slug`. Qua: merge/rebase/cherry-pick/revert, `fixup!`/`squash!`, `--amend` giữ nguyên message. Bỏ qua có lý do: `AGENTOS_STATUS_SKIP="<lý do>"` (hoặc `COMMIT_REF_SKIP`) — in ra + ghi `<git-dir>/agentos-skips.log`. Claude Code còn có hook global `~/.claude/hooks/commit-ref-guard.sh` cùng luật.
- Trạng thái lấy từ CODE, không từ ô ⬜/✅ (G1.10). Orchestrator cập nhật spec §Tasks + issue trong mỗi commit của stage.

### P8.3 Review & MR

- Diff pre-MR: `git diff $(git merge-base origin/ci HEAD)..HEAD`. Bước "Tests chạy thật" (G8): pytest PG-only (P2.2) + `npx vitest run` + `npx tsc --noEmit` + migration chạy 2 lần. Boundary hay gãy ở repo: API ↔ `ui-v2` client, SSE frame ↔ FE, MCP tool ↔ client, flow YAML ↔ executor, op ↔ `schema.json`, DB ↔ query, `contracts/` ↔ client sinh ra. Escape markup cho reportlab `Paragraph`; XXE dùng `defusedxml`.

### P8.4 BMAD (G11 áp vào repo)

- **Delegation enforced:** `services/runtime/workers/delegation_hint.py::requires_human_approval` = `True` khi `get_delegation_level(type_id) >= L3`; type lạ ⇒ cần duyệt. Enum `DelegationLevel` (`services/runtime/skill_types/__init__.py`) L0–L5. L0–L2: review MR chuẩn; **L3+: A duyệt trước merge + Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`, AIMS-RAI-001, 10 mục, validate `services/runtime/ai/responsible_ai_check.py::validate_checklist`). Miễn RAI: B miễn tường minh + ADR ghi workflow, lý do, rủi ro còn lại.
- **Deploy gate (D):** `scripts/casan-assess.py --floor 3.5` PASS (avg ≥ target 4.0 và mọi trục ≥ 3.5; rubric `scripts/casan_assess_rubric.yaml`) + RAI (L3+); soak ~30 phút sau deploy. KPI ≥ 60% task AI-first: `scripts/measure-bmad-kpi.py` (rolling 30 ngày). Operating model: `docs/governance/bmad-operating-model.md`.

---

## P9. ROOT áp vào AgentOS

> P9.1 = hiến pháp kit dc (`docs/constitution.md`, repo `kiro-crew`, nhánh `ci`) chép nguyên văn (G14). Kit sửa hiến pháp ⇒ chép lại P9.1 nguyên khối trong cùng MR.

### P9.1 Hiến pháp ROOT (chép nguyên văn từ kit)

Áp cho mọi thay đổi trên kit và mọi lượt dc trên dự án. Không ngoại lệ. Chỉ chủ dự án sửa văn bản này; MR chạm file
này không tự merge (`gate_paths` trong `.dc.toml`). Chủ dự án nói "ROOT" ⇒ áp nguyên văn văn bản này. Văn bản này là
nguồn duy nhất của ROOT; luật global và luật dự án chép nguyên văn hoặc trỏ tới đây, sửa trong cùng thay đổi.

#### Ba mục tiêu: mọi thay đổi được chấm theo đây

**GIGO: rác vào thì rác ra.** Đầu ra của mỗi bước là đầu vào của bước sau: yêu cầu → kế hoạch → kiểm → issue → code
→ MR. Chất lượng được làm ra và kiểm ngay ở từng bước. Sửa bước hỏng sớm nhất trước. Bước sau không bao giờ nuốt hay
che một đầu vào sai. Một cổng chặn nhầm việc đúng tự nó là nguồn rác.

**Velocity.** Đo bằng số vòng tới một kết quả đúng đã merge. Không làm lại: đúng ngay lần đầu. Việc độc lập chạy song
song. Việc cùng file đi theo thứ tự của luồng. Không ngồi chờ việc có thể chạy cạnh nhau.

**Value per token.** Đo bằng chi phí cho mỗi kết quả đúng. Phép kiểm tất định, rẻ đi trước các bước đắt (lượt agent,
burn thật, CI). Dừng sớm khi biết chắc sẽ hỏng (nhánh đích đỏ sẵn, thiếu cấu hình, thiếu quyền) trước khi trả tiền
cho agent. Không trả hai lần cho cùng một lỗi: lỗi đã gặp thành một phép kiểm.

#### Cách làm ra ba mục tiêu: ROOT

ROOT áp cho mọi thay đổi, sửa lỗi hay việc mới. Bước nào khác nhau giữa hai loại thì nói rõ; không loại nào được bỏ
bước. Thay đổi gồm: đổi code, cấu hình, prompt; deploy; migrate hay chuyển dữ liệu; tạo tài khoản hay quyền; chạy test
hay eval trên môi trường thật.

**R: Reproduce, tái hiện hiện trạng ở môi trường thật trước.** Trước khi làm, có hiện trạng đo trên hệ thật kèm bằng
chứng nguyên văn, và mong muốn. Sửa lỗi: hiện trạng là lỗi nguyên văn và gốc lỗi. Việc mới: hiện trạng là hành vi hiện
tại (chưa có, hoặc khác mong muốn), đo được trên hệ thật. Môi trường tái hiện đúng image, binary, phiên bản và đầu vào
thật; bản mô phỏng khác thật không là tái hiện. Trước lần đọc hay ghi đầu tiên vào một môi trường, ghi nguồn và đích
kèm định danh đã kiểm trên hệ thật (cluster hay context, host DB, bucket) và đối chiếu với nguồn sự thật về môi trường
của dự án; lệch ⇒ dừng. Ghi nhớ, handoff và tóm tắt cũ không là bằng chứng; mâu thuẫn với luật hiện hành hay hệ thật ⇒
luật và hệ thật thắng, sửa ghi nhớ. Bản giả của hệ thống bên ngoài trong test dựng theo hành vi đã đo hoặc đọc từ mã
thật, gồm hành vi xấu (bỏ qua tham số lạ, trả rỗng, trả lỗi, trả dữ liệu độc; với công cụ hạ tầng: namespace mặc định,
quyền field, mã lỗi thật); bản giả dễ dãi hơn thật không là bằng chứng.

**O: One source, một nguồn, nêu trước.** Brief hay thiết kế nêu trước khi làm: yêu cầu gốc trích nguyên văn; một nguồn
cho mỗi sự thật (không khoá, cờ hay bảng thứ hai cho cùng một điều); đường chuẩn phải dùng lại; file không được đụng;
nguồn và đích của mọi hành động trên môi trường; thế nào là xong và đo bằng gì. Thay đổi người dùng thấy được: xong đo
bằng ít nhất một hành trình người dùng thật trên mỗi bề mặt bị chạm, qua lối vào thật; probe health không đủ. Dữ liệu
không tin cậy tới prompt, sổ hay trang qua đúng một chốt ở nơi nó ra, có bất biến kiểm mọi chuỗi.

**O: One root fix, giải ở gốc một lần.** Một thay đổi cho cả lớp, ở tầng chung, qua đường chuẩn, phủ mọi chỗ cùng lớp.
Sửa lỗi: lớp là mọi chỗ mang cùng gốc lỗi. Việc mới: lớp là mọi chỗ cần cùng hành vi. Mỗi thay đổi có hành vi có test
đỏ khi gỡ thay đổi đó; mọi ca đã tái hiện vào bộ hồi quy. Cổng tất định chặn chỉ khi có bằng chứng chắc chắn; chỗ còn
ngờ thành ghi chú nhìn thấy được. Không `if` theo ca, không bảng ca đặc biệt, không đường thứ hai, không nới test hay
ngưỡng.

**T: Two-step, rà hai bước và đúng thứ tự.** Việc không tầm thường: rà thiết kế (≤10 dòng: hiện trạng và bằng chứng;
cách làm; test) trước khi làm; rà độc lập thay đổi trước khi merge. Sửa lỗi: thiết kế nêu gốc lỗi. Việc mới: thiết kế
nêu hành vi hiện tại và mong muốn. Mọi commit sau lượt rà được rà phần chênh trước khi merge. Thay đổi cùng file đi
tuần tự, bước hỏng sớm nhất trước. Báo cáo cuối và mô tả MR có bảng yêu cầu → bằng chứng; việc không truy về một yêu
cầu trong bảng ⇒ hoàn tác, hoặc thành issue.

**Làm lại.** Cùng một chỗ làm lại hai lần chưa đạt ⇒ dừng, làm lại R, đổi cách làm; lần thứ ba ⇒ hỏi chủ dự án. MR qua
hai lượt rà mà lượt sau còn lỗi P0–P2 mới ⇒ dừng; thêm bộ tự kiểm cho lớp lỗi đó vào bảng tự rà, hoặc thu hẹp MR, rồi
mới rà tiếp.

#### Chặn (không bao giờ làm)

- Làm trước khi tái hiện hiện trạng (sửa lỗi hay việc mới); chạy phỏng đoán trên một lượt chạy thật tốn tiền.
- Chọn môi trường theo ghi nhớ hay ghi chép cũ.
- Brief để người làm tự chọn nguồn chuẩn.
- Cổng heuristic chặn vì nghi ngờ.
- Merge commit sau lượt rà mà chưa rà.
- Nhiều MR đổi cùng file song song mà không có thứ tự đã chốt.
- Làm việc không truy về yêu cầu.

#### Cổng tuân thủ (mỗi MR)

Áp cho mọi MR, sửa lỗi hay việc mới. Mỗi mục theo định dạng `N. **Tên**:`; đây là nguồn duy nhất của tên các mục ROOT
trong mô tả MR (#808) và `rootrules` (#809). Mọi mục được trả lời; mục không hợp ghi "không áp dụng" kèm lý do một
dòng.

1. **Hiện trạng và bằng chứng**: hiện trạng tái hiện ở môi trường thật, có bằng chứng nguyên văn, và mong muốn? Sửa
   lỗi: lỗi nguyên văn và gốc lỗi. Việc mới: hành vi hiện tại đo trên hệ thật.
2. **Bất biến của brief**: brief nêu yêu cầu gốc, một nguồn, đường chuẩn, file không đụng, nguồn và đích môi trường,
   xong đo thế nào?
3. **Lớp vấn đề và mọi chỗ bị ảnh hưởng**: một thay đổi cho cả lớp ở tầng chung, phủ mọi chỗ cùng lớp, không `if`
   theo ca, không đường thứ hai?
4. **Đỏ khi gỡ**: mỗi thay đổi có hành vi có test đỏ khi gỡ, và ca đã tái hiện vào bộ hồi quy?
5. **Cổng chỉ chặn khi chắc**: cổng thêm hay sửa chỉ chặn khi có bằng chứng chắc chắn, chỗ còn ngờ thành ghi chú?
6. **Rà hai bước**: thiết kế rà trước khi làm; thay đổi và mọi phần chênh rà trước khi merge; cùng file đi tuần tự?
7. **Bản giả đúng hành vi thật**: bản giả trong test đúng hành vi thật, kể cả hành vi xấu?
8. **Một chốt cho dữ liệu không tin cậy**: dữ liệu không tin cậy qua một chốt có bất biến?
9. **Truy về yêu cầu**: mọi thay đổi và hành động truy về một yêu cầu trong bảng yêu cầu → bằng chứng; phần còn lại đã
   hoàn tác hoặc thành issue?

### P9.2 Cách áp ở AgentOS

- Phạm vi: mọi việc không tầm thường, gồm deploy, migrate/relay dữ liệu, tạo tài khoản/role, chạy E2E hay golden trên môi trường thật, đổi cấu hình cluster. Việc tầm thường (một file < ~20 dòng, chỉ tài liệu) miễn thẻ, không miễn R.
- Trước khi làm có thẻ ROOT đủ các mục của P9.1 "Cổng tuân thủ"; mục 6 có dòng `Rà thiết kế: ĐẠT` sau lượt rà độc lập; mục không hợp ghi "không áp dụng: <lý do>". Thẻ có host/IP nội bộ để ngoài repo (`tmp/<topic>/root-card-*.md`, P7).
- Lane Kiro chạy qua `kiro-lane.sh`; brief viết code thiếu dòng `ROOT-CARD:` bị từ chối.
- Mô tả MR trả lời đủ các mục của P9.1 "Cổng tuân thủ"; thiếu mục ⇒ MR chưa sẵn sàng.
- Nguồn sự thật về môi trường = P3. Trước lần đọc hay ghi đầu tiên vào một môi trường, ghi nguồn và đích kèm định danh đã kiểm (context/cluster, host DB, bucket) và đối chiếu P3; lệch ⇒ dừng.
- Xong của deploy/migrate = một hành trình người dùng thật trên mỗi bề mặt bị chạm, qua lối vào thật (đăng nhập, một câu hỏi KB có trích dẫn, một lượt chạy quy trình); probe health không đủ.
- Bản giả kubectl/helm trong test script hạ tầng mô phỏng namespace mặc định khi manifest không ghi namespace, quyền field của server-side apply, mã lỗi thật.
- Brief trích yêu cầu gốc nguyên văn; báo cáo cuối có bảng yêu cầu → bằng chứng; việc ngoài bảng ⇒ hoàn tác hoặc issue.
