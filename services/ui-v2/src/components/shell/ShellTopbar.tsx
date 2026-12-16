/**
 * Thanh trên cùng desktop (spec portal-shell-layout R-3): nút thu/mở sidebar bên trái; chuông + avatar
 * bên phải. Chiều cao lấy từ `--shell-topbar-h` qua `SHELL_TOPBAR_HEIGHT_CLASS`. AppShell chỉ render
 * khi ở bố cục desktop (nên chỉ có MỘT `NotificationCenter` mỗi tab).
 */
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { SHELL_TOPBAR_HEIGHT_CLASS } from "@/lib/shellLayout";
import { NotificationCenter } from "@/components/notifications/NotificationCenter";
import { UserMenu } from "@/components/shell/UserMenu";
import { PageInfoButton } from "@/components/PageInfoButton";
import { useShellPageTitle } from "@/components/shell/ShellPageContext";

const MSG = defineMessages({
  collapse: { id: "shell.topbar.collapse-sidebar", defaultMessage: "Thu gọn thanh bên", description: "Nút thu gọn sidebar trên thanh trên cùng" },
  expand: { id: "shell.topbar.expand-sidebar", defaultMessage: "Mở rộng thanh bên", description: "Nút mở rộng sidebar trên thanh trên cùng" },
});

export function ShellTopbar({ collapsed, onToggle, userName, hasUserName, onLogout }: {
  collapsed: boolean;
  onToggle: () => void;
  userName: string;
  hasUserName: boolean;
  onLogout: () => void;
}) {
  const Icon = collapsed ? PanelLeftOpen : PanelLeftClose;
  const page = useShellPageTitle();
  return (
    <div data-testid="shell-topbar" className={cn("sticky top-0 z-30 flex shrink-0 items-center justify-between gap-4 border-b border-line bg-card px-10", SHELL_TOPBAR_HEIGHT_CLASS)}>
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onToggle}
          aria-label={t(collapsed ? MSG.expand : MSG.collapse)}
          aria-expanded={!collapsed}
          aria-controls="app-sidebar"
          className="grid h-10 w-10 shrink-0 place-items-center rounded-xl text-muted transition hover:bg-card-2 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <Icon className="h-5 w-5" aria-hidden="true" />
        </button>
        {page && (
          <h1
            className="min-w-0 truncate text-xl font-semibold tracking-[-0.02em] text-ink"
            title={page.title}
            data-i18n={page.titleIsUserContent ? "user-content" : undefined}
          >{page.title}</h1>
        )}
        {page?.desc && <PageInfoButton title={page.title} desc={page.desc} descIsUserContent={page.descIsUserContent} />}
      </div>
      <div className="flex shrink-0 items-center gap-3">
        <NotificationCenter />
        <UserMenu name={userName} hasName={hasUserName} onLogout={onLogout} />
      </div>
    </div>
  );
}
