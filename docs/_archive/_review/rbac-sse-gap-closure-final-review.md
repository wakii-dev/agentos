# Conformance Closure (RBAC + SSE + Bundled Cleanup) — P5 Final Senior Review

| Field | Value |
|---|---|
| Project | Conformance Closure (Wave 1 + Wave 2 + Wave 3 + P4) |
| Plan | `docs/plans/rbac-sse-gap-closure-plan.html` (PM-locked 2026-05-20) |
| SDD | `docs/design/rbac-sse-gap-closure-sdd.html` |
| Reviewer model | `claude-opus-4-7` (Opus 4.7) |
| Review date | 2026-05-20 |
| HEAD at review | `8a5923e` (pre-P5); P5 patch commit appended below |
| Baseline | `50fa670` (handoff baseline) |
| Total commits in scope | 30 (Wave 1: 12 · Wave 2: 5+3 review · Wave 3: 6+1 review · P4: 1 · scaffolding: 1 + handoff prompt: 1) |

---

## 1. 12-Acceptance-Criteria Checklist (plan §5)

| # | Acceptance criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | 9 endpoints have auth dep; `scripts/.be-checks-allowlist.json` `entries=[]` | ✅ | `scripts/.be-checks-allowlist.json` → `"entries": []`; `node scripts/check-be-auth.mjs` → "OK — no NEW routes missing auth, no expired allowlist entries"; commit `ed5c516` wired 9 endpoints in `services/api/app.py` |
| 2 | 3 SSE endpoints with envelope + heartbeat per ADR-0005 | ✅ | `services/api/app.py:1604`, `:1631`, `:1655` — 3 `EventSourceResponse` handlers; `_SSE_HEARTBEAT_SECONDS = 25` at `:1533`; `pytest services/tests/test_sse_streams.py` → 11/11 passed |
| 3 | 3 new BE roles in `auth.py` + Keycloak; FE `admin.platform` → `platform.admin` | ✅ | `services/api/auth.py:42-44` (`workflow.publish`, `builder.finance`, `builder.tax` in `VALID_ROLES`); `infra/keycloak/realm-export.json` lines 25-27/36-38/112-141; `grep -rn "admin.platform" services/ui/src/` → 0 hits; commit `c51723c` |
| 4 | Helm: securityContext + no plaintext secrets | ✅ | `infra/helm/agentops-api/templates/deployment.yaml` — Pod + container `securityContext` block (runAsNonRoot, capabilities.drop ALL, readOnlyRootFilesystem); `infra/helm/agentops-api/templates/externalsecret-minio.yaml` using `external-secrets.io/v1`; `helm lint infra/helm/agentops-api` → 1 chart linted, 0 failed |
| 5 | ApprovalCard + SwipeableApprovalCard + useOfflineApprovals use snake_case | ✅ | `services/ui/src/types/approvals.ts` defines `ApprovalReason` `{reason_category, reason_note}`; 3 consumer files import + thread it; vitest `ApprovalCard.test.tsx` 8/8 + `offline-inbox.test.ts` 10/10 |
| 6 | LoadingSkeleton + ErrorState use intl; vi+en keys present | ✅ | `services/ui/src/components/composite/LoadingSkeleton.tsx:18` + `ErrorState.tsx:15,23`; vi.json/en.json carry `common.loading`, `common.error.title`, `common.retry` |
| 7 | SQLite fallback removed; ruff mandatory; allowlist has ADR refs (entries empty) | ✅ | `services/api/app.py` boots fails fast on missing `AGENTOPS_DB_URL`; `.gitlab-ci.yml` ruff step no longer `--exit-zero` (bare `ruff check services/`); `scripts/.ruff-allowlist.json` entries=[] with policy note |
| 8 | ADR-0005 + ADR-0006 status = Accepted | ✅ | `head -5 docs/roadmap/decisions/0005-sse-contract.md` → `**Status:** Accepted`; ADR-0006 same; both contain a `## Gap closure 2026-05-20` subsection |
| 9 | CI 4 gates mandatory pass (fe-checks, be-checks, proto-drift, ruff) | ✅ | `check-be-auth` 0 · `check-be-pagination` 0 · `check-proto-drift` 0 · `ruff check services/` 0 · `npm run check:fe` 0 |
| 10 | Senior review APPROVED · 0 P0-P2 | ✅ | This document; W1-Review + W2-Review + W3-Review all APPROVED·0 P0-P2; P5 adds zero new P0-P2 findings |
| 11 | SDD populated per wave (W1, W1-Review, W2, W2-Review, W3, W3-Review, P4, P5) | ✅ | `docs/design/rbac-sse-gap-closure-sdd.html` — every section populated; P5 subsection appended in this pass |
| 12 | PM push gate respected (no push since Wave 1) | ✅ | No `git push` invoked by any sub-agent; orchestrator has stopped at "ready to push"; remote sync deferred to PM gate |

**Summary: 12/12 ✅ · 0/12 ❌**

---

## 2. Tech Freshness (Context7 — 6 libraries)

| Library | Pinned | Installed | Latest stable | API verdict | Action |
|---|---|---|---|---|---|
| `sse-starlette` | `>=2.1.3,<3.0` | 2.4.1 | 2.4.x (current 2.x line) | OK — `EventSourceResponse(generator, ping=N, ping_message_factory=...)` + `ServerSentEvent(comment=...)` exactly match Context7 idiomatic README pattern | none |
| `FastAPI` | `>=0.110` | 0.115.2 | 0.115.x → 0.128.x available | OK — `Depends`/`StreamingResponse`/`EventSourceResponse` API surface unchanged in 0.115→0.128; no deprecated patterns in our use | none (within stable line) |
| `react-intl` | `^7.1.0` | 7.1.x | 7.x | OK — `useIntl()` + `intl.formatMessage({id})` is the current canonical pattern per FormatJS docs | none |
| `ruff` | (CI) | 0.15.13 | 0.15.x | OK — `pyproject.toml [tool.ruff.lint]` + bare `ruff check services/` is the documented current invocation (no CLI flag drift) | none |
| `external-secrets-operator` | manifest pin | `external-secrets.io/v1` | v1 (GA; v1beta1 sunset 2026-05-01) | OK — patched in W1-Review (commit `0572b9d`); `ExternalSecret` `spec` shape matches current schema | already patched |
| `anyio` | transitive | 4.13.0 | 4.x | OK — used only via sse-starlette + httpx; no direct anyio API calls; no deprecation warnings in test runs | none |

**Summary: 6/6 OK · 0 OUTDATED · 0 DEPRECATED API in shipping code.**

---

## 3. Cross-Stream Consistency

Verified that role names + auth dep names match between `services/api/auth.py`, `docs/conventions/backend-architecture.md` §5, `docs/conventions/api-contract.md` §8, ADR-0005, and ADR-0006:

- `verify_internal_token` — defined in `services/api/auth.py`, recognized by `scripts/check-be-auth.mjs` `AUTH_HINT_RE`, used by 2 `/api/internal/*` endpoints.
- `require_role("finance.tax_lead","finance.operator","finance.approver","finance.auditor","platform.admin")` allow-set for run-scoped reads — identical wording in BE conv §5, API conv §8, ADR-0006 §"Audit evidence", and `services/api/app.py`.
- `Depends(current_principal)` SSE allow-sets — identical between `app.py:1612/1638/1662`, BE conv §9 table, API conv §6 table, ADR-0005 §Endpoints table.
- FE has 0 hits for `admin.platform` (verified via grep); `platform.admin` used 6× across hook + palette + tests.
- `VALID_ROLES` (BE) vs `infra/keycloak/realm-export.json` realm roles — diff = ∅ (verified by W3 reviewer Python diff).

**P3 docs-drift patched in this P5 pass:** 4 anti-pattern entries in BE conv §2.1 + §12 and API conv §12 referenced **closed** gaps in present-tense ("4 endpoints lack ANY auth", "hardcoded minioadmin12345", "SQLite fallback", "deployment.yaml missing securityContext", "FE roles don't exist"). All struck-through with closure citation (Wave 1/2/3 commit SHAs).

---

## 4. Spot-Checks vs SDD Commit Citations

3 random SDD commit references verified via `git show --stat`:

| Commit | Claimed by SDD | `git show` confirms |
|---|---|---|
| `b368703` | W2 — new `services/api/sse_bus.py` (in-process pub-sub) | ✅ — adds `services/api/sse_bus.py`, pin `sse-starlette` in `services/requirements.txt` |
| `a55212d` | W2 — 3 SSE endpoints in `services/api/app.py` | ✅ — `services/api/app.py` "── SSE ──" block + 3 `EventSourceResponse` handlers |
| `0572b9d` | W1-Review — bump ESO ExternalSecret apiVersion v1beta1 → v1 | ✅ — `infra/helm/agentops-api/templates/externalsecret-minio.yaml` apiVersion change |

---

## 5. Findings & Patches Table

| ID | Sev | File:line | Finding | Fix commit |
|---|---|---|---|---|
| P5-R1 | P3 | `docs/conventions/backend-architecture.md` §2.1 (lines 80-89) | Present-tense reference to closed gap (`/api/inbox` lacking auth) | this P5 review (patched) |
| P5-R2 | P3 | `docs/conventions/backend-architecture.md` §12 (3 rows) | 3 anti-pattern rows referencing closed P1 gaps in present tense (4 endpoints / securityContext / minioadmin12345) | this P5 review (patched) |
| P5-R3 | P3 | `docs/conventions/backend-architecture.md` §12 (SQLite row) | Anti-pattern row referencing closed SQLite-fallback gap | this P5 review (patched) |
| P5-R4 | P3 | `docs/conventions/api-contract.md` §12 (2 rows) | 2 anti-pattern rows referencing closed gaps (4 unauth endpoints + FE↔BE role mismatch) | this P5 review (patched) |

**No P0, P1, or P2 findings.** All findings are P3 documentation-drift items, patched directly in this pass — convention docs now cite Wave 1/3 closure commits inline.

---

## 6. Independent CI / Test Outputs (post-patch)

| Gate | Command | Result |
|---|---|---|
| BE auth (CI) | `node scripts/check-be-auth.mjs` | OK · `entries=[]` |
| BE pagination (CI) | `node scripts/check-be-pagination.mjs` | OK |
| Proto drift (CI) | `node scripts/check-proto-drift.mjs` | OK · 11 prototypes match baseline |
| Ruff (CI) | `.venv/bin/ruff check services/` | All checks passed! (exit 0) |
| FE checks (CI) | `cd services/ui && npm run check:fe` | Exit 0 — lint clean, token check clean, 11/11 proto coverage |
| FE vitest | `cd services/ui && npm run test:fe -- --run` | **62 passed (11 files)** |
| SSE pytest | `.venv/bin/pytest services/tests/test_sse_streams.py -ra --timeout=30` | **11 passed** in 6.5 s |
| Endpoint auth pytest | `.venv/bin/pytest services/tests/test_endpoint_auth.py -ra --timeout=30` | **42 passed** (incl. 5 `TestWave3RoleExpansion`) |
| Full BE pytest | `.venv/bin/pytest services/tests -ra --timeout=60` | **349 passed · 28 skipped · 4 failed** |
| Helm lint | `helm lint infra/helm/agentops-api` | 1 chart linted, 0 failed |

The **4 BE failures** are pre-existing on the Wave-1 HEAD baseline (zero regression introduced by Waves 1–3 or P4 or P5):

- `services/tests/test_live_fetch.py::test_fetch_tax_sources_cqt` — live CQT portal unreachable in sandbox.
- `services/tests/test_ma5_ui_alignment.py::test_no_stale_an_tam_in_plan` — stale MA-5 plan text fixture archived by W3.1 commit `b301921`.
- `services/tests/test_ma5_ui_alignment.py::test_no_stale_an_phuc_in_plan` — same.
- `services/tests/test_perf_backend.py::test_dual_write_parity` — `pyarrow` module not installed in the venv.

These match the W1-Review / W2-Review / W3-Review baselines exactly.

---

## 7. Commit List (30 commits since `50fa670`, grouped by wave)

**Scaffolding + handoff (2):**
- `811b403` docs(design): scaffold SDD for RBAC+SSE gap closure (wave-1/2/3/p4/p5 anchors)
- `01d1b06` docs(_handoff): resume prompt for Conformance Closure (Wave 2 onwards)

**Wave 1 — Streams A · E · F · G · H (12):**
- `67cdcda` feat(ui/i18n): move hardcoded VN strings in LoadingSkeleton + ErrorState to intl (Stream W1-G)
- `d47d1a8` docs(design): SDD W1-G subsection
- `ca94d0a` feat(infra/helm): harden agentops-api with securityContext + ExternalSecret for MinIO creds (Stream W1-E)
- `f5aae19` docs(design): SDD W1-E subsection
- `e009f13` feat(ui/approvals): migrate to {reason_category, reason_note} snake_case (Stream W1-F)
- `634f7a7` test(ui/approvals): update existing tests + add offline migration test (W1-F)
- `12f550c` docs(design): SDD W1-F subsection
- `ed5c516` feat(api): wire auth on 9 unauth endpoints (Stream W1-A)
- `ae3cdf3` chore(api,ci): remove SQLite fallback + flip ruff to mandatory (Stream W1-H)
- `e4a9759` docs(design): SDD W1-A+H subsection
- `0572b9d` fix(infra/helm): bump ESO ExternalSecret apiVersion v1beta1 → v1 (W1-Review patch)
- `d787ffb` docs(design): SDD W1-Review subsection

**Wave 2 — Stream B SSE (8):**
- `b368703` feat(api/sse): in-process pub-sub bus for ADR-0005 fan-out
- `a55212d` feat(api): 3 SSE endpoints (runs/approvals/run-events) per ADR-0005
- `cf0a9b9` test(api/sse): envelope + heartbeat + Last-Event-ID + auth
- `744564c` docs(conventions): API §6 + BE §9 — real SSE examples
- `a626410` docs(design): SDD W2 subsection
- `b26d2be` fix(api/sse): single datetime.now snapshot in _utc_now_iso (W2-Review)
- `979d02e` docs(helm/agentops-api): comment SSE single-replica invariant on replicaCount (W2-Review)
- `e2c1fc2` docs(design): SDD W2-Review subsection

**Wave 3 — Stream C role expansion (7):**
- `37ede7c` feat(api/auth): add workflow.publish + builder.{finance,tax} roles to closed-set enum
- `82662cd` feat(infra/keycloak): seed workflow.publish + builder.{finance,tax} roles in realm
- `c51723c` refactor(ui/rbac): rename admin.platform → platform.admin to match BE canonical
- `06e1d11` test(api,ui): cover new roles + renamed admin role + regression guards
- `2e51714` docs(adr-0006): close FE↔BE role reconciliation gap
- `0949f4b` docs(design): SDD W3 subsection — Stream C closure
- `3550b00` docs(design): SDD W3-Review subsection

**P4 — Allowlist retire + ADR close (1):**
- `8a5923e` docs(roadmap): P4 — close ADR-0005 + ADR-0006 gaps + retire allowlist

**P5 — Final senior review (this pass — will add 1 patch commit):**
- (P5 docs drift patch — see "Findings & Patches" §5 above)

---

## 8. Verdict & Push-Readiness

> **VERDICT: APPROVED · 0 P0–P2 findings remaining.**
>
> 12/12 plan acceptance criteria ✅. 6/6 tech-freshness OK. Cross-stream consistency verified. 4 P3 docs-drift items patched in this pass.

**Push-readiness flag: GREEN.**

PM may push `main` (30 commits ahead of `50fa670`). All CI gates pass; helm lint passes; full BE suite shows zero regression vs the pre-Wave-1 baseline (4 failures are pre-existing and unrelated to any commit in scope).

---

## 9. Notes for the PM push step

- Push command (when PM authorizes): `git push origin main`.
- Post-push: revisit deadlines on ADR-0005 + ADR-0006 are now `2026-08-19` (90-day regular cycle, restored after gap closure).
- Allowlist `scripts/.be-checks-allowlist.json` is empty; if any future endpoint regresses, `check-be-auth.mjs` will fail the BE-checks CI gate immediately.
- The 4 pre-existing BE pytest failures are tracked outside this project (MA-5 fixture archival, missing pyarrow, live CQT portal).
