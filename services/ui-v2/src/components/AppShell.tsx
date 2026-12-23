import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { NAV_ITEMS } from "@/lib/nav";
import { defineMessages, t, useLocale } from "@/lib/i18n";

const msgs = defineMessages({
  brand: { id: "shell.brand", defaultMessage: "AgentOS", description: "Tên thương hiệu" },
  navLabel: { id: "shell.nav.label", defaultMessage: "Điều hướng chính", description: "aria-label của thanh điều hướng" },
});

/** Khung app tối giản của bộ khung: thanh thương hiệu + nav (rỗng) + vùng nội dung. */
export function AppShell({ children }: { children: ReactNode }) {
  const locale = useLocale();
  return (
    <div className="flex min-h-dvh flex-col bg-bg text-ink">
      <header className="border-b border-line bg-card">
        <div className="mx-auto flex h-12 w-full max-w-6xl items-center gap-6 px-4">
          <span className="font-semibold">{t(msgs.brand)}</span>
          <nav aria-label={t(msgs.navLabel)} className="flex items-center gap-4">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  isActive ? "text-accent" : "text-muted hover:text-ink"
                }
              >
                {t(item.message)}
              </NavLink>
            ))}
          </nav>
          <span className="ml-auto text-xs text-muted">{locale}</span>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">{children}</main>
    </div>
  );
}
