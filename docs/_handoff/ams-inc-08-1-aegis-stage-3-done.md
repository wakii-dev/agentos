> Superseded 2026-11-02 by draft 3 (RSA ICT): see ams-inc-08-1-aegis-ict-stage-3-done.md.
# ams-inc-08-1-aegis — Stage 3 done (T-5 lane E2E + docs sync)

> Spec `docs/specs/ams-inc-08-1-aegis.html` (R-5) · orchestrator `docs/_handoff/ams-inc-08-1-aegis.md` ·
> stage 2 `ams-inc-08-1-aegis-stage-2-done.md` · issue #1718. Worktree `tmp/wt-1718`, branch
> `feat/1718-inc-08-1-aegis`. Nothing committed or pushed; the real index is untouched (the gates
> that read the index ran on a temporary `GIT_INDEX_FILE` copy in the scratchpad).
> This Mac has no EKS kubeconfig: **the lane was not run on dev EKS**. Every gate below is static/offline.

## Files changed (stage 3)

| File | Change |
|---|---|
| `scripts/e2e/pack_golden_e2e.py` | **new** (252 LOC): driver of lane `pack_goldens` |
| `scripts/e2e/fixtures/pack_goldens.json` | **new**: the data list, one row per shipped pack-workflow golden (row 1 = `wf_ams_inc_08_1`, tenant `long_chau`) |
| `scripts/e2e/workflow_golden_lane.py` | **new** (62 LOC): `run_and_score()` + `score_detail()`, extracted from `factory_e2e.py` (DRY, G5) |
| `scripts/e2e/factory_e2e.py` | scenario G calls `G.run_and_score(...)`; local `score_detail` and the runner/scorer argv moved out; `import os` dropped. Same argv, plus `cwd=ROOT` for both subprocesses. The runner exiting non-zero still raises (as before). 424 → 394 LOC |
| `scripts/e2e-local.sh` | lane `pack_goldens` in `LANES_ALL` + `LANES_QUICK` (after `factory`), `lane_pack_goldens()`, `lane_desc`, header doc |
| `services/tests/test_pack_golden_lane.py` | **new** (12 tests, offline) |
| `docs/specs/ams-inc-08-1-aegis.html` | Changelog row 2026-11-02; §Design "Autonomous decisions" AD-1…AD-9; §Tasks status + evidence T-A, T-0…T-7; header badge "CHỜ APPROVE" → "ĐANG LÀM — xem Tasks" (it was stale; approval is not stored in the HTML, G1.3). 9 sections, same order; Reviewer Log untouched |
| `docs/project/_tools/factory_onboarding/{extract,render,xlsx}.py` | generator source (see "Onboarding plan") |
| `docs/project/factory-onboarding-plan.{html,xlsx}` | regenerated |
| `docs/integrations/open-questions-hr-ams.md` | AM-02: one clause (INC-08.1 now runs on `long_chau` via aegis, PL stays the run input `pl`) |
| `docs/integrations/mcp-tool-contracts.html` | regenerated again: its generator reads `open-questions-hr-ams.md`, so the AM-02 clause made it stale (test `test_build_is_deterministic_and_committed_file_is_current` caught it) |

Not touched: `docs/project/tracker.md`, `docs/techdebt/TECHDEBT.md` (frozen, P8.2).

## Lane design (R-5)

**Why not extend the `factory` lane (AD-8).** `factory_e2e.py` seeds its own synthetic one-workflow pack: tenant
`fptshop`, a ticket trigger on mock Jira, the owner's PAT, its own worker id per run, and teardown retires
everything it created. A shipped pack golden needs other things: a tenant instance id, the hand-off targets
published, a company-SSO check, and **no** teardown (the packs belong to boot / pack-sync). Adding that to
`factory` would couple two unrelated flows. So the smallest generic mechanism is:
- one new driver, data-driven by `fixtures/pack_goldens.json`;
- the shared run+score code moved to `workflow_golden_lane.py`, used by both lanes.

The next workflow is one JSON row.

**Row:** `{workflow_id, golden, tenant?, ref?}`. Everything else is **derived** from the golden + pack
(`plan_row`, no cluster call). A row whose `workflow_id` does not match its golden fails loud.
- **Instance:** `workflow_golden_data.target_workflow_id(config, tenant)`, e.g. `wf_ams_inc_08_1.long_chau`.
- **Tenant:** from the row, or else from the pack's `workflow_tenants`, when that names exactly one tenant.
- **Hand-off targets:** every `params.target_workflow` / `allowed_targets` of the workflow's steps, mapped to
  its shipped pack and instance id with `pack_v2.instance_id`. For INC-08.1 this is
  `wf_ams_w1_02.long_chau` (pack `ams-w1-ticket-coordination`). `activities/handoff.py` re-points to the
  tenant instance the same way.
- **Company-SSO servers:** the golden's `mock_servers` ∩ the pack's `mcp_servers` where
  `mcp_requester_identity.requires_company_identity(token_strategy, transport, zone)` is true.
  For INC-08.1 these are `lc-order-read` and `lc-payment-read` (aegis + `user`).

**Per row, at run time:**
1. **P — preconditions. A missing one is a SKIP with the reason, printed `(K skipped: …)`, so the
   `e2e-local.sh` table shows `+Ks`.**
   - (a) Every mock in `mock_servers` answers `GET /__stats` from the worker pod. This uses the runner's own
     `KubectlExecMockControl`. If one does not answer, the reason names the mock and points to
     `infra/eks/mcp-mocks.yaml` / `install-all.sh`.
   - (b) Applies when a company-SSO server is called. Every requester role (`as_user` of the cases) is
     resolved through `e2e_target`, and its token is minted with `T.mint_token`. The token must carry an
     `identity_provider` claim (`token_signed_in_via_sso`). Without it, the hub refuses the call with
     `sso_required`, so the run could only fail.
2. **S — publication.** Each needed instance must be `published` at the pack's version: read
   `workflows.status` + the `workflow_versions.version` of `current_version_id` (read-only SQL via
   `L.sql`, ids regex-checked).
   - If it is not, the lane runs the ONE installer `scripts/seed_worker_pack.py --pack <id>` in the api pod
     (idempotent, as boot does) and checks again.
   - If it is still not published, that is a **FAIL** that quotes the installer's own words.
3. **G — golden.** `workflow_golden_run` runs through `{ORIGIN}/api`, with `--tenant`, `--user-for role=<realm
   login>` for each golden role, `--password-file`, `--insecure-tls` on eks, and `--kube-context` = the
   resolver's. Then `workflow_golden_score` runs. A non-zero score exit is a **FAIL** that carries the
   scorer's verdicts (`score_detail`). A broken runner raises, and that is a FAIL too.

Exit 0 = every check that ran passed. Exit 1 = a failure. A skip is never a silent pass: the reason is printed,
and the lane table count gets `+1s`.

**Accounts:** only the resolver's personas. The golden's roles are `requester=finance.lead` and
`approver=admin.platform`, mapped with `L.user` (on EKS, `e2e.finance.lead` / …). No new users.

**What will happen on today's dev EKS (expected, not run):** the INC-08.1 row SKIPS at P(b). The CI-realm
lane accounts sign in by password, which gives no `identity_provider` claim, and there is no SSO persona
yet (#1596). This is the same blocker as the `sso` / `teach_byot` company-SSO checks. The lane goes green
end to end only when a requester persona is signed in via company SSO.

### How to run it on EKS (after the merge into `ci` auto-deploys)
```bash
bash infra/helm/bootstrap/install-all.sh          # applies infra/eks/mcp-mocks.yaml (2 new mock pods), idempotent
bash scripts/e2e-local.sh --only pack_goldens     # or --in-cluster --only pack_goldens (needs ./scripts/deploy-fast.sh e2e first)
# logs: tmp/e2e-local/<ts>/pack_goldens.log ; golden run dir: tmp/workflow-golden/pack-wf_ams_inc_08_1-<ts>/
```
Note: the post-merge `deploy-eks` job rolls out the app only. Whether it also applies `infra/eks/mcp-mocks.yaml`
is **not checked**. If the mocks are missing, the lane skips with that reason, and `install-all.sh` fixes it.

## Onboarding plan (`docs/project/factory-onboarding-plan.{html,xlsx}`)

The generator lives in the repo: `docs/project/_tools/factory_onboarding/` (`build.sh` → `extract.py` reads the finished
packs + libraries, `plan.py` reads `open-questions-hr-ams.md`, then `render.py`, then `xlsx.py`). The source is the
packs, not the AMS workbook, so the files were regenerated rather than hand-edited. Changes:
- `extract.py`: a workflow's tenants = the pack's `deployment.workflow_tenants[wf]`, else the pack's
  tenants. This is generic. Before, every workflow showed the pack's `[fptshop, long_chau]`.
- `render.py`: `AEGIS` gets `lc-order-read` and `lc-payment-read` = `MR !74 (chưa deliver)`. The Workflow
  cell gets `tenant: …`.
- `xlsx.py`:
  - a `Tenant` column after `Workflow id` (sheet "Team AMS/HR");
  - a **byte-stable save**: fixed document and zip dates through `docs/integrations/_tools/_mcp_req_xlsx._fixed_zip`
    / `FIXED_DATE`, the helper `mcp-requirements.xlsx` already uses. Without it, two runs gave different
    xlsx md5s, because openpyxl stamps the current time.

INC-08.1 after the regeneration:
- HTML row: `INC-08.1 … wf_ams_inc_08_1 · tenant: long_chau | lc-order-read, lc-payment-read |
  lc-order-read: MR !74 (chưa deliver); lc-payment-read: MR !74 (chưa deliver) | NEW lc-order-read, lc-payment-read (trước 2026-11-16) | L1 · 0 duyệt · chỉ đọc | AM-01, AM-02`.
- Systems table: `lc-order-read | MR !74 (chưa deliver) | INC-08.1 | 2026-11-18 | 2026-11-16`.
- xlsx: `('2026-11-18', 32, 'W2 …', 'INC-08.1', 'wf_ams_inc_08_1', 'long_chau', …, 'lc-order-read, lc-payment-read', 'lc-order-read: MR !74 (chưa deliver); …')`.

**The whole AMS schedule shifts. Reviewer / KhoiPD should know (follow-up, not fixed here):**
- INC-08.1 moves from day 5 (2026-10-30) to #32 (2026-11-18), because its systems are now new.
- **Pre-existing drift** also lands in this regeneration. The committed plan still said W1 uses
  `jira-confluence`. In the code, W1 now uses `jira`, `jira-files` and `jira-write` (earlier aegis Jira
  MRs, e.g. `66c88e5a`). The generator's `plan.py::REAL_READY` (the Jira day-1 condition) and the
  `render.py::AEGIS` map still key on `jira-confluence`. So the regenerated plan lists `jira`,
  `jira-files` and `jira-write` as NEW systems for WF-W1-01, with "chưa" on aegis. Which Jira servers
  are delivered on aegis CI is **not checked** here, so I did not guess them.
- **Follow-up for KhoiPD (plan owner):**
  - update `REAL_READY` / `AEGIS` to the current Jira server keys;
  - confirm the reordered schedule;
  - fix `build.sh`, which calls `$ROOT/.venv/bin/python` and so fails in a worktree. I ran the 4 steps
    by hand with `../../.venv/bin/python`.
- Suggest opening a `kind::tech-debt` `area::docs` issue for it. I did not open one: no forge access from
  this stage.

## Gate outputs (verbatim)

`bash -n scripts/e2e-local.sh` → `bash -n OK`

`../../.venv/bin/python -m py_compile scripts/e2e/pack_golden_e2e.py scripts/e2e/workflow_golden_lane.py scripts/e2e/factory_e2e.py` → `py_compile OK`

`../../.venv/bin/ruff check scripts/e2e/pack_golden_e2e.py scripts/e2e/workflow_golden_lane.py scripts/e2e/factory_e2e.py services/tests/test_pack_golden_lane.py`
```
All checks passed!
```
`ruff check docs/project/_tools/factory_onboarding/xlsx.py`: 5 × E702, the same count as `HEAD`'s version of the file
(the file's own one-line style). No net new finding.

`../../.venv/bin/python scripts/wf_readiness.py --workflow wf_ams_inc_08_1`
```
wf_ams_inc_08_1 (pack ams-w2-order-payment-investigation): 0 missing · 13 unknown · 21 ok · exit 2
```
`--json` shows the gap: `"subject": "e2e_lane", "status": "ok", "evidence": "wf_ams_inc_08_1 xuất hiện trong ['scripts/e2e/fixtures/pack_goldens.json']"`.
Exit 2 = `EXIT_UNKNOWN`: the 13 remaining items are the `unknown` ones the stage 2 handoff lists. They are
`verified_against` (aegis !74), and `mcp_endpoints` / `mcp_servers` / `mcp_credentials` / `AGENTOS_MCP_AEGIS_BASE_URL`
(no `--endpoints` / `--db`). Stage 2 had `1 missing` (`e2e_lane`), exit 1.

`bash scripts/e2e-local.sh --list` (no cluster needed), the relevant lines:
```
  factory     Nhà máy nhân viên số: gói v2 + trigger ticket + PAT chủ + duyệt + golden (API)
  pack_goldens Golden của quy trình trong gói (danh sách fixtures/pack_goldens.json) qua ingress, trên mock MCP (API)
  mcp_credentials Playwright · Kết nối của tôi: PAT → gắn từng bước → phát hành
```
(in the quick set: no `[full run only]` marker)

`../../.venv/bin/python -m pytest --noconftest -p no:cacheprovider -o addopts='' services/tests/test_mcp_tool_contracts_doc.py services/tests/test_mcp_requirements_doc.py services/tests/test_pack_golden_lane.py -q`
```
22 passed in 4.99s
```
- Before the second `mcp-tool-contracts.html` regeneration, this command gave
  `1 failed … test_build_is_deterministic_and_committed_file_is_current`. Cause: the AM-02 clause, because
  the generator reads `open-questions-hr-ams.md`. I regenerated the file (2 runs, md5 `adb97777…` both
  times) and the test passes.
- There is no test of the onboarding-plan generator in the repo (grep `factory_onboarding` in
  `services/tests` / `scripts`: none).
- `test_wf_readiness.py` with `--noconftest`: 1 error, `test_db_and_endpoints_export_give_the_same_gaps`
  (PG fixture, missing under `--noconftest`). It is not a failure, and the rest pass.

Red-on-revert: with the SSO precondition disabled (`if False and plan.company_sso_servers:`), the run gives
`1 failed, 11 passed` (`test_a_requester_without_company_sso_skips_with_the_reason`). With the file restored: `12 passed`.

Generators, two runs each, identical md5:
```
factory-onboarding-plan.html fbede556ccc73ec3a3080566afab7649 (both runs)
factory-onboarding-plan.xlsx a6c86e6e98c25b46a8804eacc4ae3915 (both runs)
mcp-tool-contracts.html      adb9777714c83aa1def92e591ff929ea (both runs)
mcp-requirements.html        bb6347f41be8ba43e02b35a97892c8eb (= stage 2)
mcp-requirements.xlsx        567533d310cd769df63dacb18167ae57 (= stage 2)
```

`bash scripts/check-status-sync.sh` reads the staged index, so I ran it on a temp index (`GIT_INDEX_FILE` copy + `git add -A`):
```
  ✓ [H] generated status pages in sync with their sources
status-sync exit 0
```
Same temp index: `bash scripts/lint-guardrails.sh --staged` → `ALL CLEAN`. `scripts/secret-scan.sh <every changed/new non-xlsx file>` →
`BLOCK=0  WARN=0  INFO=0  CLEAN`.

`git diff --stat` (tracked, whole branch so far): 27 files, +1490 −786. Stage 3's tracked files:
- `docs/integrations/mcp-tool-contracts.html`
- `docs/integrations/open-questions-hr-ams.md`
- `docs/project/_tools/factory_onboarding/{extract,render,xlsx}.py`
- `docs/project/factory-onboarding-plan.{html,xlsx}`
- `scripts/e2e-local.sh`
- `scripts/e2e/factory_e2e.py`

Untracked, new in stage 3:
- `scripts/e2e/fixtures/pack_goldens.json`
- `scripts/e2e/pack_golden_e2e.py`
- `scripts/e2e/workflow_golden_lane.py`
- `services/tests/test_pack_golden_lane.py`
- this handoff

`git status --short` (full):
```
 M docs/integrations/mcp-requirements.html
 M docs/integrations/mcp-requirements.xlsx
 M docs/integrations/mcp-tool-contracts.html
 M docs/integrations/open-questions-hr-ams.md
 M docs/project/_tools/factory_onboarding/extract.py
 M docs/project/_tools/factory_onboarding/render.py
 M docs/project/_tools/factory_onboarding/xlsx.py
 M docs/project/factory-onboarding-plan.html
 M docs/project/factory-onboarding-plan.xlsx
 M docs/specs/_tools/dwf-tool-bindings.json
 M docs/specs/_tools/dwf_catalog.py
 M docs/specs/_tools/dwf_server_notes.py
 M infra/eks/mcp-mocks.yaml
 M scripts/_pack_from_template_build.py
 M scripts/e2e-local.sh
 M scripts/e2e/factory_e2e.py
 M services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json
 M services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json
 M services/runtime/workforce_seed/packs/drafts/ams-w2-order-payment-investigation.json
 M services/tests/fixtures/workflow_golden/wf_ams_inc_08_1.jsonl
 M services/tests/fixtures/workflow_golden/wf_ams_inc_08_1_broken.jsonl
 M services/tests/test_dwf_pack_from_template.py
 M services/tests/test_mcp_catalog_aegis.py
 M services/tests/test_mcp_conformance_checker.py
 M services/tests/test_mcp_mock_catalog.py
 M services/tests/test_s3_w2_golden.py
 M services/tests/test_s3_w2_pack.py
?? docs/_handoff/ams-inc-08-1-aegis-stage-1-done.md
?? docs/_handoff/ams-inc-08-1-aegis-stage-2-done.md
?? docs/_handoff/ams-inc-08-1-aegis-stage-3-done.md
?? docs/_handoff/ams-inc-08-1-aegis.md
?? docs/specs/ams-inc-08-1-aegis.html
?? scripts/e2e/fixtures/pack_goldens.json
?? scripts/e2e/pack_golden_e2e.py
?? scripts/e2e/workflow_golden_lane.py
?? services/runtime/workforce_seed/packs/library-lc-sales.json
?? services/tests/test_lc_sales_library_defs.py
?? services/tests/test_pack_golden_lane.py
?? tools/mcp_mock/fixtures/lc-order-read.json
?? tools/mcp_mock/fixtures/lc-payment-read.json
```

## Not verified

- **The lane on dev EKS, both halves.** That means the `kubectl exec` mock probe, `L.sql`, the in-pod
  `seed_worker_pack.py`, and the golden through the ingress. Nothing ran against a cluster. The factory
  lane's refactored G scenario has not run on EKS either; it is checked only by py_compile, ruff, and a
  read of the diff.
- **The expected EKS outcome (SKIP at the SSO precondition) is my inference from the code.** It comes from
  `requires_company_identity` + `token_signed_in_via_sso` and the password grant in `e2e_target`; I did not
  observe it.
- **The precondition check vs. the runner's token.** The runner logs in through `/auth/login`, but the
  precondition checks the token from `e2e_target.mint_token` (the realm's password grant). I assume both
  are password sign-ins without `identity_provider`. This is not checked.
- **Tenant membership.** Whether the resolver's `finance.lead` / `admin.platform` logins may run
  long_chau workflows on the CI realm is not checked. If they may not, the G step fails loud, which is the
  honest outcome.
- **The mock pods on EKS.** Whether the post-merge `deploy-eks` job applies `infra/eks/mcp-mocks.yaml` is
  not checked.
- **Which Jira servers are on aegis CI.** This matters for the onboarding-plan follow-up above.
- **The pytest suite on PG** (EKS Job / GitLab pipeline), as in stages 1 and 2.

## For the final stage

- Senior review (T-6), with these things to look at:
  - `factory_e2e.py` G scenario equivalence;
  - whether `pack_goldens` belongs in `LANES_QUICK`. I put it there because it is API-only, 4 cases ×
    ≤180 s, like `factory`;
  - the onboarding-plan schedule shift and its pre-existing W1 drift.
- MR description: `Closes #1718`.
- After the merge, on EKS: run `install-all.sh`, then `e2e-local.sh --only pack_goldens`, and paste the
  table into T-5.

## Orchestrator note (2026-11-02, after this stage)
The onboarding-plan changes above (generator `docs/project/_tools/factory_onboarding/{extract,render,xlsx}.py` and
`docs/project/factory-onboarding-plan.{html,xlsx}`) were **reverted** before commit: regenerating reorders the whole AMS
schedule (INC-08.1 30/10 → 18/11) and surfaces the pre-existing `jira-confluence` drift — a planning decision for the
plan owner, out of this spec's scope (spec AD-10, OQ-5). The patch is kept outside the repo for the plan owner.
Mock pods reach EKS only through `install-all.sh` (the post-merge `deploy-eks` job does not apply `infra/eks/mcp-mocks.yaml`;
spec AD-11) — run it once after the merge, before the `pack_goldens` lane.
