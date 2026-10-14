/**
 * task6 — tenant switch must survive a browser refresh.
 *
 * Root cause (fixed): `resolveActive` ranked the JWT `chain` claim ABOVE the
 * persisted localStorage selection, so after a user switched FPTShop → Long Châu
 * (which only writes a branding hint to localStorage), a refresh resolved back to
 * the JWT chain (fptshop) and snapped the view back.
 *
 * Fix: an EXPLICIT switch via `set()` writes a PIN flag (`aops.tenant.pinned`);
 * `resolveActive` then prefers the pinned, still-active selection over the JWT
 * chain claim. The pin is a VIEW/branding hint only — the BE always binds
 * request→tenant from the verified JWT chain (`tenant_of`), so this never changes
 * data isolation.
 *
 * These tests drive the real `TenantProvider` with a mocked `GET /tenants`
 * (active-slug list) + a controlled localStorage + a fake JWT (chain=fptshop),
 * and read the resolved tenant through a consumer. The provider mounting runs the
 * same resolve/effect path the app uses on a refresh.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { TenantMeta } from '@/types/api';

// Mock the HTTP client: TenantProvider only needs `api.listTenants()`.
vi.mock('@/lib/api', () => ({
  api: { listTenants: vi.fn() },
}));

import { api } from '@/lib/api';
import { TenantProvider, useTenant, STORAGE_KEY, PIN_KEY } from '@/lib/tenant';

const TOKEN_KEY = 'agentops.token';

// Both seed chains are ACTIVE (long_chau is a real chain — underscore slug).
const ACTIVE_TENANTS: TenantMeta[] = [
  { slug: 'fptshop', display_name: 'FPT Shop', sub_label: 'FRT · FPT Shop', logo: 'FS', brand_color: '#f97316', status: 'active' },
  { slug: 'long_chau', display_name: 'Long Châu', sub_label: 'FRT · Long Châu', logo: 'LC', brand_color: '#3b82f6', status: 'active' },
];

/** Build a (signature-less) JWT whose payload carries `chain`. The FE decoder is
 *  base64url-tolerant and never verifies the signature (it is a view hint only). */
function fakeToken(chain: string): string {
  const b64url = (obj: unknown) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `${b64url({ alg: 'none' })}.${b64url({ chain })}.sig`;
}

function ShowTenant() {
  const { tenant, isLoading } = useTenant();
  return <div data-testid="active-tenant" data-loading={String(isLoading)}>{tenant}</div>;
}

function renderProvider() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <TenantProvider>
        <ShowTenant />
      </TenantProvider>
    </QueryClientProvider>,
  );
}

async function resolvedTenant(): Promise<string> {
  const el = await screen.findByTestId('active-tenant');
  // Wait for the active-set query (listTenants) to SETTLE before reading. Reading on
  // first-non-empty races the resolver: before the active set loads it optimistically
  // shows the pinned slug, then corrects once it can validate membership. Gating on
  // data-loading="false" makes the assertion deterministic (was a CI-only flake).
  await waitFor(() => expect(el.getAttribute('data-loading')).toBe('false'));
  await waitFor(() => expect(el.textContent).not.toBe(''));
  return el.textContent ?? '';
}

describe('task6 — tenant pin survives refresh', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    (api.listTenants as ReturnType<typeof vi.fn>).mockResolvedValue(ACTIVE_TENANTS);
  });

  it('REGRESSION: pinned long_chau survives a refresh even when JWT chain=fptshop', async () => {
    // Simulate the post-switch state a refresh would load: JWT chain still fptshop,
    // but the user explicitly switched to long_chau (pin set by set()).
    localStorage.setItem(TOKEN_KEY, fakeToken('fptshop'));
    localStorage.setItem(STORAGE_KEY, 'long_chau');
    localStorage.setItem(PIN_KEY, '1');

    renderProvider();
    expect(await resolvedTenant()).toBe('long_chau');
  });

  it('no pin → resolves to the JWT chain claim', async () => {
    localStorage.setItem(TOKEN_KEY, fakeToken('fptshop'));
    // A stale stored slug WITHOUT a pin must NOT win (only the branding hint).
    localStorage.setItem(STORAGE_KEY, 'long_chau');
    // no PIN_KEY

    renderProvider();
    expect(await resolvedTenant()).toBe('fptshop');
  });

  it('pinned slug NOT in the active set → falls through to the JWT chain (fail-safe)', async () => {
    localStorage.setItem(TOKEN_KEY, fakeToken('fptshop'));
    localStorage.setItem(STORAGE_KEY, 'deactivated_chain');
    localStorage.setItem(PIN_KEY, '1');

    renderProvider();
    // The pinned slug isn't active → skipped → JWT chain wins.
    expect(await resolvedTenant()).toBe('fptshop');
  });

  it('URL ?tenant=long_chau with no pin wins over the JWT chain', async () => {
    localStorage.setItem(TOKEN_KEY, fakeToken('fptshop'));
    // no pin, no stored selection
    const orig = window.location;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...orig, search: '?tenant=long_chau' },
    });
    try {
      renderProvider();
      expect(await resolvedTenant()).toBe('long_chau');
    } finally {
      Object.defineProperty(window, 'location', { configurable: true, value: orig });
    }
  });

  it('an explicit set() pins the selection (writes both keys)', async () => {
    localStorage.setItem(TOKEN_KEY, fakeToken('fptshop'));
    let switchTo: ((t: string) => void) | null = null;

    function Switcher() {
      const { tenant, set } = useTenant();
      switchTo = set;
      return <div data-testid="active-tenant">{tenant}</div>;
    }
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <TenantProvider><Switcher /></TenantProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByTestId('active-tenant').textContent).toBe('fptshop'));
    act(() => switchTo!('long_chau'));

    await waitFor(() => expect(screen.getByTestId('active-tenant').textContent).toBe('long_chau'));
    expect(localStorage.getItem(STORAGE_KEY)).toBe('long_chau');
    expect(localStorage.getItem(PIN_KEY)).toBe('1');
  });
});
