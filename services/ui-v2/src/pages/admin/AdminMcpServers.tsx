/** Trang `/admin/mcp-servers` — "Kết nối hệ thống": máy chủ + công cụ MCP (quyền `mcp.admin`, R-12). */
import { AdminPage } from "@/components/admin/AdminPage";
import { McpServersPanel } from "@/pages/admin/mcp/McpServersPanel";
import { McpCredentialsAdminPanel } from "@/pages/admin/mcp/McpCredentialsAdminPanel";
import { useCapability } from "@/lib/useCapability";

export function AdminMcpServersPage() {
  // mcp-enabler R-11: kết nối cá nhân (metadata + thu hồi) — quyền riêng `mcp.credential.admin`.
  const canCredentials = useCapability("mcp.credential.admin").allowed;
  return (
    <AdminPage
      title="Kết nối hệ thống"
      desc="Máy chủ MCP và công cụ của từng hệ thống công ty: làm mới danh mục từ cổng MCP, xác nhận nhãn đọc/ghi và mức uỷ quyền, chọn công cụ mỗi chuỗi được dùng. Mọi thay đổi có lý do và được ghi kiểm toán."
      capability="mcp.admin"
    >
      <McpServersPanel />
      {canCredentials && <div className="mt-8"><McpCredentialsAdminPanel /></div>}
    </AdminPage>
  );
}
