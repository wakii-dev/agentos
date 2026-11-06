/**
 * Typed client cho đăng nhập SSO công ty (spec v3-sso-login R-2 · R-4 · R-8).
 *
 * Hai bề mặt, một module:
 *   • **Công khai** (`/login`, chưa có phiên): `GET /bff/auth/providers` — route
 *     của chính BFF, chỉ trả IdP đang bật `{alias, label}`; nút bấm đi tới
 *     `GET /bff/auth/oidc/start?idp=<alias>&next=<path>` (BFF dựng PKCE + đẩy
 *     `kc_idp_hint`).
 *   • **Quản trị** (`admin_flags.manage`): `/admin/sso-providers…` qua proxy
 *     `/bff/api/*` → core (`routes_admin_sso.py`). Không có xoá: tắt = soft-delete.
 *
 * Tách khỏi `adminApi.ts` để giữ file đó dưới ngân sách 500 LOC (rules §6.2);
 * lỗi vẫn dùng chung `adminErrorMessage` (DRY).
 */
import { ApiError, BFF_ROOT, call } from "@/lib/http";

/** Một nút trên `/login` (`AuthProviders.providers[]` ở core, BFF chuyển nguyên). */
export interface AuthProvider {
  alias: string;
  label: string;
}

/** Một dòng cấu hình IdP (schema `SsoProvider` — `contracts/openapi/agentos-core.yaml`). */
export interface SsoProvider {
  alias: string;
  label: string;
  enabled: boolean;
  order: number;
  /** Mã đơn vị gửi sang IdP làm cookie `tenantId` (R-9); null = không gửi cookie. */
  tenant_hint: string | null;
  /** null khi còn là seed env chưa lưu lần nào. */
  updated_by: string | null;
  updated_at: string | null;
}

export interface SsoProviderList {
  providers: SsoProvider[];
  /** `db` = đã lưu trên Portal · `env` = đang dùng seed `AGENTOS_KEYCLOAK_IDP_ALIASES`. */
  source: "db" | "env";
}

export interface CreateSsoProviderBody {
  alias: string;
  label: string;
  enabled?: boolean;
  order?: number;
  tenant_hint?: string | null;
}

/** Trường bỏ qua = giữ nguyên; riêng `tenant_hint: null` = xoá mã (R-9). */
export type UpdateSsoProviderBody = Partial<Pick<SsoProvider, "label" | "enabled" | "order" | "tenant_hint">>;

/** Ràng buộc trùng `config_infra.IDP_ALIAS_PATTERN` — chặn sớm ở form, server vẫn kiểm. */
export const IDP_ALIAS_PATTERN = "^[a-z0-9][a-z0-9._\\-]{0,63}$";
export const LABEL_MAX = 80;
export const ORDER_MAX = 1000;
/** Trùng `sso_provider_store.TENANT_HINT_PATTERN` (dạng thuộc tính `pattern` HTML). */
export const TENANT_HINT_PATTERN = "^[A-Za-z0-9\\-]{1,64}$";
export const TENANT_HINT_MAX = 64;

/**
 * URL bắt đầu SSO của BFF. `next` chỉ nhận path nội bộ (`/…`, không `//`) — BFF
 * cũng kiểm (`safeNextPath`), đây là phòng thủ thêm để không dựng URL lạ.
 */
export function ssoStartUrl(alias: string, next: string | null): string {
  const sp = new URLSearchParams({ idp: alias });
  if (next && next.startsWith("/") && !next.startsWith("//")) sp.set("next", next);
  return `${BFF_ROOT}/auth/oidc/start?${sp.toString()}`;
}

/**
 * Trường của body mà server gắn lỗi vào, hoặc null. Hiểu cả hai dạng 422:
 * problem canonical (`location.field`, vd alias không có trên realm) và lỗi
 * validate FastAPI (`detail[].loc = ["body", <field>]`, vd `tenant_hint` sai mẫu).
 */
export function apiErrorField(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  try {
    const body = JSON.parse(error.body) as {
      location?: { field?: unknown };
      detail?: unknown;
    };
    if (typeof body?.location?.field === "string") return body.location.field;
    if (Array.isArray(body?.detail)) {
      for (const issue of body.detail as { loc?: unknown }[]) {
        const loc = issue?.loc;
        if (Array.isArray(loc) && loc[0] === "body" && typeof loc[1] === "string") return loc[1];
      }
    }
  } catch {
    return null;
  }
  return null;
}

/** `true` khi lỗi 422 do server gắn vào trường `alias` (không có trên realm / trùng). */
export function isAliasFieldError(error: unknown): boolean {
  return apiErrorField(error) === "alias";
}

export const ssoApi = {
  /**
   * IdP đang bật cho nút đăng nhập. Gọi khi CHƯA có phiên ⇒ `noAuthRedirect`
   * (401 ở đây không có nghĩa "phiên hết hạn"); caller coi lỗi là "không có nút",
   * form mật khẩu vẫn dùng được (OQ-2).
   */
  async publicProviders(): Promise<AuthProvider[]> {
    const r = await call<{ providers?: AuthProvider[] }>("/auth/providers", {
      scope: "session",
      noAuthRedirect: true,
    });
    return Array.isArray(r?.providers) ? r.providers : [];
  },
  listProviders(): Promise<SsoProviderList> {
    return call(`/admin/sso-providers`);
  },
  createProvider(body: CreateSsoProviderBody): Promise<SsoProvider> {
    return call(`/admin/sso-providers`, { method: "POST", body });
  },
  updateProvider(alias: string, body: UpdateSsoProviderBody): Promise<SsoProvider> {
    return call(`/admin/sso-providers/${encodeURIComponent(alias)}`, { method: "PATCH", body });
  },
};
