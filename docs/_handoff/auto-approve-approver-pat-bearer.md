# fix/1802 — auto-approve + approver_pat: service bearer thay cho bearer người duyệt

> Issue #1802 · milestone `auto-approve-and-access-confirmation` · branch `fix/1802-auto-approve-approver-pat-bearer`
> Spec nguồn: docs/specs/auto-approve-and-access-confirmation.html (R-A5, R-A6, Design dòng 124)

## ROOT CAUSE (xác nhận qua log worker production)
Traceback: `mcp_person_pat.py:251 raise PersonSessionExpired`.
- Bước ghi comment Jira dùng `approver_pat`. `person_identity()` nạp **bearer JWT** của người duyệt qua `load_approver_token` (dòng 245-248), rồi dòng 250-251 `if _needs_bearer(policy) and bearer_expired(bearer): raise PersonSessionExpired`.
- Khi **auto-duyệt** (`decided_by=system:auto`, `on_behalf_of=enabled_by`): KHÔNG có cú bấm Duyệt của người thật → `store_approver_token` chưa bao giờ vault bearer → `load_approver_token` trả None → `bearer_expired(None)=True` → raise → run park `awaiting_login`, comment không lên ticket.
- Phụ: cột `error` DB ghi "chưa đăng ký PAT" (do `refused_by_system` map khi park) → gây hiểu nhầm thiếu PAT, dù PAT có đủ (active/live). PAT (`person_credential`) hoạt động ĐÚNG.

## GENERIC GAP (G0)
Component **Security/Governance**: luồng `approver_pat` thiết kế cho "người thật bấm" (có bearer tươi). Nhánh auto-duyệt (spec R-A5) chỉ được lo ở tầng PAT (`approver_of` nhận `on_behalf_of`), CHƯA lo ở tầng **bearer**. Auto-duyệt không bao giờ có bearer người duyệt → gap.

## QUYẾT ĐỊNH (B duyệt) + khớp spec
- R-A5: bước ghi chạy bằng **PAT của người bật** → GIỮ NGUYÊN PAT (`person_credential(on_behalf_of)`).
- Bearer (thứ qua cổng aegis/gateway, KHÁC PAT): khi auto-duyệt, dùng **service JWT nền tảng** (`mcp_gateway_identity.service_bearer(tenant_id)`) thay cho bearer người duyệt. Không mượn PAT người khác → R-A6 vẫn thoả (PAT vẫn của người bật; comment vẫn đứng tên người bật vì Jira attribute theo PAT).
- Người thật bấm duyệt: KHÔNG đổi (vẫn load_approver_token + bearer_expired như cũ).

## FILES TO EDIT
1. `services/runtime/tools/mcp_person_pat.py`
   - `approver_of()`: trả thêm `auto: bool` (True khi quyết định gốc là `system:auto`). Hiện đã map decided_by→on_behalf_of nhưng mất dấu auto.
   - `_acting()`: trả thêm `auto` (tuple → thêm phần tử, hoặc trả dict).
   - `person_identity()`: khi `APPROVER_PAT` và `auto` → bearer = service JWT thay vì load_approver_token; KHÔNG raise PersonSessionExpired.
     * Ràng buộc kỹ thuật: `service_bearer` sync + gọi Keycloak (network). `person_identity` là sync, gọi từ `_resolve_token` (async). Mint service bearer Ở TẦNG ASYNC (`mcp_client_hub._resolve_token`) qua `asyncio.to_thread` rồi truyền vào `person_identity` (giống `owner_identity`). → thêm tham số `service_bearer_mint` (callable/đã mint) cho person_identity.
2. `services/runtime/tools/mcp_client_hub.py`
   - `_resolve_token` (async): nhánh approver_pat → mint service bearer off-loop khi cần, truyền vào person_identity.
3. (Lỗi phụ gộp MR) tag reporter `[~Nguyễn Minh Đạt]` → `[~31184]`: TÌM chỗ sinh `reporter_mention` (workflow `wf_ams_w1_01`? hay op synth?). Chưa định vị — bước sau.

## BOUNDARY CONTRACTS
- `approver_of` → `_acting` → `person_identity` → `_resolve_token`: đổi shape trả về của approver_of/_acting. Phải sửa MỌI caller của `approver_of` (grep: mcp_person_pat, mcp_person_session `refill_waits`→`_refill_one`, refused_by_system). ĐỌC CẢ HAI PHÍA.

## TEST (tái hiện, red khi revert)
- `services/tests/test_mcp_person_pat.py`: thêm test auto-approve (`decided_by=system:auto`, on_behalf_of=person, KHÔNG store_approver_token) + approver_pat → person_identity trả CallIdentity (bearer = service JWT, PAT = người bật), KHÔNG raise PersonSessionExpired.
- Giữ test người-thật hiện có (store bearer → dùng bearer đó, không service JWT).
- Chạy: `scripts/test-eks.sh services/tests/test_mcp_person_pat.py` (cần B chạy trên cluster).

## EXIT GATE
- Test mới PASS; test cũ không đỏ thêm.
- diff chỉ gồm files liệt kê trên.
- Message park sửa lại không còn hiểu nhầm "chưa đăng ký PAT" cho nhánh session-expired.
