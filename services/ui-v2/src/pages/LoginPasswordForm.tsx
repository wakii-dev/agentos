import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import { fullPageTarget, safeInternalPath } from "@/lib/nav";
import { Button, Field, TextInput, ErrorNote } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  user: { id: "login.form.username", defaultMessage: "Tài khoản", description: "Nhãn ô tài khoản" },
  pass: { id: "login.form.password", defaultMessage: "Mật khẩu", description: "Nhãn ô mật khẩu" },
  busy: { id: "login.form.submitting", defaultMessage: "Đang đăng nhập…", description: "Nút đăng nhập khi đang gửi" },
  submit: { id: "login.form.submit", defaultMessage: "Đăng nhập", description: "Nút đăng nhập" },
});

/** `id` của form — đích `aria-controls` của liên kết mở/đóng ở `Login.tsx` (#2005). */
export const PASSWORD_FORM_ID = "login-password-form";

/**
 * Form tài khoản/mật khẩu của `/login` — tách khỏi `Login.tsx` (spec login-sso-first) mà
 * không đổi logic: `POST /bff/auth/login` qua `api.login`, rồi về `?next` (hoặc rời cả trang
 * sang app riêng cùng origin).
 *
 * `focusOnMount`: chỉ khi người dùng vừa BẤM mở form — không cướp focus khi trang tải với
 * `?method=password`. `toMessage`: bảng lỗi `loginErrorMessage` của `Login.tsx` (truyền vào
 * để không import vòng).
 */
export function LoginPasswordForm({ focusOnMount, toMessage }: {
  focusOnMount: boolean;
  toMessage: (err: unknown) => string;
}) {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const userRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (focusOnMount) userRef.current?.focus();
  }, [focusOnMount]);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.login(username, password);
      const next = params.get("next");
      const fullPage = fullPageTarget(next);
      if (fullPage !== null) {
        // Rời portal sang app riêng cùng origin (Văn phòng số, spec living-enterprise R-33): router portal
        // không có route đó — rules P4 cho phép điều hướng cả trang khi rời app, kèm comment. `fullPageTarget`
        // chỉ nhận path nội bộ khớp đúng một mục `fullPage` của NAV_ITEMS (không open-redirect).
        window.location.assign(fullPage);
        return;
      }
      navigate(next ? safeInternalPath(next) ?? "/" : "/workflows", { replace: true });
    } catch (err) {
      setError(toMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form id={PASSWORD_FORM_ID} onSubmit={onSubmit} className="flex flex-col gap-5">
      <Field label={t(MSG.user)} id="username">
        <TextInput
          ref={userRef} id="username" value={username} autoComplete="username" required
          onChange={(e) => setUsername(e.target.value)}
        />
      </Field>
      <Field label={t(MSG.pass)} id="password">
        <TextInput
          id="password" type="password" value={password} autoComplete="current-password" required
          onChange={(e) => setPassword(e.target.value)}
        />
      </Field>
      {error && <ErrorNote message={error} />}
      <Button type="submit" disabled={busy} className="mt-1 w-full py-3">
        {busy ? t(MSG.busy) : t(MSG.submit)}
      </Button>
    </form>
  );
}
