# rules-global-gitlab-tracker — Stage 1: labels (T-2) + migration script & dry-run (T-3)

> Spec: `docs/specs/rules-global-gitlab-tracker.html` · Date: 2026-10-30 · Project: `frt-public-projects/aix-bo/agentos` (id 14662, GitLab 18.11 EE)
> Label vocabulary = global rules **G10** (`kind::` / `P1-3` / `status::` / `area::`) — it supersedes the spec's older `type::/sev::` wording in R-2 (spec R-2 text still needs updating).

## Files

| File | Role |
|---|---|
| `scripts/gitlab/labels.json` | label set (39) + milestones (2) + `area_map` (Area cell → one `area::` label) |
| `scripts/gitlab/ensure_labels.py` | idempotent create/update; `--check` read-only drift check; also hosts the `GitLab` client (`glab api`, pinned to this project, backoff + full jitter on 429/5xx/network) |
| `scripts/gitlab/td_to_issues.py` | ledger + tracker → issues; `--dry-run` (default) / `--apply` / `--verify`; `--offline` = dry-run without reading GitLab |
| `services/tests/test_gitlab_td_migration.py` | 32 unit tests (no network; runs the real `secret-scan.sh` on a synthetic key) |

## T-2 — done for real

- `ensure_labels.py` run: **39 labels created + 2 milestones** (`backlog`, `rules-global-gitlab-tracker`). Re-run: create=0 update=0; `--check` exit 0.
- Label scopes are single-valued per issue (one `kind::`, one `status::`, one `area::`) — scoped labels are exclusive on EE.

| Label | Color | Description |
|---|---|---|
| `kind::bug` | #d9534f | Defect: behaviour differs from spec/contract |
| `kind::feature` | #428bca | New capability or spec task |
| `kind::tech-debt` | #8e44ad | Known debt (migrated from or replacing docs/techdebt/TECHDEBT.md) |
| `kind::chore` | #7f8c8d | Ops / housekeeping / pending decision, no product behaviour change |
| `kind::spike` | #f0ad4e | Time-boxed investigation |
| `P1` | #c0392b | Soon: security / robustness (a real P0 incident is filed as kind::bug P1) |
| `P2` | #e67e22 | Smell / architecture / performance |
| `P3` | #95a5a6 | Polish |
| `status::todo` | #bdc3c7 | Board column: not started |
| `status::doing` | #3498db | Board column: in progress (incl. partially done) |
| `status::review` | #9b59b6 | Board column: MR open / waiting for review |
| `status::blocked` | #e74c3c | Board column: blocked or deferred; the issue states WHY (Blocked by #n or a named external wait) |
| `area::api` | #0e8a16 | services/api (FastAPI core, routes, auth/RBAC) |
| `area::worker` | #0e8a16 | services/runtime outside ai/ (Temporal worker, workflow, activities, skills) |
| `area::ai` | #0e8a16 | services/runtime/ai (LLM gateway, composer, intent, synth) |
| `area::guard` | #0e8a16 | Content guard + guard policy (services/runtime/ai/guard) |
| `area::ui` | #0e8a16 | services/ui-v2 Portal |
| `area::bff` | #0e8a16 | services/bff token handler |
| `area::edge-gateway` | #0e8a16 | services/edge-gateway (Rust) |
| `area::cowork` | #0e8a16 | apps/cowork (Tauri host) + apps/cowork-extension |
| `area::devices` | #0e8a16 | Device execution domain (runtime/devices, device jobs, write approvals) |
| `area::infra` | #0e8a16 | Helm, cluster, CI/CD, docker, ingress, GPU, config/env |
| `area::keycloak` | #0e8a16 | Keycloak realm, SSO, identity provisioning |
| `area::kb` | #0e8a16 | Knowledge base + KB chat + FAQ |
| `area::teach` | #0e8a16 | Dạy việc (teach flow, wizard, compose) |
| `area::contracts` | #0e8a16 | contracts/ schemas, codegen, naming-map |
| `area::connectors` | #0e8a16 | MCP, tools, connectors, integrations, notify |
| `area::db` | #0e8a16 | Postgres schema + migrations |
| `area::etl` | #0e8a16 | ETL v2 -> v3, data migration |
| `area::tenancy` | #0e8a16 | Multi-tenant isolation (RLS, tenant_id) |
| `area::security` | #0e8a16 | Secrets, redaction, security hardening |
| `area::governance` | #0e8a16 | Approvals, delegation, audit, RAI |
| `area::observability` | #0e8a16 | Metrics, OTel, dashboards, performance |
| `area::test` | #0e8a16 | Test suites, harness, E2E lanes, fixtures |
| `area::eval` | #0e8a16 | Golden / bake-off evaluation |
| `area::tooling` | #0e8a16 | scripts/, hooks, guardrails, dev process |
| `area::deps` | #0e8a16 | Dependency versions / upgrades |
| `area::docs` | #0e8a16 | Specs, ADRs, guides, runbooks |
| `area::misc` | #0e8a16 | Area not mappable from the source row (see the issue body for the original text) |

Milestones: `backlog` (default for every migrated issue until a spec claims it) · `rules-global-gitlab-tracker` (this spec). One milestone per other open spec was **not** created — left for each spec owner (avoids guessing which of ~100 specs are "open").

## Mapping decisions (Autonomous Decisions — copy into spec §Design)

**Area map** (`labels.json` › `area_map`): lower-case the Area cell, take the part before the first `(`, split on `/ + · , &` and spaces. First token that maps to a non-generic area wins; generic containers (`runtime`, `apps`, `services`, `ai`, `infra`) only win when nothing more specific is present, and then the innermost one wins (`runtime/ai` → `ai`, `runtime` → `worker`, `infra/keycloak` → `keycloak`, `ai/teach` → `teach`, `api/ui` → `api`). Head maps nothing → substring `text_rules` over the whole cell (e.g. `` `_op_grounding.py` `` → `ai`, `.tsx` → `ui`) → fallback `area::misc`. Key token groups: `runtime/worker/workflow/activities/executor` → worker · `ai/intent/llm/show-me` → ai · `ui/ui-v2/ux/marketplace/parity` → ui · `cowork/cowork-extension/extension/host` → cowork · `migrations/db` → db · `etl/etl_v2/data` → etl · `mcp/tools/integrations/connectors/notify/gateway` → connectors · `test/e2e/fixture/harness` → test · `helm/kind/ci/devops/config/ops/release` → infra · `audit/approvals/governance` → governance · `perf/metrics/obs` → observability. The original Area string is always kept in the issue body. Tracker items: area from the title via `text_rules`, the whole row only when the title maps nothing.

**Priority:** Sev `P1/P2/P3` → same label; `**P0**` (2 rows) → `P1` + body note (G10: P0 is not debt). Tracker items → `P2` (tracker has no severity).

**Status:** `Open` → `status::todo` · `In-progress` / `Phần…` (partial) → `status::doing` · `Deferred` → `status::blocked` + body note "Deferred ⇒ blocked, waiting on B / the condition in the original Status" (no extra free-form label, per G10) · `Done…` (incl. `**Done…**`, `Done**`) → issue created, closing note with the original Status text as evidence, then closed (no `status::` label). Unknown → `status::todo` + note (0 rows today).

**Kind:** TD rows → `kind::tech-debt`. Tracker §2/§3 → `kind::feature`, §4 → `kind::bug`, §5 OQs → `kind::chore` + `status::blocked` (waiting on B). Rows already ✅ are not migrated (nhật ký §6 stays as history).

**Idempotency:** title prefix `TD-NNNN · ` / `TRK · <key> · ` (key e.g. `S3-T-30`, `S5-OQ-39`, `S2-1g-2` for a repeated id); existing issues are listed (`state=all`, all pages) and skipped. **Not set:** assignee (spec OQ-3 still open) — G10 wants one; decide before `--apply`.

**Secret scan:** every title+body+closing note is written to a temp file and scanned with `scripts/secret-scan.sh` (batches of 200); a BLOCK ⇒ that item is skipped and listed. If the scanner exits 1 but no file can be attributed, the run aborts.

## T-3 — dry-run result (`td_to_issues.py --dry-run`, read GitLab: 0 existing issues)

```
{
 "ledger_rows": 1446,
 "ledger_parse_failures": [
  [
   204,
   "9 cells, expected 8"
  ],
  [
   352,
   "12 cells, expected 8"
  ]
 ],
 "tracker_items": 76,
 "tracker_stats": {
  "mojibake_fixed": 16,
  "done_skipped": 9,
  "covered_by_td_issue": 15,
  "log_row_outside_s6": 8,
  "s3_row_foreign_id": 24,
  "duplicate_row": 25
 },
 "unrecognised": [],
 "secret_scan_blocked": [],
 "already_on_gitlab": 0,
 "to_create": 1522,
 "counts": {
  "kind": {
   "kind::tech-debt": 1446,
   "kind::feature": 62,
   "kind::chore": 14
  },
  "priority": {
   "P2": 703,
   "P3": 669,
   "P1": 150
  },
  "state": {
   "status::todo": 852,
   "closed": 580,
   "status::blocked": 45,
   "status::doing": 45
  },
  "area": {
   "area::worker": 308,
   "area::api": 250,
   "area::test": 210,
   "area::ui": 141,
   "area::infra": 124,
   "area::cowork": 93,
   "area::ai": 76,
   "area::teach": 42,
   "area::docs": 32,
   "area::eval": 29,
   "area::connectors": 25,
   "area::db": 23,
   "area::tooling": 23,
   "area::bff": 17,
   "area::contracts": 16,
   "area::etl": 16,
   "area::keycloak": 13,
   "area::security": 12,
   "area::devices": 12,
   "area::misc": 12,
   "area::governance": 10,
   "area::kb": 9,
   "area::guard": 8,
   "area::observability": 7,
   "area::deps": 6,
   "area::edge-gateway": 4,
   "area::tenancy": 4
  }
 }
}

```

- **1522 issues would be created**: 1446 TD (580 then closed) + 76 tracker (62 feature, 14 chore). Ledger has **1448** `| TD-` rows (spec said ~731 — stale).
- **Secret-scan skipped:** none (0 BLOCK across 1522 bodies).
- **Rows that failed to parse (`--apply` refuses until fixed):**
  - `docs/techdebt/TECHDEBT.md:204` **TD-0175** — 9 cells: a real extra column (a "**Trigger: …**" cell between Fix and Status). Fix: merge it into the Fix cell.
  - `docs/techdebt/TECHDEBT.md:352` **TD-0323** — 12 cells: unescaped `|q|`, `|faq|` (set-size notation) in the Fix cell outside backticks. Fix: escape as `\|q\|` or wrap in backticks.
- **tracker.md is damaged by bad merges** (found while parsing; worth its own fix before T-4 freezes it): §2 and §3 are duplicated (second copy at lines ~111–264 with cp1252 mojibake such as `âœ…` — 16 runs repaired in memory), a §6 log row `2026-10-28 W1-02…` is pasted into 8 tables (skipped), 24 §2 rows sit inside §3 "Chặng 1b" (skipped as foreign ids), 25 duplicate rows collapsed (first = newest wins), 15 rows only point at TD ids (covered by the TD issues), 9 ✅ rows skipped.
- 10 rendered samples: in the dry-run output (TD open/closed/deferred, TRK feature, TRK chore). Example body:

```
**TD-0008** · Sev `P2` · Ngày 2026-07-07 · Area `api`
> Status gốc **Deferred** ⇒ `status::blocked` (chờ quyết định B / điều kiện nêu trong Status gốc).
- **Nguồn:** MR !349 (pre-commit warning)
- **Status gốc:** Deferred — …
### Mô tả … ### Fix đề xuất …
---
_Migrated from `docs/techdebt/TECHDEBT.md` (row TD-0008, line 37) on 2026-10-30._
```

## Verification run

- `ensure_labels.py` ×2 + `--check` → exit 0 (labels now 39, missing 0).
- `pytest services/tests/test_gitlab_td_migration.py` (PG harness :5434, mutex) → **32 passed**.
- `ruff check scripts/gitlab services/tests/test_gitlab_td_migration.py` → clean. LOC: td_to_issues 456, ensure_labels 151, tests 208.

## Next (not done here)

1. Fix TD-0175 / TD-0323 rows; decide assignee (OQ-3); optionally repair tracker.md duplication.
2. `td_to_issues.py --apply` (~1522 creates + 580 close/notes ≈ 2700 writes at 0.3 s pause ≈ 15–25 min; resumable — re-run skips what exists) → writes `docs/techdebt/td-issue-map.json`.
3. `td_to_issues.py --verify` → exit 0; re-run `--apply` → created=0. After MR !97/!98 merge, re-run `--apply`.
