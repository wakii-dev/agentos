# Conventions — Single Rule Layer

This folder holds the four canonical convention documents that every contributor (human or sub-agent) must read before touching code in this repository. Each document is the **single source of truth** for its domain. Anywhere else that mentions the same rule (Kiro steering files, global `CLAUDE.md`, in-code comments, plans, SDDs) is a non-canonical pointer that must defer to the files listed here.

The Roadmap Reset (W2.1) consolidated three drifting FE rule sources into one canonical FE doc + two thin pointers; this README is the entry point that keeps that consolidation honest going forward.

---

## 1. Source priority + deviation process

### Source priority (FE rules — applies analogously to BE / API / UX)

When two locations disagree, the higher-priority one wins.

| Priority | Location | Role |
|----------|----------|------|
| 1 (canonical) | `docs/conventions/frontend-architecture.md` | Single source of truth. All FE rule reasoning lives here. |
| 2 (pointer) | `.kiro/steering/rules.md` §3.7 | FE rules now live in the single consolidated rule file (`inclusion: always`, §3.7); it defers to the canonical doc above. |
| 3 (pointer) | `~/.claude/CLAUDE.md` (global workflow) | References this folder; does not redefine FE rules. |

The same priority pattern applies to the other three convention docs (BE / API / UX): the file in this folder is canonical; any other mention is a pointer.

### Deviation process

If you need to deviate from a convention rule:

1. Open an ADR in `docs/roadmap/decisions/` using the template `0001-adr-template.md` (e.g. `0007-<short-title>.md`).
2. Tag the ADR with the affected convention area: `[fe-architecture]`, `[be-architecture]`, `[api-contract]`, or `[ux-design-system]`.
3. Get approval from the Technical Architect (senior-architect reviewer, model cao nhất đang có — `.kiro/steering/rules.md` §8).
4. Update the canonical convention doc in the same PR if the deviation becomes permanent.
5. Link the ADR in the PR description so reviewers can verify scope.

Do **not** edit the consolidated rule file (`.kiro/steering/rules.md`, `CLAUDE.md`) without first updating the canonical doc in this folder.

---

## 2. Conventions index

| Convention | File | 1-line summary | Owner role | Last reviewed |
|------------|------|----------------|------------|---------------|
| Frontend Architecture | [`frontend-architecture.md`](./frontend-architecture.md) | React 19 / Tailwind 4 / shadcn rules + semantic tokens + a11y for `services/ui` (316+ lines, canonical) | FE Lead | 2026-05-20 (W2.1-D) |
| Backend Architecture | [`backend-architecture.md`](./backend-architecture.md) | FastAPI + Temporal + Postgres patterns extracted from `services/api/` + `services/runtime/` (≥250 lines, new W2.1-A) | BE Lead | 2026-05-20 (W2.1-A) |
| API Contract | [`api-contract.md`](./api-contract.md) | REST envelope + SSE envelope (ADR-0005) + approval reason shape (ADR-0002) (≥150 lines, new W2.1-B) | API Lead | 2026-05-20 (W2.1-B) |
| UX Design System | [`ux-design-system.md`](./ux-design-system.md) | Theming (`data-theme` × `data-tenant`, ADR-0003) + prototype contract + multi-tenant brand tokens (≥200 lines, new W2.1-C) | UX Lead | 2026-05-20 (W2.1-C) |

---

## 3. Pre-commit hook + CI gates

Convention enforcement runs in three layers — **CONFORMANCE GATE fully active since 2026-05-20 W4.1 (all three conformance jobs mandatory; legacy violations gated through an allowlist with expiring entries).**

### 3.1 CI gate matrix (`.gitlab-ci.yml`)

| Job | What it checks | Mandatory? | Enforcement phase |
|-----|----------------|------------|-------------------|
| `fe-checks` | `npm run check:fe` (lint + tokens + proto coverage) + `npm run test:fe` on `services/ui/**`. Respects `scripts/.fe-checks-allowlist.json`. | mandatory (no `allow_failure`) | active since W2.1 |
| `be-checks` | `ruff check services/ --select E,F,W,I --exit-zero` + fast `pytest` subset + `check-be-auth.mjs` + `check-be-pagination.mjs` on `services/api/**`, `services/runtime/**`, `services/tests/**`. Respects `scripts/.be-checks-allowlist.json`. | mandatory (no `allow_failure`) | warn since W2.2 → mandatory in W4.1 |
| `conformance-gate` | SoT / convention / RBAC-drift **AST guards** (blocking): `test_sot_guard` (no `os.environ` outside config; no new `_*_ROLES` route tuples; no vertical-keyed catalog dicts) + `test_config_sot_p5_clean` (single config home) + `test_rbac_role_reconciliation` (realm ↔ `VALID_ROLES` ↔ prod-template lock-step) + `test_rbac_matrix` (matrix ⊆ VALID_ROLES, admin-floor). Fast + DB-free. Deviation → ADR + the guard's explicit allowlist. | mandatory (no `\|\| true`) | hardened to **blocking 2026-06-07** (was warn-only inside `be-checks`' pytest subset) |
| `proto-drift-check` | SHA-256 diff of `docs/prototypes/*.html` vs `docs/prototypes/.baseline.json`. Accept drift via re-baseline + ADR (no allowlist). | mandatory (no `allow_failure`) | warn since W2.2 → mandatory in W4.1 |
| `phase4-postgres-contract` | Phase 4A Postgres contract tests against a real Postgres 16 service container | mandatory on `Phase 4B` MRs (configure in GitLab project settings) | active pre-reset |
| `pages` | Builds the docs site (this repo's GitLab Pages output) | mandatory on `main` for doc changes | active pre-reset |

### 3.2 Pre-commit hook (local)

The hook source lives at `scripts/hooks/pre-commit` (tracked). Install it once after cloning:

```bash
bash scripts/install-pre-commit.sh
```

The hook runs three steps, fast-failing:

1. `npm run check:fe` inside `services/ui/` — **only when** `services/ui/**` files are staged.
2. `ruff check services/ --select E,F,W --exit-zero` — warn-only locally (skipped if `ruff` not installed; CI is the source of truth).
3. `node scripts/check-proto-drift.mjs` — fails the commit on prototype drift.

Bypass once (not recommended): `git commit --no-verify`.

### 3.3 Prototype drift workflow

`docs/prototypes/.baseline.json` is the canonical SHA-256 baseline. To accept legitimate drift:

1. Author an ADR in `docs/roadmap/decisions/` describing the prototype change and its consumers.
2. Run `node scripts/check-proto-drift.mjs --baseline` to refresh the file.
3. Commit the prototype change **and** the updated `.baseline.json` in the same PR; link the ADR.

For a one-shot bypass (escape hatch, audited), set `ALLOW_DRIFT=1`.

### 3.4 Deviation process recap

When a CI gate flags a real deviation that you want to accept:

1. Author an ADR in `docs/roadmap/decisions/` (see §1 above) describing the deviation and its cleanup path.
2. Link the ADR in the merge request description (`.gitlab/merge_request_templates/Default.md` enforces the checkbox).
3. If the deviation becomes permanent, update the canonical convention doc in the same PR.

### 3.5 Allowlist policy

Two JSON allowlists let the mandatory gates ship without rewriting legacy code on day one:

- `scripts/.fe-checks-allowlist.json` — consumed by `scripts/check-fe-tokens.mjs`.
- `scripts/.be-checks-allowlist.json` — consumed by `scripts/check-be-auth.mjs` and `scripts/check-be-pagination.mjs`.

**Schema** (every entry):

```json
{
  "file": "services/api/app.py",
  "rule": "be-auth/missing-depends",
  "reason": "Why this specific deviation is acceptable (one line).",
  "adr_ref": "docs/roadmap/decisions/0006-rbac-matrix.md",
  "expires": "2026-07-19"
}
```

The BE allowlist additionally carries `endpoint: "METHOD /path"` for `be-auth/missing-depends` and may carry `param` / `lineno` for `be-pagination/forbidden-param`. The FE allowlist matches by `(file, rule)` keyed on the repo-root-relative path.

**Rules**:

1. **Specificity** — each entry MUST name a concrete `file` + `rule` (BE: + `endpoint`). No wildcards. No `rule: "*"`. No directory-level entries.
2. **ADR required** — every entry MUST point to an ADR (existing or new) that explains the deviation and the cleanup plan. Reuse of an existing ADR is preferred when the deviation belongs to the same class (e.g., all ADR-0006 RBAC gaps share `0006-rbac-matrix.md`).
3. **Expiry 60 days** — default `expires` is +60 days from the entry's add date. Longer expiries require explicit approval in the ADR's "Alternatives Considered" section.
4. **Expired entries fail CI** — once `expires < today`, the gate exits non-zero. There is no grace period. This is the forcing function for legacy cleanup. To extend, update the ADR (revise the PM revisit deadline) and bump `expires`.
5. **Adding to the allowlist** is itself a deviation — open or extend an ADR in the same MR, link it in the description, and reference it in the entry's `adr_ref`.
6. **Prototype drift has no allowlist** — accepting drift requires re-baselining via `node scripts/check-proto-drift.mjs --baseline` plus an ADR; this gives every drift its own explicit audit trail.

**Inspecting the allowlist** — each enforcer supports `--show-allowlist` to print active entries with days-until-expiry:

```bash
node scripts/check-fe-tokens.mjs --show-allowlist
node scripts/check-be-auth.mjs --show-allowlist
node scripts/check-be-pagination.mjs --show-allowlist
```

**Current entries (W4.1 baseline)**:

| Allowlist | Entries | Rule(s) | ADR |
|-----------|---------|---------|-----|
| `scripts/.fe-checks-allowlist.json` | 0 | — | — |
| `scripts/.be-checks-allowlist.json` | 9 | `be-auth/missing-depends` | ADR-0006 (4 original gap endpoints + 5 W4.1-discovered, see ADR §Newly identified gaps (W4.1)) |

---

## 4. ADR cross-index

Architecture Decision Records live in `docs/roadmap/decisions/`. They codify decisions that span pillars; the convention docs above reference them by ID.

| ADR | File | 1-line summary |
|-----|------|----------------|
| ADR-0001 | [`0001-adr-template.md`](../roadmap/decisions/0001-adr-template.md) | Canonical template for all future ADRs (status, context, decision, consequences, alternatives, implementation tasks). |
| ADR-0002 | [`0002-approval-reason-schema.md`](../roadmap/decisions/0002-approval-reason-schema.md) | Approval reason payload locked to `{reason_category, reason_note}` (Pillar 03 + 04 cross-cut). |
| ADR-0003 | [`0003-theming-contract.md`](../roadmap/decisions/0003-theming-contract.md) | Theming = `data-theme="light\|dark"` × `data-tenant="frt\|fptshop\|longchau"` × semantic tokens. |
| ADR-0004 | [`0004-telemetry-infrastructure.md`](../roadmap/decisions/0004-telemetry-infrastructure.md) | OTel SDK → OTLP Collector → Tempo / Loki / Mimir / Grafana on Ceph S3. |
| ADR-0005 | [`0005-sse-contract.md`](../roadmap/decisions/0005-sse-contract.md) | SSE endpoints, envelope shape, reconnect + heartbeat policy (BE gap auto-locked). |
| ADR-0006 | [`0006-rbac-matrix.md`](../roadmap/decisions/0006-rbac-matrix.md) | RBAC roles, principal source (Keycloak JWT), endpoint-to-role mapping. |

---

## 5. References

- Plan: [`docs/plans/roadmap-reset-master-plan.html`](../plans/roadmap-reset-master-plan.html) §5 (Stream B item 7 — 3-source FE reconciliation), §6 W2.1 (Conventions full)
- SDD: [`docs/design/roadmap-reset-master-sdd.html`](../design/roadmap-reset-master-sdd.html) §W2.1-D (this reconciliation)
- Global workflow: `~/.claude/CLAUDE.md` (plan-first → DAG → senior review)
- Pillar 03 (FE/UX) and Pillar 04 (Runtime) consume these conventions: [`docs/roadmap/pillars/`](../roadmap/pillars/)
