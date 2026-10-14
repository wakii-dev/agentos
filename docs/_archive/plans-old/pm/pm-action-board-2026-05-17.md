# PM Action Board — HO AgentOps

**Date:** 2026-05-18 (post-overnight run)
**PM:** Phạm Đăng Khôi
**Refresh cadence:** every Monday standup + ad-hoc when a row closes
**Authoritative source for "what's blocking us now"** — supersedes any open-question list in individual sprint plans.

---

## 🌙 Overnight autonomous run delta (2026-05-17 → 18)

- **33 commits, 11 tracks**, all on `main` — see `docs/_overnight/MORNING_REPORT.md`.
- **Production Hardening 60% → 100%** (5 of 5 gaps closed: CORS, JWT iss/aud, HPA+PDB, NetworkPolicy, worker probe).
- **7 sprints moved from PLANNED 0% → SCAFFOLDED 15–60%** (S8 Long Châu, S9 UAT, S10 Bank, S11 Multi-domain, S12 Polars, S13 UX, S14 Builder, S15 PWA+Admin).
- **Phase 4A–D — 4 SDDs landed** + AgentRegistry scaffold + 7 bootstrap agents + DDL stubs.
- **No blockers logged tonight** (`docs/_overnight/BLOCKERS.md` is empty).

---

## Top 10 open decisions blocking progress

Sorted by urgency (deadline ascending). Each row has a single owner, single deadline, and one-line acceptance test.

| # | Decision / blocker | Owner | Deadline | Closes |
|---|---|---|---|---|
| 1 | Commit uncommitted live-fetch changes (heartbeat fix, vault migration, session_vault.py) on the dev branch and push to `main` | Platform Eng | **18/05** (Mon) | Sprint 2 Live, master-timeline §5 action 1 |
| 2 | Re-login BI portal session (8h TTL expired); confirm new session writes correctly to Postgres-backed vault | Finance Operator | **18/05** (Mon) | Sprint 2 Live last-mile |
| 3 | Run full E2E with `live_mode=true` against all 3 CQT entities + BI + e-invoice; capture acceptance evidence in `docs/verification/acceptance-evidence.md` | Platform Eng | **19/05** (Tue) | Sprint 2 Live exit; unblocks Production Hardening + Sprint 9 |
| 4 | ~~Ground-truth Production Hardening "60%" claim~~ **CLOSED 18/05** — Track 1 audit confirms 5/5 gaps closed, 60% → 100%. Commits `b67381d 8db87c8 baada99 acea595 d7367ac 3d54fb1 fa7757b`. **New action:** SRE load-test to validate HPA thresholds (CPU 70%/mem 80%/min 2/max 5 currently TBD); confirm production CORS allowed-origins domain. | Platform Eng → SRE | **22/05** | Production go-live |
| 5 | ~~Architecture Board sign-off on Sprint 6 (Legacy Cleanup) start~~ **REVISED 18/05** — Track 2 audit confirms zero stale legacy refs in live code (commit `c44f4dc`). **New action:** Arch Board to mark Sprint 6 "DONE — no migration required" (5-min ack). | Arch Board (chair) | **23/05** (Sat) | Sprint 6 close-out |
| 6 | Long Châu BU confirmation: sample files (5 BU specs already in `docs/requirements/af/long-chau/`), output schemas, owner contact, escalation rules. **18/05 update:** Track 3 has scaffolded all 5 chains (`longchau_{tax,ewallet,revenue_cogs,cod_gsm,cash}`) + workflow templates + intake doc. All business rules raise `NotImplementedError("TBD: BU confirm ...")`. | PM → Long Châu BU lead | **23/05** (Sat) | Sprint 8 implementation start |
| 7 | Book Finance UAT team for Sprint 9: 2-week slot, ≥ 3 testers (1 tax accountant, 1 approver, 1 auditor). **18/05 update:** Track 4 shipped 44 test scenarios + masked fixtures + 5-day runbook (`docs/plans/sprint-09-uat-finance-end-to-end-plan.html` Day 1–5 section). Tester onboarding is now push-button. | PM + Finance Tax Lead | **23/05** (Sat) | Sprint 9 kickoff |
| 8 | Confirm FE team capacity for UX-stream S13/14/15: dedicated 2 FE + 1 BE for 9 weeks, NOT shared with S12 Polars work | PM + Tech Lead | **before 19/05** | Sprint 13 kickoff (otherwise UX stream stalls) |
| 9 | PO confirm S13 defaults (currently `TODO: PO confirm` in SDD): multi-tenant theming colors, Hybrid SSO with Entra fallback, approval reason 5-category + free-text ≥ 10 chars, push channels in-app + email only, telemetry 90-day retention. **18/05 update:** Track 8 scaffolded the UX foundation under these defaults (commit `9a279cc`); PO sign-off needed before continuing. | Product Owner | **before 19/05** | Sprint 13 SDD finalization |
| 10 | ~~Phase 4A–D sub-sprint SDDs (TBD)~~ **CLOSED 18/05** — 4 SDDs written by Track 11 (commit `5fd40e4`): `phase-4{a,b,c,d}-*.html`. **New action:** Architecture Board to schedule formal review of Phase 4A SDD before code start. | Platform Architect | **after Sprint 6 sign-off (item 5)** | Phase 4A kickoff |

**Newly added overnight (18/05):**

| # | Decision / blocker | Owner | Urgency | Closes |
|---|---|---|---|---|
| 11 | Bank reconciliation matching thresholds (fuzzy-match similarity %, allowed date drift days, partial-match grouping rules) — Track 5 scaffold has all 6 matchers raising `NotImplementedError("TBD: Finance confirm ...")` | Finance domain | Sprint 10 kickoff | Sprint 10 implementation start |
| 12 | Bank statement column schemas (per bank) + ERP export column schema | Finance + IT | Sprint 10 kickoff | Sprint 10 implementation start |
| 13 | Confirm production CORS allowed-origins domain (current default `https://agentops.test`) | Platform Eng + IT | Before production rollout | Sprint 9 UAT prep |

---

## Sprint status — quick-read (post-overnight)

Snapshot updated 2026-05-18 ~07:00. For full evidence, see `master-timeline-and-critical-path.html`.

| Sprint | Status | Owner | This week's exit |
|---|---|---|---|
| S0 Architecture | ✅ DONE | — | — |
| S1 MVP | ✅ DONE | Platform | — |
| S2 Post-MVP | ✅ DONE | Platform | — |
| **S2 Live FPTShop** | 🟡 95% — last mile | Platform Eng + Finance | Items 1, 2, 3 above |
| **S2L Vault→Postgres** | 🟡 code complete | Platform Eng | Item 1 |
| S3 Core Reliability | ✅ DONE | Platform | — |
| S4 Tax Recon v2 | ✅ DONE | Platform | — |
| S5 Domain Template | ✅ DONE | Platform | — |
| S6 Legacy Cleanup | 🟢 AUDIT-COMPLETE (no code change needed) | Arch Board | Item 5 (5-min ack) |
| **Production Hardening** | ✅ **100% DONE** (overnight) | Platform Eng | Item 4 (SRE load-test only) |
| S7 Multi-domain (historical) | 📦 ARCHIVED — split into S10/11/12 | — | — |
| S8 Long Châu AF | 🟡 SCAFFOLDED 15% (5 chains skeleton) | PM → Long Châu BU | Item 6 |
| S9 UAT Finance | 🟢 UAT-READY (44 tests, fixtures, runbook) | PM + Finance | Item 7 |
| S10 Bank Recon | 🟡 SCAFFOLDED 20% (SDD + 6 matchers + schema) | Finance domain | Items 11, 12 |
| S11 Multi-domain | 🟡 SCAFFOLDED 20% (registry + bus + correlator + 6 events) | Platform | After Sprint 10 + Phase 4B |
| S12 Polars | 🟡 SCAFFOLDED 20% (backend selector + benchmark harness + dual-write) | Platform | Trigger-gated (data > 500 MB) |
| **S13 UX Foundation** | 🟡 SCAFFOLDED 30% code (stack + 14 shadcn + 4 composites + 3 pages) | FE team | Items 8, 9 |
| **S14 Workflow Builder** | 🟡 SCAFFOLDED 15% code (Builder.tsx + 6 REST stubs) | FE team | After S13 |
| **S15 PWA + Admin** | 🟡 SCAFFOLDED 15% code (PWA config + offline-inbox + 4 admin stubs) | FE team | After S13 + S14 |
| Phase 4A — Schema | 🟢 SDD-COMPLETE + registry scaffold + DDL stubs | Platform Arch | Item 10 |
| Phase 4B–D | 🟢 SDDs COMPLETE | Platform Arch | After Phase 4A |

**Snapshot:** Done 7/21 (33%) → **post-overnight:** Done 9/21 (43%) (S6 audit-complete + Production Hardening) · 9 SCAFFOLDED · 1 UAT-READY · 1 ACTIVE · 1 GATED.

---

## Critical path (post-overnight)

```
S2L (1w) ─▶ Prod-Harden ✅ DONE ─▶ S6 ✅ AUDIT ─▶ Phase 4A (2w) ─▶ Phase 4B (2w) ─▶ Phase 4C (2w) ─▶ Phase 4D (2w) ─▶ S11 (4w)
                                                                                                                       │
                              S9 UAT ✅ READY ────────────────────────────────────────────────────────────────────────┤
                              S10 SCAFFOLDED ─────────────────────────────────────────────────────────────────────────┤
                                                                                                                       ▼
                                                                                                              Multi-domain LIVE
                                                                                                            (target mid-Sep 2026)

Parallel UX stream (FE-only):
S13 (4w 30%) ─▶ S14 (2w 15%) ─▶ S15 (3w 15%) = 9 weeks
   ↑ All 3 sprints scaffolded overnight; code work continues per FE capacity (Item 8)
```

**Longest chain shrunk:** Production Hardening + Sprint 6 effectively close ahead of schedule. New longest: ~13 weeks (S2L → Phase 4D → S11). Multi-domain LIVE target on track for mid-September 2026.

---

## Risks register (top 5 + 3 new from overnight)

| # | Risk | Probability | Impact | Mitigation owner |
|---|---|---|---|---|
| R1 | BI portal session re-auth requires MFA → manual ops bottleneck | Medium | High (blocks S2 Live exit) | Finance Operator + Platform Eng |
| R2 | Long Châu BU does not respond within 1 week → S8 implementation delayed | Medium-High | Medium (S8 scaffold ready, but cannot ship without BU rules) | PM — escalate to BU executive sponsor |
| R3 | FE team is 2 engineers split across UX + S12 Polars frontend wrapper → UX stream stalls | Medium | High (S13-15 delayed by 3–4 weeks) | PM — explicit resource exclusion in resource plan |
| R4 | ~~Production hardening "60%" overstated~~ **CLOSED** — confirmed 100% via Track 1 audit + 6 unit tests | — | — | — |
| R5 | ~~Phase 4 sub-sprints (A-D) have no SDDs~~ **CLOSED** — 4 SDDs in `docs/design/phase-4{a,b,c,d}-*.html` | — | — | — |
| R6 | Track 8 UX scaffold is functional but 6/7 pages still legacy; switching `AGENTOPS_UI_NEXT=true` prematurely breaks them | Medium | High (UAT regression) | Keep flag false until all 7 pages migrated; document in runbook |
| R7 | All Track 5 (Bank) matchers + Track 3 (Long Châu) chains raise `NotImplementedError` — sprint implementation cannot start without business rules | High | High | Items 6 + 11 + 12 escalation; consider parallel intake meeting |
| R8 | 4 pre-existing tests fail with `psycopg.OperationalError` (need running Postgres, from track-2l browser-pod work, not overnight) | Low (already known) | Low (test infra) | Add Postgres setup to dev-onboarding; keep these tests excluded from CI smoke until track-2l ships |

---

## Plan portfolio cleanup (no change overnight)

| Doc | New status |
|---|---|
| `sprint-07-multi-domain-orchestrator-and-performance-plan.html` | ⚠️ HISTORICAL — scope split into S10 / S11 / S12. Banner added. |
| `sprint-02-next-execution-plan.html` | ⚠️ HISTORICAL (15/05) — superseded by S2 post-MVP + S2 Live + S2L plans. Banner added. |
| `sprint-02-ac3-column-mapping-ui-plan.html` | ✅ CLOSED — AC3 UI shipped per `bfe1880` + `733cc90`. Banner added. |
| `sprint-02l-vault-postgres-migration-plan.html` | 🔗 PREREQUISITE — banner added, will close when S2 Live closes. |
| Sprint 09/10/11 (UX old numbering) | Renumbered to 13/14/15 per commit `771b807`. |

Authoritative active plans for the next 6 weeks:
- `sprint-02l-enhancement-e2e-tax-mvp-plan.html` (95% — last mile)
- `sprint-02l-vault-postgres-migration-plan.html` (prerequisite, code complete)
- `production-gap-hardening-plan.html` (✅ 100% post-overnight)
- `sprint-08-long-chau-af-reconciliation-suite-plan.html` (15% scaffolded post-overnight, gated on BU)
- `sprint-09-uat-finance-end-to-end-plan.html` (UAT-READY post-overnight)
- `sprint-10-bank-reconciliation-plan.html` (20% scaffolded post-overnight)
- `sprint-13-ux-foundation-plan.html` (30% code post-overnight)
- `sprint-phase4-first-class-agent-domain-model-plan.html` (4 SDDs ready post-overnight)
- `master-timeline-and-critical-path.html` (this board's parent)

---

## Process notes

- **Standup format:** start with reading the top 3 rows of this board; only discuss those plus blockers from yesterday. **18/05 standup:** Items 4, 5, 10 are now closed/revised; lead with Items 1–3 (S2 Live last mile) + 6 (Long Châu BU) + 11/12 (Bank schemas).
- **Closing a row:** put `~~strikethrough~~` and add date + commit hash; do not delete (keep for audit).
- **Adding a row:** new decisions go to the bottom; if urgent, re-sort.
- **Source of truth:** if a sprint plan and this board disagree, this board wins for "what's actually blocking right now"; the sprint plan wins for "what the scope of the sprint is".
