import { useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { login, type Me } from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.login.title", defaultMessage: "Đăng nhập AgentOS", description: "Tiêu đề trang đăng nhập" },
  email: { id: "shell.login.email", defaultMessage: "Email", description: "Nhãn ô email" },
  password: { id: "shell.login.password", defaultMessage: "Mật khẩu", description: "Nhãn ô mật khẩu" },
  submit: { id: "shell.login.submit", defaultMessage: "Đăng nhập", description: "Nút gửi form" },
  badCredentials: { id: "shell.login.bad-credentials", defaultMessage: "Email hoặc mật khẩu sai", description: "Lỗi đăng nhập" },
  rateLimited: { id: "shell.login.rate-limited", defaultMessage: "Thử lại sau 1 phút", description: "Bị chặn rate-limit" },
});

/** Trang đăng nhập tối giản (JARVIS HUD polish ở Phase 2). */
export function Login({ onSuccess }: { onSuccess: (me: Me) => void }) {
  const [error, setError] = useState<"badCredentials" | "rateLimited" | null>(null);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    const data = new FormData(e.currentTarget);
    try {
      onSuccess(await login(String(data.get("email") ?? ""), String(data.get("password") ?? "")));
    } catch (err) {
      setError(err instanceof Error && err.message === "rate_limited" ? "rateLimited" : "badCredentials");
    }
  }

  return (
    <section className="mx-auto max-w-sm">
      <h1 className="text-xl font-semibold">{t(msgs.title)}</h1>
      <form onSubmit={onSubmit} className="mt-6 flex flex-col gap-3">
        <label className="flex flex-col gap-1">
          <span className="text-sm text-muted">{t(msgs.email)}</span>
          <input name="email" type="email" required autoComplete="email"
                 className="rounded border border-line-field bg-card px-3 py-2 text-ink" />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-sm text-muted">{t(msgs.password)}</span>
          <input name="password" type="password" required autoComplete="current-password"
                 className="rounded border border-line-field bg-card px-3 py-2 text-ink" />
        </label>
        {error && (
          <span role="alert" className="text-sm text-status-err">
            {t(error === "rateLimited" ? msgs.rateLimited : msgs.badCredentials)}
          </span>
        )}
        <button type="submit"
                className="mt-2 rounded border border-line bg-card px-3 py-2 text-ink hover:text-accent">
          {t(msgs.submit)}
        </button>
      </form>
    </section>
  );
}
