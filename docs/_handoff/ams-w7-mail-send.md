# ams-w7-mail-send — Execution Prompt
> Plan: docs/specs/ams-w7-mail-send.html (approved 2026-12-08) · Stages: 3 · Deliverables: T-1..T-5 (T-6 blocked)

## TASK            Nối W7 (SR-06.1/07.1/08.1) vào wf_mail_send / wf_mail_track_replies, chỉ mock.
## WORKING DIR     /home/dieppnn/agentos/tmp/wt-w7-mail, branch feat/2830-ams-w7-mail-send (từ ci 810b32ab2), issue #2830
## CONTEXT         mail-worker.json 1.0.1 có sẵn; #2827: request_id tự sinh từ handoff (item_key bắt buộc).
                   W7 pack 1.1.0, workflow 2.0.1; ib_card + s09_mail_send_slot sẽ bỏ.
                   Test: bash scripts/test-eks.sh <paths> (EKS Job). Không gọi mcp-mail thật.
## OWNER DECISIONS 1 lần duyệt ở approve_send (Monitor qua approver_from) · To/CC = account, ghép @fpt.com ·
                   cấu hình ở ams_data_export_chains · skill ghi ref generic · sửa mail-worker.json ở nhánh này
## FIXED NAMES     result flow id: wf_ams_sr_data_export_mail_result · column type: account_list
## CONSTRAINTS     G0/G4/G5, P1.2 (no per-case), P2.3 guardrails; no commit inside a stage

## STAGES
### Stage 1 (parallel)
| Agent | T | FILES TO WRITE |
|---|---|---|
| A | T-1 | services/runtime/workforce_seed/pack_tables.py, services/tests/test_pack_tables_account_list.py (new), docs/adr/adr-pack-table-account-list.html (new) |
| B | T-2 | services/runtime/operations/write_ref.py (new) + registration, library skill entry, services/tests/test_write_ref.py (new) |
| C | T-3 | services/runtime/workforce_seed/packs/mail-worker.json, services/tests/test_mail_flows.py (+ golden fixture wf_mail_*) |
- Exit gate: test-eks.sh on each agent's tests green
- Handoff: docs/_handoff/ams-w7-mail-send-stage-1-done.md

### Stage 2: T-4 W7 pack (authoring + finished) + T-5 golden — reads stage-1 handoff
### Final: test-eks full W7/mail/pack suites vs baseline → senior review → scan → user test → commit
