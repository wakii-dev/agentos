import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { PlayCircle, PlusCircle, KeyRound, History, BookOpen, MessagesSquare, Library, ShieldCheck, Users, Lightbulb, Stamp, Inbox, ScrollText, LayoutTemplate, TrendingUp, ShieldHalf, SlidersHorizontal, Laptop, Link2, Building2, UserCog, ClipboardPen, ClipboardList, ClipboardCheck, type LucideIcon } from "lucide-react";

/** Đường của "Đăng ký Oshin số", "Phiếu của tôi" và màn Quản lý (spec work-intake §FE IA) — App.tsx khai route theo các hằng này. */
export const WORK_INTAKE_PATH = "/work-intake";
export const WORK_INTAKE_MANAGE_PATH = "/work-intake/manage";
/** "Phiếu của tôi" (D38): kênh xem trạng thái duy nhất của người gửi (OQ-31) — mục nav + link ở chi tiết phiếu. */
export const WORK_INTAKE_MINE_PATH = "/work-intake/mine";

/** Đường của app Văn phòng số (Living Enterprise) — khớp Vite base + location nginx (spec living-enterprise R-33). */
export const LIVING_ENTERPRISE_PATH = "/living-enterprise/";

/** Cổng quyền của một mục nav / route: một permission, hoặc "một trong" các permission (AD-28). */
export type CapabilityGate = string | readonly string[];

/**
 * MỘT hàm kiểm cổng cho cả bộ lọc nav lẫn `ROUTE_GATES` (spec work-intake AD-28): không khai ⇒ qua;
 * chuỗi ⇒ `can(chuỗi)` (hành vi cũ, không đổi); mảng ⇒ có một trong các quyền.
 */
export function capabilityAllowed(gate: CapabilityGate | undefined, can: (permission: string) => boolean): boolean {
  if (gate === undefined) return true;
  return typeof gate === "string" ? can(gate) : gate.some(can);
}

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
   * Permission bắt buộc để THẤY mục này (so với `capabilities` từ /auth/me): một chuỗi, hoặc một mảng
   * = có MỘT TRONG các quyền (spec work-intake AD-28). Kiểm bằng `capabilityAllowed` — cùng hàm cho nav
   * và cổng route của AppShell. Không khai ⇒ mọi người đã đăng nhập đều thấy. Đây chỉ là lớp hiển thị —
   * quyết định truy cập vẫn ở backend (`require_permission`).
   */
  capability?: CapabilityGate;
  /**
   * `true` = `to` là một app RIÊNG cùng origin do nginx phục vụ (không phải route của router
   * portal) ⇒ AppShell render thẻ `<a href>` mở cả trang thay cho `<Link>` (rules P4: nav nội
   * bộ qua router; đây là rời portal sang app khác). Trang đăng nhập cũng quay về nó bằng điều
   * hướng cả trang (`fullPageTarget`).
   */
  fullPage?: true;
}

const NAV_MESSAGES = defineMessages({
  overview: { id: "nav.overview", defaultMessage: "Giới thiệu chung", description: "Mục điều hướng chính /overview" },
  kbChat: { id: "nav.kb-chat", defaultMessage: "Hỏi đáp quy định", description: "Mục điều hướng chính /kb-chat" },
  kbAdmin: { id: "nav.kb-admin", defaultMessage: "Quản trị kho văn bản", description: "Mục điều hướng chính /kb-admin" },
  workflows: { id: "nav.workflows", defaultMessage: "Chạy quy trình", description: "Mục điều hướng chính /workflows" },
  // spec work-intake T-22: id tiền tố work.intake.* (EN ở en/work.json, R-17/R-18).
  workIntake: { id: "work.intake.nav.register", defaultMessage: "Đăng ký Oshin số", description: "Mục điều hướng chính /work-intake (người dùng kể việc muốn giao cho Oshin số)" },
  workIntakeMine: { id: "work.intake.nav.mine", defaultMessage: "Phiếu của tôi", description: "Mục điều hướng chính /work-intake/mine (D38: người gửi xem phiếu đã kể và trạng thái)" },
  workIntakeManage: { id: "work.intake.nav.manage", defaultMessage: "Quản lý đăng ký Oshin số", description: "Mục điều hướng chính /work-intake/manage (team xem và xử lý phiếu đăng ký)" },
  teach: { id: "nav.teach", defaultMessage: "Dạy việc", description: "Mục điều hướng chính /workflows/new" },
  sessions: { id: "nav.sessions", defaultMessage: "Phiên đăng nhập", description: "Mục điều hướng chính /sessions" },
  myConnections: { id: "nav.my-connections", defaultMessage: "Kết nối của tôi", description: "Mục điều hướng chính /my-connections" },
  runs: { id: "nav.runs", defaultMessage: "Ca làm", description: "Mục điều hướng chính /runs" },
  approvals: { id: "nav.approvals", defaultMessage: "Phiếu duyệt", description: "Mục điều hướng chính /approvals" },
  tasks: { id: "nav.tasks", defaultMessage: "Việc chờ tôi", description: "Mục điều hướng chính /tasks" },
  workforce: { id: "nav.workforce", defaultMessage: "Nhân viên số", description: "Mục điều hướng chính /workforce" },
  departmentStaff: { id: "nav.department-staff", defaultMessage: "Nhân sự của phòng", description: "Mục điều hướng chính /department-staff (lead cấp quyền làm việc ở đơn vị khác)" },
  devices: { id: "nav.devices", defaultMessage: "Thiết bị", description: "Mục điều hướng chính /devices" },
  templates: { id: "nav.templates", defaultMessage: "Mẫu quy trình", description: "Mục điều hướng chính /templates" },
  insights: { id: "nav.insights", defaultMessage: "Giá trị & điểm nghẽn", description: "Mục điều hướng chính /insights" },
  livingEnterprise: { id: "nav.living-enterprise", defaultMessage: "Văn phòng số", description: "Mục điều hướng chính /living-enterprise/ (app văn phòng 3D riêng, mở cả trang)" },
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
  // spec work-intake R-17/R-18 (+ D38): ba mục ngay trước "Dạy việc" (kể việc trước khi dạy). "Phiếu của tôi"
  // đứng ngay sau Đăng ký, cùng cổng submit; tiền tố dài nhất ⇒ ở /work-intake/mine chỉ mục này sáng. Mục Quản lý
  // dùng cổng "một trong" (AD-28): team (manage) hoặc người chỉ xem (view_all); `/work-intake/manage/:id` kế thừa
  // cổng này, còn `/work-intake/*` khác (new, :id) theo cổng submit của mục đầu.
  navItem({ to: WORK_INTAKE_PATH, message: NAV_MESSAGES.workIntake, icon: ClipboardPen, capability: "work_intake.submit" }),
  navItem({ to: WORK_INTAKE_MINE_PATH, message: NAV_MESSAGES.workIntakeMine, icon: ClipboardList, capability: "work_intake.submit" }),
  navItem({ to: WORK_INTAKE_MANAGE_PATH, message: NAV_MESSAGES.workIntakeManage, icon: ClipboardCheck, capability: ["work_intake.manage", "work_intake.view_all"] }),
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
  // spec cross-tenant-staff R-2: cùng là "người của phòng tôi" — lead đơn vị gốc cấp/gỡ quyền làm
  // việc ở đơn vị khác. Chỉ lead + quản trị nền tảng có `people.cross_tenant.manage` (backend vẫn chặn).
  navItem({ to: "/department-staff", message: NAV_MESSAGES.departmentStaff, icon: UserCog, capability: "people.cross_tenant.manage" }),
  // `devices.link` là open-to-all (mọi role đã đăng nhập đều có — xem
  // `_device_permissions.py`): liên kết laptop của chính mình là tự phục vụ,
  // không phải quyền của IT. Khai capability ở đây để mục nav biến mất đúng lúc
  // nếu một ngày quyền đó bị siết, chứ không phải để ẩn với ai hôm nay.
  navItem({ to: "/devices", message: NAV_MESSAGES.devices, icon: Laptop, capability: "devices.link" }),
  navItem({ to: "/templates", message: NAV_MESSAGES.templates, icon: LayoutTemplate }),
  // spec insights-ticket-dashboard §Design 1: tab Tổng quan cần `insights.view_domain` (lead phòng, admin nền tảng),
  // ba tab còn lại giữ `metrics.read` ⇒ cổng "một trong" (AD-28). Ai chỉ có `metrics.read` vào thẳng tab Giá trị.
  navItem({ to: "/insights", message: NAV_MESSAGES.insights, icon: TrendingUp, capability: ["insights.view_domain", "metrics.read"] }),
  // Văn phòng số (spec living-enterprise R-33): app 3D riêng `apps/living-enterprise`, cùng image + cùng
  // origin (nginx `/living-enterprise/`), tự kiểm phiên BFF lúc mở. Không `capability`: ai đăng nhập
  // được đều xem được (chủ dự án 2026-11-08); đứng cạnh "Giá trị & điểm nghẽn" vì cùng là màn quan sát.
  navItem({ to: LIVING_ENTERPRISE_PATH, message: NAV_MESSAGES.livingEnterprise, icon: Building2, fullPage: true }),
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

/** Origin giả để phân giải `next` — chỉ dùng để so origin, không bao giờ điều hướng tới. */
const PATH_PROBE_ORIGIN = "https://portal.invalid";

/**
 * Path nội bộ an toàn (`/…`, không `//`, không `/\`, không ký tự điều khiển — trình duyệt bỏ tab/xuống
 * dòng nên `/\t/evil` thành `//evil`), đã chuẩn hoá `pathname + search + hash`; còn lại ⇒ `null`.
 * Cùng ý với `safeNextPath` của BFF (`services/bff/src/oidc.ts`): `next` không bao giờ là open-redirect.
 */
export function safeInternalPath(raw: string | null | undefined): string | null {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) return null;
  if ([...raw].some((ch) => ch.charCodeAt(0) < 0x20 || ch.charCodeAt(0) === 0x7f)) return null;
  let parsed: URL;
  try {
    parsed = new URL(raw, PATH_PROBE_ORIGIN);
  } catch {
    return null;
  }
  if (parsed.origin !== PATH_PROBE_ORIGIN || parsed.pathname.startsWith("//")) return null;
  return `${parsed.pathname}${parsed.search}${parsed.hash}`;
}

/**
 * Đích điều hướng CẢ TRANG khi `next` thuộc một app riêng (`fullPage`) chứ không phải route của portal —
 * vd `next=/living-enterprise/office` của trang đăng nhập. Router portal không có route đó (sẽ ra "Không
 * tìm thấy"). Chỉ nhận path nội bộ an toàn (`safeInternalPath`) mà tiền tố khớp ĐÚNG một mục `fullPage`
 * của `NAV_ITEMS` (`/living-enterprise` hoặc `/living-enterprise/…`, không `/living-enterprise-fake`);
 * còn lại ⇒ `null` và caller đi router như cũ. Suy ra từ `NAV_ITEMS`, không có danh sách thứ hai.
 */
export function fullPageTarget(next: string | null | undefined, items: readonly NavItem[] = NAV_ITEMS): string | null {
  const path = safeInternalPath(next);
  if (path === null) return null;
  const pathname = path.split(/[?#]/, 1)[0];
  const hit = items.some(({ to, fullPage }) => {
    if (!fullPage) return false;
    const root = to.endsWith("/") ? to.slice(0, -1) : to;
    return pathname === root || pathname.startsWith(`${root}/`);
  });
  return hit ? path : null;
}

/** `path` có phải đích cả trang (xem `fullPageTarget`). */
export function isFullPagePath(path: string | null | undefined, items: readonly NavItem[] = NAV_ITEMS): boolean {
  return fullPageTarget(path, items) !== null;
}
