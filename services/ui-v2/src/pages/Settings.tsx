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
import { defineMessages, setLocale, t, tNode, useLocale, type Locale } from "@/lib/i18n";
import { adminErrorMessage, meApi } from "@/lib/adminApi";
import { Badge, Button, Card, ErrorNote, Field, PageHeader, Spinner } from "@/components/ui";
import { CheckboxField, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { ADMIN_SECTIONS } from "@/components/admin/AdminPage";
import { useCapabilitySet } from "@/lib/useCapability";
import { RoleCodeToggle, RoleNames } from "@/components/admin/RoleName";

const MSG = defineMessages({
  saved: { id: "settings.notify.saved", defaultMessage: "Đã lưu tuỳ chọn thông báo.", description: "Thông báo sau khi lưu kênh thông báo" },
  saveError: { id: "settings.notify.save-error", defaultMessage: "Không lưu được tuỳ chọn thông báo.", description: "Lỗi chung khi lưu kênh thông báo thất bại" },
  title: { id: "settings.page.title", defaultMessage: "Cài đặt", description: "Tiêu đề trang Cài đặt cá nhân" },
  desc: { id: "settings.page.desc", defaultMessage: "Tuỳ chọn của riêng bạn: ngôn ngữ, thông báo, và nơi quản lý bảo mật tài khoản.", description: "Mô tả dưới tiêu đề trang Cài đặt" },
  account: { id: "settings.account.title", defaultMessage: "Tài khoản", description: "Tiêu đề thẻ hồ sơ người dùng" },
  loadingProfile: { id: "settings.account.loading", defaultMessage: "Đang tải hồ sơ…", description: "Spinner khi tải hồ sơ" },
  profileError: { id: "settings.account.load-error", defaultMessage: "Không tải được hồ sơ người dùng.", description: "Lỗi tải hồ sơ" },
  name: { id: "settings.account.name", defaultMessage: "Họ tên", description: "Nhãn trường họ tên" },
  username: { id: "settings.account.username", defaultMessage: "Tên đăng nhập", description: "Nhãn trường tên đăng nhập" },
  email: { id: "settings.account.email", defaultMessage: "Email", description: "Nhãn trường email" },
  roles: { id: "settings.account.roles", defaultMessage: "Vai trò", description: "Nhãn trường vai trò (danh sách role)" },
  langTitle: { id: "settings.locale.title", defaultMessage: "Ngôn ngữ & giao diện", description: "Tiêu đề thẻ ngôn ngữ và giao diện" },
  langLabel: { id: "settings.locale.label", defaultMessage: "Ngôn ngữ", description: "Nhãn ô chọn ngôn ngữ hiển thị" },
  langHint: { id: "settings.locale.hint", defaultMessage: "Áp dụng ngay cho giao diện và cho nội dung do máy chủ trả về (thông báo lỗi, nhãn sinh từ backend).", description: "Gợi ý dưới ô chọn ngôn ngữ — đổi là có hiệu lực ngay, không cần tải lại" },
  langLoadError: { id: "settings.locale.load-error", defaultMessage: "Không tải được bộ chữ của ngôn ngữ này. Thử lại sau.", description: "Lỗi khi nạp bộ chữ ngôn ngữ thất bại (mạng)" },
  optVi: { id: "settings.locale.option-vi", defaultMessage: "Tiếng Việt", description: "Tên lựa chọn tiếng Việt trong ô ngôn ngữ" },
  optEn: { id: "settings.locale.option-en", defaultMessage: "English", description: "Tên lựa chọn tiếng Anh trong ô ngôn ngữ" },
  theme: { id: "settings.locale.theme-note", defaultMessage: "Giao diện sáng/tối đi theo cài đặt của hệ điều hành — chưa có công tắc chủ đề riêng trong ứng dụng.", description: "Ghi chú: chủ đề sáng/tối đi theo hệ điều hành" },
  notify: { id: "settings.notify.title", defaultMessage: "Thông báo", description: "Tiêu đề thẻ thông báo" },
  loadingNotify: { id: "settings.notify.loading", defaultMessage: "Đang tải tuỳ chọn thông báo…", description: "Spinner khi tải kênh thông báo" },
  notifyError: { id: "settings.notify.load-error", defaultMessage: "Không tải được tuỳ chọn thông báo.", description: "Lỗi tải kênh thông báo" },
  inApp: { id: "settings.notify.in-app", defaultMessage: "Thông báo trong ứng dụng", description: "Ô chọn kênh thông báo trong ứng dụng" },
  byEmail: { id: "settings.notify.email", defaultMessage: "Thông báo qua email", description: "Ô chọn kênh thông báo qua email" },
  fptchat: { id: "settings.notify.fptchat", defaultMessage: "FPT Chat (kênh của tổ chức)", description: "Tên kênh FPT Chat cấp tổ chức (chỉ đọc)" },
  on: { id: "settings.notify.fptchat-on", defaultMessage: "Đang bật", description: "Trạng thái kênh FPT Chat: bật" },
  off: { id: "settings.notify.fptchat-off", defaultMessage: "Đang tắt", description: "Trạng thái kênh FPT Chat: tắt" },
  notConfigured: { id: "settings.notify.fptchat-not-configured", defaultMessage: " · chưa cấu hình", description: "Hậu tố khi FPT Chat bật nhưng chưa cấu hình (giữ dấu cách và dấu chấm giữa ở đầu)" },
  fptchatNote: { id: "settings.notify.fptchat-note", defaultMessage: "Kênh gửi thật của nền tảng, do quản trị cấu hình theo chuỗi — bạn không tự bật/tắt ở đây.", description: "Giải thích kênh FPT Chat do quản trị cấu hình" },
  security: { id: "settings.security.title", defaultMessage: "Bảo mật", description: "Tiêu đề thẻ bảo mật" },
  loadingIdentity: { id: "settings.security.loading", defaultMessage: "Đang tải thông tin định danh…", description: "Spinner khi tải thông tin định danh" },
  idp: { id: "settings.security.idp", defaultMessage: "Đăng nhập qua <b>{provider}</b>. Xác thực hai bước, đổi mật khẩu và danh sách phiên đăng nhập được quản lý tại trang tài khoản của hệ thống định danh — nền tảng này không giữ các thiết lập đó.", description: "Giải thích nơi quản lý MFA/mật khẩu; {provider} = tên hệ thống định danh (in đậm qua thẻ <b>)" },
  accountLink: { id: "settings.security.account-link", defaultMessage: "Mở trang quản lý tài khoản ↗", description: "Liên kết ra trang tự quản tài khoản của IdP (mở tab mới)" },
  noAccount: { id: "settings.security.no-account-page", defaultMessage: "Môi trường hiện tại không có trang tự quản tài khoản (đang chạy chế độ định danh nội bộ).", description: "Khi IdP không có trang tự quản tài khoản" },
  adminTitle: { id: "settings.admin.title", defaultMessage: "Quản trị hệ thống", description: "Tiêu đề khối lối tắt quản trị" },
  adminDesc: { id: "settings.admin.desc", defaultMessage: "Bạn có quyền vào các khu vực quản trị sau.", description: "Mô tả khối lối tắt quản trị" },
});

export function SettingsPage() {
  const navigate = useNavigate();
  const { can } = useCapabilitySet();
  const locale = useLocale();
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
    onSuccess: () => setSaved(t(MSG.saved)),
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  const onChannel = (kind: "in_app" | "email", value: boolean) => {
    const next = { in_app: kind === "in_app" ? value : inApp, email: kind === "email" ? value : email };
    setInApp(next.in_app);
    setEmail(next.email);
    save.mutate(next);
  };

  // spec ui-i18n-en R-1: đổi là có hiệu lực ngay (lib/i18n lưu lựa chọn, đổi <html lang>,
  // làm mới query) — không còn câu "tải lại trang" (câu cũ sai: tải lại cũng không đổi UI).
  // Nạp bộ chữ lỗi (mạng) ⇒ báo lỗi, ngôn ngữ giữ nguyên — không im lặng.
  const onLocale = (value: string) => {
    setError("");
    setSaved("");
    setLocale(value as Locale).catch(() => setError(t(MSG.langLoadError)));
  };

  const user = meQ.data;
  const identity = identityQ.data;
  const adminLinks = ADMIN_SECTIONS.filter((s) => can(s.capability));

  return (
    <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />

      <SavedNote message={saved} />
      {error && <div className="mt-3"><ErrorNote message={error} /></div>}

      <div className="mt-5 grid gap-4 lg:grid-cols-2">
        <Card className="flex flex-col gap-3">
          <h2 className="text-base font-semibold text-ink">{t(MSG.account)}</h2>
          {meQ.isLoading && <Spinner label={t(MSG.loadingProfile)} />}
          {meQ.isError && <ErrorNote message={t(MSG.profileError)} />}
          {user && (
            <dl className="flex flex-col gap-2 text-sm">
              <div className="flex gap-2">
                <dt className="w-32 shrink-0 text-muted">{t(MSG.name)}</dt>
                <dd className="text-ink">{user.name || "—"}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="w-32 shrink-0 text-muted">{t(MSG.username)}</dt>
                <dd className="text-ink">{user.username || "—"}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="w-32 shrink-0 text-muted">{t(MSG.email)}</dt>
                <dd className="text-ink">{user.email || "—"}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="w-32 shrink-0 text-muted">{t(MSG.roles)}</dt>
                <dd className="flex flex-wrap items-center gap-2 text-ink">
                  <span><RoleNames roles={user.roles} /></span>
                  <RoleCodeToggle />
                </dd>
              </div>
            </dl>
          )}
        </Card>

        <Card className="flex flex-col gap-3">
          <h2 className="text-base font-semibold text-ink">{t(MSG.langTitle)}</h2>
          <Field
            label={t(MSG.langLabel)}
            id="settings-locale"
            hint={t(MSG.langHint)}
          >
            <SelectInput id="settings-locale" value={locale} onChange={(e) => onLocale(e.target.value)}>
              <option value="vi">{t(MSG.optVi)}</option>
              <option value="en">{t(MSG.optEn)}</option>
            </SelectInput>
          </Field>
          <p className="text-sm text-muted">
            {t(MSG.theme)}
          </p>
        </Card>

        <Card className="flex flex-col gap-3">
          <h2 className="text-base font-semibold text-ink">{t(MSG.notify)}</h2>
          {channelsQ.isLoading && <Spinner label={t(MSG.loadingNotify)} />}
          {channelsQ.isError && <ErrorNote message={t(MSG.notifyError)} />}
          {channels && (
            <>
              <CheckboxField
                id="settings-notify-inapp"
                label={t(MSG.inApp)}
                checked={inApp}
                disabled={save.isPending}
                onChange={(e) => onChannel("in_app", e.target.checked)}
              />
              <CheckboxField
                id="settings-notify-email"
                label={t(MSG.byEmail)}
                checked={email}
                disabled={save.isPending}
                onChange={(e) => onChannel("email", e.target.checked)}
              />
              <div className="mt-2 rounded-xl bg-card-2 px-4 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-medium text-ink">{t(MSG.fptchat)}</span>
                  <Badge
                    className={
                      channels.fptchat?.enabled && channels.fptchat?.configured
                        ? "bg-status-ok-bg text-status-ok"
                        : "bg-card text-muted"
                    }
                  >
                    {channels.fptchat?.enabled ? t(MSG.on) : t(MSG.off)}
                    {channels.fptchat?.enabled && !channels.fptchat?.configured ? t(MSG.notConfigured) : ""}
                  </Badge>
                </div>
                <p className="mt-1 text-xs text-muted">
                  {t(MSG.fptchatNote)}
                </p>
              </div>
            </>
          )}
        </Card>

        <Card className="flex flex-col gap-3">
          <h2 className="text-base font-semibold text-ink">{t(MSG.security)}</h2>
          {identityQ.isLoading && <Spinner label={t(MSG.loadingIdentity)} />}
          {identity && (
            <>
              <p className="text-sm text-muted">
                {tNode(MSG.idp, {
                  provider: identity.provider === "keycloak" ? "Keycloak" : identity.provider,
                  b: (chunks) => <strong>{chunks}</strong>,
                })}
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
                  {t(MSG.accountLink)}
                </a>
              ) : (
                <p className="text-sm text-muted">
                  {t(MSG.noAccount)}
                </p>
              )}
            </>
          )}
        </Card>

        {adminLinks.length > 0 && (
          <Card className="flex flex-col gap-3 lg:col-span-2">
            <h2 className="text-base font-semibold text-ink">{t(MSG.adminTitle)}</h2>
            <p className="text-sm text-muted">{t(MSG.adminDesc)}</p>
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
