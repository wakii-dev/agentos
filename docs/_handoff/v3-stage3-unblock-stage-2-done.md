# v3-stage3-unblock — Stage 2 done
| T | Kết quả | Handoff |
|---|---|---|
| T-6+T-7 O-5 | `uploaded_samples` trên projection bản nháp (`routes_teams_drafts.get_draft`, cả `/teams/{id}` và `/v2/setup/teams/{id}`); FE hydrate qua `teachReducer`; xoá 2 nhánh chết `TeamCreate.tsx` | `v3-stage3-unblock-T-6-7-done.md` |
| T-8 O-6 | core `/auth/login` trả refresh_token/expires_in + `POST /auth/refresh` (`auth_keycloak.py`); BFF `refresh.ts` chủ động + single-flight + luân chuyển; `/auth/refresh` bị proxy chặn | `…-T-8-done.md` |
| T-13 O-8 | Cowork journal bền vững (`journal.rs`), ack sau khi ghi đĩa, khôi phục `host_restarted`; gateway không cần sửa `src/`; mô tả ack trong `edge-frame.schema.json` | `…-T-13-done.md` |
Cổng (lệnh thật): bff 136 · ui-v2 check:fe + vitest 495/495 · cowork 280/0 · gateway 74/0 · pytest 6 file 102 · guardrails 0 BLOCKED · contracts-gen idempotent.
Việc chuyển sang Stage 3/4: thêm bước `page.reload()` cho O-5 trong `e2e/teach.spec.ts`; E2E O-6 phiên 30′; E2E O-8k/O-8s.
