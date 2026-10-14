/**
 * Auth-token accessor — single source of truth (TD-0071a).
 *
 * The bearer is persisted under `agentops.token` (written by the typed api client's
 * `setToken`/`clearToken`). Before this module the raw `localStorage.getItem('agentops.token')`
 * read was copy-pasted across the api client, the SSE connector, the tenant context and
 * several session surfaces — so a future key rename had to be chased through every file.
 * This is the ONE reader; call-sites keep their own string fallback (`?? ''` / `|| ''`)
 * so behavior is byte-for-byte identical to the inline reads it replaces.
 *
 * Zero imports on purpose: a leaf module both the `.ts` api client and the `.tsx` tenant
 * context can import without a cycle.
 */

/** localStorage key the bearer is stored under. */
export const AUTH_TOKEN_KEY = 'agentops.token';

/** The current bearer token, or `null` when unauthenticated (never throws). */
export function authToken(): string | null {
  return localStorage.getItem(AUTH_TOKEN_KEY);
}
