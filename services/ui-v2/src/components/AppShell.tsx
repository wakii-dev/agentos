import { Link, useLocation, useNavigate } from "react-router-dom";
import { type ReactNode } from "react";
import { LogOut, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/format";
import { activeNavPath, NAV_ITEMS } from "@/lib/nav";
import { useCapabilitySet } from "@/lib/useCapability";

export function AppShell({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const user = api.currentUser();
  // Mục có `capability` chỉ hiện khi server xác nhận có permission (fail-open khi
  // chưa biết — xem useCapabilitySet). Chỉ dùng cho hiển thị, không phải lớp bảo vệ:
  // quyết định truy cập vẫn ở backend (`require_permission`).
  const { can } = useCapabilitySet();
  const items = NAV_ITEMS.filter((item) => !item.capability || can(item.capability));
  const activeTo = activeNavPath(pathname, items);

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
          >
            A
          </div>
          <div>
            <div className="text-xl font-bold leading-tight tracking-[-0.03em] text-sidebar-ink drop-shadow-[0_0_12px_rgba(32,199,217,0.28)]">AgentOS</div>
          </div>
        </div>
        <nav className="mt-3 flex gap-1 overflow-x-auto lg:mt-0 lg:flex-1 lg:flex-col" aria-label="Điều hướng chính">
          {items.map(({ to, label, icon: Icon }) => {
            // Mục đang mở do `activeNavPath` quyết định (tiền tố khớp DÀI NHẤT),
            // KHÔNG do `NavLink` tự khớp tiền tố: `/workflows/new` nằm trong
            // `/workflows` nên mặc định của NavLink làm hai mục cùng sáng và cùng
            // mang `aria-current="page"` (test `AppShell.nav.test.tsx` ghim).
            const isActive = to === activeTo;
            return (
              <Link
                key={to}
                to={to}
                aria-current={isActive ? "page" : undefined}
                className={cn(
                  "relative flex shrink-0 items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition duration-200",
                  isActive
                    ? "bg-gradient-ai text-on-ai glow-ai"
                    : "text-sidebar-muted hover:translate-x-0.5 hover:bg-sidebar-hover hover:text-sidebar-ink hover:shadow-[0_0_22px_rgba(32,199,217,0.08)]",
                )}
              >
                {isActive && (
                  <span className="absolute left-0 top-1/2 hidden h-5 w-1 -translate-y-1/2 rounded-r-full bg-on-ai/80 lg:block" aria-hidden="true" />
                )}
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="mt-4 hidden border-t border-sidebar-line pt-4 lg:block">
          <div className="mb-3 flex items-center gap-2 rounded-xl bg-sidebar-hover px-3 py-2.5">
            <ShieldCheck className="h-4 w-4 text-status-ok" aria-hidden="true" />
            <div><div className="text-sm font-medium text-sidebar-ink">{user?.name || user?.username || "Người dùng"}</div><div className="text-xs text-sidebar-muted">Phiên làm việc an toàn</div></div>
          </div>
          <button
            onClick={onLogout}
            className="mt-2 flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-sidebar-muted transition hover:bg-sidebar-hover hover:text-sidebar-ink"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            Đăng xuất
          </button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 overflow-y-auto px-4 py-7 sm:px-7 lg:px-10 lg:py-9">
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>
    </div>
  );
}
