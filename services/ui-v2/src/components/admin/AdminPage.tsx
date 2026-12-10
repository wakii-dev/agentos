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
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";
import { ErrorNote, PageHeader } from "@/components/ui";
import { useCapability, useCapabilitySet } from "@/lib/useCapability";
import { PACK_TABLE_EDIT_CAPABILITY } from "@/lib/adminPackTablesApi";

export interface AdminSection {
  to: string;
  /** Descriptor của nhãn — dịch lúc hiển thị. */
  message: MessageDescriptor;
  /** Nhãn ĐÃ dịch theo ngôn ngữ đang chọn — getter `t(message)`, tính lại mỗi lần đọc. */
  readonly label: string;
  /** Permission key backend yêu cầu (`require_permission`). */
  capability: string;
}

/** Nhãn các màn quản trị — cũng là tiêu đề trang của từng màn (`pages/admin/*`). */
export const ADMIN_SECTION_MESSAGES = defineMessages({
  users: { id: "admin.shell.section-users", defaultMessage: "Người dùng", description: "Mục nội khu Quản trị + tiêu đề màn /admin/users" },
  rbac: { id: "admin.shell.section-rbac", defaultMessage: "Quyền theo vai trò", description: "Mục nội khu Quản trị + tiêu đề màn /admin/rbac" },
  policies: { id: "admin.shell.section-policies", defaultMessage: "Ngưỡng duyệt", description: "Mục nội khu Quản trị + tiêu đề màn /admin/policies" },
  autoApproval: { id: "admin.shell.section-auto-approval", defaultMessage: "Tự duyệt", description: "Mục nội khu Quản trị + tiêu đề màn /admin/auto-approval" },
  autoApprovalLog: { id: "admin.shell.section-auto-approval-log", defaultMessage: "Nhật ký tự duyệt", description: "Mục nội khu Quản trị + tiêu đề màn /admin/auto-approval-log" },
  departments: { id: "admin.shell.section-departments", defaultMessage: "Phòng ban", description: "Mục nội khu Quản trị + tiêu đề màn /admin/departments" },
  tenants: { id: "admin.shell.section-tenants", defaultMessage: "Chuỗi (tenant)", description: "Mục nội khu Quản trị /admin/tenants (pháp nhân / chuỗi)" },
  domains: { id: "admin.shell.section-domains", defaultMessage: "Lĩnh vực & tuân thủ", description: "Mục nội khu Quản trị + tiêu đề màn /admin/domains" },
  settings: { id: "admin.shell.section-settings", defaultMessage: "Cấu hình nền tảng", description: "Mục nội khu Quản trị + tiêu đề màn /admin/settings" },
  mcp: { id: "admin.shell.section-mcp", defaultMessage: "Kết nối hệ thống", description: "Mục nội khu Quản trị /admin/mcp-servers (kết nối MCP)" },
  capabilities: { id: "admin.shell.section-capabilities", defaultMessage: "Năng lực & thẻ mô tả", description: "Mục nội khu Quản trị + tiêu đề màn /admin/capabilities" },
  referenceTables: { id: "admin.shell.section-reference-tables", defaultMessage: "Bảng tra cứu", description: "Mục nội khu Quản trị + tiêu đề màn /admin/reference-tables" },
});

const MSG = defineMessages({
  navLabel: { id: "admin.shell.nav-label", defaultMessage: "Khu vực quản trị hệ thống", description: "aria-label của thanh điều hướng nội khu Quản trị" },
  noCapability: { id: "admin.shell.no-capability", defaultMessage: "Bạn chưa được cấp quyền {capability}. Liên hệ quản trị nền tảng — các thao tác bên dưới sẽ bị từ chối.", description: "Cảnh báo khi người dùng thiếu quyền vào màn quản trị; {capability} = mã quyền" },
});

/** Dựng một mục: `label` là getter dịch `message` lúc đọc (cùng mẫu `lib/nav.ts`). */
function adminSection(item: Omit<AdminSection, "label">): AdminSection {
  return {
    ...item,
    get label() {
      return t(item.message);
    },
  };
}

const S = ADMIN_SECTION_MESSAGES;
export const ADMIN_SECTIONS: AdminSection[] = [
  adminSection({ to: "/admin/users", message: S.users, capability: "rbac.admin" }),
  adminSection({ to: "/admin/rbac", message: S.rbac, capability: "rbac.admin" }),
  adminSection({ to: "/admin/policies", message: S.policies, capability: "rbac.admin" }),
  // spec approval-policy-admin R-1/R-9/R-10: tự duyệt bước duyệt + nhật ký (quản trị nền tảng).
  adminSection({ to: "/admin/auto-approval", message: S.autoApproval, capability: "auto_approval.admin" }),
  adminSection({ to: "/admin/auto-approval-log", message: S.autoApprovalLog, capability: "auto_approval.admin" }),
  adminSection({ to: "/admin/departments", message: S.departments, capability: "departments.admin" }),
  adminSection({ to: "/admin/tenants", message: S.tenants, capability: "tenants.admin" }),
  adminSection({ to: "/admin/domains", message: S.domains, capability: "domains.admin" }),
  adminSection({ to: "/admin/settings", message: S.settings, capability: "admin_flags.manage" }),
  adminSection({ to: "/admin/mcp-servers", message: S.mcp, capability: "mcp.admin" }),
  // capability-registry T-4b / R-3: duyệt thẻ năng lực + câu ví dụ (cùng khu quản trị).
  adminSection({ to: "/admin/capabilities", message: S.capabilities, capability: "capabilities.admin" }),
  // factory S1e TD-1976: masterdata của gói nhân viên số (pack tables), sửa theo phiên bản.
  adminSection({ to: "/admin/reference-tables", message: S.referenceTables, capability: PACK_TABLE_EDIT_CAPABILITY }),
];

function AdminSectionNav() {
  const tabStripRef = useTabStrip();
  const { can } = useCapabilitySet();
  const items = ADMIN_SECTIONS.filter((s) => can(s.capability));
  if (items.length === 0) return null;
  return (
    <nav ref={tabStripRef} aria-label={t(MSG.navLabel)} className={`mb-6 flex gap-1 ${TAB_STRIP_CLASS}`}>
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
          {t(s.message)}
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
            message={t(MSG.noCapability, { capability })}
          />
        </div>
      )}
      {children}
    </>
  );
}
