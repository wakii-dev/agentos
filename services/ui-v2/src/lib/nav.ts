import { PlayCircle, PlusCircle, KeyRound, History, BookOpen, MessagesSquare, Library, ShieldCheck, Users, Lightbulb, Stamp, Inbox, ScrollText, LayoutTemplate, TrendingUp, ShieldHalf, SlidersHorizontal, type LucideIcon } from "lucide-react";

/** Một mục điều hướng chính của Portal v2. */
export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /**
   * Permission key bắt buộc để THẤY mục này (so với `capabilities` từ /auth/me).
   * Không khai ⇒ mọi người đã đăng nhập đều thấy. Đây chỉ là lớp hiển thị —
   * quyết định truy cập vẫn ở backend (`require_permission`).
   */
  capability?: string;
}

/**
 * Nguồn DUY NHẤT của danh sách tab (DRY — working-model §4.1).
 * AppShell (sidebar) và trang Giới thiệu chung cùng đọc mảng này để không lệch
 * khi thêm/sửa tab. "Giới thiệu chung" đặt đầu tiên làm cửa vào cho người mới.
 */
export const NAV_ITEMS: NavItem[] = [
  { to: "/overview", label: "Giới thiệu chung", icon: BookOpen },
  { to: "/kb-chat", label: "Hỏi đáp quy định", icon: MessagesSquare },
  { to: "/workflows", label: "Chạy quy trình", icon: PlayCircle },
  { to: "/teams", label: "Tạo quy trình", icon: PlusCircle },
  { to: "/sessions", label: "Phiên đăng nhập", icon: KeyRound },
  { to: "/runs", label: "Ca làm", icon: History },
  { to: "/approvals", label: "Phiếu duyệt", icon: Stamp },
  { to: "/tasks", label: "Việc chờ tôi", icon: Inbox, capability: "tasks.manage" },
  { to: "/workforce", label: "Nhân viên số", icon: Users, capability: "workers.read" },
  { to: "/templates", label: "Mẫu quy trình", icon: LayoutTemplate },
  { to: "/insights", label: "Giá trị & điểm nghẽn", icon: TrendingUp, capability: "metrics.read" },
  { to: "/audit", label: "Nhật ký", icon: ScrollText, capability: "audit.read" },
  { to: "/kb-admin", label: "Quản trị kho văn bản", icon: Library, capability: "kb.admin" },
  { to: "/content-safety", label: "An toàn nội dung", icon: ShieldCheck, capability: "guard.admin" },
  { to: "/skill-type-proposals", label: "Đề xuất loại kỹ năng", icon: Lightbulb, capability: "skill_type.list" },
  { to: "/admin/users", label: "Quản trị hệ thống", icon: ShieldHalf, capability: "rbac.admin" },
  { to: "/settings", label: "Cài đặt", icon: SlidersHorizontal },
];

/** Route của trang Giới thiệu chung (loại khỏi phần "tính năng" khi tự mô tả). */
export const OVERVIEW_PATH = "/overview";
