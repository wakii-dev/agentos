/**
 * Runtime endpoint config (spec R-7) — resolve apiBase/wsBase tại RUNTIME để 1 image
 * chạy nhiều env không rebuild. Cùng hợp đồng window.__APP_CONFIG__ với container
 * entrypoint (infra/docker/ui-entrypoint.sh reuse chung với v1).
 *
 * Thứ tự (first non-empty thắng):
 *   1. window.__APP_CONFIG__  — inject từ env container (k8s ConfigMap) lúc start.
 *   2. import.meta.env.VITE_* — build-time (dev, static build).
 *   3. same-origin "/api"     — single-host deploy + dev (qua vite proxy / nginx v2).
 */
export interface AppConfig {
  apiBase?: string;
  wsBase?: string;
  /** Gốc Jira để mở ticket, vd "https://reqs.frt.vn" (spec ams-approval-card-ticket-info R-11). */
  jiraBrowseBase?: string;
  /**
   * Gốc API của trang chat nhúng trong app di động (relay của app, vd
   * "https://relay.example/kb-chat-api"). Path `/kb/...` được nối sau. Chỉ do cấu hình triển khai
   * đặt — KHÔNG đọc từ URL/query vì token sẽ được gửi tới đúng địa chỉ này.
   */
  embedApiBase?: string;
  /**
   * Giá trị CSP `frame-ancestors` đã kiểm của môi trường (vd `'none'`, `https: http://localhost:*`), do
   * `ui-entrypoint.sh` ghi cùng lúc với header khung (spec AD-30). Nguồn DUY NHẤT để kênh iframe nhận
   * trang cha `http://localhost` / `http://127.0.0.1`.
   */
  embedFrameAncestors?: string;
}

function appConfig(): AppConfig {
  if (typeof window === "undefined") return {};
  return (window as unknown as { __APP_CONFIG__?: AppConfig }).__APP_CONFIG__ || {};
}

function firstNonEmpty(...vals: Array<string | undefined>): string {
  for (const v of vals) {
    if (v && v.trim()) return v.trim();
  }
  return "";
}

/** HTTP API base, vd "/api" hoặc "https://api.x.frt.vn/api". */
export function getApiBase(): string {
  return firstNonEmpty(appConfig().apiBase, import.meta.env.VITE_API_BASE, "/api");
}

/** WebSocket base — mặc định theo apiBase khi không cấu hình riêng. */
export function getWsBase(): string {
  return firstNonEmpty(appConfig().wsBase, import.meta.env.VITE_WS_BASE, getApiBase());
}

/**
 * Gốc API của trang chat nhúng (relay của app di động), đúng như cấu hình: runtime rồi build-time,
 * trống nếu không đặt. Trống KHÔNG có nghĩa là "báo lỗi": `embed/embedApiBase.ts::resolveEmbedApiBase`
 * quyết định mặc định (API cùng origin của portal); giá trị đã đặt mà sai thì báo lỗi cấu hình.
 */
export function getEmbedApiBase(): string {
  return firstNonEmpty(appConfig().embedApiBase, import.meta.env.VITE_EMBED_API_BASE, "");
}

/**
 * Danh sách `frame-ancestors` của môi trường (spec AD-30), trống nếu không đặt. Chỉ đọc runtime: giá trị phải
 * khớp đúng header khung mà nginx trả, nên không có mặc định build-time. Trống ⇒ không nhận trang cha localhost.
 */
export function getEmbedFrameAncestors(): string {
  return firstNonEmpty(appConfig().embedFrameAncestors, "");
}

/** Gốc Jira theo môi trường; trống ⇒ portal không dựng link Jira (R-11). */
export function getJiraBrowseBase(): string {
  return firstNonEmpty(appConfig().jiraBrowseBase, import.meta.env.VITE_JIRA_BROWSE_BASE, "");
}

const JIRA_ISSUE_KEY = /^[A-Z][A-Z0-9_]*-\d+$/;

/**
 * URL mở ticket trên Jira, hoặc `null` khi không dựng an toàn được: gốc trống / không phải
 * `https://` (chặn `http:`, `javascript:`…) / mã sai dạng. Fail-safe: không link còn hơn link sai.
 */
export function jiraIssueUrl(key: string | null | undefined, base: string = getJiraBrowseBase()): string | null {
  if (!key || !JIRA_ISSUE_KEY.test(key)) return null;
  let parsed: URL;
  try {
    parsed = new URL(base);
  } catch {
    return null;
  }
  if (parsed.protocol !== "https:" || !parsed.host) return null;
  return `${parsed.origin}${parsed.pathname.replace(/\/+$/, "")}/browse/${key}`;
}

/**
 * Dựng URL ws(s):// tuyệt đối cho một route WS backend. `routePath` là path SAU
 * prefix api-base (vd "/v2/setup/skills/x/recordings/y/stream"). Host/scheme lấy từ
 * wsBase — KHÔNG từ location.host — để split-domain deploy nối đúng service.
 */
export function buildWsUrl(routePath: string): string {
  const origin = typeof window !== "undefined" ? window.location.origin : "http://localhost";
  const baseUrl = new URL(getWsBase(), origin);
  const wsProto = baseUrl.protocol === "https:" || baseUrl.protocol === "wss:" ? "wss:" : "ws:";
  const prefix = baseUrl.pathname.replace(/\/+$/, "");
  const path = routePath.startsWith("/") ? routePath : `/${routePath}`;
  return `${wsProto}//${baseUrl.host}${prefix}${path}`;
}
