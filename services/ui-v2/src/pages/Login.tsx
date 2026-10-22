import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/http";
import { ssoApi, ssoStartUrl } from "@/lib/ssoApi";
import { Building2, FileCheck2, ShieldCheck, Workflow } from "lucide-react";
import { Button, Field, TextInput, ErrorNote } from "@/components/ui";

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
  if (!(err instanceof ApiError)) return "Không kết nối được hệ thống đăng nhập. Kiểm tra mạng rồi thử lại.";
  const code = bffErrorCode(err.body);
  if (err.status === 503 && code === "login_misconfigured") return LOGIN_MISCONFIGURED_MESSAGE;
  if (err.status === 403 && code === "no_tenant") return NO_TENANT_MESSAGE;
  if (err.status === 401) return "Sai tài khoản hoặc mật khẩu.";
  if (err.status === 400) return "Nhập đủ tài khoản và mật khẩu.";
  if (err.status === 429) return RATE_LIMITED_MESSAGE;
  if (err.status === 403) return "Yêu cầu đăng nhập bị từ chối. Tải lại trang rồi thử lại.";
  if (err.status === 502 || err.status === 503) return "Hệ thống đăng nhập tạm thời không sẵn sàng. Thử lại sau ít phút.";
  return "Đăng nhập thất bại. Thử lại sau.";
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
export const LOGIN_MISCONFIGURED_MESSAGE = "Cấu hình đăng nhập chưa đúng — liên hệ quản trị hệ thống.";

/** Core chặn tài khoản này vì thử sai quá nhiều lần trong một phút (TD-0801). */
export const RATE_LIMITED_MESSAGE = "Đăng nhập sai quá nhiều lần. Đợi khoảng một phút rồi thử lại.";

/** Chữ cho người dùng khi tài khoản SSO đăng nhập được nhưng chưa thuộc chuỗi nào. */
export const NO_TENANT_MESSAGE = "Tài khoản chưa được gán đơn vị — liên hệ quản trị hệ thống.";

/**
 * SSO trả về một tài khoản KHÔNG đến từ IdP đã chọn — trình duyệt còn phiên đăng nhập
 * của tài khoản khác (BFF `ssoProbe.ts`, `sso_identity_mismatch`). BFF đã đóng phiên
 * đó, nên bấm lại là đúng chỉ dẫn (không phải "liên hệ quản trị").
 */
export const SSO_IDENTITY_MISMATCH_MESSAGE =
  "Trình duyệt đang giữ phiên đăng nhập của một tài khoản khác. Phiên đó đã được đóng — bấm lại nút đăng nhập bằng tài khoản công ty.";

/**
 * `?error=<code>` mà BFF đặt khi đưa người dùng về `/login` sau callback SSO
 * (R-4). `no_tenant` có chỉ dẫn riêng (người dùng không tự sửa được — phải nhờ
 * quản trị gán đơn vị); `sso_identity_mismatch` bảo bấm lại; mọi mã khác ⇒ một
 * câu chung, không in mã thô ra UI.
 */
export function ssoErrorMessage(code: string | null): string | null {
  if (!code) return null;
  if (code === "no_tenant") return NO_TENANT_MESSAGE;
  if (code === "sso_identity_mismatch") return SSO_IDENTITY_MISMATCH_MESSAGE;
  return "Đăng nhập bằng tài khoản công ty không thành công. Thử lại, hoặc dùng tài khoản và mật khẩu.";
}

export function LoginPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ssoError = ssoErrorMessage(params.get("error"));
  // Lỗi tải danh sách ⇒ không có nút SSO, form mật khẩu vẫn dùng được (OQ-2).
  const providersQ = useQuery({
    queryKey: ["auth", "providers"],
    queryFn: () => ssoApi.publicProviders(),
    retry: false,
    staleTime: 60_000,
  });
  const providers = providersQ.data ?? [];

  const startSso = (alias: string) => {
    // Rời app sang IdP công ty qua BFF (full-page, trang ngoài) — rules §3.7 cho
    // phép `assign` cho SSO redirect kèm comment; router không đi ra ngoài được.
    window.location.assign(ssoStartUrl(alias, params.get("next")));
  };

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.login(username, password);
      const next = params.get("next") || "/workflows";
      navigate(next, { replace: true });
    } catch (err) {
      setError(loginErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-sidebar-gradient p-4 sm:p-8">
      <div className="pointer-events-none absolute -left-32 -top-32 h-96 w-96 rounded-full bg-accent/30 blur-3xl" aria-hidden="true" />
      <div className="pointer-events-none absolute -bottom-40 right-0 h-[30rem] w-[30rem] rounded-full bg-domain-operations/20 blur-3xl" aria-hidden="true" />
      <div className="relative w-full max-w-5xl rounded-[25px] bg-gradient-ai p-px shadow-[var(--glow-ai-strong)]">
      <div className="grid overflow-hidden rounded-3xl bg-card lg:grid-cols-[1fr_0.82fr]">
        <section className="bg-sidebar-gradient relative overflow-hidden p-8 text-on-ai sm:p-10 lg:p-12">
          <div className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-accent/35 blur-3xl" aria-hidden="true" />
          <div className="pointer-events-none absolute -bottom-24 left-16 h-56 w-56 rounded-full bg-domain-operations/25 blur-3xl" aria-hidden="true" />
          <div className="relative flex h-full min-h-80 flex-col">
            <div className="flex items-center justify-center gap-3 text-center"><div className="bg-gradient-ai glow-ai grid h-11 w-11 place-items-center rounded-xl font-bold">A</div><div className="text-2xl font-bold tracking-[-0.03em] text-on-ai drop-shadow-[0_0_14px_rgba(32,199,217,0.32)]">AgentOS</div></div>
            <div className="my-auto py-10">
              <h1 className="text-center text-3xl font-semibold leading-tight tracking-[-0.035em] sm:text-4xl"><span className="text-gradient-ai ao-shimmer">Nhân viên số tự động hóa</span></h1>
              <div className="mt-8 grid gap-3">
                <Benefit icon={Workflow} text="Quy trình nhất quán qua mỗi ca làm" />
                <Benefit icon={FileCheck2} text="Kết quả có thể kiểm tra và đối chiếu" />
                <Benefit icon={ShieldCheck} text="Dữ liệu và phiên đăng nhập được bảo vệ" />
              </div>
            </div>
          </div>
        </section>

        <section className="relative flex items-center p-7 sm:p-10 lg:p-12">
          <span className="absolute left-0 top-0 h-1 w-full bg-gradient-ai lg:h-full lg:w-1" aria-hidden="true" />
          <div className="w-full">
            <div className="mb-8">
              <p className="text-sm font-semibold text-accent">Đăng nhập</p>
              <h2 className="mt-2 text-3xl font-semibold tracking-[-0.03em] text-ink">Chào mừng trở lại</h2>
              <p className="mt-2 text-base leading-6 text-muted">Tiếp tục các quy trình và công việc đang chờ bạn.</p>
            </div>
            {ssoError && <div className="mb-5"><ErrorNote message={ssoError} /></div>}
            {providers.length > 0 && (
              <div className="mb-6 flex flex-col gap-3">
                <ul className="flex flex-col gap-3" aria-label="Đăng nhập bằng tài khoản công ty">
                  {providers.map((p) => (
                    <li key={p.alias}>
                      <Button type="button" variant="ghost" className="w-full py-3" onClick={() => startSso(p.alias)}>
                        <Building2 className="h-4 w-4" aria-hidden="true" />
                        Đăng nhập {p.label}
                      </Button>
                    </li>
                  ))}
                </ul>
                <div className="flex items-center gap-3 text-xs text-muted" aria-hidden="true">
                  <span className="h-px flex-1 bg-line" />hoặc dùng tài khoản và mật khẩu<span className="h-px flex-1 bg-line" />
                </div>
              </div>
            )}
            <form onSubmit={onSubmit} className="flex flex-col gap-5">
          <Field label="Tài khoản" id="username">
            <TextInput
              id="username" value={username} autoComplete="username" required
              onChange={(e) => setUsername(e.target.value)}
            />
          </Field>
          <Field label="Mật khẩu" id="password">
            <TextInput
              id="password" type="password" value={password} autoComplete="current-password" required
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          {error && <ErrorNote message={error} />}
          <Button type="submit" disabled={busy} className="mt-1 w-full py-3">
            {busy ? "Đang đăng nhập…" : "Đăng nhập"}
          </Button>
            </form>
            <div className="mt-6 flex items-center gap-2 text-xs text-muted"><ShieldCheck className="h-4 w-4 text-status-ok" aria-hidden="true" />Phiên đăng nhập được bảo vệ</div>
          </div>
        </section>
      </div>
      </div>
    </div>
  );
}

function Benefit({ icon: Icon, text }: { icon: typeof Workflow; text: string }) {
  return <div className="flex items-center gap-3 rounded-xl border border-on-ai/12 bg-on-ai/8 px-3.5 py-3 text-sm text-on-ai/85 backdrop-blur transition duration-200 hover:translate-x-1 hover:border-domain-operations/45 hover:bg-on-ai/12 hover:shadow-[0_0_24px_rgba(32,199,217,0.12)]"><span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-on-ai/12 text-domain-operations"><Icon className="h-4 w-4" aria-hidden="true" /></span>{text}</div>;
}
