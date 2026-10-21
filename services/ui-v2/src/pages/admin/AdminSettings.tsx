/** Trang `/admin/settings` — cờ tính năng theo chuỗi + đăng nhập SSO + kho văn bản (quyền `admin_flags.manage`). */
import { AdminPage } from "@/components/admin/AdminPage";
import { KbSettingsPanel } from "@/components/admin/KbSettingsPanel";
import { SsoProvidersPanel } from "@/components/admin/SsoProvidersPanel";
import { TenantFlagsPanel } from "@/components/admin/TenantFlagsPanel";

export function AdminSettingsPage() {
  return (
    <AdminPage
      title="Cấu hình nền tảng"
      desc="Bật/tắt tính năng cho từng chuỗi, nút đăng nhập SSO và tham số kho văn bản. Khác trang Cài đặt cá nhân — đây là cấu hình cấp nền tảng, có ghi kiểm toán."
      capability="admin_flags.manage"
    >
      <div className="flex flex-col gap-10">
        <TenantFlagsPanel />
        <SsoProvidersPanel />
        <KbSettingsPanel />
      </div>
    </AdminPage>
  );
}
