# Mẫu ĐẦU VÀO — làm một UC AMS mới

Dùng cùng **master prompt** trong [ams-use-case-playbook.md](ams-use-case-playbook.md#master-prompt--làm-một-uc-tới-done).

1. Copy nguyên khối master prompt.
2. Điền 3 dòng ở mục `# ĐẦU VÀO` (khối dưới).
3. Dán vào một phiên mới (model mạnh nhất, mở trong repo `agentos`). Mỗi người một UC, một phiên.

```markdown
# ĐẦU VÀO (người chạy chỉ điền 3 dòng)
- UC: <mã, vd INC-05.2>
- Sheet AMS: <dán dòng Use_case + các dòng Bước của UC>
- Ticket test (không bắt buộc): <FADS-…, TADS-…>
```

Mọi thứ khác (workflow, pack, token, tenant, Monitor test, quyền, kiểm UC song song) là **mặc định** ghi sẵn trong master prompt; phiên tự tra ở Pha 1. Để trống ticket test thì phiên đề xuất tạo ticket "[AI TEST] …" và chỉ tạo khi anh chị đồng ý.

## Kiểm trước khi dán

- [ ] PAT Jira của anh chị còn hạn (anh chị là Monitor test mặc định).
- [ ] Ticket test (nếu điền) là ticket mới, chưa phiên nào chạy.
