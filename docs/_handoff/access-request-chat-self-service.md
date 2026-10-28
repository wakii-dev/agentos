# access-request-chat-self-service — Execution Prompt
> Plan: docs/specs/access-request-chat-self-service.html (B duyệt 2026-10-28) · Stages: 5 (Stage 5 = T-15, ngoài đợt này) · Deliverables: T-1…T-14

## TASK
Người dùng non-tech tự xin quyền Jira/Confluence chỉ bằng chat Hỏi Đáp Quy Định: form trong chat chỉ hiện ô còn thiếu, dán link ⇒ project/space, gợi ý group từ aegis (vai trò project), kiểm đăng nhập lần đầu theo từng hệ thống trước khi tới AMS, AMS sửa trên phiếu, kết quả về chat + FPT Chat.

## WORKING DIR
`/Users/huyenduong/Documents/Dev/Git-lab/frt-agent-os/agentos`, nhánh `feat/access-request-chat-self-service` (tách từ `ci` `86ca2793`, không upstream — KHÔNG push lên `ci`).

## CONTEXT
- Chat ↔ quy trình đã nối: `_intent_chat.portal_turn` → `gateway_turn` (S4 `slots.fill`) → thiếu ô ⇒ hôm nay chỉ trả link form; Cowork có thẻ form `chat_cards.form_from_definition` (hiện mọi ô).
- SR-10.1 `wf_ams_sr_10_1` (pack W6) đang 1.6.0 trên `ci`; CI đã có 1.7.0 (nút Publish) ⇒ bản mới ≥ 1.9.0.
- aegis đã kiểm thật 2026-10-28 (spec §Context bảng 7 tool): `jira_list_groups`, `jira_list_projects`, `confluence_list_groups`, `confluence_list_spaces`; group của project = actor `atlassian-group-role-actor` của các vai (`jira_get_project_role`). `X-Confluence-Username` không bắt buộc.
- Test PG-only, hẹp: `source tmp/test-env.sh && .venv/bin/python -m pytest -n 0 -q -p no:cacheprovider <files>`. 9 test đỏ sẵn TD-2199 (W1-01) — không chase.

## QUYẾT ĐỊNH B
QĐ-1…QĐ-10 + OQ-1…OQ-13 trong spec (mục "Đề xuất cho Open Questions", B duyệt 2026-10-28). Đặc biệt: bảng `ams_jira_groups` đã bỏ; gợi ý chỉ từ aegis; OQ-13 bỏ actor là người trước khi lưu; OQ-8 AMS không sửa `username`/`issue_key`; OQ-3 không dựng chuông thông báo.

## CONSTRAINTS
rules.md §0 (harness, generic tier), §3 (no per-case), §4 (self-host LLM, guard), §5 (PG, migration idempotent), §6 (size budget, config allowlist, DRY), §13 (đọc trước khi viết, không bịa, không vẽ vời). Không commit, không deploy trong stage 1–3. Commit chỉ sau khi owner test và xác nhận (CLAUDE.md).

## STAGES (DAG)
Theo spec §Tasks — Stage 1: T-1, T-2, T-3, T-4, T-13 (song song) · Stage 2: T-5, T-6, T-7, T-14 · Stage 3: T-8 · Stage 4: T-9 E2E kind → T-10 docs → T-12 review + scan → (owner test) → commit → T-11 CI thật.
- Exit gate mỗi task: lệnh ở cột "Exit gate" của spec.
- Handoff: `docs/_handoff/access-request-chat-self-service-stage-N-done.md`.

## ORCHESTRATOR
đọc lại spec mỗi stage · giao sub-agent · tự chạy lại exit gate · FAIL ⇒ §13.3 · ghi handoff · stage kế.

## ERROR RECOVERY
agent trả thiếu ⇒ chạy lại phần thiếu · hạ tầng chết ⇒ khởi động lại, không mock · Context7 không có trong phiên ⇒ `unverified`.

## FINAL EXIT
T-1…T-14 ✅ · E2E kind xanh · review 0 P0–P1 · scan CLEAN · owner xác nhận · commit.
