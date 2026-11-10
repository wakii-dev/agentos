# dc-pilot — Execution Prompt
> Plan: docs/specs/dc-pilot.html (B duyệt 2026-11-10) · Stages: 4 · GitLab #1954

## TASK
Đưa kit Digital Coder (dc v4) vào repo và chạy pilot có đo trên 5 issue tech-debt: #1444 → #1083 → #1813 → #1209 → #632.

## WORKING DIR
Clone riêng của dc (`~/.dc-fleet/agentos-1`), nhánh `feat/1954-dc-pilot` cắt từ `ci`. Không dùng checkout đang làm việc của người.

## CONTEXT
- pytest là harness PG-only, chỉ chạy qua `scripts/test-eks.sh` (Job trên EKS); dc kiểm tĩnh + vitest/bff trong sandbox.
- CI opt-in: MR không có pipeline. Merge vào `ci` = deploy dev EKS.
- `ci` có đỏ sẵn (ruff 15 lỗi, 2 test vitest) ⇒ chỉ lỗi mới so với merge-base mới chặn.
- Kit: `origin/ci` của repo kit @ a8229b5 (có `status.json`, log agent, `dc.status`).

## QUYẾT ĐỊNH B
- OQ-1: dc commit/push trên `feat/<n>-dc-*` và mở MR; B merge (ADR-0101).
- OQ-2: kiểm tĩnh trong dc; pytest vùng ảnh hưởng qua `test-eks.sh` sau khi MR mở.
- OQ-3: `watch_ci = false`; không bật runner local.
- OQ-4: claude; 10 USD mỗi issue; 50 USD cả pilot.
- OQ-5: chỉ tech-debt trước; 5 issue trên; loại việc team đang làm.
- Đo đủ 7 chiều (R-10).

## CONSTRAINTS
G4, G5, G8, G9, G10, G12, G13; P8.1 + ADR-0101. Không `--no-verify`, không force push, không đụng `ci`/`main`,
không nới cổng. Repo kit là repo công khai: không ghi host, id dự án, tên cluster, đường dẫn máy vào đó.

## STAGES (DAG)
### Stage 1: research + rà issue — xong (số đo ở spec §Context; báo cáo rà issue gửi B)
### Stage 2: cấu hình (T-1, T-2) — docs/_handoff/dc-pilot-stage-2-done.md
- Exit gate: `dc.doctor` ✓; `scripts/dc/check.sh` xanh trên `ci` sạch, đỏ với từng mẫu hỏng; test mới xanh.
### Stage 3: MR cấu hình (T-3) — Reads: dc-pilot-stage-2-done.md
- Senior review (G8) → scan (G9) → commit → B cho phép push → MR vào `ci` → B merge.
### Stage 4: pilot + báo cáo (T-4, T-5) — Reads: MR của stage 3 đã merge
- Mỗi issue: rà (R-9) → `claim.sh <n> --no-worktree` → `dc run --from-issue <n>` → pytest EKS nếu đổi Python (R-6) → `metrics.py run … --ledger`.
- Dừng khi tổng USD chạm 50.
- Exit gate: sổ đo 5 dòng; `docs/_handoff/dc-pilot-report.html`; issue ở repo kit cho từng khoảng trống.

## ERROR RECOVERY
dc trượt ⇒ đọc `report.json` + `_logs/`, phân nhóm (cổng chặn nhầm, test phụ thuộc môi trường, issue mơ hồ, lỗi agent),
sửa ở đúng tầng. Cùng chỗ sửa 2 lần vẫn đỏ ⇒ đổi cách; lần 3 ⇒ hỏi B. EKS hỏng ⇒ dừng, báo, không mock.

## FINAL EXIT
Cấu hình vào `ci` qua MR được B duyệt · pilot đủ 5 issue có số đo · báo cáo gửi B · khoảng trống của kit thành issue ở repo kit · review 0 P0–P1 · scan CLEAN.
