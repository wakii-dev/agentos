/**
 * Trang `/settings` — **cài đặt của chính người dùng** (ai đã đăng nhập cũng
 * vào được). Khác `/admin/settings` (cấu hình nền tảng, chỉ quản trị viên).
 *
 * Nguyên tắc của màn này: **chỉ hiện những gì nền tảng thật sự có.**
 *   • Kênh thông báo: hai tuỳ chọn cá nhân `in_app`/`email` lưu ở server
 *     (`/me/notifications/channels`). `teams`/`zalo` KHÔNG hiện vì không phải
 *     kênh thật — nhưng vẫn gửi `false` để giữ đúng contract 4 boolean
 *     (`StrictBool` ở backend, không coerce).
 *   • FPT Chat là kênh gửi THẬT cấp tổ chức: chỉ đọc (bật/đã cấu hình), không
 *     cho người dùng tự tắt.
 *   • Bảo mật: MFA/SSO/phiên thiết bị sống ở Keycloak và nền tảng không có API
 *     cho chúng ⇒ dẫn người dùng tới trang tự quản tài khoản thật thay vì bày
 *     các công tắc giả.
 *   • Giao diện sáng/tối đi theo cài đặt hệ điều hành (ui-v2 chưa có công tắc
 *     chủ đề riêng) — nói rõ, không dựng một select không có tác dụng.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { LOCALE_KEY, locale as currentLocale } from "@/lib/authToken";
import { adminErrorMessage, meApi } from "@/lib/adminApi";
import { Badge, Button, Card, ErrorNote, Field, PageHeader, Spinner } from "@/components/ui";
import { CheckboxField, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { ADMIN_SECTIONS } from "@/components/admin/AdminPage";
import { useCapabilitySet } from "@/lib/useCapability";

export function SettingsPage() {
  const navigate = useNavigate();
  const { can } = useCapabilitySet();
  const [locale, setLocale] = useState<string>(() => currentLocale());
  const [inApp, setInApp] = useState(true);
  const [email, setEmail] = useState(true);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");

  const meQ = useQuery({ queryKey: ["auth", "me"], queryFn: () => api.me(), staleTime: 5 * 60 * 1000 });
  const channelsQ = useQuery({ queryKey: ["me", "channels"], queryFn: () => meApi.getNotificationChannels() });
  const identityQ = useQuery({ queryKey: ["me", "identity"], queryFn: () => meApi.getIdentity() });

  const channels = channelsQ.data;
  useEffect(() => {
    if (!channels) return;
    setInApp(channels.in_app);
    setEmail(channels.email);
  }, [channels]);

  const save = useMutation({
    mutationFn: (next: { in_app: boolean; email: boolean }) =>
      // teams/zalo luôn false: contract cần đủ 4 boolean, nhưng hai kênh đó
      // không được bày ra vì nền tảng không gửi qua chúng.
      meApi.setNotificationChannels({ in_app: next.in_app, email: next.email, teams: false, zalo: false }),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => setSaved("Đã lưu tuỳ chọn thông báo."),
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được tuỳ chọn thông báo.")),
  });

  const onChannel = (kind: "in_app" | "email", value: boolean) => {
    const next = { in_app: kind === "in_app" ? value : inApp, email: kind === "email" ? value : email };
    setInApp(next.in_app);
    setEmail(next.email);
    save.mutate(next);
  };

  const onLocale = (value: string) => {
    setLocale(value);
    // Phòng thủ như `authToken.locale()`: môi trường không có `localStorage`
    // (jsdom cấu hình tối giản, SSR) thì vẫn đổi được trong phiên hiện tại chứ
    // không làm trắng màn hình vì một ngoại lệ khi ghi tuỳ chọn hiển thị.
    if (typeof localStorage !== "undefined") localStorage.setItem(LOCALE_KEY, value);
    setSaved("Đã lưu ngôn ngữ — tải lại trang để áp dụng cho toàn bộ nội dung.");
  };

  const user = meQ.data;
  const identity = identityQ.data;
  const adminLinks = ADMIN_SECTIONS.filter((s) => can(s.capability));

  return (
    <>
      <PageHeader
        title="Cài đặt"
        desc="Tuỳ chọn của riêng bạn: ngôn ngữ, thông báo, và nơi quản lý bảo mật tài khoản."
      />

      <SavedNote message={saved} />
      {error && <div className="mt-3"><ErrorNote message={error} /></div>}

      <div className="mt-5 grid gap-4 lg:grid-cols-2">
        <Card className="flex flex-col gap-3">
          <h2 className="text-base font-semibold text-ink">Tài khoản</h2>
          {meQ.isLoading && <Spinner label="Đang tải hồ sơ…" />}
          {meQ.isError && <ErrorNote message="Không tải được hồ sơ người dùng." />}
          {user && (
            <dl className="flex flex-col gap-2 text-sm">
              <div className="flex gap-2">
                <dt className="w-32 shrink-0 text-muted">Họ tên</dt>
                <dd className="text-ink">{user.name || "—"}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="w-32 shrink-0 text-muted">Tên đăng nhập</dt>
                <dd className="text-ink">{user.username || "—"}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="w-32 shrink-0 text-muted">Email</dt>
                <dd className="text-ink">{user.email || "—"}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="w-32 shrink-0 text-muted">Vai trò</dt>
                <dd className="text-ink">{(user.roles ?? []).join(", ") || "—"}</dd>
              </div>
            </dl>
          )}
        </Card>

        <Card className="flex flex-col gap-3">
          <h2 className="text-base font-semibold text-ink">Ngôn ngữ & giao diện</h2>
          <Field
            label="Ngôn ngữ nội dung"
            id="settings-locale"
            hint="Dùng cho nội dung do máy chủ trả về (thông báo lỗi, nhãn sinh từ backend)."
          >
            <SelectInput id="settings-locale" value={locale} onChange={(e) => onLocale(e.target.value)}>
              <option value="vi">Tiếng Việt</option>
              <option value="en">English</option>
            </SelectInput>
          </Field>
          <p className="text-sm text-muted">
            Giao diện sáng/tối đi theo cài đặt của hệ điều hành — chưa có công tắc chủ đề riêng trong ứng dụng.
          </p>
        </Card>

        <Card className="flex flex-col gap-3">
          <h2 className="text-base font-semibold text-ink">Thông báo</h2>
          {channelsQ.isLoading && <Spinner label="Đang tải tuỳ chọn thông báo…" />}
          {channelsQ.isError && <ErrorNote message="Không tải được tuỳ chọn thông báo." />}
          {channels && (
            <>
              <CheckboxField
                id="settings-notify-inapp"
                label="Thông báo trong ứng dụng"
                checked={inApp}
                disabled={save.isPending}
                onChange={(e) => onChannel("in_app", e.target.checked)}
              />
              <CheckboxField
                id="settings-notify-email"
                label="Thông báo qua email"
                checked={email}
                disabled={save.isPending}
                onChange={(e) => onChannel("email", e.target.checked)}
              />
              <div className="mt-2 rounded-xl bg-card-2 px-4 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-medium text-ink">FPT Chat (kênh của tổ chức)</span>
                  <Badge
                    className={
                      channels.fptchat?.enabled && channels.fptchat?.configured
                        ? "bg-status-ok-bg text-status-ok"
                        : "bg-card text-muted"
                    }
                  >
                    {channels.fptchat?.enabled ? "Đang bật" : "Đang tắt"}
                    {channels.fptchat?.enabled && !channels.fptchat?.configured ? " · chưa cấu hình" : ""}
                  </Badge>
                </div>
                <p className="mt-1 text-xs text-muted">
                  Kênh gửi thật của nền tảng, do quản trị cấu hình theo chuỗi — bạn không tự bật/tắt ở đây.
                </p>
              </div>
            </>
          )}
        </Card>

        <Card className="flex flex-col gap-3">
          <h2 className="text-base font-semibold text-ink">Bảo mật</h2>
          {identityQ.isLoading && <Spinner label="Đang tải thông tin định danh…" />}
          {identity && (
            <>
              <p className="text-sm text-muted">
                Đăng nhập qua <strong>{identity.provider === "keycloak" ? "Keycloak" : identity.provider}</strong>.
                Xác thực hai bước, đổi mật khẩu và danh sách phiên đăng nhập được quản lý tại trang tài khoản của
                hệ thống định danh — nền tảng này không giữ các thiết lập đó.
              </p>
              {identity.account_url ? (
                // Liên kết RA NGOÀI (trang tự quản tài khoản của IdP) — không phải
                // điều hướng nội bộ, nên dùng <a> thay vì useNavigate (rules §3.7).
                <a
                  href={identity.account_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="self-start rounded-xl px-3 py-1.5 text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  Mở trang quản lý tài khoản ↗
                </a>
              ) : (
                <p className="text-sm text-muted">
                  Môi trường hiện tại không có trang tự quản tài khoản (đang chạy chế độ định danh nội bộ).
                </p>
              )}
            </>
          )}
        </Card>

        {adminLinks.length > 0 && (
          <Card className="flex flex-col gap-3 lg:col-span-2">
            <h2 className="text-base font-semibold text-ink">Quản trị hệ thống</h2>
            <p className="text-sm text-muted">Bạn có quyền vào các khu vực quản trị sau.</p>
            <div className="flex flex-wrap gap-2">
              {adminLinks.map((s) => (
                <Button key={s.to} type="button" variant="ghost" onClick={() => navigate(s.to)}>
                  {s.label}
                </Button>
              ))}
            </div>
          </Card>
        )}
      </div>
    </>
  );
}
