// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).
import { call, clearAuthenticatedClientState, getUser, setToken, setUser, token } from './_client';
import type { LoginResponse } from '@/types/api';
import { ApiError } from '@/lib/api-errors';

// Canonical source for these two keys is `@/lib/tenant` (exported STORAGE_KEY /
// PIN_KEY). They are replicated here as string literals — NOT imported — to avoid
// a runtime import cycle (tenant.tsx imports `api` from this module) and to keep
// this plain `.ts` HTTP client free of a React `.tsx` dependency. Keep in sync.
const TENANT_STORAGE_KEY = "aops.tenant";
const TENANT_PIN_KEY = "aops.tenant.pinned";

/** Decode a JWT's `chain` (tenant) claim without verifying — FE-side guard only. */
function jwtChain(jwt: string): string | null {
  try {
    const payload = jwt.split(".")[1];
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(payload.length / 4) * 4, "="));
    return (JSON.parse(json).chain as string) || null;
  } catch {
    return null;
  }
}

export const authApi = {
  async login(username: string, password: string): Promise<LoginResponse> {
    const r = await call<LoginResponse>("/auth/login", { method: "POST", body: { username, password } });
    // A successful credential exchange is an identity transition even when the new
    // token is unusable (for example, no tenant claim). Purge the previous principal
    // before validating or accepting the fresh identity so a rejected account switch
    // cannot leave the old user's cache and credentials active.
    clearAuthenticatedClientState();
    // Loop-guard: tenant is sourced from the token's `chain` claim. If the fresh
    // token has none, the account isn't assigned to a tenant — fail clearly here
    // instead of letting tenant pages 403 NO_TENANT → redirect → re-login → loop.
    if (!jwtChain(r.access_token)) {
      throw new ApiError(403, "Forbidden", JSON.stringify({ detail: { error: "NO_TENANT_ASSIGNED" } }));
    }
    setToken(r.access_token);
    setUser(r.user);
    return r;
  },
  logout(): void {
    clearAuthenticatedClientState();
    // Clear the tenant branding pin + selection so the NEXT user on this device
    // does not inherit a previous user's pinned tenant view (the BE still binds
    // request→tenant from the verified JWT chain, so this is a view/branding reset).
    try {
      localStorage.removeItem(TENANT_PIN_KEY);
      localStorage.removeItem(TENANT_STORAGE_KEY);
    } catch { /* ignore — storage may be unavailable */ }
  },
  isAuthed(): boolean { return !!token(); },
  user: getUser,
};
