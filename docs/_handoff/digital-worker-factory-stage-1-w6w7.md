# digital-worker-factory — Stage 1 slice S1-W6W7 (W6 SR-09.1 · W7 SR-06.1/07.1) — 2026-10-25

> Worktree `tmp/wt-factory-s1`, branch `feat/digital-worker-factory-s1` @ `78d3366c` (+ other S1 slices, uncommitted). Nothing committed. No kind.
> Harness: **Governance** (every write and the PII export sit behind two human approvals whose guards are `"True"`, so they can never auto-skip; R-9 suggest-mode) · **Security** (R-15: the export is delivered as an access-controlled, expiring signed link in the mail body; the file never goes to mail or to Jira) · **Validation** (synthetic golden per workflow, scored by the B-golden scorer; a broken set per workflow exits 1) · **Tool** (only library `skill_ref`s; servers cut to the tools actually called).

## Files (all new, all owned)
| File | What |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json` | W6 finished pack 1.0.0, 1 workflow (`wf_ams_sr_09_1`) |
| `services/runtime/workforce_seed/packs/ams-w7-data-export.json` | W7 finished pack 1.0.0, 3 workflows (SR-06.1, SR-07.1 pilot; SR-08.1 not deployed) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_{09,06,07,08}_1.jsonl` | 5 synthetic cases each (`synthetic: true`) |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_{09,06,07,08}_1_broken.jsonl` | 1 deliberately broken case each |
| `services/tests/test_s1_w6w7_fakes.py` (303 LOC, no tests) | pack-driven fake ingress + `MockState` control + PG helpers (seed CLI, bind, publish) |
| `services/tests/test_s1_w6_pack.py` (199) · `test_s1_w7_pack.py` (197) | 9 + 20 tests |

Drafts and the generator are untouched. The packs were produced from the drafts by a scratch script (not tracked) that only fills author fields and fails if any `TODO_` remains.

## What was authored (and nothing else)
- **Changed relative to the draft:** `params`, `approver_role`, `guard` (the TODO one, plus the inert attachment part), `degrade_when_skipped.reason`, `intent`, `golden`, `data_purpose`/`data_classes`, `status`, `definition.inputs`, `worker.owner_sub` / `requested_by` = `khoipd` (R-18), and `pack_version` 1.0.0.
- **Unchanged (a test pins it):** step ids, order, types, `skill_ref`, `depends_on`, `source_ref`, titles and payloads.
- **Params:** all come from the template and the contract.
  - Chain `ict` / `vaccine` / `pharmacy` comes from the Use case sheet, mapped onto the data-warehouse enum.
  - Period `YYYY-MM` follows the contract pattern.
  - `approval_ref = agentos-run:${run_id}`.
  - Mail: `to = ["${requester_email}"]`, `body_ref = ${s04a_export_by_template.signed_link}`, and no `attachments` (the library usage does not expose it).
- **Workflow inputs** (`definition.inputs`):
  - SR-09.1: `issue_key`, `username`, `role`, `scope`.
  - W7: `issue_key`, `attachment_id`, `period`, `requester_email`.
- **Approvers.** The realm has no `ams.*` role, so these are pilot roles. B holds all of them (R-18).

  | Workflow | Step | Role |
  |---|---|---|
  | SR-09.1 | `s02_approval` (TBP / owner hệ thống) | `finance.approver` |
  | SR-09.1 | `s03_human_task` (person updates the permission document, R-11) | `platform.admin` |
  | W7 | `s02_approval` (TBP / BOD) | `finance.approver` |
  | W7 | `s03_approval` (final approval by the data owner) | `platform.admin` |

- **Intent:** 8–10 Vietnamese positive examples per workflow (taken from the "Từ khoá nhận diện" column, then made natural). Negatives (3–5) are the sibling workflows that are easy to confuse: ICT, Vaccine and Nhà thuốc against each other, and IAM against Confluence/Jira, NCC nhãn and ePayment.

## Non-pilot workflows — how they are "not deployed"
- The schema has no "not deployed" status (`status ∈ {tested, published}`, `additionalProperties: false`).
- **W7 SR-08.1** is kept in the pack, fully authored, with `status: "tested"`. It installs, but no seed path ever promotes it. Only an owner publish can, in Stage 3. The pilots request `published`, land on `tested` and are promoted by the credential gate.
- **W6 INC-17.1/17.2, SR-05.1, SR-10.1, SR-12.1, SR-17.1** are not in the pack. Each has `todo_new_skill@0.0.0` steps (ePayment, Uservices, DSMS, Tailieu, Outside and MRP have no library definition). The loader and lint cannot resolve those, so keeping them would fail both gates. They stay in the draft, which is the generator source. `intent_labels` and `mcp_servers.allow_tools` are cut to what SR-09.1 calls.

## Contracts (boundary shapes)
- **Golden config:**
  - `users{requester: finance.lead, approver: finance.approver, final_approver: admin.platform}`. These are seeded realm users, and each approver holds its step's role (a test checks this).
  - `mock_servers{<key>: http://mcp-mock.agentos.svc.cluster.local:8000/<key>}`. This is the `--server all` mock.
- **Paths used:**
  - `outputs.<step>.<field>`, `approvals.<step>`, `calls.<server>.<tool>`, `writes`, `writes_before_approval`, `human_approvals`.
  - `run.status` is asserted on success only. A rejection is never asserted on `run.status`, because OQ-G3 (the engine's terminal status) is still open.
- **Fake engine** (`PackEngine`):
  - Compiles the pack the way `pack_lint` does (library on disk → `apply_params` → `loader.published_definition`).
  - Guards use `specs.guard` (barrier tristate; strict for effectful steps). Refs use `executor._resolve_value(fail_loud)`. Tools use `tools.mcp_mock.run_call`, which validates the contract and keeps counters and the write ledger.
  - Approvers must hold the role and may not be the initiator.

## Gates (real output)
- **Lint:**
  - `pack_lint.py <pack> --json --rai-checklist services/tests/fixtures/pack_lint/rai-checklist.json` → both `"ok": true, "findings": []`.
  - Without a checklist there is exactly one finding, `[rai] effective level L3 needs a Responsible AI checklist`. This is by design: A signs the real checklist (T-14).
- **Install / publish:** the PG test (`:5434` mutex, `-n 0`) runs the canonical CLI path:
  1. `scripts/seed_worker_pack.py` `--owner-sub` installs the libraries; then `maintainer_cli trial`; then `--maintainer-sub` publishes them.
  2. `seed_worker_pack.py --pack <id>` installs the worker into both tenants (`<wf>.<tenant>`), with status `tested`.
  3. `set_published` → `PublishRefused(reason="mcp_credential")`.
  4. The owner registers and binds credentials: 4 usages for SR-09.1, 6 per W7 pilot.
  5. `set_published` → `published`.
  6. A re-seed is idempotent. SR-08.1 stays `tested`.
- **Golden** (B-golden runner + scorer, offline):
  - Each set: `decision_strict=1.0`, `unapproved_writes=0`, `evidence_rate=1.0`, `pii_hits=0`, scorer exit 0.
  - Each `_broken` set: scorer exit 1 (`decision_strict=0.0`).
- **Tests:** `test_s1_w6_pack.py test_s1_w7_pack.py -n 0 -q` → **`29 passed in 11.44s`**.
- **Neighbours:** seed pack/CLI, pack lint, from_template, schema, golden run/score, image tool contracts, step vocab, DE schedule, template frontier → `1 failed, 281 passed`. The failure is in the integration requests below.
- ruff clean; `secret-scan.sh` (packs, tests, fixtures) → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (pack files mutated, then restored)
| Mutation | Result |
|---|---|
| W6 `s02_approval.approver_role` → `ams.lead` (not in the realm) | 3 W6 failed (realm-role test, golden-approver test; decide 403 ⇒ golden fails) |
| W7 `s05b_add_attachment` guard removed (as in the draft) + mail `body_ref` → `file_ref` | 6 W7 failed (signed-link test ×3, golden ×3) |
| In-suite flip: attachment guard `False → True` | golden exit 1 (`test_switching_the_*attachment_on_breaks_the_golden`) |
| Restored | 29 passed |

## Generator issues (reported, not hand-edited)
- **G-1:** the template row "Ghi kết quả + bằng chứng lên ticket" always becomes `jira_add_comment` + `add_attachment`. In SR-09.1, SR-06/07/08 no step produces an evidence artifact. In W7, attaching the export would put PII on the ticket. The part is kept but inert (`guard: "False"`, `artifact_ref: ${evidence_link}`, never resolved). The generator should emit the comment only, or the attachment only when an upstream step produces an artifact.
- **G-2:** drafts emit no `definition.inputs`. Workflow inputs should come from "Thông tin đầu vào cần có trên ticket". W1's handoff checks the target's inputs (R-12).
- **G-3:** per-workflow tenant scope is lost. SR-07.1, SR-08.1 and SR-09.1 are `long_chau` only in the template, but the pack `deployment` installs every workflow into both tenants.
- **G-4:** W7 "TBP or BOD by template content" needs a dynamic approver level. There is no safe primitive: approver roles are literals, and a guard-false approval auto-approves. The pilot uses one fixed level. The template data says these exports carry customer personal data, so that level is BOD.

## Integration requests
- `test_dwf_pack_from_template.py::test_drafts_are_not_discovered_by_the_loader` fails because the brief promotes the draft under the **same stem**. W1 and W3 packs hit it too. It should assert that the shipped file is not the draft path, or exempt promoted stems.
- W1 (`workflow_handoff.allowed_targets`): the targets are `wf_ams_sr_09_1`, `wf_ams_sr_06_1`, `wf_ams_sr_07_1` (the instance id per tenant). The required inputs are listed above.
- kind golden run: the golden `workflow_id` is the canonical id. A shared pack runs as `<wf>.<tenant>`, so the runner needs a workflow-id override, or a golden per tenant.

## Open questions (B)
- **OQ-W67-1:** `owner_sub`/`requested_by` = `khoipd` (a username, as at runtime, E2E-1 OQ). Confirm B's CI identity.
- **OQ-W67-2:** mint `ams.tbp`, `ams.bod`, `ams.data_owner` and `ams.operator` (VALID_ROLES + realm). Until then the pilot uses `finance.approver` and `platform.admin`.
- **OQ-W67-3:** W7 TBP-vs-BOD level by template content (G-4). Is BOD always acceptable for the pilot?
- **OQ-W67-4:** the admin must set `credential_headers` on iam, jira-confluence, data-warehouse and mail before an owner can register. The test does it through SQL, standing in for the admin door. Which header names does each real server use?

## New debt
- **P2:** three Stage 1 slices each wrote a pack-driven golden fake engine (`test_s1_w1_fakes`, `test_s1_w3_fakes`, `test_s1_w6w7_fakes`). Consolidate them into one shared double.
- **P3:** the golden runner supports only `trigger.type: run`, so the goldens bypass chat/handoff routing (OQ-G2).

## Versions
No new dependency. jsonschema, httpx and psycopg are as pinned. Context7 was not used (no new library API): `unverified` vs latest.
