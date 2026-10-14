// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).
import { ApiError } from '@/lib/api-errors';
import { queryClient } from '@/lib/queryClient';
import { authToken } from '@/lib/authToken';
import { getApiBase } from '@/lib/runtimeConfig';
import type { User } from '@/types/api';

/**
 * Server-side pagination params for the Phase-1 list endpoints. Both optional so
 * callers that don't paginate (or want the default page) can omit them; the BE
 * defaults are page=1, page_size=20 (clamped 1..200).
 */
export interface PageParams {
  page?: number;
  page_size?: number;
}

/** Build a `?a=b&c=d` string from defined params (skips undefined/null). */
export function qs(params: object): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : '';
}

// Runtime-resolved API base (window.__APP_CONFIG__ → VITE_API_BASE → "/api"), so one
// built image serves any environment without a rebuild. See lib/runtimeConfig.ts.
export const BASE = getApiBase();

export function token(): string | null { return authToken(); }
export function setToken(t: string): void { localStorage.setItem("agentops.token", t); }
function clearToken(): void { localStorage.removeItem("agentops.token"); }
export function setUser(u: User): void { localStorage.setItem("agentops.user", JSON.stringify(u)); }
export function getUser(): User | null {
  const raw = localStorage.getItem("agentops.user");
  return raw ? JSON.parse(raw) : null;
}

/**
 * Identity boundary for the singleton client. User-scoped queries (including both
 * `['sessions']` and targeted `['session', key]` entries) and mutation state must
 * never survive logout, expiry, or account switching on a shared browser.
 */
export function clearAuthenticatedClientState(): void {
  clearToken();
  localStorage.removeItem("agentops.user");
  // Clear after credentials: active observers are notified by TanStack during cache
  // teardown and must not be able to issue a final request under the stale principal.
  queryClient.clear();
}

// Module-private helper: when a request comes back 401 (token expired or
// invalid), clear local credentials + all user-scoped client state and bounce
// the user to /login carrying a `next` query param so we can return them to the
// page they were on after re-auth.
function redirectToLogin(reason: string): void {
  clearAuthenticatedClientState();
  if (typeof window === "undefined") return; // SSR / test guard
  const here = window.location.pathname;
  if (here === "/login") return; // idempotent — already on login page
  const next = window.location.pathname + window.location.search;
  const url = `/login?next=${encodeURIComponent(next)}&reason=${encodeURIComponent(reason)}`;
  window.location.assign(url);
}

export interface CallOptions extends Omit<RequestInit, 'body'> {
  body?: unknown;
  /** When true, a 401 (or 403 NO_TENANT) is thrown as an ApiError WITHOUT
   * bouncing the whole SPA to /login — lets a caller surface an inline error
   * (e.g. the artifact-download click) instead of triggering a redirect. */
  noAuthRedirect?: boolean;
}

export async function call<T = unknown>(path: string, opts: CallOptions = {}): Promise<T> {
  // Pull noAuthRedirect OUT before fetch so it is never forwarded into RequestInit.
  const { noAuthRedirect, ...rest } = opts;
  const headers: Record<string, string> = { ...(rest.headers as Record<string, string> || {}) };
  const t = token();
  if (t) headers.Authorization = `Bearer ${t}`;
  headers["Accept-Language"] = localStorage.getItem("aops.locale") || "vi";
  let body: BodyInit | undefined;
  if (rest.body && !(rest.body instanceof FormData) && typeof rest.body !== "string") {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(rest.body);
  } else {
    body = rest.body as BodyInit | undefined;
  }
  const res = await fetch(`${BASE}${path}`, { ...rest, headers, body });
  if (res.status === 401) {
    // A 401 invalidates the current identity even when the caller owns the inline
    // presentation and intentionally suppresses navigation. Purge user-scoped query
    // and mutation state before either error path can render another identity's data.
    if (noAuthRedirect) {
      const raw = await res.text().catch(() => "");
      clearAuthenticatedClientState();
      throw new ApiError(401, res.statusText, raw);
    }
    redirectToLogin("expired");
    throw new Error(`401 Unauthorized`);
  }
  if (!res.ok) {
    const text = await res.text();
    // A token minted before the tenant (chain) claim existed → 403 NO_TENANT.
    // Re-auth to mint a fresh token carrying the chain claim. A normal role-403
    // must NOT bounce to login (genuine permission denial), so gate on the code.
    if (res.status === 403 && text.includes("NO_TENANT")) {
      // NO_TENANT invalidates the current identity even when a caller suppresses
      // navigation to present the error inline. Never leave that principal's cache
      // available to the next login on this browser.
      if (noAuthRedirect) clearAuthenticatedClientState();
      else redirectToLogin("tenant");
      throw new ApiError(403, res.statusText, text);
    }
    throw new ApiError(res.status, res.statusText, text);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}
