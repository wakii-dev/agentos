# Teams/new Coherence — DONE (P0–P5)

> Plan: `docs/plans/teams-wizard-coherence-2026-06-21.html` · SDD: `docs/design/teams-wizard-coherence.html`
> Branch `harden/uc10-succeed` → MR #261 → ci. Locked: Q1=A no-branch, Q2=LLM(superseded — see deviation), Q3=Depth2, Q4=provenance, Q5=autonomous.

## Outcome — root-cause, end-to-end (not a hotfix)
The two parallel teams/new composition mechanisms are now **ONE**: the op-chain (Phân tích) **becomes** the agents' ops (Đề xuất/Đặc tả) via ONE canonical op→agent composer, ONE persona SoT, op-level provenance lineage, Depth-2 native filter conditions, friendly editing for every common op, and visible lineage UI.

| Phase | What shipped | Commit |
|------|--------------|--------|
| P0 | op `provenance` schema+TS; filter Depth-2 schema (`conditions[]`); `work_chain.py` canonical model; `agent_name_for` naming SoT | daa3430 |
| P1 | executor evaluates `conditions[]` natively (no derived predicate); `operations/_conditions.py` (DRY, correct layering) | 0537b26 |
| P2a | `build_from_mapped` via canonical chain + op provenance; `/propose` convergence guard (intake team never overwritten by LLM) | 182d148 |
| P2b | ONE `op_to_agent` composer for BOTH lanes; classic `compose_team_from_analysis`; `propose_team` decomposition retired; goldens updated | 03325f4 |
| P3 | friendly picker coverage: filter(conditions)/merge/dedupe/rename/cast round-trip-editable; adapter split 603→375 | ca642e8 |
| P4 | visible lineage (`← từ bước N`), Tổ/role org line (no fake name), friendly OpParamsEditor + shrunk advanced | b1f4337 |
| P5 | real-UI E2E + senior review + security scan + push | (this) |

## Verification (evidence)
- BE pytest (coherence/work_chain/filter/golden/propose/compose/team/build/intake/synth/validator): **1215 passed / 0 failed**.
- FE: `tsc` 0; full vitest **741 passed / 0 failed**; i18n en=vi=1856 balanced; palette net-zero.
- Real-UI Playwright (`opchain-consistency`, kind): **5 passed** against the deployed coherence build (shared core renders Đề xuất + Đặc tả, friendly-first); propose now deterministic (faster).
- **No-branch audit: CONFIRMED** — one `_agent_factory.op_to_agent` composer; the only branch is the ingestion op-source/cache selection (`routes_teams:632`); 0 `propose_team(` calls on the composition path.
- Senior review (W4): **APPROVED** — 0 P0/P1; §3 (architecture-conformance + teams-wizard) = YES both; per-case scrutiny CLEAN; boundary-shapes traced E2E; round-trip gate intact.
- Security scan (W5): **CLEAN** (0 BLOCK/WARN).

## Deviations to know (flagged, intentional)
1. **Q2 (naming):** locked Q2=LLM (keep LLM personal names) was **superseded by Q1=A**: full unification on `resolve_persona` makes BOTH lanes role-named — so Phân tích label = Đề xuất agent name = consistent (the coherence goal). LLM-random names + full name-coherence are mutually exclusive; the plan itself named LLM random naming as a root cause of "nhìn như người lạ". If you want LLM-flavored display names back, that's a naming layer on top of the composer (follow-up).
2. **Classic behaviour:** the classic (non-structured-intake) lane now composes **deterministically** (op-derived, role-named) instead of via LLM — the direct, intended consequence of Q1=A no-branch. A tenant without structured intake still gets a runnable team; classic goldens updated to the unified shape.

## Non-blocking follow-ups (senior-review P3 notes)
- `work_chain.analysis_to_chain` (CanonicalOpChain dataclass) is a tested contract skeleton; the classic runtime converges at `op_to_agent` (the run-time op dict) via `_chain_kinds`, not the dataclass. Convergence (one composer) is real; wiring the dataclass through is a later refactor.
- TS `OperationKind` union omits derive_column/pivot/llm_generate (pre-existing drift; `kind: …|string` makes it non-blocking).
- `routes_teams.py` (1390 LOC) + `AgentProfilePanel.tsx` (573 LOC) exceed the size guardrail (pre-existing) — split in a follow-up.

## Final exit criteria (plan §9) — ✅
ONE canonical model both lanes · lineage traceable · consistent Tổ/SoT naming · Depth-2 filter · provenance · friendly editing all common ops · advanced shrinks · backward-compat green · tsc+pytest+vitest+real-UI E2E green · senior review APPROVED · security CLEAN · 0 per-case hardcode · 0 new endpoint · 0 downstream branch.

---

## P6 — Consistency consolidation (DONE, pushed)

User follow-up: add the LLM-style personal-name display layer + handle the debt, all for consistency (OK to wipe old data, no migrate).

| Phase | What shipped | Commit |
|------|--------------|--------|
| P6a | Deterministic LLM-style personal display names: `persona_registry.GIVEN_NAMES` (48) + `assign_team_display_names` keyed on stable `agent_id` (unique, stable, no LLM call = consistent); both composers apply it; `resolve_persona` demoted to gate/role-label; Tổ=archetype bridge. Fixes the same-role R-6 collision. | ba65b09 |
| P6b | `work_chain.CanonicalOpChain` is now the LITERAL single model both lanes build+consume (fan-in normalization ported into `analysis_to_chain`; `_chain_kinds` retired). Classic team structurally equivalent. | f199889 |
| P6c | `routes_teams.py` 1390→322 + 6 routers (<500 each); `AgentProfilePanel.tsx` 573→312 + 3 components; TS `OperationKind` union == schema (10); old-compat audit (none safely removable). | 669f8e6 |
| P6d | Real-UI E2E (5 passed) + senior review APPROVED + flake fix + security CLEAN + push | 6516813 |

**Q2 resolved:** personal names (An Hải…) are back as a **deterministic** layer — personal-teammate feel + full consistency (same agent → same name across steps/lanes/re-propose; no LLM non-determinism). Tổ + lineage bridge to Phân tích.

**P6 verification:** BE pytest (coherence/work_chain/persona/compose/team/routes_teams/propose/activate/golden/intake) 986 passed / 0 failed; FE tsc 0, vitest 741 passed (5× + post-fix, deterministic); real-UI E2E 5 passed; senior review APPROVED (0 P0/P1, naming deterministic/unique/stable, one-model + no-branch confirmed, splits behavior-preserving 28 routes unique, §3 both gates YES); **intermittent FE flake root-caused + fixed** (a11y-admin fixed-timeout → findBy on settled content); security CLEAN.

**Follow-up debt (non-blocking, flagged):** `services/api/app.py` (1036 LOC, assembly file — extract `register_routers`/bootstrap next); other FE test suites share the fixed-timer act()-warning anti-pattern (apply the same findBy fix); `op_to_agent` computes a resolve_persona default later overridden (harmless).

---

## P7 — Debt cleanup (DONE, pushed) — the 2 remaining follow-ups

| Item | What shipped | Commit |
|------|--------------|--------|
| app.py size (1036) | Split into 7 routers (routes_auth/uploads/approvals/audit_inbox/policies/internal/streams, each <500) + `_app_bootstrap.py` (init_otel/bootstrap_store/seed_registries/signal_reconciler, 247); app.py → **458** (FastAPI create + lifespan + middleware + singletons + router assembly + /health). MECHANICAL move: **route table IDENTICAL (246 before==after)**; SSE streams moved verbatim. Caught+fixed a real tenant-gate regression (sse_run_events/decide resolve the run store via `routes_runs._get_store`); 3 white-box test patch-targets follow moved symbols. | ced5fd4 |
| FE fixed-timer flake anti-pattern | `insights-pages.test` + `pages-v2.test` `setTimeout(N)` race-waits → `findBy` on settled content (the a11y-admin fix); act() warnings gone for all fixed suites. | ced5fd4 |

**P7 verification:** app boots, **246 routes** (28 teams) incl /auth/login·/uploads·/approvals/stream·/runs/stream·/policies; deployed to kind + smoked (all extracted endpoints 405/401, never 404; error logs clean). BE auth/approval/stream/route suite 819 + teams/coherence/runs 458 passed/0 failed. FE tsc 0, vitest 741 passed ×5 (flake gone), 0 setTimeout race-waits. Security CLEAN (auth/internal/uploads reference config/vault, no embedded secrets). All file-size guardrails now PASS.

**Remaining (truly optional, flagged):** the bare-`except Exception` handlers (boot resilience + endpoint→500) moved verbatim into the new routers/_app_bootstrap are pre-existing patterns; tightening them to specific exceptions is a separate hygiene pass (not size/flake debt).
