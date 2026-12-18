import { useLocation, useNavigate } from "react-router-dom";
import { type ReactNode } from "react";
import { LogOut } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { activeNavPath, capabilityAllowed, NAV_ITEMS, type CapabilityGate } from "@/lib/nav";
import { PAGE_GUTTER_CLASS, PAGE_WIDTH_CLASS, pageWidthTier } from "@/lib/pageWidth";
import { SIDEBAR_COLLAPSED_CLASS, SIDEBAR_COLLAPSED_KEY, SIDEBAR_EXPANDED_CLASS } from "@/lib/shellLayout";
import { useCapabilitySet } from "@/lib/useCapability";
import { useStoredFlag } from "@/lib/useStoredFlag";
import { ADMIN_SECTIONS } from "@/components/admin/AdminPage";
import { NoPermission } from "@/components/NoPermission";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { FAB_CLEARANCE_CLASS, FeedbackButton } from "@/components/feedback/FeedbackButton";
import { Spinner } from "@/components/ui";
import { NotificationCenter } from "@/components/notifications/NotificationCenter";
import { useDesktopLayout } from "@/components/notifications/useDesktopLayout";
import { ShellTopbar } from "@/components/shell/ShellTopbar";
import { SidebarNav } from "@/components/shell/SidebarNav";
import { ShellPageProvider, useShellFramedValue } from "@/components/shell/ShellPageContext";
import { USER_MENU_MSG } from "@/components/shell/UserMenu";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  mainNav: { id: "shell.app-shell.main-nav", defaultMessage: "Điều hướng chính", description: "aria-label của thanh điều hướng bên trái" },
});

/**
 * Cổng hiển thị theo route (spec v3-identity-access-layer R-5 / D-6): mỗi màn có
 * `capability` ở `NAV_ITEMS` (sidebar) hoặc `ADMIN_SECTIONS` (thanh nội khu Quản trị
 * — `/admin/rbac`… không có mục sidebar riêng) đòi đúng permission đó. Một nguồn
 * cho cả "ẩn mục nav" lẫn "chặn vào thẳng URL", không danh sách route thứ hai.
 * Khớp tiền tố DÀI NHẤT (cùng luật `activeNavPath`) để `/workforce/:id` kế thừa
 * `workers.read` của `/workforce`. Cổng có thể là "một trong" nhiều quyền (AD-28); nav và route cùng
 * kiểm bằng `capabilityAllowed`.
 */
const ROUTE_GATES: ReadonlyArray<{ to: string; capability: CapabilityGate }> = [...NAV_ITEMS, ...ADMIN_SECTIONS]
  .flatMap(({ to, capability }) => (capability ? [{ to, capability }] : []));

function requiredCapability(pathname: string): CapabilityGate | null {
  let best: { to: string; capability: CapabilityGate } | null = null;
  for (const gate of ROUTE_GATES) {
    if (pathname !== gate.to && !pathname.startsWith(`${gate.to}/`)) continue;
    if (best === null || gate.to.length > best.to.length) best = gate;
  }
  return best?.capability ?? null;
}

export function AppShell({ children }: { children: ReactNode }) {
  return <ShellPageProvider><AppShellLayout>{children}</AppShellLayout></ShellPageProvider>;
}

function AppShellLayout({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const user = api.currentUser();
  // Mục có `capability` chỉ hiện khi server xác nhận có permission (fail-open khi
  // chưa biết — xem useCapabilitySet). Chỉ dùng cho hiển thị, không phải lớp bảo vệ:
  // quyết định truy cập vẫn ở backend (`require_permission`).
  const { can, resolved, loading } = useCapabilitySet();
  const items = NAV_ITEMS.filter((item) => capabilityAllowed(item.capability, can));
  const activeTo = activeNavPath(pathname, items);
  const widthTier = pageWidthTier(pathname);
  // Chuông thông báo: MỘT bản mỗi tab — thanh trên <main> (desktop) hoặc hàng logo (mobile).
  const desktop = useDesktopLayout();
  // Thu gọn chỉ có nghĩa từ `lg`: dưới đó cờ đã lưu bị bỏ qua (không dựa vào CSS ẩn).
  const [collapsed, setCollapsed] = useStoredFlag(SIDEBAR_COLLAPSED_KEY, false);
  const compact = desktop && collapsed;
  // Trang bọc khung cao cố định (PageFrame…) tự cuộn vùng danh sách ⇒ `<main>` không cuộn, không lề dưới từ `lg`
  // (khoảng chừa nút "Báo lỗi" nằm trong khung) — chỉ còn MỘT thanh cuộn (spec portal-topbar-dashboard-overview R-1).
  const framed = useShellFramedValue();
  // Cùng fail-open với nav: chỉ chặn khi server ĐÃ trả `capabilities` chắc chắn.
  // Đang tải ⇒ chưa render màn (không bắn API để rồi 403), cũng không vội báo thiếu quyền.
  const gate = requiredCapability(pathname);
  const content = gate === null
    ? children
    : loading
      ? <Spinner />
      : resolved && !capabilityAllowed(gate, can)
        ? <NoPermission capability={typeof gate === "string" ? gate : gate.join(" | ")} />
        : children;

  const onLogout = () => {
    api.logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen lg:flex">
      <aside
        id="app-sidebar"
        className={cn(
          "bg-sidebar-gradient border-b border-sidebar-line px-4 py-3 text-sidebar-ink shadow-[8px_0_30px_rgba(15,35,75,0.10)] transition-[width] duration-200 motion-reduce:transition-none lg:sticky lg:top-0 lg:flex lg:h-screen lg:shrink-0 lg:flex-col lg:border-b-0 lg:border-r lg:p-5",
          compact ? SIDEBAR_COLLAPSED_CLASS : SIDEBAR_EXPANDED_CLASS,
        )}
      >
        <div className={cn("flex items-center gap-3 px-1 lg:mb-8", compact && "lg:justify-center lg:px-0")}>
          <div
            className="bg-gradient-ai glow-ai grid h-10 w-10 shrink-0 place-items-center rounded-xl text-sm font-bold text-on-ai"
            aria-hidden="true"
            // eslint-disable-next-line formatjs/no-literal-string-in-jsx -- logo monogram, not copy
          >A</div>
          {!compact && (
            <div>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- product brand name, same in every language */}
              <div className="text-xl font-bold leading-tight tracking-[-0.03em] text-sidebar-ink drop-shadow-[0_0_12px_rgba(32,199,217,0.28)]">AgentOS</div>
            </div>
          )}
          {!desktop && <div className="ml-auto"><NotificationCenter /></div>}
        </div>
        <SidebarNav items={items} activeTo={activeTo} compact={compact} ariaLabel={t(MSG.mainNav)} />
        {/* Mobile: chỉ nút Đăng xuất, luôn hiện (#1638). Desktop: Đăng xuất nằm trong menu avatar của thanh trên. */}
        {!desktop && (
          <div className="mt-3 border-t border-sidebar-line pt-3">
            <button
              onClick={onLogout}
              className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-sidebar-muted transition hover:bg-sidebar-hover hover:text-sidebar-ink"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              {t(USER_MENU_MSG.logout)}
            </button>
          </div>
        )}
      </aside>
      <div className="min-w-0 lg:flex lg:flex-1 lg:flex-col">
        {desktop && (
          <ShellTopbar
            collapsed={collapsed}
            onToggle={() => setCollapsed(!collapsed)}
            userName={user?.name || user?.username || t(USER_MENU_MSG.userFallback)}
            hasUserName={Boolean(user?.name || user?.username)}
            onLogout={onLogout}
          />
        )}
        <main className={cn("min-w-0 flex-1 scrollbar-ui overflow-y-auto", PAGE_GUTTER_CLASS[widthTier], FAB_CLEARANCE_CLASS, framed && "lg:overflow-hidden lg:pb-0")}>
          <div className={cn("mx-auto", PAGE_WIDTH_CLASS[widthTier])} data-width-tier={widthTier}>{content}</div>
        </main>
      </div>
      {/* Nút nổi "Báo lỗi" (spec platform-feedback R-1): boundary riêng — widget lỗi thì ẩn, trang vẫn chạy. */}
      <ErrorBoundary fallback={null}><FeedbackButton /></ErrorBoundary>
    </div>
  );
}
