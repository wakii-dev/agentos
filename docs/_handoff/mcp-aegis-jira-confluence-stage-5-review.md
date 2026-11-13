# mcp-aegis-jira-confluence — Stage 5 review (SR-10.1 1.6.0 · R-19 / R-20 · T-11)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` (§Reviewer Log Pass 3 — 2026-10-27) · branch
> `feat/sr10-jira-group` (uncommitted) · reviewer = senior architect, self-patching (rules.md §8.2/§8.8, §13).
> Input: `docs/_handoff/mcp-aegis-jira-confluence-stage-5-group-done.md`. Every claim below was re-checked on the
> live code, not taken from the handoff. No commit / push / deploy; Playwright on kind NOT run (owner's call).

## Verdict

**SẴN SÀNG commit — 0 P0 · 0 P1 · 2 P2 (1 patched, 1 for the orchestrator) · 3 P3 (ledgered).**
Scope R-19/R-20 is ✅ at unit + golden level (13 golden cases × 2 tenants, evaluator checks, pack-shape asserts);
the kind E2E (3 new Playwright cases) is still owed by the orchestrator, so T-11 stays 🔄.

## Hard checks (live code)

| # | Check | Result |
|---|-------|--------|
| a | Every L3 write guard ⊇ every top-level conjunct of the approval guard (`mcp_gate._enforces` + `guard_algebra.guard_conjuncts`, with `_decided_before`) | approval = 5 conjuncts; `s04a`, `s04b`, `s04c`, `s04d`, `s05a`: `enforced_approval_upstream` True, `A ⊆ W` True, each +1 own conjunct; `s02a/s02c/s02d` are ancestors of `s03` |
| b | R-20: nothing requested ⇒ approval skipped AND the degrade reason is the new sentence | approval conjunct `(jira_group or jira_project or space_key or doc_group)` false ⇒ skipped; comment skipped, `unless` false, no `cases.when` true ⇒ default reason "Chưa cấp quyền nào: … group Jira, project Jira, space Confluence hay group Tailieu." — both with and without a ticket (golden `sr10_nothing_requested`, evaluator assert) |
| c | Already-in-group reads the real field; fixtures use a group the user HAS for the stop and one they do NOT have for the grant | contract `jira_get_user_access.output_schema.groups: array<string>|null`; mock 90001/90002 ∈ {`jira-software-users`, `tads-members`}, `dx-members` nobody. Stop cases use `tads-members` (golden 90002, Playwright 90001, evaluator `member`); grants use `dx-members` ✓ |
| d | `jira_add_user_to_group` params vs contract + library | `{group, username}` = contract `required`, `group` maxLength 255 = form `max_length` 255, username pattern = employee code; library `mcp_jira_admin_jira_add_user_to_group` inputs identical ✓ |
| e | Approval payload | `why` names Jira group / Jira project+role / Confluence space+group / Tailieu with `\|\| 'không yêu cầu'`, plus current Jira + Confluence groups ✓ |
| f | Comment body mentions group | `Jira: group '${jira_group?}', project ${jira_project?}, …` + audit ref re-pointed to `s04d` ✓ |
| g | `degrade_when_skipped.unless` | `not issue_key and <full approval guard>` (= `ok`), asserted in `test_declared_degrade_branches` ✓ |
| h | `required_with` | unchanged: `project_key`/`issue_type` ← `issue_key`, `group` ← `space_key`; `jira_group` / `jira_project` / `jira_role` none (empty role handled by R-16 case) ✓ |
| i | Stage-2 draft regeneration + finish | `sim_sr10.py check` on the current draft: `steps identical: True \| inputs identical: True`; `_dwf_finish_support._finished()` vs disk: **0/14 packs differ** (`git status`: only the 3 W6 files) ✓ |
| j | Playwright strings exist in the pack | labels "Group Jira cần add", "Project Jira cần cấp quyền"; sentences `ALREADY_IN`, `NOTHING` byte-equal to pack `cases[].reason` / default `reason` with `${username}`=90001, `${jira_group}`=tads-members ✓ |
| k | Guide §4b ↔ pack | version 1.6.0 (3 mentions; the one remaining "1.4.0" is the honest note that form/approval screenshots are older), labels, both stop sentences, mock data (`dx-members` nobody, 90001/90002 in `jira-software-users` + `tads-members`) ✓ |

Boundary (§8.5): bindings row ↔ generator ↔ draft ↔ overlay ↔ finished pack ✅ · pack guard ↔ `guard_algebra` ↔ `mcp_gate` ✅ ·
pack params ↔ `jira-admin.json` contract ↔ library ✅ · pack sentences ↔ golden `run.error` ↔ Playwright constants ↔ guide ✅ ·
`mcp-tool-contracts.html` regenerated and `test_mcp_tool_contracts_doc` green ✅.

## §13 answers

(a) Symptom patches / special cases: **no** — the two new conjuncts are generic guards (Governance + Validation tier) reading
the real read-step output; no per-case `if`, no mock-only branch. (b) Drift beyond R-19/R-20: **no** — 12 changed files all
trace to R-19/R-20/T-11; no new flag/endpoint/tab. (c) Unconfirmed symbols: **none** — `groups[]`, `jira_add_user_to_group`
params, `s04d_grant_user_access.audit_ref` all verified in contracts/mock/library. (d) Module canon: **yes** — structural
change went through bindings → `build_pack` → draft → overlay → `--finish`; guards keep the `X and G` shape; tests sit beside
the module's own tests in the same style.

## Findings

| Sev | Where | Finding | Action |
|-----|-------|---------|--------|
| P2 | spec OQ-4, R-4 | OQ-4 still said "Chốt: vai trò project; `jira_add_user_to_group` không nằm trong allow_tools" — contradicts R-19 + Changelog (doc ↔ code gap, §1.10) | **Patched**: OQ-4 gained the 2026-10-27 extension (date → 2026-10-27); R-4 points to R-19 |
| P2 | `docs/project/tracker.md` 0a.3 + Nhật ký | No 1.6.0 / R-19 / R-20 / T-11 line yet (§1.10 requires it in the same commit) | Orchestrator, when closing T-11 after Playwright; not blocking |
| P3 | approval guard / AD-7 | Found account with `groups` null/missing ⇒ tristate `None` ⇒ approval kept (as AD-7 says), but after the human approves every write evaluates the same guard strictly ⇒ `GUARD_UNEVALUABLE`, run fails — approval effort wasted. Real aegis always returns `groups[]` (T-0 probe) | TD-2119 |
| P3 | "already in" conjunct | Exact string match: `DX-Members` ≠ `dx-members` ⇒ phiếu + duplicate add (no-op upstream) | TD-2120 |
| P3 | AD-7 mixed request | Already in the Jira group but also asking Confluence/role ⇒ whole request stops (same rule as R-5). Design decision for B | TD-2121 (Deferred) |

Not raised: `jira_group` has no input `pattern` mirroring the contract's `^[^/\\?#%]+$` — same as every other SR-10.1 input
(readiness only checks `required_with`), so it is module canon, not a regression.

## Patches made by the reviewer (docs only — no code/test change was needed)

- `docs/specs/mcp-aegis-jira-confluence.html`: OQ-4 row extended; R-4 cross-ref to R-19; §Reviewer Log **Pass 3 — 2026-10-27** appended.
- `docs/techdebt/TECHDEBT.md`: TD-2119, TD-2120, TD-2121.
- this file.

## Test output (real)

```
$ source tmp/test-env.sh && .venv/bin/python -m pytest -n 0 -q -p no:cacheprovider \
    services/tests/test_s3_w6_golden.py services/tests/test_s3_w6_pack.py services/tests/test_s1_w6_pack.py \
    services/tests/test_s1d_finish.py services/tests/test_mcp_run_readiness.py services/tests/test_mcp_mock_catalog.py \
    services/tests/test_mcp_tool_contracts_doc.py services/tests/test_dwf_pack_lint.py services/tests/test_pack_sync_plan.py
385 passed, 2 skipped in 76.79s      (skips = the two workbook-reproducibility tests)

$ cd services/ui-v2 && npx eslint --quiet e2e/aegis-access-grant.spec.ts && npx tsc --noEmit -p tsconfig.e2e.json
ESLINT_OK  TSC_OK

$ bash scripts/secret-scan.sh <12 changed files>
BLOCK=0  WARN=0  INFO=4   CLEAN

live gate check (python, services.runtime.tools.mcp_gate):
  approval conjuncts: 5
  s04a_jira_add_user_to_project_role enforced=True  A<=W True  extra 1
  s04b_jira_add_user_to_group        enforced=True  A<=W True  extra 1
  s04c_confluence_add_user_to_group  enforced=True  A<=W True  extra 1
  s04d_grant_user_access             enforced=True  A<=W True  extra 1
  s05a_jira_add_comment              enforced=True  A<=W True  extra 1
cross-pack finish: finished packs differing from disk: []  (14 packs)
sim_sr10.py check: steps identical: True | inputs identical: True
evaluator probe: groups=['tads-members'] → True · ['dx-members'] → False · [] → True · None/missing → None (fail-closed)
```

Red-when-removed (existing, verified by reading): `test_guards_evaluate_on_the_shared_evaluator` fails if the "already in
group" conjunct is dropped (`member` case) or the "something requested" conjunct is dropped (R-20 assert);
`test_declared_degrade_branches` pins every guard string; golden `sr10_already_in_jira_group` / `sr10_nothing_requested`
fail at run level (handoff mutation 3+3 red). No reviewer code patch ⇒ no new test required.

## Still owed (orchestrator)

1. Playwright `--project=aegis-access-grant` on kind after `deploy-fast` + publishing SR-10.1 1.6.0 (3 new cases:
   "Jira theo group", "đã thuộc group", "không xin hệ thống nào"); re-take guide shots (`E2E_GUIDE_SHOTS=1`).
2. Tracker 0a.3 + Nhật ký line for 1.6.0 in the commit; T-11 → ✅ with the Playwright count.
3. B decisions: TD-2121 (mixed request), OQ-10 (consent text, unchanged from Pass 2).
