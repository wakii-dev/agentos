/**
 * Per-service endpoint configuration, resolved at RUNTIME so ONE built image can be
 * deployed to many environments (different API / WS hosts, multi-pod k8s) WITHOUT a
 * rebuild. The FE must never assume same-origin (`location.host`) — in a multi-pod
 * deploy the UI, the API and the realtime/WS gateway can live on different services.
 *
 * Resolution order per endpoint (first non-empty wins):
 *   1. window.__APP_CONFIG__  — injected by the UI container entrypoint from
 *      AGENTOPS_API_BASE / AGENTOPS_WS_BASE env (k8s ConfigMap, set per-deploy).
 *   2. import.meta.env.VITE_*  — build-time (local `npm run dev`, static builds).
 *   3. same-origin default ("/api") — single-host deploys + dev.
 *
 * Each base may be:
 *   - relative  "/api"                      → resolved against the current page origin
 *   - absolute  "https://api.x.frt.vn/api"  → that exact origin + prefix is used
 */
export interface AppConfig {
  apiBase?: string;
  wsBase?: string;
}

function appConfig(): AppConfig {
  if (typeof window === 'undefined') return {};
  return (window as unknown as { __APP_CONFIG__?: AppConfig }).__APP_CONFIG__ || {};
}

function firstNonEmpty(...vals: Array<string | undefined>): string {
  for (const v of vals) {
    if (v && v.trim()) return v.trim();
  }
  return '';
}

/** HTTP API base, e.g. "/api" or "https://api.x.frt.vn/api". */
export function getApiBase(): string {
  return firstNonEmpty(
    appConfig().apiBase,
    import.meta.env.VITE_API_BASE as string | undefined,
    '/api',
  );
}

/** WebSocket base. Defaults to the API base (same gateway) when not configured separately. */
export function getWsBase(): string {
  return firstNonEmpty(
    appConfig().wsBase,
    import.meta.env.VITE_WS_BASE as string | undefined,
    getApiBase(),
  );
}

/**
 * Build an absolute ws(s):// URL for a backend WS route. `routePath` is the path
 * AFTER the api-base prefix (e.g. "/sessions/abc/browser" or "/v1/agents/x/recordings/y/stream").
 *
 * Host, prefix and scheme are derived from the configured WS base — NEVER from
 * location.host — so a split-domain / multi-pod deploy connects the WebSocket to
 * the correct service. A relative base resolves against the page origin (dev /
 * single-host); an absolute base pins the exact gateway.
 */
export function buildWsUrl(routePath: string): string {
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost';
  const baseUrl = new URL(getWsBase(), origin);
  const wsProto = (baseUrl.protocol === 'https:' || baseUrl.protocol === 'wss:') ? 'wss:' : 'ws:';
  const prefix = baseUrl.pathname.replace(/\/+$/, ''); // "/api", or "" for a bare-host base
  const path = routePath.startsWith('/') ? routePath : `/${routePath}`;
  return `${wsProto}//${baseUrl.host}${prefix}${path}`;
}
