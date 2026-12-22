import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { defineMessages, t } from "@/lib/i18n";
import { fetchMe, logout, type Me } from "@/lib/session";
import { Login } from "@/pages/Login";

const msgs = defineMessages({
  homeTitle: { id: "shell.home.title", defaultMessage: "Bản đồ công ty đang xây", description: "Tiêu đề placeholder trang chủ" },
  homeBody: {
    id: "shell.home.body",
    defaultMessage: "Màn điều hành (bản đồ node sống + chat) ship ở Phase 2.",
    description: "Mô tả placeholder trang chủ",
  },
  logout: { id: "shell.logout", defaultMessage: "Đăng xuất", description: "Nút đăng xuất" },
});

/**
 * Guard phiên: undefined = đang hỏi /auth/me; null = ẩn danh (render Login);
 * Me = vào placeholder Home. Bất kỳ 401 nào về sau (hết hạn 7 ngày) → null,
 * Login hiện lại — "interceptor" của Phase 1 là state-level, http.ts BFF
 * chưa phục vụ (đường BFF là donor, gỡ khi P2 thay bằng lib/session).
 */
export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);

  useEffect(() => {
    fetchMe().then(setMe).catch(() => setMe(null));
  }, []);

  if (me === undefined) return null;
  if (me === null) return <Login onSuccess={setMe} />;

  return (
    <AppShell>
      <section className="max-w-2xl">
        <div className="flex items-center gap-4">
          <h1 className="text-xl font-semibold">{t(msgs.homeTitle)}</h1>
          <button onClick={() => logout().then(() => setMe(null))}
                  className="ml-auto text-sm text-muted hover:text-ink">
            {t(msgs.logout)}
          </button>
        </div>
        <p className="mt-2 text-muted">{t(msgs.homeBody)}</p>
      </section>
    </AppShell>
  );
}
