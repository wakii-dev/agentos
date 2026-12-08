/**
 * The sign-in card of the main window (desktop: company SSO through the host;
 * web: the dev login). Moved out of `CoworkApp.tsx` unchanged so that file stays
 * within its size budget.
 */
import { useEffect, useRef, useState } from "react";
import { LogIn } from "lucide-react";

import { Button, Card, Field, TextInput } from "@/components/ui";
import { TimAvatar } from "@/components/kb/TimAvatar";

import { devLogin } from "../api";
import { type AuthStatus, type SsoProvider, authLogin, authLoginCancel, authProviders, isLoginCancelled } from "../ipc";
import { describeAuthError } from "../session";

export const SIGNED_OUT: AuthStatus = { authenticated: false, username: null, expires_in_s: null, flow: "none" };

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
  return (
    <Card className="mx-auto mt-10 w-full max-w-md">
      <div className="flex flex-col items-center text-center">
        <TimAvatar size={56} />
        <h2 className="mt-3 text-xl font-semibold text-ink">Chào anh chị 👋</h2>
        <p className="mt-1 text-sm text-muted">Hỏi quy định, nhờ làm việc, theo dõi và duyệt — trong một cửa sổ.</p>
      </div>
      <form data-testid="login" className="mt-5 flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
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
        <Button type="submit" data-testid="login-submit" disabled={busy}>
          <LogIn className="h-4 w-4" aria-hidden="true" />{desktop ? "Đăng nhập bằng tài khoản công ty" : "Đăng nhập"}
        </Button>
        {desktop && providers.map((p) => (
          <Button key={p.alias} type="button" variant="ghost" data-testid={`login-sso-${p.alias}`} disabled={busy}
            onClick={() => submit(p.alias)}>
            <LogIn className="h-4 w-4" aria-hidden="true" />Đăng nhập bằng {p.label}
          </Button>
        ))}
        {waiting ? (
          <div className="flex flex-col items-center gap-2" data-testid="login-waiting">
            <p role="status" aria-live="polite" className="text-center text-xs text-muted">
              Đang chờ anh chị đăng nhập trên trình duyệt. Nếu trình duyệt báo lỗi hoặc anh chị đã đóng trang, bấm Huỷ rồi đăng nhập lại.
            </p>
            <Button type="button" variant="ghost" data-testid="login-cancel" aria-label="Huỷ lần đăng nhập đang chờ" onClick={cancel}>
              Huỷ
            </Button>
          </div>
        ) : desktop && <p className="text-center text-xs text-muted">Trình duyệt sẽ mở trang đăng nhập của công ty.</p>}
      </form>
    </Card>
  );
}
