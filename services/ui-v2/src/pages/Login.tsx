import { useState } from "react";
import { signInWithGoogleDesk } from "@/lib/firebase";
import { defineMessages, t } from "@/lib/i18n";
import { login, loginWithFirebaseIdToken, type Me } from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.login.title", defaultMessage: "Đăng nhập AgentOS", description: "Tiêu đề trang đăng nhập" },
  subtitle: { id: "shell.login.subtitle", defaultMessage: "Điều phối AI Agent, Ticket Board và không gian làm việc nhóm.", description: "Mô tả ngắn dưới tiêu đề trang đăng nhập" },
  googleSubmit: { id: "shell.login.google", defaultMessage: "Đăng nhập bằng Google", description: "Nút đăng nhập bằng tài khoản Google qua Firebase Auth" },
  googleSubmitting: { id: "shell.login.google-busy", defaultMessage: "Đang kết nối Google…", description: "Trạng thái nút khi đang đăng nhập Google" },
  orDivider: { id: "shell.login.or-divider", defaultMessage: "hoặc tài khoản nội bộ", description: "Dòng ngăn cách giữa đăng nhập Google và form email mật khẩu" },
  googleError: { id: "shell.login.google-error", defaultMessage: "Không thể đăng nhập bằng Google. Vui lòng thử lại.", description: "Thông báo lỗi khi đăng nhập Google thất bại" },
  email: { id: "shell.login.email", defaultMessage: "Email", description: "Nhãn ô email" },
  password: { id: "shell.login.password", defaultMessage: "Mật khẩu", description: "Nhãn ô mật khẩu" },
  showPass: { id: "shell.login.show-pass", defaultMessage: "Hiện mật khẩu", description: "Aria label bật hiện mật khẩu" },
  hidePass: { id: "shell.login.hide-pass", defaultMessage: "Ẩn mật khẩu", description: "Aria label ẩn mật khẩu" },
  submit: { id: "shell.login.submit", defaultMessage: "Đăng nhập", description: "Nút gửi form" },
  submitting: { id: "shell.login.submitting", defaultMessage: "Đang đăng nhập…", description: "Trạng thái nút khi đang gửi form đăng nhập" },
  badCredentials: { id: "shell.login.bad-credentials", defaultMessage: "Email hoặc mật khẩu sai", description: "Lỗi đăng nhập" },
  rateLimited: { id: "shell.login.rate-limited", defaultMessage: "Thử lại sau 1 phút", description: "Bị chặn rate-limit" },
});

export function Login({ onSuccess }: { onSuccess: (me: Me) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || googleBusy) return;
    setError(null);
    setBusy(true);
    const data = new FormData(e.currentTarget);
    try {
      onSuccess(await login(String(data.get("email") ?? ""), String(data.get("password") ?? "")));
    } catch (err) {
      setError(
        err instanceof Error && err.message === "rate_limited"
          ? t(msgs.rateLimited)
          : t(msgs.badCredentials),
      );
    } finally {
      setBusy(false);
    }
  }

  async function onGoogleLogin() {
    if (busy || googleBusy) return;
    setError(null);
    setGoogleBusy(true);
    try {
      const fbUser = await signInWithGoogleDesk();
      const idToken = await fbUser.getIdToken();
      const me = await loginWithFirebaseIdToken(idToken);
      onSuccess(me);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      setError(msg && !/popup-closed-by-user/i.test(msg) ? msg : t(msgs.googleError));
    } finally {
      setGoogleBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen w-screen items-center justify-center bg-[#060a14] bg-[radial-gradient(circle_at_top,_rgba(56,189,248,0.12),_transparent_52%)] p-4 text-slate-100">
      <section className="w-full max-w-sm rounded-2xl border border-white/12 bg-[#0b1222]/90 p-6 shadow-2xl backdrop-blur-xl sm:p-7">
        <div className="space-y-1.5">
          {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
          <div className="bbgo-brand text-sm">AgentOS</div>
          <h1 className="text-xl font-semibold tracking-tight text-white">{t(msgs.title)}</h1>
          <p className="text-xs leading-relaxed text-slate-400">{t(msgs.subtitle)}</p>
        </div>

        <div className="mt-5">
          <button
            type="button"
            onClick={() => void onGoogleLogin()}
            disabled={busy || googleBusy}
            data-testid="google-login-btn"
            className="flex w-full items-center justify-center gap-2.5 rounded-lg border border-white/15 bg-white/95 px-4 py-2.5 text-sm font-semibold text-slate-900 transition-colors hover:bg-white disabled:opacity-50"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
              <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
              <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
              <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
              <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
            </svg>
            <span>{googleBusy ? t(msgs.googleSubmitting) : t(msgs.googleSubmit)}</span>
          </button>
        </div>

        <div className="my-5 flex items-center gap-3">
          <div className="h-px flex-1 bg-white/10" />
          <span className="text-[11px] uppercase tracking-wider text-slate-500">{t(msgs.orDivider)}</span>
          <div className="h-px flex-1 bg-white/10" />
        </div>

        <form onSubmit={onSubmit} className="flex flex-col gap-4">
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-slate-300">{t(msgs.email)}</span>
            <input
              name="email"
              type="email"
              required
              autoComplete="email"
              className="rounded-lg border border-white/12 bg-[#0d1527] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 outline-none transition-colors focus:border-sky-400/70"
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-slate-300">{t(msgs.password)}</span>
            <div className="relative flex items-center">
              <input
                name="password"
                type={showPassword ? "text" : "password"}
                required
                autoComplete="current-password"
                className="w-full rounded-lg border border-white/12 bg-[#0d1527] py-2 pl-3 pr-10 text-sm text-slate-100 placeholder:text-slate-500 outline-none transition-colors focus:border-sky-400/70"
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={t(showPassword ? msgs.hidePass : msgs.showPass)}
                className="absolute right-2 rounded p-1 text-slate-400 hover:bg-white/8 hover:text-slate-100"
              >
                {showPassword ? (
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24" strokeLinecap="round" strokeLinejoin="round" />
                    <path d="M1 1l22 22" strokeLinecap="round" />
                  </svg>
                ) : (
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" strokeLinecap="round" strokeLinejoin="round" />
                    <circle cx="12" cy="12" r="3" />
                  </svg>
                )}
              </button>
            </div>
          </label>

          {error && (
            <div
              role="alert"
              data-testid="login-error"
              className="rounded-lg border border-rose-400/35 bg-rose-500/12 px-3 py-2 text-xs text-rose-200"
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={busy || googleBusy}
            className="mt-1 rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition-colors hover:bg-sky-400 disabled:opacity-50"
          >
            {busy ? t(msgs.submitting) : t(msgs.submit)}
          </button>
        </form>
      </section>
    </div>
  );
}
