/** Trang `/admin/mcp-servers` — "Kết nối hệ thống": máy chủ + công cụ MCP (quyền `mcp.admin`, R-12). */
import { defineMessages, t } from "@/lib/i18n";
import { AdminPage } from "@/components/admin/AdminPage";
import { McpServersPanel } from "@/pages/admin/mcp/McpServersPanel";
import { McpCredentialsAdminPanel } from "@/pages/admin/mcp/McpCredentialsAdminPanel";
import { McpEndpointsPanel } from "@/pages/admin/mcp/McpEndpointsPanel";
import { VendorProfilesPanel } from "@/pages/admin/mcp/VendorProfilesPanel";
import { useCapability } from "@/lib/useCapability";

const MSG = defineMessages({
  title: { id: "admin.mcp.page.title", defaultMessage: "Kết nối hệ thống", description: "Tiêu đề trang quản trị Kết nối hệ thống (MCP)" },
  desc: { id: "admin.mcp.page.desc", defaultMessage: "Máy chủ MCP và công cụ của từng hệ thống công ty: làm mới danh mục từ cổng MCP, xác nhận nhãn đọc/ghi và mức uỷ quyền, chọn công cụ mỗi chuỗi được dùng. Mọi thay đổi có lý do và được ghi kiểm toán.", description: "Mô tả trang Kết nối hệ thống" },
});

export function AdminMcpServersPage() {
  // mcp-enabler R-11: kết nối cá nhân (metadata + thu hồi) — quyền riêng `mcp.credential.admin`.
  const canCredentials = useCapability("mcp.credential.admin").allowed;
  return (
    <AdminPage
      title={t(MSG.title)}
      desc={t(MSG.desc)}
      capability="mcp.admin"
    >
      <McpServersPanel />
      {/* B 2026-10-25: địa chỉ từng hệ thống ở CI / UAT / Production (cùng quyền mcp.admin). */}
      <div className="mt-8"><McpEndpointsPanel /></div>
      {/* spec mcp-external-gateway T-8: hồ sơ hãng ngoài (dữ liệu, cùng quyền mcp.admin). */}
      <div className="mt-8"><VendorProfilesPanel /></div>
      {canCredentials && <div className="mt-8"><McpCredentialsAdminPanel /></div>}
    </AdminPage>
  );
}
