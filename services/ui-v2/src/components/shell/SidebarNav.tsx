/**
 * Danh sách điều hướng của sidebar (spec portal-shell-layout R-2). Chế độ `compact` (desktop + thu gọn):
 * mục chỉ còn icon, tên vẫn là tên truy cập (`sr-only`), và MỘT tooltip `position: fixed` đặt NGOÀI
 * vùng cuộn của nav (nav có overflow nên tooltip con sẽ bị cắt) hiện khi rê chuột / focus.
 */
import { useEffect, useState, type FocusEvent, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";
import type { NavItem } from "@/lib/nav";

interface Tip { label: string; top: number; left: number }

export function SidebarNav({ items, activeTo, compact, ariaLabel }: {
  items: readonly NavItem[];
  activeTo: string | null;
  compact: boolean;
  ariaLabel: string;
}) {
  const [tip, setTip] = useState<Tip | null>(null);
  const hide = () => setTip(null);
  const show = (label: string) => (e: MouseEvent<HTMLElement> | FocusEvent<HTMLElement>) => {
    if (!compact) return;
    const r = e.currentTarget.getBoundingClientRect();
    setTip({ label, top: r.top + r.height / 2, left: r.right + 8 });
  };

  useEffect(() => {
    if (!tip) return undefined;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setTip(null); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [tip]);
  useEffect(() => { if (!compact) setTip(null); }, [compact]);

  return (
    <>
      {/* Desktop: chỉ cuộn dọc; khi mở rộng nav lấn 12px vào lề phải của aside để thanh cuộn nằm
          sát mép, `pr-2` chừa chỗ cho hiệu ứng hover dịch phải. */}
      <nav
        className={cn(
          "scrollbar-sidebar mt-3 flex gap-1 overflow-x-auto lg:mt-0 lg:flex-1 lg:flex-col lg:overflow-x-hidden lg:overflow-y-auto",
          compact ? "lg:items-center" : "lg:-mr-3 lg:pr-2",
        )}
        aria-label={ariaLabel}
        onScroll={hide}
      >
        {items.map(({ to, message, icon: Icon, fullPage }) => {
          // Mục đang mở do `activeNavPath` quyết định (tiền tố khớp DÀI NHẤT), KHÔNG do `NavLink`
          // tự khớp tiền tố: `/workflows/new` nằm trong `/workflows` nên NavLink làm hai mục cùng
          // mang `aria-current="page"` (test `AppShell.nav.test.tsx` ghim).
          const isActive = to === activeTo;
          const label = t(message);
          const className = cn(
            "relative flex shrink-0 items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition duration-200",
            compact && "lg:h-10 lg:w-10 lg:justify-center lg:gap-0 lg:px-0 lg:py-0",
            isActive
              ? "bg-gradient-ai text-on-ai glow-ai"
              : cn("text-sidebar-muted hover:bg-sidebar-hover hover:text-sidebar-ink hover:shadow-[0_0_22px_rgba(32,199,217,0.08)]", !compact && "hover:translate-x-0.5"),
          );
          const tipProps = { onMouseEnter: show(label), onFocus: show(label), onMouseLeave: hide, onBlur: hide };
          const content = (
            <>
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              {compact ? <span className="sr-only">{label}</span> : label}
            </>
          );
          if (fullPage) {
            // App riêng cùng origin (Văn phòng số, spec living-enterprise R-33), không phải route của router:
            // rules P4 — rời portal sang app khác bằng thẻ <a> thường (tải cả trang), không `<Link>`.
            return <a key={to} href={to} className={className} {...tipProps}>{content}</a>;
          }
          return (
            <Link key={to} to={to} aria-current={isActive ? "page" : undefined} className={className} {...tipProps}>
              {isActive && (
                <span className="absolute left-0 top-1/2 hidden h-5 w-1 -translate-y-1/2 rounded-r-full bg-on-ai/80 lg:block" aria-hidden="true" />
              )}
              {content}
            </Link>
          );
        })}
      </nav>
      {tip && (
        <div
          aria-hidden="true"
          data-testid="sidebar-tooltip"
          style={{ top: tip.top, left: tip.left }}
          className="pointer-events-none fixed z-50 -translate-y-1/2 whitespace-nowrap rounded-md border border-sidebar-line bg-sidebar px-2 py-1 text-xs font-medium text-sidebar-ink shadow-lg"
        >
          {tip.label}
        </div>
      )}
    </>
  );
}
