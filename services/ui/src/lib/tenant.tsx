import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { authToken } from './authToken'; // TD-0071a: shared bearer accessor
import type { TenantMeta } from '@/types/api';

/**
 * Tenant identity is a free-form slug (DB source of truth — spec
 * tenant-management-db-sot R-4). The previous hardcoded
 * `'frt' | 'fptshop' | 'longchau'` union + static `TENANT_META` map are gone:
 * the switcher list and brand metadata now come from `GET /tenants`.
 *
 * SECURITY (spec §4.1): the registry is NOT the security boundary. The active
 * tenant is resolved from the verified JWT `chain` claim (validated against the
 * fetched active-slug list — no hardcoded array). The FE selection only scopes
 * the VIEW; the BE binds request→tenant from the same `chain` claim via
 * `tenant_of`, so a FE switch can never cross BE isolation.
 */
export type Tenant = string;

/** localStorage key holding the active tenant slug (a UI/branding hint, NOT a
 *  security boundary — see the module doc). Exported so `api.logout()` clears it. */
export const STORAGE_KEY = 'aops.tenant';
/** localStorage flag: set to "1" only after an EXPLICIT user switch via `set()`.
 *  When present, the stored slug (if still active) outranks the JWT chain claim so a
 *  deliberate switch survives a browser refresh. Cleared on logout. */
export const PIN_KEY = 'aops.tenant.pinned';

interface TenantCtx {
  /** Active tenant slug used for view scoping. */
  tenant: Tenant;
  /** Switch the active tenant (view only — BE isolation is unaffected). */
  set: (t: Tenant) => void;
  /** Active tenants fetched from the DB registry (for the switcher). */
  tenants: TenantMeta[];
  /** Look up metadata for a slug; falls back to a minimal stub while loading. */
  metaFor: (slug: string) => TenantMeta;
  /** True until the first `GET /tenants` response resolves. */
  isLoading: boolean;
}

/** Minimal placeholder so the shell never crashes / flashes before the list
 *  loads or for an unknown slug. */
function fallbackMeta(slug: string): TenantMeta {
  return {
    slug,
    display_name: 'AgentOps',
    sub_label: slug ? `FRT · ${slug}` : 'FRT',
    logo: (slug.slice(0, 2) || '·').toUpperCase(),
    brand_color: '',
    status: 'active',
  };
}

const TenantContext = createContext<TenantCtx>({
  tenant: '',
  set: () => {},
  tenants: [],
  metaFor: fallbackMeta,
  isLoading: true,
});

export function useTenant() {
  return useContext(TenantContext);
}

/** Decode the JWT `chain` (tenant) claim without verifying — FE-side hint only,
 *  always re-validated against the fetched active-slug list. */
function jwtChainClaim(): string | null {
  try {
    const token = authToken();
    if (!token) return null;
    const part = token.split('.')[1];
    const json = atob(part.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(part.length / 4) * 4, '='));
    const payload = JSON.parse(json) as { chain?: unknown; tenant?: unknown };
    const claim = payload.chain ?? payload.tenant;
    return typeof claim === 'string' && claim ? claim : null;
  } catch {
    return null;
  }
}

function urlTenantParam(): string | null {
  try {
    return new URLSearchParams(window.location.search).get('tenant');
  } catch {
    return null;
  }
}

function storedTenant(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** True when the user explicitly pinned a tenant via `set()` (see PIN_KEY). A
 *  pinned, still-active selection outranks the JWT chain claim on resolve so a
 *  deliberate switch survives a refresh. Mirrors `storedTenant`'s try/catch. */
function storedPin(): boolean {
  try {
    return localStorage.getItem(PIN_KEY) === '1';
  } catch {
    return false;
  }
}

/**
 * Resolve the active tenant from the fetched active-slug list. Precedence:
 *   (1) `current` if still valid (an explicit switch is not clobbered on refetch),
 *   (2) URL `?tenant=` override (deep-link / share),
 *   (3) PINNED localStorage selection — only if the user explicitly switched
 *       (`storedPin()`) AND the stored slug is still active. This outranks the JWT
 *       chain claim so a deliberate switch survives a browser refresh (task6 fix),
 *   (4) verified JWT `chain` claim (the default view when no explicit pin exists),
 *   (5) first active tenant (deterministic, server-ordered).
 * Every candidate is validated against `activeSlugs`; an unknown/deactivated
 * candidate is skipped (fail-safe). The pin is only a VIEW/branding hint — BE
 * isolation always binds request→tenant from the verified chain claim.
 */
function resolveActive(activeSlugs: Set<string>, current: string): string {
  if (current && activeSlugs.has(current)) return current;
  const qp = urlTenantParam();
  if (qp && activeSlugs.has(qp)) return qp;
  if (storedPin()) {
    const pinned = storedTenant();
    if (pinned && activeSlugs.has(pinned)) return pinned;
  }
  const chain = jwtChainClaim();
  if (chain && activeSlugs.has(chain)) return chain;
  // Deterministic default: first active slug (the list is server-ordered).
  const [first] = activeSlugs;
  return first ?? '';
}

export function TenantProvider({ children }: { children: ReactNode }) {
  const { data: tenants = [], isLoading } = useQuery<TenantMeta[]>({
    queryKey: ['tenants'],
    queryFn: () => api.listTenants(),
    staleTime: 5 * 60_000,
  });

  // Lazy initial value avoids a flash before the list resolves. Mirrors
  // resolveActive's precedence so the seeded `current` does not shadow a
  // higher-priority signal once the active list arrives: explicit URL `?tenant=`
  // deep-link → explicit pin (so a deliberate switch survives a refresh — task6) →
  // JWT chain claim → stored slug → empty (filled + re-validated against the active
  // set once the list loads). NOTE: every candidate here is UN-validated (the list
  // isn't loaded yet); resolveActive re-checks each against activeSlugs on mount.
  const [tenant, setTenant] = useState<Tenant>(
    () =>
      urlTenantParam() ??
      (storedPin() ? storedTenant() : null) ??
      jwtChainClaim() ??
      storedTenant() ??
      '',
  );

  const metaBySlug = useMemo(() => {
    const m = new Map<string, TenantMeta>();
    for (const t of tenants) m.set(t.slug, t);
    return m;
  }, [tenants]);

  // Re-resolve whenever the fetched list changes — validates the current slug
  // against the live active set and fills the default once data arrives.
  useEffect(() => {
    if (tenants.length === 0) return;
    const activeSlugs = new Set(tenants.map((t) => t.slug));
    const next = resolveActive(activeSlugs, tenant);
    if (next && next !== tenant) setTenant(next);
  }, [tenants, tenant]);

  // Apply branding: `data-tenant` keeps the existing styles.css [data-tenant]
  // blocks working; a non-empty DB `brand_color` overrides --brand inline so a
  // DB-only tenant (no static CSS rule) still gets its colour.
  useEffect(() => {
    if (!tenant) return;
    const root = document.documentElement;
    root.setAttribute('data-tenant', tenant);
    try { localStorage.setItem(STORAGE_KEY, tenant); } catch { /* ignore */ }
    const meta = metaBySlug.get(tenant);
    if (meta?.brand_color) {
      root.style.setProperty('--brand', meta.brand_color);
    } else {
      // Defer to the CSS [data-tenant] block (remove any prior inline override).
      root.style.removeProperty('--brand');
    }
  }, [tenant, metaBySlug]);

  // Explicit user switch: persist the selection AND set the pin flag so the choice
  // outranks the JWT chain claim on the next refresh (task6). Write both keys here
  // (the branding effect also writes STORAGE_KEY, but only an explicit switch pins).
  const set = useCallback((t: Tenant) => {
    try {
      localStorage.setItem(STORAGE_KEY, t);
      localStorage.setItem(PIN_KEY, '1');
    } catch { /* ignore — storage may be unavailable (private mode); view still switches */ }
    setTenant(t);
  }, []);

  const metaFor = useCallback(
    (slug: string): TenantMeta => metaBySlug.get(slug) ?? fallbackMeta(slug),
    [metaBySlug],
  );

  const value = useMemo<TenantCtx>(
    () => ({ tenant, set, tenants, metaFor, isLoading }),
    [tenant, set, tenants, metaFor, isLoading],
  );

  return <TenantContext.Provider value={value}>{children}</TenantContext.Provider>;
}
