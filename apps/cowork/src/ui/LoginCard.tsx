/**
 * The sign-in card of the main window (desktop: company SSO through the host;
 * web: the dev login). Same layout, tokens and words as the Portal's sign-in page
 * (`services/ui-v2/src/pages/Login.tsx`, #3375): the AgentOS column on one side, the
 * form on the other, the company IdP buttons first and the realm's own form as the
 * secondary "tài khoản nội bộ" link. Two columns from `md`, so the smallest window
 * (1000 px wide) keeps them.
 */
import { useEffect, useRef, useState } from "react";
import { Building2, FileCheck2, LogIn, ShieldCheck, Workflow } from "lucide-react";

import { Button, Field, TextInput } from "@/components/ui";

import { devLogin } from "../api";
import { type AuthStatus, type SsoProvider, authLogin, authLoginCancel, authProviders, isLoginCancelled } from "../ipc";
import { describeAuthError } from "../session";

export const SIGNED_OUT: AuthStatus = { authenticated: false, username: null, expires_in_s: null, flow: "none" };

/** Link-styled button for the secondary way in, as on the Portal. */
const LINK_CLASS = "rounded text-sm font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";

export function LoginCard({ desktop, onDone, onError }: {
  desktop: boolean;
  onDone: (status: AuthStatus) => void;
  onError: (message: string) => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  // Company-SSO buttons (R-7). A failed fetch leaves only the realm's own form:
  // the existing login keeps working, it just opens without a hint.
  const [providers, setProviders] = useState<readonly SsoProvider[]>([]);
  useEffect(() => {
    if (desktop) void authProviders().then(setProviders).catch(() => setProviders([]));
  }, [desktop]);
  // Each attempt has a number; "Huỷ" moves it on, so the cancelled attempt's
  // late answer cannot flip the card back to busy or show an error.
  const attempt = useRef(0);
  const submit = (idp?: string) => {
    const mine = ++attempt.current;
    setBusy(true);
    const run = desktop
      ? authLogin(idp)
      : devLogin(username.trim(), password).then(() => ({ ...SIGNED_OUT, authenticated: true, username: username.trim() }));
    void run.then(onDone).catch((e: unknown) => {
      // A cancelled wait is the person's own choice: back to idle, no error.
      if (mine !== attempt.current || (desktop && isLoginCancelled(e))) return;
      onError(desktop ? describeAuthError(e) : `Đăng nhập không thành công: ${String(e)}`);
    }).finally(() => { if (mine === attempt.current) setBusy(false); });
  };
  const cancel = () => {
    attempt.current += 1;
    setBusy(false);
    void authLoginCancel().catch(() => undefined);
  };
  const waiting = desktop && busy;
  const hasSso = desktop && providers.length > 0;
  return (
    <div className="flex min-h-0 flex-1 flex-col items-center overflow-auto py-2">
      <div className="relative my-auto w-full max-w-4xl rounded-[25px] bg-gradient-ai p-px shadow-[var(--glow-ai-strong)]">
        <div className="grid overflow-hidden rounded-3xl bg-card md:grid-cols-[1fr_0.9fr]">
          <Hero />
          <section className="relative order-1 flex items-center p-7 md:order-none md:p-10">
            <span className="absolute left-0 top-0 h-1 w-full bg-gradient-ai md:h-full md:w-1" aria-hidden="true" />
            <div className="w-full">
              <div className="mb-6">
                <p className="text-sm font-semibold text-accent">Đăng nhập</p>
                <h2 className="mt-2 text-2xl font-semibold tracking-[-0.03em] text-ink">Chào mừng trở lại</h2>
                <p className="mt-2 text-sm leading-6 text-muted">Tiếp tục các quy trình và công việc đang chờ bạn.</p>
              </div>
              <form data-testid="login" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
                {!desktop && (
                  <>
                    <Field label="Tài khoản" id="login-username">
                      <TextInput id="login-username" data-testid="login-username" autoComplete="username"
                        value={username} onChange={(e) => setUsername(e.target.value)} />
                    </Field>
                    <Field label="Mật khẩu" id="login-password">
                      <TextInput id="login-password" data-testid="login-password" type="password" autoComplete="current-password"
                        value={password} onChange={(e) => setPassword(e.target.value)} />
                    </Field>
                  </>
                )}
                {hasSso && (
                  <ul className="flex flex-col gap-3" aria-label="Đăng nhập bằng tài khoản công ty">
                    {providers.map((p) => (
                      <li key={p.alias}>
                        <Button type="button" className="w-full py-3" data-testid={`login-sso-${p.alias}`} disabled={busy}
                          onClick={() => submit(p.alias)}>
                          <Building2 className="h-4 w-4" aria-hidden="true" />Đăng nhập {p.label}
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
                {hasSso ? (
                  // The realm's own form: secondary, as on the Portal (#2005).
                  <div className="flex flex-col items-center gap-1 text-center">
                    <button type="submit" data-testid="login-submit" className={LINK_CLASS} disabled={busy}>
                      Đăng nhập bằng tài khoản nội bộ
                    </button>
                    <p className="text-xs text-muted">Chỉ dành cho tài khoản do quản trị AgentOS cấp.</p>
                  </div>
                ) : (
                  <Button type="submit" className="w-full py-3" data-testid="login-submit" disabled={busy}>
                    <LogIn className="h-4 w-4" aria-hidden="true" />{desktop ? "Đăng nhập bằng tài khoản công ty" : "Đăng nhập"}
                  </Button>
                )}
                {waiting ? (
                  <div className="flex flex-col items-center gap-2" data-testid="login-waiting">
                    <p role="status" aria-live="polite" className="text-center text-xs text-muted">
                      Đang chờ anh chị đăng nhập trên trình duyệt. Nếu trình duyệt báo lỗi hoặc anh chị đã đóng trang, bấm Huỷ rồi đăng nhập lại.
                    </p>
                    <Button type="button" variant="ghost" data-testid="login-cancel" aria-label="Huỷ lần đăng nhập đang chờ" onClick={cancel}>
                      Huỷ
                    </Button>
                  </div>
                ) : desktop && !hasSso && <p className="text-center text-xs text-muted">Trình duyệt sẽ mở trang đăng nhập của công ty.</p>}
              </form>
              <div className="mt-6 flex items-center gap-2 text-xs text-muted">
                <ShieldCheck className="h-4 w-4 text-status-ok" aria-hidden="true" />Phiên đăng nhập được bảo vệ
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

/** The AgentOS column of the Portal's sign-in page; below the form on a narrow window. */
function Hero() {
  return (
    <section className="relative order-2 overflow-hidden bg-sidebar-gradient p-7 text-on-ai md:order-none md:p-10">
      <div className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-accent/35 blur-3xl" aria-hidden="true" />
      <div className="pointer-events-none absolute -bottom-24 left-16 h-56 w-56 rounded-full bg-domain-operations/25 blur-3xl" aria-hidden="true" />
      <div className="relative flex h-full flex-col">
        <div className="flex items-center justify-center gap-3 text-center">
          <div className="bg-gradient-ai glow-ai grid h-11 w-11 place-items-center rounded-xl font-bold">A</div>
          <div className="text-2xl font-bold tracking-[-0.03em] text-on-ai drop-shadow-[0_0_14px_rgba(32,199,217,0.32)]">AgentOS</div>
        </div>
        <div className="my-auto py-4 md:py-8">
          <p className="text-center text-3xl font-semibold leading-tight tracking-[-0.035em]">
            <span className="text-gradient-ai ao-shimmer">Nhân viên số tự động hóa</span>
          </p>
          <div className="mt-5 grid gap-3 md:mt-7">
            <Benefit icon={Workflow} text="Quy trình nhất quán qua mỗi ca làm" />
            <Benefit icon={FileCheck2} text="Kết quả có thể kiểm tra và đối chiếu" />
            <Benefit icon={ShieldCheck} text="Dữ liệu và phiên đăng nhập được bảo vệ" />
          </div>
        </div>
      </div>
    </section>
  );
}

function Benefit({ icon: Icon, text }: { icon: typeof Workflow; text: string }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-on-ai/12 bg-on-ai/8 px-3.5 py-3 text-sm text-on-ai/85 backdrop-blur">
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-on-ai/12 text-domain-operations"><Icon className="h-4 w-4" aria-hidden="true" /></span>
      {text}
    </div>
  );
}
