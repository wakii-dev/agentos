/**
 * Menu tài khoản trên thanh trên cùng (spec portal-shell-layout R-3c): avatar mở hộp thoại không-modal
 * gồm tên, "Phiên làm việc an toàn" và "Đăng xuất". Đăng xuất do AppShell cấp (`onLogout`) để mobile
 * và desktop dùng chung MỘT đường.
 */
import { useId, useRef, useState } from "react";
import { LogOut, ShieldCheck } from "lucide-react";
import { defineMessages, t } from "@/lib/i18n";
import { useDropdownDismiss } from "@/components/shell/useDropdownDismiss";

export const USER_MENU_MSG = defineMessages({
  userFallback: { id: "shell.app-shell.user-fallback", defaultMessage: "Người dùng", description: "Tên hiển thị khi hồ sơ chưa có họ tên/tên đăng nhập" },
  secureSession: { id: "shell.app-shell.secure-session", defaultMessage: "Phiên làm việc an toàn", description: "Dòng phụ dưới tên người dùng trong menu tài khoản" },
  logout: { id: "shell.app-shell.logout", defaultMessage: "Đăng xuất", description: "Nút đăng xuất (menu tài khoản desktop, chân sidebar mobile)" },
  accountMenu: { id: "shell.user-menu.account", defaultMessage: "Menu tài khoản", description: "Tên truy cập của nút avatar và hộp thoại menu tài khoản" },
});

export function UserMenu({ name, hasName, onLogout }: { name: string; hasName: boolean; onLogout: () => void }) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const panelId = useId();
  const onPanelKey = useDropdownDismiss({ open, onClose: () => setOpen(false), wrapRef, panelRef, buttonRef });
  // Ký tự đầu theo điểm mã (không cắt đôi cặp thay thế), viết hoa.
  const initial = (Array.from(name)[0] ?? "").toUpperCase();

  return (
    <div ref={wrapRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        aria-label={t(USER_MENU_MSG.accountMenu)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen((v) => !v)}
        className="grid h-10 w-10 place-items-center rounded-full bg-accent text-sm font-bold text-accent-ink transition hover:opacity-90 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2"
      >
        <span aria-hidden="true" data-i18n={hasName ? "user-content" : undefined}>{initial}</span>
      </button>
      {open && (
        <div
          ref={panelRef}
          id={panelId}
          role="dialog"
          aria-label={t(USER_MENU_MSG.accountMenu)}
          onKeyDown={onPanelKey}
          className="absolute right-0 top-full z-50 mt-2 w-64 rounded-2xl border border-line bg-card p-3 shadow-2xl"
        >
          <div className="flex items-center gap-2 rounded-xl bg-card-2 px-3 py-2.5">
            <ShieldCheck className="h-4 w-4 shrink-0 text-status-ok" aria-hidden="true" />
            <div className="min-w-0">
              <div className="truncate text-sm font-medium text-ink" data-i18n={hasName ? "user-content" : undefined}>{name}</div>
              <div className="text-xs text-muted">{t(USER_MENU_MSG.secureSession)}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => { setOpen(false); onLogout(); }}
            className="mt-2 flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-muted transition hover:bg-card-2 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            {t(USER_MENU_MSG.logout)}
          </button>
        </div>
      )}
    </div>
  );
}
