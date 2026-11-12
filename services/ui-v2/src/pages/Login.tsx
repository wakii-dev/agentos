import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { ssoApi, ssoStartUrl } from "@/lib/ssoApi";
import { Building2, FileCheck2, ShieldCheck, Workflow } from "lucide-react";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { LoginPasswordForm, PASSWORD_FORM_ID } from "@/pages/LoginPasswordForm";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  network: { id: "login.error.network", defaultMessage: "Không kết nối được hệ thống đăng nhập. Kiểm tra mạng rồi thử lại.", description: "Lỗi mạng/không phải ApiError khi đăng nhập" },
  badCreds: { id: "login.error.invalid-credentials", defaultMessage: "Sai tài khoản hoặc mật khẩu.", description: "401 khi đăng nhập bằng mật khẩu" },
  missing: { id: "login.error.missing-fields", defaultMessage: "Nhập đủ tài khoản và mật khẩu.", description: "400 — thiếu tài khoản hoặc mật khẩu" },
  forbidden: { id: "login.error.forbidden", defaultMessage: "Yêu cầu đăng nhập bị từ chối. Tải lại trang rồi thử lại.", description: "403 do kiểm Origin của BFF chặn" },
  unavailable: { id: "login.error.unavailable", defaultMessage: "Hệ thống đăng nhập tạm thời không sẵn sàng. Thử lại sau ít phút.", description: "502/503 — core hoặc store phiên chưa sẵn sàng" },
  generic: { id: "login.error.generic", defaultMessage: "Đăng nhập thất bại. Thử lại sau.", description: "Lỗi đăng nhập còn lại (500…)" },
  misconfigured: { id: "login.error.misconfigured", defaultMessage: "Cấu hình đăng nhập chưa đúng — liên hệ quản trị hệ thống.", description: "503 login_misconfigured — client Keycloak cấu hình sai" },
  rateLimited: { id: "login.error.rate-limited", defaultMessage: "Đăng nhập sai quá nhiều lần. Đợi khoảng một phút rồi thử lại.", description: "429 — thử sai quá nhiều lần" },
  noTenant: { id: "login.error.no-tenant", defaultMessage: "Tài khoản chưa được gán pháp nhân — liên hệ quản trị hệ thống.", description: "Tài khoản đăng nhập được nhưng chưa thuộc pháp nhân/pháp nhân nào" },
  ssoMismatch: { id: "login.error.sso-identity-mismatch", defaultMessage: "Trình duyệt đang giữ phiên đăng nhập của một tài khoản khác. Phiên đó đã được đóng — bấm lại nút đăng nhập bằng tài khoản công ty.", description: "SSO trả về tài khoản khác IdP đã chọn" },
  ssoGeneric: { id: "login.error.sso-generic", defaultMessage: "Đăng nhập bằng tài khoản công ty không thành công. Thử lại, hoặc dùng tài khoản và mật khẩu.", description: "Lỗi SSO chung (mã ?error= khác)" },
  headline: { id: "login.hero.headline", defaultMessage: "Nhân viên số tự động hóa", description: "Khẩu hiệu lớn ở cột trái trang đăng nhập" },
  benefit1: { id: "login.hero.benefit-consistent", defaultMessage: "Quy trình nhất quán qua mỗi ca làm", description: "Lợi ích 1 ở cột trái" },
  benefit2: { id: "login.hero.benefit-verifiable", defaultMessage: "Kết quả có thể kiểm tra và đối chiếu", description: "Lợi ích 2 ở cột trái" },
  benefit3: { id: "login.hero.benefit-protected", defaultMessage: "Dữ liệu và phiên đăng nhập được bảo vệ", description: "Lợi ích 3 ở cột trái" },
  eyebrow: { id: "login.form.eyebrow", defaultMessage: "Đăng nhập", description: "Dòng nhỏ trên tiêu đề form" },
  welcome: { id: "login.form.title", defaultMessage: "Chào mừng trở lại", description: "Tiêu đề form đăng nhập" },
  sub: { id: "login.form.subtitle", defaultMessage: "Tiếp tục các quy trình và công việc đang chờ bạn.", description: "Mô tả dưới tiêu đề form" },
  ssoList: { id: "login.sso.list", defaultMessage: "Đăng nhập bằng tài khoản công ty", description: "aria-label danh sách nút SSO" },
  ssoButton: { id: "login.sso.button", defaultMessage: "Đăng nhập {provider}", description: "Nút SSO; {provider} = tên IdP do quản trị đặt" },
  or: { id: "login.sso.or", defaultMessage: "hoặc dùng tài khoản và mật khẩu", description: "Dải phân cách giữa nút SSO và form mật khẩu" },
  ssoLoading: { id: "login.sso.loading", defaultMessage: "Đang tải cách đăng nhập…", description: "Spinner khi đang tải danh sách nút SSO" },
  showPassword: { id: "login.password.show", defaultMessage: "Đăng nhập bằng tài khoản nội bộ", description: "Liên kết phụ mở form tài khoản/mật khẩu (SSO là cách chính, #2005)" },
  passwordHint: { id: "login.password.hint", defaultMessage: "Chỉ dành cho tài khoản do quản trị AgentOS cấp.", description: "Dòng nhỏ dưới liên kết mở form mật khẩu" },
  backToSso: { id: "login.password.back", defaultMessage: "Quay lại đăng nhập bằng tài khoản công ty", description: "Liên kết đóng form mật khẩu, về SSO" },
  secure: { id: "login.form.secure", defaultMessage: "Phiên đăng nhập được bảo vệ", description: "Dòng nhỏ dưới form" },
});

/**
 * Trạng thái lỗi của `POST /bff/auth/login` → chữ cho người dùng.
 *
 * T-36 (ADR-0068) đổi phía trả lời: không còn core trả `{access_token}` mà là
 * **BFF** trả cookie + hồ sơ, với bộ trạng thái riêng
 * (`services/bff/src/authRoutes.ts`). Mỗi nhóm cần một chỉ dẫn **làm được**:
 *
 *   • 401 `invalid_credentials` → người dùng sửa được (nhập lại).
 *   • 403 `forbidden` → kiểm `Origin` của BFF chặn: trang đang mở từ gốc khác
 *     (tab cũ, proxy lạ). Thử lại y nguyên sẽ fail tiếp ⇒ bảo tải lại trang,
 *     đừng bảo "thử lại sau".
 *   • 503 `login_misconfigured` → client Keycloak cấu hình sai (không phải lỗi
 *     của người dùng) ⇒ "liên hệ quản trị", KHÔNG bao giờ "sai mật khẩu".
 *   • 403 `no_tenant` → tài khoản chưa được gán đơn vị (cùng câu với SSO).
 *   • 429 `rate_limited` → core chặn vì thử quá nhiều lần (TD-0801) ⇒ bảo đợi.
 *   • 502/503 khác → core hoặc store phiên chưa sẵn sàng; chờ rồi thử lại là đúng.
 *   • còn lại (mạng chết, 500) → câu chung.
 *
 * Không hiển thị `reason` thô: nó là chẩn đoán cho log, không phải chỉ dẫn cho
 * người dùng (và là bề mặt rò thông tin không cần thiết).
 */
export function loginErrorMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return t(MSG.network);
  const code = bffErrorCode(err.body);
  if (err.status === 503 && code === "login_misconfigured") return t(LOGIN_MISCONFIGURED_MESSAGE);
  if (err.status === 403 && code === "no_tenant") return t(NO_TENANT_MESSAGE);
  if (err.status === 401) return t(MSG.badCreds);
  if (err.status === 400) return t(MSG.missing);
  if (err.status === 429) return t(RATE_LIMITED_MESSAGE);
  if (err.status === 403) return t(MSG.forbidden);
  if (err.status === 502 || err.status === 503) return t(MSG.unavailable);
  return t(MSG.generic);
}

/** Mã `error` trong body JSON của BFF (`{error: "..."}`); `null` khi không đọc được. */
function bffErrorCode(body: string): string | null {
  try {
    const parsed: unknown = JSON.parse(body);
    if (typeof parsed === "object" && parsed !== null) {
      const code = (parsed as Record<string, unknown>).error;
      return typeof code === "string" ? code : null;
    }
  } catch {
    // Body không phải JSON (proxy trả HTML) ⇒ rơi về bảng theo status.
  }
  return null;
}

/** Client Keycloak của BFF bị từ chối (vd chưa bật Direct access grants) — lỗi cấu hình. */
export const LOGIN_MISCONFIGURED_MESSAGE: MessageDescriptor = MSG.misconfigured;

/** Core chặn tài khoản này vì thử sai quá nhiều lần trong một phút (TD-0801). */
export const RATE_LIMITED_MESSAGE: MessageDescriptor = MSG.rateLimited;

/** Chữ cho người dùng khi tài khoản SSO đăng nhập được nhưng chưa thuộc chuỗi nào. */
export const NO_TENANT_MESSAGE: MessageDescriptor = MSG.noTenant;

/**
 * SSO trả về một tài khoản KHÔNG đến từ IdP đã chọn — trình duyệt còn phiên đăng nhập
 * của tài khoản khác (BFF `ssoProbe.ts`, `sso_identity_mismatch`). BFF đã đóng phiên
 * đó, nên bấm lại là đúng chỉ dẫn (không phải "liên hệ quản trị").
 */
export const SSO_IDENTITY_MISMATCH_MESSAGE: MessageDescriptor = MSG.ssoMismatch;

/**
 * `?error=<code>` mà BFF đặt khi đưa người dùng về `/login` sau callback SSO
 * (R-4). `no_tenant` có chỉ dẫn riêng (người dùng không tự sửa được — phải nhờ
 * quản trị gán đơn vị); `sso_identity_mismatch` bảo bấm lại; mọi mã khác ⇒ một
 * câu chung, không in mã thô ra UI.
 */
export function ssoErrorMessage(code: string | null): string | null {
  if (!code) return null;
  if (code === "no_tenant") return t(NO_TENANT_MESSAGE);
  if (code === "sso_identity_mismatch") return t(SSO_IDENTITY_MISMATCH_MESSAGE);
  return t(MSG.ssoGeneric);
}

/** `?method=password` mở sẵn form mật khẩu (admin, tài khoản test, E2E) — spec login-sso-first R-3. */
export const PASSWORD_METHOD = "password";

export function LoginPage() {
  const [params, setParams] = useSearchParams();
  // Focus theo thao tác vừa bấm (mở form ⇒ ô Tài khoản; đóng ⇒ lại liên kết mở) — không cướp focus lúc tải trang.
  const [focus, setFocus] = useState<"form" | "toggle" | null>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const ssoError = ssoErrorMessage(params.get("error"));
  // Lỗi tải danh sách ⇒ không có nút SSO, form mật khẩu vẫn dùng được (OQ-2).
  const providersQ = useQuery({
    queryKey: ["auth", "providers"],
    queryFn: () => ssoApi.publicProviders(),
    retry: false,
    staleTime: 60_000,
  });
  const providers = providersQ.data ?? [];
  // SSO-first (#2005): có IdP ⇒ SSO là nút chính, form mật khẩu chỉ hiện khi URL có
  // `?method=password` (một nguồn sự thật, không state song song). Không có IdP / tải lỗi
  // ⇒ form hiện ngay như cũ (fail-open cho đăng nhập, OQ-2 của v3-sso-login).
  const hasSso = providers.length > 0;
  const showPassword = params.get("method") === PASSWORD_METHOD || (!providersQ.isPending && !hasSso);

  const setPasswordMode = (open: boolean) => {
    setFocus(open ? "form" : "toggle");
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (open) next.set("method", PASSWORD_METHOD);
      else next.delete("method");
      return next;
    }, { replace: true });
  };

  useEffect(() => {
    if (focus === "toggle" && !showPassword) toggleRef.current?.focus();
  }, [focus, showPassword]);

  const startSso = (alias: string) => {
    // Rời app sang IdP công ty qua BFF (full-page, trang ngoài) — rules §3.7 cho
    // phép `assign` cho SSO redirect kèm comment; router không đi ra ngoài được.
    window.location.assign(ssoStartUrl(alias, params.get("next")));
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-sidebar-gradient p-4 sm:p-8">
      <div className="pointer-events-none absolute -left-32 -top-32 h-96 w-96 rounded-full bg-accent/30 blur-3xl" aria-hidden="true" />
      <div className="pointer-events-none absolute -bottom-40 right-0 h-[30rem] w-[30rem] rounded-full bg-domain-operations/20 blur-3xl" aria-hidden="true" />
      <div className="relative w-full max-w-5xl rounded-[25px] bg-gradient-ai p-px shadow-[var(--glow-ai-strong)]">
      <div className="grid overflow-hidden rounded-3xl bg-card lg:grid-cols-[1fr_0.82fr]">
        {/*
          Thứ tự fold mobile (issue #1635): tác vụ chính là đăng nhập, nên form
          đứng TRƯỚC (order-1) và khối giới thiệu xếp SAU (order-2) ở màn hình
          hẹp; từ `lg` trở lên trả về thứ tự DOM (hero trái, form phải) nên
          desktop không đổi. Khối giới thiệu cũng thu gọn chiều cao ở mobile
          (`min-h-80`/`py-10`/`mt-8` chỉ áp từ `lg`) để không chiếm trọn fold.
        */}
        <section className="order-2 bg-sidebar-gradient relative overflow-hidden p-8 text-on-ai sm:p-10 lg:order-none lg:p-12">
          <div className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-accent/35 blur-3xl" aria-hidden="true" />
          <div className="pointer-events-none absolute -bottom-24 left-16 h-56 w-56 rounded-full bg-domain-operations/25 blur-3xl" aria-hidden="true" />
          <div className="relative flex h-full flex-col lg:min-h-80">
            {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- logo monogram + product brand name, same in every language */}
            <div className="flex items-center justify-center gap-3 text-center"><div className="bg-gradient-ai glow-ai grid h-11 w-11 place-items-center rounded-xl font-bold">A</div><div className="text-2xl font-bold tracking-[-0.03em] text-on-ai drop-shadow-[0_0_14px_rgba(32,199,217,0.32)]">AgentOS</div></div>
            <div className="my-auto py-4 lg:py-10">
              <h1 className="text-center text-3xl font-semibold leading-tight tracking-[-0.035em] sm:text-4xl"><span className="text-gradient-ai ao-shimmer">{t(MSG.headline)}</span></h1>
              <div className="mt-5 grid gap-3 lg:mt-8">
                <Benefit icon={Workflow} text={t(MSG.benefit1)} />
                <Benefit icon={FileCheck2} text={t(MSG.benefit2)} />
                <Benefit icon={ShieldCheck} text={t(MSG.benefit3)} />
              </div>
            </div>
          </div>
        </section>

        <section className="order-1 relative flex items-center p-7 sm:p-10 lg:order-none lg:p-12">
          <span className="absolute left-0 top-0 h-1 w-full bg-gradient-ai lg:h-full lg:w-1" aria-hidden="true" />
          <div className="w-full">
            <div className="mb-8">
              <p className="text-sm font-semibold text-accent">{t(MSG.eyebrow)}</p>
              <h2 className="mt-2 text-3xl font-semibold tracking-[-0.03em] text-ink">{t(MSG.welcome)}</h2>
              <p className="mt-2 text-base leading-6 text-muted">{t(MSG.sub)}</p>
            </div>
            {ssoError && <div className="mb-5"><ErrorNote message={ssoError} /></div>}
            {providersQ.isPending && !showPassword && <div className="mb-6 flex justify-center"><Spinner label={t(MSG.ssoLoading)} /></div>}
            {hasSso && (
              <div className="mb-6 flex flex-col gap-3">
                <ul className="flex flex-col gap-3" aria-label={t(MSG.ssoList)}>
                  {providers.map((p) => (
                    <li key={p.alias}>
                      <Button type="button" variant={showPassword ? "ghost" : "primary"} className="w-full py-3" onClick={() => startSso(p.alias)}>
                        <Building2 className="h-4 w-4" aria-hidden="true" />
                        {t(MSG.ssoButton, { provider: p.label })}
                      </Button>
                    </li>
                  ))}
                </ul>
                {showPassword && (
                  <div className="flex items-center gap-3 text-xs text-muted" aria-hidden="true">
                    <span className="h-px flex-1 bg-line" />{t(MSG.or)}<span className="h-px flex-1 bg-line" />
                  </div>
                )}
              </div>
            )}
            {!showPassword && (
              <div className="flex flex-col items-center gap-1 text-center">
                <button
                  ref={toggleRef} type="button" aria-expanded={false} aria-controls={PASSWORD_FORM_ID}
                  onClick={() => setPasswordMode(true)} className={LINK_CLASS}
                >
                  {t(MSG.showPassword)}
                </button>
                <p className="text-xs text-muted">{t(MSG.passwordHint)}</p>
              </div>
            )}
            {showPassword && <LoginPasswordForm focusOnMount={focus === "form"} toMessage={loginErrorMessage} />}
            {showPassword && hasSso && (
              <div className="mt-4 text-center">
                <button type="button" onClick={() => setPasswordMode(false)} className={LINK_CLASS}>
                  {t(MSG.backToSso)}
                </button>
              </div>
            )}
            <div className="mt-6 flex items-center gap-2 text-xs text-muted"><ShieldCheck className="h-4 w-4 text-status-ok" aria-hidden="true" />{t(MSG.secure)}</div>
          </div>
        </section>
      </div>
      </div>
    </div>
  );
}

/** Nút dạng liên kết (mẫu `pages/Audit.tsx`) — phương thức phụ, không cạnh tranh với nút chính. */
const LINK_CLASS = "rounded text-sm font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

function Benefit({ icon: Icon, text }: { icon: typeof Workflow; text: string }) {
  return <div className="flex items-center gap-3 rounded-xl border border-on-ai/12 bg-on-ai/8 px-3.5 py-3 text-sm text-on-ai/85 backdrop-blur transition duration-200 hover:translate-x-1 hover:border-domain-operations/45 hover:bg-on-ai/12 hover:shadow-[0_0_24px_rgba(32,199,217,0.12)]"><span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-on-ai/12 text-domain-operations"><Icon className="h-4 w-4" aria-hidden="true" /></span>{text}</div>;
}
