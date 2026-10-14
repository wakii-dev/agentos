# Period dataset retention — phạm vi review spec con

Tài liệu này ghi lại ranh giới giữa hai spec con đã được human owner phê duyệt
out-of-band ngày 2026-09-23 và spec cha `period-dataset-retention.html`.

## Trạng thái phê duyệt

- `dataset-persist-activity.html`: Requirements, Design và Tasks đã được phê duyệt.
- `dataset-read-activity.html`: Requirements, Design và Tasks đã được phê duyệt.
- `dataset-completeness-gate.html`: spec con cho coverage tracking + fail-loud
  missing-date gate; approval state được quản lý out-of-band theo working model.
- `period-dataset-retention.html`: không sửa và không thay đổi trạng thái phê duyệt;
  spec cha vẫn thuộc quyền review của B/owner.

## Điểm lệch hoặc phần mở so với spec cha

- Hai spec con triển khai catalog, migration và activity read/write cần thiết cho
  boundary period-dataset, nhưng không tuyên bố hoàn tất toàn bộ retention/reporting
  trong spec cha.
- Tầng đọc chỉ hỗ trợ sáu kỳ tương đối đã chốt; quý/QTD, kỳ năm và arbitrary period
  vẫn ngoài phạm vi.
- Completeness/missing-date gate, aggregate, reconcile, report và retention purge
  không thuộc hai spec con.
- `dataset_register` được tách khỏi `dataset_persist` nhưng có composite
  `dataset_store` để giữ canonical register → persist wiring.
- Trial Mode A là synthetic/no-DB; Mode B dùng transaction sandbox và rollback.
- UI upload mẫu đã nối với endpoint validate-sample; raw-read 403 đã dùng canonical
  `PERMISSION_DENIED` problem shape trên các route publish/activate/trial/run.
- Evidence E2E trên kind vẫn để owner thực hiện trước khi kết luận feature hoàn tất.
- Đây là thay đổi L3 liên quan dữ liệu tài chính; human approver và Responsible AI
  Checklist vẫn là merge gate độc lập, không được suy ra từ approval spec con.

## Baseline review

Review code dùng merge-base của `origin/ci` và nhánh feature. Remote ref chưa được
refresh trong phiên review nếu `git fetch` không được cấp quyền; verdict phải nêu rõ
giới hạn này.
