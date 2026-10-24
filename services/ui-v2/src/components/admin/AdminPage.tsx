/**
 * Vỏ chung của khu vực **Quản trị hệ thống**: tiêu đề + điều hướng nội khu +
 * cảnh báo khi thiếu quyền.
 *
 * Vị trí trong IA: 7 màn admin là MỘT khu vực, vào từ một mục nav duy nhất
 * ("Quản trị hệ thống" → `/admin/users`), rồi đi ngang giữa các màn bằng thanh
 * điều hướng ở đây. Không rải 7 mục vào sidebar (rules §13.1: mỗi mục nav mới
 * phải có chỗ trong IA — khu vực quản trị là một chỗ).
 *
 * `ADMIN_SECTIONS` là nguồn DUY NHẤT của danh sách màn admin (thanh nav ở đây,
 * và INTEGRATION REQUEST cho `App.tsx`/`lib/nav.ts` đọc cùng danh sách này).
 *
 * Quyền: mỗi màn gắn `capability` khớp `require_permission` của route backend.
 * Mục nào không có quyền thì ẩn khỏi thanh nav; vào thẳng URL vẫn render nhưng
 * hiện cảnh báo rõ ràng và backend trả 403 — màn không bao giờ im lặng trống
 * (cùng mẫu `GuardAdmin`).
 */
import { type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { cn } from "@/lib/format";
import { ErrorNote, PageHeader } from "@/components/ui";
import { useCapability, useCapabilitySet } from "@/lib/useCapability";

export interface AdminSection {
  to: string;
  label: string;
  /** Permission key backend yêu cầu (`require_permission`). */
  capability: string;
}

export const ADMIN_SECTIONS: AdminSection[] = [
  { to: "/admin/users", label: "Người dùng", capability: "rbac.admin" },
  { to: "/admin/rbac", label: "Quyền theo vai trò", capability: "rbac.admin" },
  { to: "/admin/policies", label: "Ngưỡng duyệt", capability: "rbac.admin" },
  { to: "/admin/departments", label: "Phòng ban", capability: "departments.admin" },
  { to: "/admin/tenants", label: "Chuỗi (tenant)", capability: "tenants.admin" },
  { to: "/admin/domains", label: "Lĩnh vực & tuân thủ", capability: "domains.admin" },
  { to: "/admin/settings", label: "Cấu hình nền tảng", capability: "admin_flags.manage" },
  { to: "/admin/mcp-servers", label: "Kết nối hệ thống", capability: "mcp.admin" },
  // capability-registry T-4b / R-3: duyệt thẻ năng lực + câu ví dụ (cùng khu quản trị).
  { to: "/admin/capabilities", label: "Năng lực & thẻ mô tả", capability: "capabilities.admin" },
  // factory S1e TD-1976: masterdata của gói nhân viên số (pack tables), sửa theo phiên bản.
  { to: "/admin/reference-tables", label: "Bảng tra cứu", capability: "admin_flags.manage" },
];

function AdminSectionNav() {
  const { can } = useCapabilitySet();
  const items = ADMIN_SECTIONS.filter((s) => can(s.capability));
  if (items.length === 0) return null;
  return (
    <nav aria-label="Khu vực quản trị hệ thống" className="mb-6 flex gap-1 overflow-x-auto">
      {items.map((s) => (
        <NavLink
          key={s.to}
          to={s.to}
          className={({ isActive }) =>
            cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              isActive ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )
          }
        >
          {s.label}
        </NavLink>
      ))}
    </nav>
  );
}

export function AdminPage({
  title, desc, capability, children,
}: {
  title: string;
  desc?: string;
  /** Permission của màn này — thiếu thì hiện cảnh báo, không ẩn nội dung. */
  capability: string;
  children: ReactNode;
}) {
  const cap = useCapability(capability);
  return (
    <>
      <PageHeader title={title} desc={desc} />
      <AdminSectionNav />
      {cap.resolved && !cap.allowed && (
        <div className="mb-5">
          <ErrorNote
            message={`Bạn chưa được cấp quyền ${capability}. Liên hệ quản trị nền tảng — các thao tác bên dưới sẽ bị từ chối.`}
          />
        </div>
      )}
      {children}
    </>
  );
}
