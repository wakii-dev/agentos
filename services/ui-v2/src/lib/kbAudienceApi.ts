/**
 * Typed API cho danh bạ nhóm / vai trò của Quyền xem (spec kb-audience-directory-picker,
 * #2737). Nguồn là nguồn định danh (Keycloak); Portal không giữ danh sách riêng.
 *
 * Route KB không prefix `/api` ở backend (rules.md §5.6); mọi request qua `lib/http.ts`.
 */
import { call } from "@/lib/http";

export interface KbAudienceOption {
  /** Giá trị lưu vào quyền xem (nhóm: full path như `/kb/hr/lead`). */
  value: string;
  label: string;
}

export interface KbAudienceOptions {
  groups: KbAudienceOption[];
  roles: KbAudienceOption[];
}

export const kbAudienceApi = {
  /** `GET /kb/audience-options` (kb.admin) — 503 `KEYCLOAK_UNAVAILABLE` khi danh bạ không phản hồi. */
  audienceOptions(): Promise<KbAudienceOptions> {
    return call("/kb/audience-options");
  },
};

/** Khoá TanStack Query của danh bạ. */
export const AUDIENCE_OPTIONS_KEY = ["kb", "audience-options"] as const;
export const AUDIENCE_OPTIONS_STALE_MS = 5 * 60 * 1000;

/**
 * 422 `{"error":"VALIDATION_ERROR","fields":{"audience":"…"}}` ⇒ câu lỗi của Quyền xem.
 * Phong bì có thể nằm trực tiếp trong thân hoặc bọc trong `detail` (FastAPI) — đọc cả hai.
 */
export function audienceFieldError(err: unknown): string | null {
  const raw = (err as { body?: unknown } | null)?.body;
  if (typeof raw !== "string" || !raw.trim()) return null;
  try {
    const parsed = JSON.parse(raw) as {
      fields?: Record<string, unknown>; detail?: { fields?: Record<string, unknown> } | string;
    };
    const inner = typeof parsed.detail === "object" ? parsed.detail?.fields : undefined;
    const msg = parsed.fields?.audience ?? inner?.audience;
    return typeof msg === "string" && msg.trim() ? msg : null;
  } catch {
    return null;
  }
}
