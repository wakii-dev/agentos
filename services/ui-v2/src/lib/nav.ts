import { PlayCircle, PlusCircle, KeyRound, History, BookOpen, MessagesSquare, Library, ShieldCheck, Users, Lightbulb, Stamp, Inbox, ScrollText, LayoutTemplate, TrendingUp, ShieldHalf, SlidersHorizontal, Laptop, Link2, type LucideIcon } from "lucide-react";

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
  // R-10 (kb-faq-admin-restore, OQ-5): quản trị kho văn bản đứng ngay sau hỏi đáp — cùng
  // một miền tri thức; người không có `kb.admin` không thấy mục này nên thứ tự của họ không đổi.
  { to: "/kb-admin", label: "Quản trị kho văn bản", icon: Library, capability: "kb.admin" },
  { to: "/workflows", label: "Chạy quy trình", icon: PlayCircle },
  { to: "/workflows/new", label: "Dạy việc", icon: PlusCircle },
  { to: "/sessions", label: "Phiên đăng nhập", icon: KeyRound },
  // mcp-enabler T-7 / R-11: mã truy cập cá nhân của chủ sở hữu nhân viên số — cạnh
  // "Phiên đăng nhập" (cùng loại: thông tin đăng nhập CỦA CHÍNH MÌNH vào hệ thống đích).
  // `mcp.credential.manage` là open-to-all; khai ở đây để mục ẩn đúng lúc nếu bị siết.
  { to: "/my-connections", label: "Kết nối của tôi", icon: Link2, capability: "mcp.credential.manage" },
  { to: "/runs", label: "Ca làm", icon: History },
  { to: "/approvals", label: "Phiếu duyệt", icon: Stamp },
  { to: "/tasks", label: "Việc chờ tôi", icon: Inbox, capability: "tasks.manage" },
  { to: "/workforce", label: "Nhân viên số", icon: Users, capability: "workers.read" },
  // `devices.link` là open-to-all (mọi role đã đăng nhập đều có — xem
  // `_device_permissions.py`): liên kết laptop của chính mình là tự phục vụ,
  // không phải quyền của IT. Khai capability ở đây để mục nav biến mất đúng lúc
  // nếu một ngày quyền đó bị siết, chứ không phải để ẩn với ai hôm nay.
  { to: "/devices", label: "Thiết bị", icon: Laptop, capability: "devices.link" },
  { to: "/templates", label: "Mẫu quy trình", icon: LayoutTemplate },
  { to: "/insights", label: "Giá trị & điểm nghẽn", icon: TrendingUp, capability: "metrics.read" },
  { to: "/audit", label: "Nhật ký", icon: ScrollText, capability: "audit.read" },
  { to: "/content-safety", label: "An toàn nội dung", icon: ShieldCheck, capability: "guard.admin" },
  { to: "/skill-type-proposals", label: "Đề xuất loại kỹ năng", icon: Lightbulb, capability: "skill_type.list" },
  { to: "/admin/users", label: "Quản trị hệ thống", icon: ShieldHalf, capability: "rbac.admin" },
  { to: "/settings", label: "Cài đặt", icon: SlidersHorizontal },
];

/** Route của trang Giới thiệu chung (loại khỏi phần "tính năng" khi tự mô tả). */
export const OVERVIEW_PATH = "/overview";

/**
 * Mục nav đang mở cho một URL — **tiền tố khớp DÀI NHẤT thắng**. `null` khi URL
 * không thuộc mục nào (vd `/recording-studio/...`).
 *
 * Vì sao cần hàm này thay vì để `NavLink` tự quyết: `NavLink` khớp theo tiền tố
 * (và tự gắn `aria-current="page"` — verify Context7 `/websites/reactrouter_6_30_3`
 * §NavLink end / aria-current). Từ v3-teach-byot O-7 có mục nằm TRONG đường của
 * mục khác (`/workflows/new` ⊂ `/workflows`), nên mặc định đó làm HAI mục cùng
 * sáng và cùng mang `aria-current="page"` ở `/workflows/new`. Dùng `end` cho mục
 * cha thì lại mất highlight ở trang con (`/workflows/wf-42`) — cả hai đều sai.
 *
 * Luật "khớp dài nhất" suy ra từ chính `NAV_ITEMS`: thêm mục lồng nhau về sau
 * không phải sửa lại chỗ nào (rules §0 — sửa ở tầng chung, không per-case).
 */
export function activeNavPath(
  pathname: string, items: readonly NavItem[] = NAV_ITEMS,
): string | null {
  let best: string | null = null;
  for (const { to } of items) {
    if (pathname !== to && !pathname.startsWith(`${to}/`)) continue;
    if (best === null || to.length > best.length) best = to;
  }
  return best;
}

/** Route của tab "Dạy việc" — copy trỏ sang tab này đọc nhãn qua `navLabel`, không gõ lại. */
export const TEACH_PATH = "/workflows/new";

/**
 * Nhãn hiển thị của một mục nav — để copy kiểu "Sang tab …" luôn khớp sidebar (TD-0530:
 * nav đổi "Tạo quy trình" → "Dạy việc" nhưng ba chỗ gõ tay vẫn giữ chữ cũ). Route không
 * có trong `NAV_ITEMS` là lỗi lập trình ⇒ ném lỗi (fail-loud), không trả chuỗi rỗng.
 */
export function navLabel(to: string, items: readonly NavItem[] = NAV_ITEMS): string {
  const item = items.find((i) => i.to === to);
  if (!item) throw new Error(`navLabel: route ${to} không có trong NAV_ITEMS`);
  return item.label;
}
