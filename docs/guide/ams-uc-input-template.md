# Mẫu ĐẦU VÀO — làm một UC AMS mới

Dùng cùng **master prompt** trong [ams-use-case-playbook.md](ams-use-case-playbook.md#master-prompt--làm-một-uc-tới-done).

Cách dùng:

1. Copy nguyên khối master prompt.
2. Thay mục `# ĐẦU VÀO` bằng khối dưới đây, rồi điền các chỗ `<…>`.
3. Dán vào một phiên điều phối mới, dùng model mạnh nhất và mở trong repo `agentos`. Mỗi người một UC, một phiên.

Điền đủ trước khi chạy. Ô nào để trống thì phiên sẽ dừng ở Pha 1 và hỏi lại.

```markdown
# ĐẦU VÀO (điền trước khi chạy)
- UC: <mã UC, vd INC-05.2> · workflow: <wf_ams_…> · pack: services/runtime/workforce_seed/packs/<file pack>.json
- Sheet AMS (dán nguyên văn):
  - Use_case: <dòng Use_case>
  - Bước: <các dòng Bước của UC, mỗi bước một dòng>
- Spec: docs/specs/ams-use-case-contract.html (luồng chuẩn TO-BE, R-1..R-12)
- Ticket test, tiêu đề "[AI TEST] …", ticket MỚI cho mỗi lượt:
  - fptshop (FADS): đủ dữ liệu <key> · thiếu dữ liệu <key> · chưa có Monitor <key>
  - long_chau (TADS): đủ dữ liệu <key> · thiếu dữ liệu <key> · chưa có Monitor <key>
  - Cần ảnh đính kèm: <có/không — ảnh gì>
- Monitor test: <username> (đăng nhập "Đăng nhập FPTShop", role ams.approver, PAT Jira còn hạn)
- Người duyệt AMS thứ hai: <username>
- Tenant: fptshop VÀ long_chau
- Hệ thống UC đọc/ghi: <server MCP, vd jira / aegis / oms>
  - Chiến lược token từng bước: <user | item_actor_sso | runner_pat | skill_owner_secret>
- Quyền chủ dự án giao:
  - Merge khi đủ 4 cổng: <có/không>
  - Đặt chính sách duyệt / gắn kết nối bằng API admin: <có/không>
  - Xoá pod khi deploy kẹt khoá migrate: <hỏi trước/có>
- UC khác đang chạy song song, cùng chạm pack này: <mã UC hoặc "không">. Nếu có thì làm lần lượt, merge xong mới tới lượt sau.
```

## Kiểm nhanh trước khi dán

- [ ] Ticket test là ticket mới, chưa phiên nào chạy. Ticket cũ đã bị khoá hoặc sẽ dùng lại phiếu cũ.
- [ ] Monitor test đăng nhập Portal được và PAT Jira còn hạn.
- [ ] Có đủ ticket cho cả hai tenant.
- [ ] Không có người khác đang sửa cùng file pack. Nếu có, ghi tên UC đó ở dòng cuối.
- [ ] Điều gì cần nới luật nền tảng thì để phiên hỏi chủ dự án, không ghi sẵn vào ĐẦU VÀO.
