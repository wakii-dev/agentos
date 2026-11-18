/**
 * Trang `/admin/auto-approval` — "Tự duyệt" (spec approval-policy-admin R-1, R-9): chế độ tự duyệt
 * của từng bước duyệt theo chuỗi. Quyền `auto_approval.admin` (khớp
 * `routes_admin_auto_approval._PERM`); vị trí IA: một màn của khu Quản trị hệ thống
 * (`ADMIN_SECTIONS`, ngay sau "Ngưỡng duyệt"), không thêm mục sidebar.
 */
import { AdminPage, ADMIN_SECTION_MESSAGES } from "@/components/admin/AdminPage";
import { AutoApprovalPanel } from "@/components/admin/AutoApprovalPanel";
import { AUTO_APPROVAL_MSG } from "@/components/admin/autoApproval.messages";
import { t } from "@/lib/i18n";

export function AdminAutoApprovalPage() {
  return (
    <AdminPage
      title={t(ADMIN_SECTION_MESSAGES.autoApproval)}
      desc={t(AUTO_APPROVAL_MSG.desc)}
      capability="auto_approval.admin"
    >
      <AutoApprovalPanel />
    </AdminPage>
  );
}
