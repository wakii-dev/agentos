# rules-global-gitlab-tracker — stage 1 (T-1 + R-6 + R-7) done

> Spec: `docs/specs/rules-global-gitlab-tracker.html` (approved 2026-10-30, Rev 2) · Branch
> `docs/rules-global-gitlab` · No commit made (orchestrator commits after review).

## Files changed

| File | Change |
|---|---|
| `.kiro/steering/rules.md` | Rewritten: Vietnamese header "Cách dùng" + **G0–G13 verbatim from `~/.kiro/steering/rules.md`** + **P1–P8 in Vietnamese** (v3 names, verified on `ci` 2026-10-30). 974 → 746 lines. |
| `.kiro/steering/rules.en.md` | Content replaced by a short "retired" pointer. Not deleted: `scripts/secret-scan.sh:128` whitelists the path and `docs/_handoff/teach-compose-v2-gw1.md:21` names it. |
| `CLAUDE.md` | Brought to the main checkout's v3 version, **without** the v2→v3 bridge table (now in the rules header + P sections); line-1 import kept; key commands switched to EKS (`--target eks`, "lands with MR !98") with the kind transition block; repo map checked against this tree. |
| `docs/_handoff/rules-global-gitlab-tracker-stage-1-rules.md` | This file. |

## Exit gates (run)

- `diff <(sed -n '/^## G0\./,/^# PROJECT SECTIONS/p' ~/.kiro/steering/rules.md) <(sed -n '/^## G0\./,/^# PROJECT SECTIONS/p' .kiro/steering/rules.md)` → exactly one differing line (396): the heading `# PROJECT SECTIONS (fill per repo — delete unused placeholders)` vs `# PROJECT SECTIONS — AgentOS v3 (luật riêng của repo, tiếng Việt)`. G0–G13 bodies identical.
- `grep -nE "ho-agentops|agentops\.test|agent_types|op_to_agent|AGENTOPS_[A-Z]" .kiro/steering/rules.md CLAUDE.md` → hits only: v2-as-separate-product lines (rules.md:14, :559, :598; CLAUDE.md:13) and the `AGENTOPS_TEST_PG_URL` carve-out (rules.md:511–513; CLAUDE.md:102, :104). rules.md:14 also names the `AGENTOPS_VAULT_KEY` carve-out (naming-map `env_carve_out`).

## Mapping — old §  →  new home

| Old section (rules.md before) | New home |
|---|---|
| Cách dùng (single file, CLAUDE import, personal rules outside, archive, structure, format, verified date, north-star) | Header "Cách dùng" (+ global Precedence) |
| Mục lục | Dropped (structure is G0–G13 + P1–P8) |
| §0 Định nghĩa L3 Harness | P1.1 |
| §0 Invariant 1–4 | G0 invariants 1–3 |
| §0 Invariant 5 CASAN alignment | P1.1 (project rule) + G0 inv. 5 |
| §0 7 component → code home | G0 table (roles) + P1.1 (code homes, v3) |
| §0 Anti-pattern / Conformance gate 1–5 | G0 |
| §0 gate 6 (soi section liên quan) | P1.1 |
| §1 header (hard rule, stay on track) | G1 |
| §1 steps 1–6, 8, 9 | G1.1–6, G1.8–9 (spec dir/template, handoff dir → header placeholders) |
| §1 step 7 E2E on kind/ingress/Playwright/golden | G1.7 + P3.4 (EKS) + P6 |
| §1 step 10 sync code↔tracker↔docs (+ 3 sub-bullets) | G1.10 + P8.2 (GitLab Issues, [H] hook transition) |
| §1 step 11 port phải đo được so với bản gốc | **P6 (project rule)** |
| §1 Autonomous / Anti-pattern / Gate | G1 |
| §2 bullets, sub-agent template, orchestrator template, anti-pattern, gate | G2 |
| §2 Context7 bắt buộc | G3 + header (tool = Context7) |
| §3 header | P1 |
| §3.1 platform invariant | P1.2 |
| §3.2 no per-case BLOCK | P1.2 (+ G0/G4 generic) |
| §3.3 gate + ONE op→skill path | P1.2 |
| §3.4 INV-1 wizard | P1.3 (status updated) |
| §3.5 INV-2 op-chain | P1.4 |
| §3.6 wizard BLOCK + gate | P1.4 |
| §3.7 FE token/router/typed-api, enforcement, ui-v2 only, i18n | P4 |
| §3.8 khi nghi ngờ hỏi | Header + G4.1.6 / G11 |
| §3.9 canonical references | P1.5 (FE rows → P4) |
| §4 header | P5 |
| §4.1 model & routing, ADR-0084, BLOCK | P5.1 |
| §4.2 extra_body + reserved | P5.2 |
| §4.3 structured output (ADR-0092) | P5.3 |
| §4.4 cost | P5.4 |
| §4.5 content guard | P5.5 (+ G6 generic) |
| §4.6 redaction & hold | P5.6 |
| §4.7 persona & tone | P5.7 |
| §4 conformance gate | P5 gate |
| §5 header | P3 |
| §5.1 invariant (PG-only, prod-like, no file state, security context) | P3.2 + P3.1 (env) |
| §5.2 anti-pattern | P3.2 / P3.3 / P3.4 / P2.4 / P3.5 (each item at its topic) |
| §5.3 DB & migration | P3.2 |
| §5.4 deploy-fast + test commands + lighter loop | P2.2 + P2.4 + P3.1 (kind transition) + P3.4.5 (docker-compose banned, G13) |
| §5.5 .dockerignore | P2.4 |
| §5.6 ingress strip /api | P3.3 |
| §5.7 helm --wait footgun | P2.4 |
| §5.8 E2E + dev-auth revert | P3.4 |
| §5.9 local LLM wiring | P5.1 + P3.1 (values-local → H100; host-ollama dropped, see below) |
| §5.10 env.ci SoT | P3.5 |
| §5.11 drifting keys | P3.5 |
| §5.12 rollback | P3.6 |
| §5.13 CI / prod | P3.6 + P8.1 |
| §5.14 gate | P3 gate |
| §6 header / §6.1 enforcement | G5 + P2.3 |
| §6.2 size budgets + ratchet | G5 + P2.3 |
| §6.3 config allowlist | G5 + P2.3 |
| §6.4 DRY, csv_io, store_boot | G5 + P2.3 |
| §6.5 security by default | G5 + P2.3 (guardrail-specific BLOCKs) |
| §6.6 error handling | G5 |
| §6.7 observability | G5 + P2.3 |
| §6.8 inline self-check | G5 |
| §7 header (no paid API) | G7 + P6 |
| §7.1 golden via ingress + commands | P6 |
| §7.2 fair accuracy | G7 + P6 (`excl_qa_sheet`, turn-class exclusion) |
| §7.3 held-out | G7 + P6 (guard counts, fixtures) |
| §7.4 guard bake-off R-7 | P6 |
| §7.5 compare to previous + pre-prod gate | G7 + P6 |
| §7.6 pre-existing red | G7 / G10 |
| §7 gate | G7 |
| §8.1–8.5, 8.7, 8.8 | G8 |
| §8.6 MR self-review (11 steps, security checklist, report) | G8 + P8.3 (repo diff base, test commands, repo boundaries, reportlab/defusedxml) |
| §9.1–9.5, 9.7, 9.10 | G9 |
| §9.6 override (literal phrase, audit log) | G9 + P7 |
| §9.8 .gitignore | G9 + P7 (verified list) |
| §9.9 tooling | P7 + P2.3 |
| §10 ledger-first (all parts) | G10 + P8.2 (GitLab Issues; TECHDEBT/tracker frozen; TD-NNNN in titles) |
| §11 roles | G11 |
| §11 delegation level (delegation_hint, DelegationLevel, RAI checklist) | P8.4 |
| §11 waiver ADR | G11 + P8.4 |
| §11 deploy gate (casan-assess, KPI) | P8.4 |
| §11 commit/branch | G11 + P8.1 |
| §11 anti-pattern | G11 + P8.4 |
| §12 (all) | G12 |
| §13 header, 13.1.1–13.1.6 | G4.1 |
| §13.1.3 canonical-path examples | P1.5 |
| §13.1.7 convention docs + ADR template | P1.6 |
| §13.1 per-layer FE (IA, design docs, labels) | P4 |
| §13.1 per-layer Core / Integration | G4.1 per-layer + P3.3 |
| §13.1 URL English + examples | G4.1 + P4 (repo examples) |
| §13.2, 13.3, 13.4, anti-pattern, gate | G4.2–G4.4 |
| Phụ lục A pattern catalog | G9 appendix + P7 (full table, PII, extensions, whitelist) |
| Phụ lục B source mapping | Header "Lịch sử nguồn" |

## Names corrected v2 → v3 (grep evidence on this branch)

| Old text | New | Evidence |
|---|---|---|
| `agentops_llm_structured_output_fallback_total` | `agentos_llm_structured_output_fallback_total` | `services/runtime/ai/metrics.py` hit; old name 0 hits in `services/` |
| `agentops_guard_{decision_total,seconds,errors_total}` | `agentos_guard_*` | `services/runtime/ai/guard/engine.py`, `ai/metrics.py`; `agentops_guard` 0 hits |
| `agentops_kb_tone_violations_total` | `agentos_kb_tone_violations_total` | `services/runtime/ai/kb_tone.py` |
| `services.runtime.ai.chat_agent_guard` | `services.runtime.ai.chat_worker_guard` | `ai/guard/__init__.py`; `chat_agent_guard` 0 hits |
| `AGENTOPS_DEV_AUTH` | `AGENTOS_DEV_AUTH` | `services/api/auth.py:3` |
| `AGENTOPS_AI_SYNTHETIC_ONLY` | `AGENTOS_AI_SYNTHETIC_ONLY` | `services/api/config_flags.py:264` |
| `AGENTOPS_BROWSER_POOL_WS_ENDPOINT` | `AGENTOS_BROWSER_POOL_WS_ENDPOINT` | `infra/helm/agentos-api/templates/configmap.yaml:26` |
| `AGENTOPS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL}` | `AGENTOS_KEYCLOAK_*` | `services/api/config_fallback.py:22`, `config_infra.py:100` |
| `agentops-worker-browser` / `agentops-{api,ui,ui-v2,worker}` | `agentos-worker-browser` / `agentos-{api,ui-v2,worker,bff,edge-gateway}` | `scripts/deploy-fast.sh:293`; `ls infra/helm` |
| `agentops-<svc>:dev` image tag | ECR `frt/agentos/<svc>:dev-<sha12>` | `wt-dev-eks` `scripts/lib/dev-eks.sh` (`DEV_EKS_ECR_PREFIX`, `ecr_git_tag`) |
| cluster/ns `ho-agentops`, `https://agentops.test` | EKS `eks-agentos-dev`, ns `agentos`/`agentos-infra`, `dev-agentos.frt.vn`; kind transition `kind-agentos`, `agentos.test:8443` | `wt-dev-eks` `install-all.sh:72-84`, `scripts/lib/e2e-target.sh` |
| ingress ns (implied infra ns) | `ingress-nginx` | `wt-dev-eks` `install-all.sh:74` |
| team-shape edge `source:"agent"` | `source: "skill"` | `services/runtime/ai/builtin_usecase1_team.py:116` |
| `AGENTOPS_TEST_PG_FLIP` (retired flag) | dropped | 0 hits in `services/` |
| `migrations_phase3` in migrate order | `migrations/agentos_core.py` → phase4b → phase4c → apply again | `services/runtime/migrate.py:56-77` (TD-0387) |
| `WizardEntry.tsx` in wizard shell | removed | not in `components/wizard/`; `pages/TeamCreate.tsx:20` |
| `connectors/config_schema.py` | `services/runtime/knowledge/connectors/config_schema.py` | `git ls-files` |
| ollama tags `gemma4:26b-a4b` / `gemma4:e4b`, host-ollama base URL | `google/gemma-4-26B-A4B-it` / `google/gemma-4-E4B-it` on the company H100 | `infra/helm/agentos-api/values-local.yaml:154,169` |
| dev-cred `agentops:agentops` | `agentos:agentos` (+ v2 inherited) | `scripts/secret-scan.sh:156` |
| `LLMService` / `ai/gateway.py` location | `services/runtime/ai/llm_service.py::LLMService` + `ai/gateway.py` | `git grep "class LLMService"` |
| pre-commit steps A–E | A, B, B2, B3, C, D, E, F, G, H | `.githooks/pre-commit:8-31` |
| config allowlist | + `*config_run_limits.py` | `scripts/lint-guardrails.sh:41` |
| TD-0410 (no FE token scanner), TD-0583 (6 `useState`) | both Done; B3 `check-fe-tokens.mjs` + `check:fe` runs `check:tokens` | `docs/techdebt/TECHDEBT.md` rows; `services/ui-v2/package.json:13-14` |

All other symbols in P1/P5/P6/P8 (skill_types registry, workers/*, op_to_skill, config_llm symbols, llm_structured_fallback functions, guard registry/tests, eval modules, csv_io, store_boot, responsible_ai_check, casan scripts, governance docs, ADR 0050/0051/0057/0058/0066/0068/0069/0084/0092) were grep/ls-confirmed on this branch.

## Not placed / decisions to confirm

1. **Label vocabulary:** spec R-2 lists `type::task|bug|tech-debt|decision`, `sev::P1|P2|P3`, `status::deferred|blocked|in-progress`; this stage followed the task brief and the **global G10 vocabulary** (`kind::…`, `P1|P2|P3`, `status::todo|doing|review|blocked`). T-2 (create labels) and the spec R-2 row must use the same set — orchestrator to reconcile the spec.
2. **R-6 "ngày gỡ kind":** no calendar date exists; P3.1 ties removal to the merge of dev-env-eks "build + pytest on EKS" and says to write the date there when it happens.
3. **env.ci repo names:** old rule said `ci-configuration/bo/<service>.git`; a CI-access note (2026-10-21) records `ci-configuration/bo/agentos-<service>`. Not greppable in the repo, so P3.5 names only `ci-configuration/bo/` (one repo per service).
4. **Dropped as obsolete (no v3 code path):** `infra/kind/host-ollama.yaml` wiring (values-local no longer points at it; file still exists for an opt-in host model); seed login `finance.lead`/`demo` on kind (EKS uses the CI realm; demo users stay in `docs/demo/agentos-v3-local-demo.html`); boundary "FE picker ↔ `agentOpAdapter`" and canonical example `OpChainEditorCore` (code deleted, TD-0407); vision default model `qwen2.5vl:7b` (only the text default kept).
5. **Not in the old file, kept out:** personal-memory rules (admin UI for every config value, B's sign-off authority, ci/uat/prod environment list) — they live outside the repo per the header.
6. `.claude/hooks/git-guard.sh` is local/gitignored (named in P8.1 and CLAUDE.md as before; not verified in this worktree).
