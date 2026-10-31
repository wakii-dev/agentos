import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { PlayCircle, PlusCircle, KeyRound, History, BookOpen, MessagesSquare, Library, ShieldCheck, Users, Lightbulb, Stamp, Inbox, ScrollText, LayoutTemplate, TrendingUp, ShieldHalf, SlidersHorizontal, Laptop, Link2, type LucideIcon } from "lucide-react";

/** Một mục điều hướng chính của Portal v2. */
export interface NavItem {
  to: string;
  /** Nhãn dạng descriptor (spec ui-i18n-en T-3) — nguồn của chữ, dịch lúc render. */
  message: MessageDescriptor;
  /**
   * Nhãn ĐÃ dịch theo ngôn ngữ đang chọn — getter, tính lại mỗi lần đọc (`t(message)`),
   * nên caller cũ đọc `.label` như chuỗi vẫn đúng và đổi ngôn ngữ không cần nạp lại module.
   */
  readonly label: string;
  icon: LucideIcon;
  /**
   * Permission key bắt buộc để THẤY mục này (so với `capabilities` từ /auth/me).
   * Không khai ⇒ mọi người đã đăng nhập đều thấy. Đây chỉ là lớp hiển thị —
   * quyết định truy cập vẫn ở backend (`require_permission`).
   */
  capability?: string;
}

const NAV_MESSAGES = defineMessages({
  overview: { id: "nav.overview", defaultMessage: "Giới thiệu chung", description: "Mục điều hướng chính /overview" },
  kbChat: { id: "nav.kb-chat", defaultMessage: "Hỏi đáp quy định", description: "Mục điều hướng chính /kb-chat" },
  kbAdmin: { id: "nav.kb-admin", defaultMessage: "Quản trị kho văn bản", description: "Mục điều hướng chính /kb-admin" },
  workflows: { id: "nav.workflows", defaultMessage: "Chạy quy trình", description: "Mục điều hướng chính /workflows" },
  teach: { id: "nav.teach", defaultMessage: "Dạy việc", description: "Mục điều hướng chính /workflows/new" },
  sessions: { id: "nav.sessions", defaultMessage: "Phiên đăng nhập", description: "Mục điều hướng chính /sessions" },
  myConnections: { id: "nav.my-connections", defaultMessage: "Kết nối của tôi", description: "Mục điều hướng chính /my-connections" },
  runs: { id: "nav.runs", defaultMessage: "Ca làm", description: "Mục điều hướng chính /runs" },
  approvals: { id: "nav.approvals", defaultMessage: "Phiếu duyệt", description: "Mục điều hướng chính /approvals" },
  tasks: { id: "nav.tasks", defaultMessage: "Việc chờ tôi", description: "Mục điều hướng chính /tasks" },
  workforce: { id: "nav.workforce", defaultMessage: "Nhân viên số", description: "Mục điều hướng chính /workforce" },
  devices: { id: "nav.devices", defaultMessage: "Thiết bị", description: "Mục điều hướng chính /devices" },
  templates: { id: "nav.templates", defaultMessage: "Mẫu quy trình", description: "Mục điều hướng chính /templates" },
  insights: { id: "nav.insights", defaultMessage: "Giá trị & điểm nghẽn", description: "Mục điều hướng chính /insights" },
  audit: { id: "nav.audit", defaultMessage: "Nhật ký", description: "Mục điều hướng chính /audit" },
  contentSafety: { id: "nav.content-safety", defaultMessage: "An toàn nội dung", description: "Mục điều hướng chính /content-safety" },
  skillTypeProposals: { id: "nav.skill-type-proposals", defaultMessage: "Đề xuất loại kỹ năng", description: "Mục điều hướng chính /skill-type-proposals" },
  admin: { id: "nav.admin", defaultMessage: "Quản trị hệ thống", description: "Mục điều hướng chính /admin/users" },
  settings: { id: "nav.settings", defaultMessage: "Cài đặt", description: "Mục điều hướng chính /settings" },
});

/** Dựng một mục nav: `label` là getter dịch `message` lúc đọc. */
function navItem(item: Omit<NavItem, "label">): NavItem {
  return {
    ...item,
    get label() {
      return t(item.message);
    },
  };
}

/**
 * Nguồn DUY NHẤT của danh sách tab (DRY — working-model §4.1).
 * AppShell (sidebar) và trang Giới thiệu chung cùng đọc mảng này để không lệch
 * khi thêm/sửa tab. "Giới thiệu chung" đặt đầu tiên làm cửa vào cho người mới.
 */
export const NAV_ITEMS: NavItem[] = [
  navItem({ to: "/overview", message: NAV_MESSAGES.overview, icon: BookOpen }),
  navItem({ to: "/kb-chat", message: NAV_MESSAGES.kbChat, icon: MessagesSquare }),
  // R-10 (kb-faq-admin-restore, OQ-5): quản trị kho văn bản đứng ngay sau hỏi đáp — cùng
  // một miền tri thức; người không có `kb.admin` không thấy mục này nên thứ tự của họ không đổi.
  navItem({ to: "/kb-admin", message: NAV_MESSAGES.kbAdmin, icon: Library, capability: "kb.admin" }),
  navItem({ to: "/workflows", message: NAV_MESSAGES.workflows, icon: PlayCircle }),
  navItem({ to: "/workflows/new", message: NAV_MESSAGES.teach, icon: PlusCircle }),
  navItem({ to: "/sessions", message: NAV_MESSAGES.sessions, icon: KeyRound }),
  // mcp-enabler T-7 / R-11: mã truy cập cá nhân của chủ sở hữu nhân viên số — cạnh
  // "Phiên đăng nhập" (cùng loại: thông tin đăng nhập CỦA CHÍNH MÌNH vào hệ thống đích).
  // `mcp.credential.manage` là open-to-all; khai ở đây để mục ẩn đúng lúc nếu bị siết.
  navItem({ to: "/my-connections", message: NAV_MESSAGES.myConnections, icon: Link2, capability: "mcp.credential.manage" }),
  navItem({ to: "/runs", message: NAV_MESSAGES.runs, icon: History }),
  navItem({ to: "/approvals", message: NAV_MESSAGES.approvals, icon: Stamp }),
  navItem({ to: "/tasks", message: NAV_MESSAGES.tasks, icon: Inbox, capability: "tasks.manage" }),
  navItem({ to: "/workforce", message: NAV_MESSAGES.workforce, icon: Users, capability: "workers.read" }),
  // `devices.link` là open-to-all (mọi role đã đăng nhập đều có — xem
  // `_device_permissions.py`): liên kết laptop của chính mình là tự phục vụ,
  // không phải quyền của IT. Khai capability ở đây để mục nav biến mất đúng lúc
  // nếu một ngày quyền đó bị siết, chứ không phải để ẩn với ai hôm nay.
  navItem({ to: "/devices", message: NAV_MESSAGES.devices, icon: Laptop, capability: "devices.link" }),
  navItem({ to: "/templates", message: NAV_MESSAGES.templates, icon: LayoutTemplate }),
  navItem({ to: "/insights", message: NAV_MESSAGES.insights, icon: TrendingUp, capability: "metrics.read" }),
  navItem({ to: "/audit", message: NAV_MESSAGES.audit, icon: ScrollText, capability: "audit.read" }),
  navItem({ to: "/content-safety", message: NAV_MESSAGES.contentSafety, icon: ShieldCheck, capability: "guard.admin" }),
  navItem({ to: "/skill-type-proposals", message: NAV_MESSAGES.skillTypeProposals, icon: Lightbulb, capability: "skill_type.list" }),
  navItem({ to: "/admin/users", message: NAV_MESSAGES.admin, icon: ShieldHalf, capability: "rbac.admin" }),
  navItem({ to: "/settings", message: NAV_MESSAGES.settings, icon: SlidersHorizontal }),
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
  if (!item) throw new Error(`navLabel: route ${to} is not in NAV_ITEMS`);
  return t(item.message);
}
