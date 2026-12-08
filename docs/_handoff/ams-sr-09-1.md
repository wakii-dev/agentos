# ams-sr-09-1 — Execution Prompt
> Plan: docs/specs/ams-sr-09-1.html (approved 2026-12-07) · Issue #2757 · Stages: 4 · Deliverables: T-2…T-8

## TASK
Viết lại `wf_ams_sr_09_1` (SR-09.1 Phân quyền IAM) theo sheet AMS v02 (bước 2.1, 2.2, 2.3/2.4, 5.1, 6.1, 8) và luồng chuẩn AMS, không sửa W1-01 / W1-02 / W1-03, không ảnh hưởng UC khác.

## WORKING DIR
`tmp/wt-2757`, nhánh `feat/2757-ams-sr-09-1` (tách từ `origin/ci` 9aeaa03b).

## CONTEXT
- Pack W6 `ams-w6-access-config-admin` (finished + `authoring/` overlay + draft); workflow hiện có 1.1.7, chỉ chat, IAM mock.
- Khuôn: fragment `authoring/fragments/wf_ams_sr_18_1.json` (kết thúc W1-02), `wf_ams_sr_04_2.json` (confirm + ghi + đọc lại), SR-10.1 / `wf_ams_access_grant` (thẻ chọn, đọc lại).
- IAM thật: aegis `kong-routes/apis/lc-iam-service/tools.yaml` (`iam-catalog`, `iam-user-access`, chỉ đọc, `lc-sso-user`).
- Test: `bash scripts/test-eks.sh <files> -o addopts= -n 6 -q -ra`; so danh sách đỏ với `ci` sạch.

## OWNER DECISIONS
Tất cả OQ-1…OQ-14 trong spec đã chốt. Điểm chính: phiếu 2.3 (PIC trong bảng owner ⇒ đi thẳng; còn lại ⇒ phiếu "Cần confirm của" / "Người confirm"); nhắc 24h tối đa 3 lần; Assignee = Monitor; PL/Epic theo chuỗi (FADS `8.ICT - Hệ thống khác`/FADS-815, TADS `PL2.1`/TADS-2521, VADS `Vaccine`/VADS-604); "comment của dự án" = comment đầu tiên sau comment 5.1 của người không phải requester / Monitor / bot; 6.1 AMS cấp tay, AgentOS đọc lại; LADS ngoài phạm vi.

## CONSTRAINTS
G0, G4 (đọc module + caller + mẫu trước khi viết), P1.2 (không hardcode theo UC trong code nền tảng), P2.3, P5; không sửa tay pack finished (chạy `pack_from_template.py --finish`); nâng version mọi workflow/bảng đổi; không commit trong stage; không đụng con trỏ submodule `connectors/aegis`.

## STAGES (DAG)
### Stage 1: dữ liệu + hợp đồng (song song, không chung file)
| Agent | Deliverables | FILES TO WRITE | Khuôn |
|---|---|---|---|
| A | T-2 bảng W1: `ams_required_fields` (dòng SR-09.1 mới), `ams_use_case_keywords` (fold), `ams_use_case_fields` (TADS/VADS/FADS, assignee=monitor), bảng mới `ams_system_owners` | pack W1 finished + overlay W1 | `ams_confirmers` (SR-04.2) |
| B | T-4 mock + library skill theo aegis `lc-iam-service` | `tools/mcp_mock/fixtures/` (mới), `packs/library-*.json` | `library-iam.json` |
- Exit gate: `pack_lint` 0 finding; `check_pack_versions --base origin/ci` rc=0.
- Handoff: `docs/_handoff/ams-sr-09-1-stage-1-done.md`

### Stage 2: workflow
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| C | T-5 fragment `wf_ams_sr_09_1` 2.0.0 + `wf_ams_sr_09_1_remind` + bảng kết luận + overlay W6 + `--finish` | `packs/authoring/fragments/wf_ams_sr_09_1*.json`, overlay W6, pack W6 finished |
| D (sau C) | T-3 khối kiểm confirm dùng chung (cần chủ nền tảng duyệt) | `packs/authoring/blocks/` |
- Exit gate: pack W6 sinh lại, lint 0, diff pack W1-01/W1-02/W1-03 chỉ ở bảng của Stage 1.

### Stage 3: test
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| E | T-6 golden `wf_ams_sr_09_1.jsonl` + `_broken`, `test_ams_2757_sr091_pack.py`, sửa test ghim cũ, RAI checklist | `services/tests/…` |
- Exit gate: test offline xanh; EKS 0 đỏ mới so với `ci`.

### Final stage
T-7 review độc lập (G8) → scan bí mật (G9) → commit + MR `Closes #2757` vào `ci`. T-8 sau merge: kiểm sau deploy, E2E hai luồng trên ticket `[AI TEST]` (hỏi trước khi tạo).

## ORCHESTRATOR
Đọc lại spec mỗi stage; kiểm exit gate bằng lệnh; lỗi ⇒ quy trình G4.3; viết handoff; mở stage sau.

## ERROR RECOVERY
Agent làm thiếu ⇒ chạy lại đúng phần thiếu; EKS / ECR không dùng được ⇒ ghi rõ, không mock; tra cứu không được ⇒ ghi `unverified`.
