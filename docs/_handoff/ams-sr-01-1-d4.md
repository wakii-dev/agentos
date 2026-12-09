# ams-sr-01-1 Draft 4 — Execution Prompt
> Spec: docs/specs/ams-sr-01-1.html, section «Draft 4» (approved 2026-12-07, issue #2724 note 1080590) · Stages: 3

## TASK
Rewrite `wf_ams_sr_01_1` (pack W5 `ams-w5-customer-vaccination-data`, tenant long_chau, VADS) as a READ-ONLY check, as fragment **2.2.0** on the model of `wf_ams_sr_01_2` (#2746): ticket → required check → ONE real RSA VAC read through aegis `vac-person-search.searchVaccinePersonByCode` → deterministic compare (code + name) → conclusion table → evidence image → ONE `workflow_handoff` to `wf_ams_w1_02`. No RSA write, no approval card, no Jira write in the workflow.

## WORKING DIR
`D:\FRT\agentos\tmp\wt-2724b`, branch `feat/2724-sr-01-1-ams-verify` (cut from `origin/ci` 4865d0e3). Python `D:\FRT\agentos\.venv\Scripts\python.exe`, `$env:PYTHONUTF8=1`. Offline tests: `python -m pytest --noconftest -o addopts="" -p no:cacheprovider -q <files>`. PG tests cannot run here. Do NOT commit. Files are CRLF in the working copy (`core.autocrlf=true`): edit JSON/Python through a Python script that reads bytes, normalises, writes back, or keep edits exact.

## CONTEXT
- Template to copy: `services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_01_2.json` (+ its W5 overlay/pack entries, golden `services/tests/fixtures/workflow_golden/wf_ams_sr_01_2*.jsonl`, test `services/tests/test_ams_2746_*`/the SR-01.2 pack test, commit `61c308b43`). How an aegis server + library skill + mock pod were added: commit `cee273c2c` (SR-18.1, `vac-person-lookup`) and `61c308b43`.
- Current SR-01.1 (to replace): fragment `authoring/fragments/wf_ams_sr_01_1.json` 2.0.0 (two LP codes, approval, `rsa-vaccine.update_customer`, re-read). CI has `wf_ams_sr_01_1` PUBLISHED as **2.1.0** (server bumped on publish) ⇒ the new version MUST be 2.2.0.
- New aegis tool (aegis MR !512, branch `feat/vac-person-search` in `D:\FRT\agentos\tmp\aegis`, file `kong-routes/apis/vac-rsa-be-v2-health/tools.yaml`): server `vac-person-search` [pii], CI only, user token (lc-sso), tool `searchVaccinePersonByCode(keyword)`; answer `{totalCount, items:[{lcvId, name, nationalVaccineCode, members:[{lcvId, name, nationalVaccineCode, isHost}]}]}`. Measured: a family member's TCQG code returns the HOST profile with the member in `members`; unknown code ⇒ totalCount 0; several = data error.
- Real ticket form (VADS-34865/34866/34832, AMS samples; do NOT copy real values into the repo, use synthetic ones of the same shape): description is a wiki table `||*Shop*|58064|` / `||*Mô tả*|58064 \\ <Họ tên> - LP<18 digits> - <15-digit TCQG> \\ <request text>|` / `||*Lý do*|…|` / `||*Người báo*|…|` / `||*OA*|…|`; variant `|<Họ tên>  LP<18> - Mã TCQG đúng: <15> \\ … gỡ mã TCQG <15> ra khỏi profile …|`. Attachment `chung_tu_1.jpg`.

## OWNER DECISIONS (spec Draft 4)
- AMS steps: 2.1 required = (LP code OR TCQG code) AND customer name; missing ⇒ `need_info` (ask Requester). 4.1 search RSA by the code (LP first when the ticket has one; else the TCQG code). 4.2 compare: matched when the code is the `lcvId` or `nationalVaccineCode` of the item OR of one of its `members`, AND the normalised name (strip Vietnamese diacritics, đ→d, lowercase, collapse spaces) of THAT person equals the ticket name. Ticket TCQG vs RSA TCQG is reported in the note, not a conclusion (autonomous decision, record in spec «Quyết định tự chọn»).
- Conclusions (table `ams_w5_tcqg_conclusions`, MAJOR bump, rows replaced): `matched` ⇒ PL Vaccine + reply Requester «khớp»; `mismatch` (code found, name differs) and `not_found` (totalCount 0) ⇒ reply Requester to check again, no PL; `need_info` ⇒ ask to add; `ambiguous` (totalCount ≥ 2) and `read_failed` (call error) ⇒ stop for a human (degraded, no handoff), like SR-01.2's `read_failed`.
- 0 RSA writes, no `approval` step, no `rsa-by-project` / `rsa-vaccine` usage in this workflow. The name from RSA only feeds the compare step: never in ticket_note, reply_*, evidence image, handoff payload. Evidence image: code, RSA code found (yes/no), conclusion — no name, no phone.
- Token strategy of `vac-person-search` = same as `vac-person-lookup` in SR-01.2 (`item_actor_sso`).

## CONSTRAINTS
rules.md G0/G4/G5, P1 (no per-case hardcode), P5. Bump every changed workflow / table version (`python scripts/check_pack_versions.py --base origin/ci` must be clean). `python scripts/pack_lint.py <pack>` 0 findings. Do not touch SR-18.1, SR-01.2, `ams_use_case_keywords`, or other workflows. No commit inside a stage.

## STAGES (DAG)
### Stage 1 (parallel, no shared file)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A | Fragment 2.2.0, W5 overlay + finished W5 pack (workflow, table `ams_w5_tcqg_conclusions`, `mcp_servers` gets `vac-person-search` aegis server, drop SR-01.1-only servers only if no other W5 workflow uses them), library skill for `searchVaccinePersonByCode` where `vac-person-lookup`'s skill lives, mock fixture + mock Deployment/Service the same way `vac-person-lookup` has one (`tools/mcp_mock/fixtures/`, `infra/eks/mcp-mocks.yaml`, any registry/contract file the SR-18.1 commit touched for its server) | `packs/authoring/fragments/wf_ams_sr_01_1.json`, `packs/authoring/ams-w5-customer-vaccination-data.json`, `packs/ams-w5-customer-vaccination-data.json`, library pack file of the skill, `tools/mcp_mock/fixtures/vac-person-search.json`, `infra/eks/mcp-mocks.yaml`, other files listed in the handoff BEFORE editing |
| B | W1 `ams_required_fields`: replace the 4 SR-01.1 rows with `customer_code` (LP OR 15-digit TCQG, one row, same style as the SR-01.2 `customer_code` row) and `full_name` (name before ` - LP` / `  LP` after a `\\` or `|` in the normalised text, or after a label «họ tên» / «tên kh»; check how SR-01.2 reads the name and reuse it); bump table + `wf_ams_w1_01` in authoring AND finished W1 pack; fix every test that pins those versions | `packs/authoring/ams-w1-ticket-coordination.json`, `packs/ams-w1-ticket-coordination.json`, the pinning `services/tests/test_*.py` (list them in the handoff before editing) |
- Exit gate A: JSON valid; fragment loads through `scripts/_pack_from_template_include.py` (no FinishError); `pack_lint.py` 0 findings on W5; shipped workflow == fragment (id, version 2.2.0, steps); no step uses `approval`, `update_customer`, `rsa-by-project`, `rsa-vaccine`.
- Exit gate B: `check_pack_versions.py --base origin/ci` exit 0; the W1 tests it touched green; the two patterns run through `ams_ticket_required_check`'s own code on three synthetic tickets shaped like VADS-34865 / 34832 / a ticket with only a TCQG code + name, and a ticket with no name.
- Handoff: `docs/_handoff/ams-sr-01-1-d4-stage-1-done-A.md`, `…-B.md`.

### Stage 2 (agent C, reads both stage-1 handoffs)
Golden `services/tests/fixtures/workflow_golden/wf_ams_sr_01_1.jsonl` rewritten (≥ 9 cases: matched_by_lp, matched_by_tcqg, member_matched (family member TCQG → host item), mismatch_name, not_found, ambiguous, read_failed, need_info_no_code, need_info_no_name; plus «name never in note/reply/evidence» assertions) + `_broken`; rewrite `services/tests/test_ams_2724_sr011_pack.py` for 2.2.0 (read-only, one RSA read, no approval, PII rules, routing to W1-02); adjust `test_s3_w5_pack.py` / `test_s3_w5_golden.py` / `test_ams_2655_sr151_pack.py` / any test pinning SR-01.1 2.0.0 or its old tables; regenerate `docs/integrations/mcp-tool-contracts.html` (+ requirements doc) if their tests demand. Exit gate: those tests green offline; `_broken` red on purpose; red list vs a clean `origin/ci` worktree identical except tests that need PG. Handoff `docs/_handoff/ams-sr-01-1-d4-stage-2-done.md`.

### Stage 3 (orchestrator)
Spec §Tasks/Verification update, review G8, scan G9, commit, MR into `ci` (Closes #2724). After aegis !512 + this MR merge: aegis deliver CI, point `vac-person-search` at aegis on CI, bind SSO credential, publish, run on CI test customers + a VADS test ticket.

## ERROR RECOVERY
Agent returns short ⇒ rerun the missing slice narrowly. A test red on `origin/ci` too ⇒ log as pre-existing, do not fix.
