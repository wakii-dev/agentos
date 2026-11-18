import { Link, useLocation, useNavigate } from "react-router-dom";
import { type ReactNode } from "react";
import { LogOut, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { activeNavPath, NAV_ITEMS } from "@/lib/nav";
import { PAGE_WIDTH_CLASS, pageWidthTier } from "@/lib/pageWidth";
import { useCapabilitySet } from "@/lib/useCapability";
import { ADMIN_SECTIONS } from "@/components/admin/AdminPage";
import { NoPermission } from "@/components/NoPermission";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { FAB_CLEARANCE_CLASS, FeedbackButton } from "@/components/feedback/FeedbackButton";
import { Spinner } from "@/components/ui";
import { NotificationCenter } from "@/components/notifications/NotificationCenter";
import { useDesktopLayout } from "@/components/notifications/useDesktopLayout";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  mainNav: { id: "shell.app-shell.main-nav", defaultMessage: "Điều hướng chính", description: "aria-label của thanh điều hướng bên trái" },
  userFallback: { id: "shell.app-shell.user-fallback", defaultMessage: "Người dùng", description: "Tên hiển thị khi hồ sơ chưa có họ tên/tên đăng nhập" },
  secureSession: { id: "shell.app-shell.secure-session", defaultMessage: "Phiên làm việc an toàn", description: "Dòng phụ dưới tên người dùng ở chân sidebar" },
  logout: { id: "shell.app-shell.logout", defaultMessage: "Đăng xuất", description: "Nút đăng xuất ở chân sidebar" },
});

/**
 * Cổng hiển thị theo route (spec v3-identity-access-layer R-5 / D-6): mỗi màn có
 * `capability` ở `NAV_ITEMS` (sidebar) hoặc `ADMIN_SECTIONS` (thanh nội khu Quản trị
 * — `/admin/rbac`… không có mục sidebar riêng) đòi đúng permission đó. Một nguồn
 * cho cả "ẩn mục nav" lẫn "chặn vào thẳng URL", không danh sách route thứ hai.
 * Khớp tiền tố DÀI NHẤT (cùng luật `activeNavPath`) để `/workforce/:id` kế thừa
 * `workers.read` của `/workforce`.
 */
const ROUTE_GATES: ReadonlyArray<{ to: string; capability: string }> = [...NAV_ITEMS, ...ADMIN_SECTIONS]
  .flatMap(({ to, capability }) => (capability ? [{ to, capability }] : []));

function requiredCapability(pathname: string): string | null {
  let best: { to: string; capability: string } | null = null;
  for (const gate of ROUTE_GATES) {
    if (pathname !== gate.to && !pathname.startsWith(`${gate.to}/`)) continue;
    if (best === null || gate.to.length > best.to.length) best = gate;
  }
  return best?.capability ?? null;
}

export function AppShell({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const user = api.currentUser();
  // Mục có `capability` chỉ hiện khi server xác nhận có permission (fail-open khi
  // chưa biết — xem useCapabilitySet). Chỉ dùng cho hiển thị, không phải lớp bảo vệ:
  // quyết định truy cập vẫn ở backend (`require_permission`).
  const { can, resolved, loading } = useCapabilitySet();
  const items = NAV_ITEMS.filter((item) => !item.capability || can(item.capability));
  const activeTo = activeNavPath(pathname, items);
  const widthTier = pageWidthTier(pathname);
  // Chuông thông báo: MỘT bản mỗi tab — thanh mảnh trên <main> (desktop) hoặc hàng logo (mobile).
  const desktop = useDesktopLayout();
  // Cùng fail-open với nav: chỉ chặn khi server ĐÃ trả `capabilities` chắc chắn.
  // Đang tải ⇒ chưa render màn (không bắn API để rồi 403), cũng không vội báo thiếu quyền.
  const gate = requiredCapability(pathname);
  const content = gate === null
    ? children
    : loading
      ? <Spinner />
      : resolved && !can(gate)
        ? <NoPermission capability={gate} />
        : children;

  const onLogout = () => {
    api.logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen lg:flex">
      <aside className="bg-sidebar-gradient border-b border-sidebar-line px-4 py-3 text-sidebar-ink shadow-[8px_0_30px_rgba(15,35,75,0.10)] lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-64 lg:shrink-0 lg:flex-col lg:border-b-0 lg:border-r lg:p-5">
        <div className="flex items-center gap-3 px-1 lg:mb-8">
          <div
            className="bg-gradient-ai glow-ai grid h-10 w-10 shrink-0 place-items-center rounded-xl text-sm font-bold text-on-ai"
            aria-hidden="true"
            // eslint-disable-next-line formatjs/no-literal-string-in-jsx -- logo monogram, not copy
          >A</div>
          <div>
            {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- product brand name, same in every language */}
            <div className="text-xl font-bold leading-tight tracking-[-0.03em] text-sidebar-ink drop-shadow-[0_0_12px_rgba(32,199,217,0.28)]">AgentOS</div>
          </div>
          {!desktop && <div className="ml-auto"><NotificationCenter /></div>}
        </div>
        {/* Desktop: chỉ cuộn dọc; nav lấn 12px vào lề phải của aside để thanh cuộn nằm
            sát mép, `pr-2` chừa chỗ cho hiệu ứng hover dịch phải. */}
        <nav className="scrollbar-sidebar mt-3 flex gap-1 overflow-x-auto lg:-mr-3 lg:mt-0 lg:flex-1 lg:flex-col lg:overflow-x-hidden lg:overflow-y-auto lg:pr-2" aria-label={t(MSG.mainNav)}>
          {items.map(({ to, message, icon: Icon, fullPage }) => {
            // Mục đang mở do `activeNavPath` quyết định (tiền tố khớp DÀI NHẤT),
            // KHÔNG do `NavLink` tự khớp tiền tố: `/workflows/new` nằm trong
            // `/workflows` nên mặc định của NavLink làm hai mục cùng sáng và cùng
            // mang `aria-current="page"` (test `AppShell.nav.test.tsx` ghim).
            const isActive = to === activeTo;
            const className = cn(
              "relative flex shrink-0 items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition duration-200",
              isActive
                ? "bg-gradient-ai text-on-ai glow-ai"
                : "text-sidebar-muted hover:translate-x-0.5 hover:bg-sidebar-hover hover:text-sidebar-ink hover:shadow-[0_0_22px_rgba(32,199,217,0.08)]",
            );
            if (fullPage) {
              // App riêng cùng origin (Văn phòng số, spec living-enterprise R-33), không phải route của router:
              // rules P4 — rời portal sang app khác bằng thẻ <a> thường (tải cả trang), không `<Link>`.
              return (
                <a key={to} href={to} className={className}>
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  {t(message)}
                </a>
              );
            }
            return (
              <Link
                key={to}
                to={to}
                aria-current={isActive ? "page" : undefined}
                className={className}
              >
                {isActive && (
                  <span className="absolute left-0 top-1/2 hidden h-5 w-1 -translate-y-1/2 rounded-r-full bg-on-ai/80 lg:block" aria-hidden="true" />
                )}
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {t(message)}
              </Link>
            );
          })}
        </nav>
        {/* Footer tài khoản: nút Đăng xuất luôn hiện (mobile + desktop, #1638); thẻ tên người dùng chỉ ở desktop cho sidebar gọn. */}
        <div className="mt-3 border-t border-sidebar-line pt-3 lg:mt-4 lg:pt-4">
          <div className="mb-3 hidden items-center gap-2 rounded-xl bg-sidebar-hover px-3 py-2.5 lg:flex">
            <ShieldCheck className="h-4 w-4 text-status-ok" aria-hidden="true" />
            <div><div className="text-sm font-medium text-sidebar-ink" data-i18n={user?.name || user?.username ? "user-content" : undefined}>{user?.name || user?.username || t(MSG.userFallback)}</div><div className="text-xs text-sidebar-muted">{t(MSG.secureSession)}</div></div>
          </div>
          <button
            onClick={onLogout}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm lg:mt-2 text-sidebar-muted transition hover:bg-sidebar-hover hover:text-sidebar-ink"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            {t(MSG.logout)}
          </button>
        </div>
      </aside>
      <div className="min-w-0 lg:flex lg:flex-1 lg:flex-col">
        {desktop && (
          <div className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-end border-b border-line bg-card px-10">
            <NotificationCenter />
          </div>
        )}
        <main className={cn("min-w-0 flex-1 scrollbar-ui overflow-y-auto px-4 pt-7 sm:px-7 lg:px-10 lg:pt-9", FAB_CLEARANCE_CLASS)}>
          <div className={cn("mx-auto", PAGE_WIDTH_CLASS[widthTier])} data-width-tier={widthTier}>{content}</div>
        </main>
      </div>
      {/* Nút nổi "Báo lỗi" (spec platform-feedback R-1): boundary riêng — widget lỗi thì ẩn, trang vẫn chạy. */}
      <ErrorBoundary fallback={null}><FeedbackButton /></ErrorBoundary>
    </div>
  );
}
