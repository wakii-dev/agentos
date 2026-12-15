/**
 * Nhãn cho các loại sự kiện nhật ký `work_intake.*` của Đăng ký Oshin số (spec work-intake, D32): ghi ở
 * `services/runtime/work_intake/{store,lifecycle,retention}.py` và `services/api/routes_work_intake_{manage,bridge}.py`. Cùng mẫu với `auditEventCatalogTicket.ts` (tách file
 * để `auditEventCatalog.ts` giữ ≤ 500 dòng); `auditEventCatalogExtra.ts` trải `WORK_INTAKE_EVENT_META` vào
 * `EXTRA_EVENT_META`. Hợp đồng: `auditEventCatalog.test.ts`. Bản dịch EN: `src/i18n/en/admin.json`.
 */
import { defineMessages } from "@/lib/i18n";
import type { CatalogSeverity } from "@/lib/auditEventCatalog";

const M = defineMessages({
  workIntakeCreated: { id: "admin.audit.event.work-intake-created", defaultMessage: "Tạo phiếu đăng ký Oshin số", description: "Nhãn loại sự kiện nhật ký `work_intake.created`" },
  workIntakeUpdated: { id: "admin.audit.event.work-intake-updated", defaultMessage: "Sửa thông tin quản lý phiếu đăng ký Oshin số", description: "Nhãn loại sự kiện nhật ký `work_intake.updated` (D22: team sửa người phụ trách, người dạy, phiếu trùng…)" },
  workIntakeSubmitted: { id: "admin.audit.event.work-intake-submitted", defaultMessage: "Gửi phiếu đăng ký Oshin số cho team AI", description: "Nhãn loại sự kiện nhật ký `work_intake.submitted`" },
  workIntakeStatusChanged: { id: "admin.audit.event.work-intake-status-changed", defaultMessage: "Đổi trạng thái phiếu đăng ký Oshin số", description: "Nhãn loại sự kiện nhật ký `work_intake.status_changed`" },
  workIntakeDuplicateChecked: { id: "admin.audit.event.work-intake-duplicate-checked", defaultMessage: "Kiểm trùng phiếu đăng ký Oshin số", description: "Nhãn loại sự kiện nhật ký `work_intake.duplicate_checked`" },
  workIntakeDuplicateAcknowledged: { id: "admin.audit.event.work-intake-duplicate-acknowledged", defaultMessage: "Người gửi trả lời kết quả kiểm trùng phiếu đăng ký Oshin số", description: "Nhãn loại sự kiện nhật ký `work_intake.duplicate_acknowledged`" },
  workIntakeViewedCrossTenant: { id: "admin.audit.event.work-intake-viewed-cross-tenant", defaultMessage: "Xem phiếu đăng ký Oshin số của pháp nhân khác", description: "Nhãn loại sự kiện nhật ký `work_intake.viewed_cross_tenant`" },
  workIntakeAttachmentExpired: { id: "admin.audit.event.work-intake-attachment-expired", defaultMessage: "Tệp đính kèm phiếu đăng ký Oshin số hết hạn lưu", description: "Nhãn loại sự kiện nhật ký `work_intake.attachment_expired`" },
  workIntakeDraftsWithdrawn: { id: "admin.audit.event.work-intake-drafts-withdrawn", defaultMessage: "Tự rút phiếu nháp đăng ký Oshin số để quá lâu", description: "Nhãn loại sự kiện nhật ký `work_intake.drafts_withdrawn` (D12: nháp không sửa quá AGENTOS_WORK_INTAKE_DRAFT_IDLE_DAYS ngày)" },
  workIntakeExported: { id: "admin.audit.event.work-intake-exported", defaultMessage: "Xuất danh sách phiếu đăng ký Oshin số", description: "Nhãn loại sự kiện nhật ký `work_intake.exported` (routes_work_intake_manage: team tải tệp Excel/CSV/JSON theo bộ lọc)" },
  workIntakeTeachLinked: { id: "admin.audit.event.work-intake-teach-linked", defaultMessage: "Gắn phiên dạy việc vào phiếu đăng ký Oshin số", description: "Nhãn loại sự kiện nhật ký `work_intake.teach_linked` (routes_work_intake_bridge: nút Bắt đầu dạy việc gắn phiên dạy vào phiếu)" },
});

export const WORK_INTAKE_EVENT_META = {
  "work_intake.created": { label: M.workIntakeCreated, severity: "ok" },
  "work_intake.updated": { label: M.workIntakeUpdated, severity: "ok" },
  "work_intake.submitted": { label: M.workIntakeSubmitted, severity: "ok" },
  "work_intake.status_changed": { label: M.workIntakeStatusChanged, severity: "ok" },
  "work_intake.duplicate_checked": { label: M.workIntakeDuplicateChecked, severity: "ok" },
  "work_intake.duplicate_acknowledged": { label: M.workIntakeDuplicateAcknowledged, severity: "ok" },
  "work_intake.viewed_cross_tenant": { label: M.workIntakeViewedCrossTenant, severity: "warn" },
  "work_intake.attachment_expired": { label: M.workIntakeAttachmentExpired, severity: "ok" },
  "work_intake.drafts_withdrawn": { label: M.workIntakeDraftsWithdrawn, severity: "ok" },
  "work_intake.exported": { label: M.workIntakeExported, severity: "ok" },
  "work_intake.teach_linked": { label: M.workIntakeTeachLinked, severity: "ok" },
} satisfies Record<string, { label: (typeof M)[keyof typeof M]; severity: CatalogSeverity }>;
