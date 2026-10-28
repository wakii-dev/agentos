# SR-10.1 qua aegis — handoff phiên 2026-10-27 (tạm dừng theo yêu cầu owner)

> Spec: `docs/specs/mcp-aegis-jira-confluence.html` (R-1…R-24) · Spec phụ: `docs/specs/pack-sync-after-deploy.html`
> Owner: kỹ sư tích hợp MCP (DatNM) · B: KhoiPD · AMS duyệt test: thanhntq2 (chị Thanh, quản trị Jira)

## 1. Đã vào `ci` (đã merge)

| MR / nhánh | Commit | Nội dung |
|---|---|---|
| `feat/mcp-aegis-jira-confluence` | 41f52987, 7cf3087c (merge 1c28fed3) | SR-10.1 qua aegis, PAT theo từng người (`runner_pat`/`approver_pat`); 1.4.0: AMS duyệt là xong (bỏ hand-off W1-04), không cần ticket, overlay `omit`, `degrade_when_skipped.unless` |
| `feat/pack-sync-after-deploy` | 9ae2946e (merge 70a4fe99) | api boot tự nạp pack đổi nội dung (`workforce_seed/pack_sync.py`, manifest `packs/sync/manifest.json`, bảng `pack_sync_state`, `AGENTOS_PACK_SYNC_MODE` off/auto/approve) |
| `feat/sr10-jira-group` | 93c7a703 (merge e6334ff0) | SR-10.1 1.6.0: Jira theo group (`jira_add_user_to_group`) + theo vai trò project; dừng trước duyệt khi "đã thuộc group" / "không xin gì" (R-19, R-20); đọc lại xác nhận sau khi cấp (R-21); 5 mock Atlassian chung 1 pod trên kind; `library-atlassian-aegis` 1.2.0 |
| `fix/api-image-mock-modules` | a6670865 (merge 003bc349) | `infra/docker/api.Dockerfile` copy thêm `tools/mcp_mock/reflects.py` + `answers.py` (thiếu ⇒ chạy thử thư viện hỏng ⇒ W6 không nạp trên CI) |

## 2. Trạng thái CI (`https://ci-agentos.frt.vn`, kiểm 17:05)

- `env.ci` api: `AGENTOS_PACK_SYNC_MODE='auto'`, `AGENTOS_PACK_SYNC_MAINTAINER='khoipd'`, `AGENTOS_MCP_AEGIS_BASE_URL` = **https** (http bị `insecure_scheme`). Owner đã đổi; CA cert tự ký của `ci-aegis.frt.local` — chưa kiểm đã mount `AGENTOS_MCP_CA_BUNDLE` hay chưa, nhưng lượt đọc ticket thật `AIN-1311` đã chạy OK.
- *Kết nối của tôi* có mục **Jira** và **Confluence** (5 server aegis đã nạp).
- **SR-10.1 `wf_ams_sr_10_1.fptshop` = published, số 1.7.0, nội dung = pack 1.6.0** (nút Publish tự tăng số). Chủ sở hữu W6 trên CI: `factory.admin.fpt`.
- Đã làm tay (qua API bằng `factory.admin.fpt`): gắn kết nối Tailieu giả `ci-mock` (`mcpc_37d701fa98d04903`) cho W6 hai lần (lần 2 vì 1.6.0 đổi id bước Tailieu `s04c`→`s04d`) + Publish hai lần.
- OQ-1 (aegis nhận token Portal v3): **đã đóng** — đọc ticket thật qua aegis từ CI thành công.
- Chưa có lượt **ghi thật** nào lên Jira.

## 3. Cập nhật 2026-10-28 — R-24 BỎ, làm theo spec mới

- **Bảng group nhập tay (R-24, `ams_jira_groups`) đã gỡ khỏi nhánh, chưa từng commit** (owner 2026-10-28). Lý do: team aegis đã mở tool liệt kê — kiểm thật 2026-10-28 trên `https://ci-aegis.frt.local/mcp/*`: `jira_list_groups(query,max_results)` → `{total, groups[str]}` (194 group), `jira_list_projects()` → 327 `{id,key,name,type,archived}`, `confluence_list_groups(limit,start)` → `{start,size,groups[str]}` (lẫn group AD hệ thống), `confluence_list_spaces(limit,space_key,start,type)` → `{spaces[{key,name,type,url}]}`. Group của project suy được: `jira_list_project_roles(TADS)` + `jira_get_project_role` ⇒ vai trò "Project Developers" có group `bo-fptshop`, `bo-ketoan-longchau`, `bo-longchau`, `DX all team`. Confluence chưa có tool space → group.
- **Spec mới:** `docs/specs/access-request-chat-self-service.html` — người non-tech tự xin quyền qua chat Hỏi Đáp Quy Định: form trong chat chỉ hiện ô còn thiếu (chung mọi quy trình), dán link ⇒ project/space, gợi ý group từ aegis, kiểm đăng nhập lần đầu theo từng hệ thống trước khi tới AMS, AMS sửa trên phiếu, kết quả về chat + FPT Chat, sửa TD-2219. **Chờ `approve spec access-request-chat-self-service`** (các OQ đã có phương án đề xuất trong spec).
- Nhánh `feat/sr10-jira-group-catalog` hiện chỉ còn: spec mới, 1 dòng Changelog ở spec cha, TD-2199 + TD-2219 trong sổ nợ, file handoff này. `origin/ci` đã đi tới `86ca2793` ⇒ rebase trước MR.
- Bản SR-10.1 kế tiếp phải **> 1.7.0** (CI đã có 1.7.0 do nút Publish) — spec mới đặt ≥ 1.9.0.
- PAT test (Jira + Confluence của tester, Confluence username kèm header `X-Confluence-Username`) đã dán trong chat 2026-10-28 ⇒ phải Revoke sau test; chỉ lưu ở scratchpad phiên, không commit.

## 4. Chặn ngoài (owner / Keycloak / aegis)

- **Quyền AgentOS trên realm `ain-dev`:** DatNM11 bị "Tài khoản chưa có quyền dùng chức năng này" khi chạy ⇒ cần vai `finance.operator` (`runs.trigger`); thanhntq2 cần `finance.approver` (`approvals.decide`). Đăng xuất/đăng nhập lại sau khi gán.
- **PAT chị Thanh đã bị dán vào chat** ⇒ phải Revoke trên Jira, tạo PAT mới, tự đăng ký ở *Kết nối của tôi*. Không ai dùng PAT của người khác.
- **Mã nhân viên dạng số** của quangnmp (tên đăng nhập Jira ở FRT là số, vd `31184`; `DatNM11`/`quangnmp` là email/AD).
- **Team aegis:** thêm client AgentOS v3 vào UC-AO-001 (hiện ghi `agentops-web`); xác nhận server ghi là `jira-admin`/`confluence-admin`; (R-23, chưa ghi spec) thêm 4 tool đọc `jira_list_groups`, `jira_list_projects`, `confluence_list_spaces`, `confluence_list_groups` để gợi ý tự động.
- Rủi ro chỉ lượt ghi thật mới trả lời: group đồng bộ từ AD có thêm được qua Jira không; thêm trùng vai trò; hình dạng thật của `jira_get_project_role` (TD-2127).

## 5. Bẫy đã gặp (đọc trước khi làm tiếp)

- Deploy chỉ đưa code; pack vào DB nhờ bộ tự nạp — chỉ nạp khi dấu vân tay nội dung đổi; quy trình `tested` không tự phát hành lại sau khi chủ sở hữu gắn kết nối (TD-2123).
- Nút Publish tạo version mới (+1 minor) ⇒ số version pack kế tiếp phải lớn hơn số trên CI.
- Đổi id bước (generator đánh số lại) ⇒ binding kết nối chủ sở hữu theo lượt dùng cũ không áp cho lượt mới ⇒ gắn lại.
- Tách module trong `tools/mcp_mock/` ⇒ phải thêm file vào `infra/docker/api.Dockerfile` (test `test_image_ships_tool_contracts.py` — luôn chạy nó khi đụng `tools/`).
- `AGENTOS_PACK_SYNC_MAINTAINER` phải là chủ sở hữu dòng thư viện trên CI (TD-2113).
- Cổng phát hành đòi cả kết nối Tailieu dù không dùng (TD-2122) ⇒ trên CI dùng kết nối giả `ci-mock`.
- `git stash@{0}` ("sr-10.1 aegis wip", nhánh cũ) là bản chụp trước rebase đầu tiên — nội dung đã commit; có thể bỏ khi owner đồng ý.
- Scratchpad phiên có `jira.pat`/`confluence.pat` (PAT DatNM11), `factory.pw`, `user.token` — không commit; owner nên thu hồi PAT sau test.

## 6. Kịch bản test thật khi gỡ chặn (SR-10.1 trên CI)

DatNM11: *Chạy quy trình* → "Phân quyền Confluence, Jira, tailieu" → Mã nhân viên = **mã số** quangnmp · Link/space/project = mô tả · **Group Jira cần add** = `bo-longchau` (hoặc `DX all team`) · còn lại trống → Chạy → *Chờ duyệt*. Chị Thanh: *Phiếu duyệt* → Đồng ý duyệt (PAT mới). Đúng ⇒ *Hoàn thành* (đã thêm + đọc lại thấy group). Gửi mã lượt chạy nếu dừng.
