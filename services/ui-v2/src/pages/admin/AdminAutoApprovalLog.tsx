/**
 * Trang `/admin/auto-approval-log` — "Nhật ký tự duyệt" (spec approval-policy-admin R-1, R-10):
 * lịch sử đổi chế độ + các lần đã tự duyệt. Quyền `auto_approval.admin`; vị trí IA: một màn của
 * khu Quản trị hệ thống (`ADMIN_SECTIONS`, ngay sau "Tự duyệt"), không thêm mục sidebar.
 */
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { AutoApprovalLogPanel } from "@/components/admin/AutoApprovalLogPanel";
import { AUTO_APPROVAL_LOG_MSG } from "@/components/admin/autoApprovalLog.messages";
import { t } from "@/lib/i18n";

export function AdminAutoApprovalLogPage() {
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.autoApprovalLog)}
      desc={t(AUTO_APPROVAL_LOG_MSG.desc)}
      capability="auto_approval.admin"
    >
      <AutoApprovalLogPanel />
    </AdminPage>
  );
}
