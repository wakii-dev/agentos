/** Trang `/admin/settings` — cờ tính năng theo chuỗi, miền email được nhận thông báo, ngân sách bài dạy, định tuyến ý định, ảnh OCR chứng từ, đăng nhập SSO + kho văn bản (quyền `admin_flags.manage`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { IntentSettingsPanel } from "@/components/admin/IntentSettingsPanel";
import { KbSettingsPanel } from "@/components/admin/KbSettingsPanel";
import { NotifyRecipientDomainsPanel } from "@/components/admin/NotifyRecipientDomainsPanel";
import { SsoProvidersPanel } from "@/components/admin/SsoProvidersPanel";
import { TeachLessonSettingsPanel } from "@/components/admin/TeachLessonSettingsPanel";
import { TenantFlagsPanel } from "@/components/admin/TenantFlagsPanel";
import { WorkflowOcrSettingsPanel } from "@/components/admin/WorkflowOcrSettingsPanel";

export function AdminSettingsPage() {
  return (
    <AdminPage
      title="Cấu hình nền tảng"
      desc="Bật/tắt tính năng cho từng chuỗi, miền email được nhận thông báo, ngân sách bài dạy, định tuyến ý định, thời gian giữ ảnh OCR chứng từ, nút đăng nhập SSO và tham số kho văn bản. Khác trang Cài đặt cá nhân — đây là cấu hình cấp nền tảng, có ghi kiểm toán."
      capability="admin_flags.manage"
    >
      <div className="flex flex-col gap-10">
        <TenantFlagsPanel />
        <NotifyRecipientDomainsPanel />
        <TeachLessonSettingsPanel />
        <IntentSettingsPanel />
        <WorkflowOcrSettingsPanel />
        <SsoProvidersPanel />
        <KbSettingsPanel />
      </div>
    </AdminPage>
  );
}
