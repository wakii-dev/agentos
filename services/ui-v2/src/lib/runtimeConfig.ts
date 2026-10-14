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
 * Dựng URL ws(s):// tuyệt đối cho một route WS backend. `routePath` là path SAU
 * prefix api-base (vd "/v2/setup/agents/x/recordings/y/stream"). Host/scheme lấy từ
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
