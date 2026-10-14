/**
 * Sessions data/adapter seam — characterization tests (Stage 12 · Package 2A.3).
 *
 * These lock the CURRENT observable behavior of `useSessionsPage` (extracted out
 * of `Sessions.tsx` without semantic change) so Stage 13 (typed session probe +
 * remediation contract) can only extend it deliberately:
 *   - query keys + polling contract: ['sessions'] @30s, ['portal-catalog'] @5min
 *   - every mutation's api call, toast and ['sessions'] invalidation
 *   - dialog target lifecycle (rename/transfer clear on success, revoke does not)
 *   - dead/expired target → "remove" wording flag (revokeIsExpired)
 *   - capture ordering: inherit BEFORE retire, and NO retire when inherit fails
 *   - deep links: ?bind_agent= (auto-open + bind + return) and ?highlight=
 *   - visibleSessions hides revoked while `sessions` (empty-state source) does not
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, act, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route, useLocation } from 'react-router-dom';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';
import type { SessionsPageAdapter } from '@/pages-next/SessionsModel';

const toastSuccess = vi.fn();
const toastError = vi.fn();
vi.mock('sonner', () => ({
  toast: {
    success: (...a: unknown[]) => toastSuccess(...a),
    error: (...a: unknown[]) => toastError(...a),
  },
}));

const listSessionsSpy = vi.fn();
const portalCatalogSpy = vi.fn();
const revokeSessionSpy = vi.fn();
const renameSessionSpy = vi.fn();
const transferSessionOwnerSpy = vi.fn();
const startSessionSpy = vi.fn();
const bindSessionAgentSpy = vi.fn();
const inheritSessionBindingsSpy = vi.fn();
const userSpy = vi.fn();

vi.mock('@/lib/api', () => ({
  // Stand-in for the real ApiError fields used by exact idempotent conflict handling.
  ApiError: class ApiError extends Error {
    status: number;
    code: string;
    constructor(status: number, message = 'api error', raw = '') {
      super(message);
      this.status = status;
      this.name = 'ApiError';
      try {
        const body = JSON.parse(raw) as { code?: string; detail?: { error?: string } };
        this.code = body.code ?? body.detail?.error ?? 'UNKNOWN_API_ERROR';
      } catch {
        this.code = 'UNKNOWN_API_ERROR';
      }
    }
  },
  api: {
    listSessions: () => listSessionsSpy(),
    portalCatalog: () => portalCatalogSpy(),
    revokeSession: (id: string) => revokeSessionSpy(id),
    renameSession: (id: string, name: string) => renameSessionSpy(id, name),
    transferSessionOwner: (id: string, owner: string) => transferSessionOwnerSpy(id, owner),
    startSession: (sys: string, url?: string, entity?: string | null, name?: string) =>
      startSessionSpy(sys, url, entity, name),
    bindSessionAgent: (id: string, agent: string) => bindSessionAgentSpy(id, agent),
    inheritSessionBindings: (id: string, old: string) => inheritSessionBindingsSpy(id, old),
    user: () => userSpy(),
  },
}));

import { useSessionsPage, SESSIONS_QUERY_KEY, PORTAL_CATALOG_QUERY_KEY } from '@/pages-next/useSessionsPage';
import { ApiError } from '@/lib/api';

// ─── Harness ─────────────────────────────────────────────────────────────────

let adapter: SessionsPageAdapter;

function Harness() {
  adapter = useSessionsPage();
  return <div data-testid="harness">{String(adapter.isLoading)}</div>;
}

function LocationProbe() {
  return <div data-testid="loc">{useLocation().pathname}</div>;
}

function mount(entry = '/sessions') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');
  const utils = render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={[entry]}>
          <LocationProbe />
          <Routes>
            <Route path="/sessions" element={<Harness />} />
            <Route path="/runs/:id" element={<div data-testid="page-run" />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
  return { qc, invalidateSpy, ...utils };
}

const activeRow = (over: Record<string, unknown> = {}) => ({
  session_id: 'sess_active',
  source_system: 'bi_report',
  target_url: 'https://bi.fptshop.com.vn',
  status: 'active',
  expires_in_days: 30,
  bound_agents: [],
  ...over,
});

const expiredRow = (over: Record<string, unknown> = {}) => ({
  session_id: 'sess_expired',
  source_system: 'cqt_portal',
  target_url: 'https://hoadondientu.gdt.gov.vn',
  status: 'active',
  entity: 'HNI',
  expires_in_days: -1,
  bound_agents: [],
  ...over,
});

function canonicalApiError(code: string, status = 409): ApiError {
  return new ApiError(status, 'Conflict', JSON.stringify({
    type: `/problems/${code.toLowerCase().replaceAll('_', '-')}`,
    title: 'Conflict',
    status,
    detail: code,
    instance: '/problem-instances/test',
    code,
    category: 'conflict',
    retryable: false,
    trace_id: 'trace-test',
  }));
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

/** Wait until the ['sessions'] query has resolved into the adapter. */
async function ready(expected = 1) {
  await waitFor(() => expect(adapter.sessions.length).toBe(expected));
}

beforeEach(() => {
  [listSessionsSpy, portalCatalogSpy, revokeSessionSpy, renameSessionSpy,
    transferSessionOwnerSpy, startSessionSpy, bindSessionAgentSpy,
    inheritSessionBindingsSpy, userSpy, toastSuccess, toastError].forEach((s) => s.mockReset());
  listSessionsSpy.mockResolvedValue([]);
  portalCatalogSpy.mockResolvedValue([]);
  inheritSessionBindingsSpy.mockResolvedValue({ status: 'inherited' });
  userSpy.mockReturnValue({ name: 'Test User', roles: [] });
  window.localStorage.setItem('agentops.token', 'tok_adapter');
});

// ─── Query keys + polling contract ────────────────────────────────────────────

describe('useSessionsPage — query contract', () => {
  it('exposes the exact query keys the page has always used', () => {
    expect(SESSIONS_QUERY_KEY).toEqual(['sessions']);
    expect(PORTAL_CATALOG_QUERY_KEY).toEqual(['portal-catalog']);
  });

  it('registers ["sessions"] (30s poll) + ["portal-catalog"] (5min stale) and fetches nothing else', async () => {
    const { qc } = mount();
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalled());
    const hashes = qc.getQueryCache().getAll().map((q) => q.queryHash).sort();
    // Package 2B adds the remediation snapshot query. It is a DEPENDENT query: with no
    // `?remediation=<id>` in the URL it stays disabled, so it registers a cache entry but
    // never fetches — the page still performs exactly two requests.
    expect(hashes).toEqual(['["portal-catalog"]', '["session-remediation",""]', '["sessions"]']);
    const remediationQuery = qc.getQueryCache().find({ queryKey: ['session-remediation', ''] });
    expect(remediationQuery?.state.fetchStatus).toBe('idle');
    expect(remediationQuery?.state.dataUpdateCount).toBe(0);
    expect(remediationQuery?.state.data).toBeUndefined();
    const sessionsQuery = qc.getQueryCache().find({ queryKey: ['sessions'] });
    const catalogQuery = qc.getQueryCache().find({ queryKey: ['portal-catalog'] });
    // `refetchInterval` / `staleTime` are observer options merged onto the Query at
    // runtime; the published `options` type only declares the query-level subset.
    type PollOpts = { refetchInterval?: number; staleTime?: number };
    expect((sessionsQuery?.options as unknown as PollOpts).refetchInterval).toBe(30_000);
    expect((catalogQuery?.options as unknown as PollOpts).staleTime).toBe(300_000);
  });

  it('falls back to the seeded systems while the catalog is empty, and admin flag reads the token roles', async () => {
    mount();
    await waitFor(() => expect(adapter.systems.length).toBe(3));
    expect(adapter.systems.map((s) => s.key)).toEqual(['cqt_portal', 'bi_report', 'einvoice']);
    expect(adapter.isAdmin).toBe(false);
  });

  it('hides revoked rows from visibleSessions but keeps them in `sessions` (empty-state source)', async () => {
    listSessionsSpy.mockResolvedValue([activeRow(), activeRow({ session_id: 'gone', status: 'revoked' })]);
    mount();
    await ready(2);
    await waitFor(() => expect(adapter.visibleSessions.map((s) => s.session_id)).toEqual(['sess_active']));
    expect(adapter.sessions.length).toBe(2);
  });
});

// ─── Mutations: api call + toast + invalidation ────────────────────────────────

describe('useSessionsPage — mutations invalidate ["sessions"]', () => {
  it('revoke calls api.revokeSession with the session key, toasts and invalidates', async () => {
    listSessionsSpy.mockResolvedValue([activeRow()]);
    revokeSessionSpy.mockResolvedValue({ ok: true });
    const { invalidateSpy } = mount();
    await ready();

    act(() => adapter.requestRevoke(adapter.visibleSessions[0]));
    await waitFor(() => expect(adapter.revokeTarget?.session_id).toBe('sess_active'));
    expect(adapter.revokeIsExpired).toBe(false);
    act(() => adapter.confirmRevoke());

    await waitFor(() => expect(revokeSessionSpy).toHaveBeenCalledWith('sess_active'));
    await waitFor(() => expect(toastSuccess).toHaveBeenCalledTimes(1));
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['sessions'] });
  });

  it('marks an expired revoke target so the page uses the "remove" wording', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    mount();
    await ready();
    act(() => adapter.requestRevoke(adapter.visibleSessions[0]));
    await waitFor(() => expect(adapter.revokeIsExpired).toBe(true));
    act(() => adapter.cancelRevoke());
    await waitFor(() => expect(adapter.revokeTarget).toBeNull());
  });

  it('rename calls api.renameSession, clears the target, toasts and invalidates', async () => {
    listSessionsSpy.mockResolvedValue([activeRow()]);
    renameSessionSpy.mockResolvedValue({ status: 'renamed' });
    const { invalidateSpy } = mount();
    await ready();

    act(() => adapter.requestRename(adapter.visibleSessions[0]));
    await waitFor(() => expect(adapter.renameTarget).not.toBeNull());
    act(() => adapter.confirmRename('New Name'));

    await waitFor(() => expect(renameSessionSpy).toHaveBeenCalledWith('sess_active', 'New Name'));
    await waitFor(() => expect(adapter.renameTarget).toBeNull());
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['sessions'] });
    expect(toastSuccess).toHaveBeenCalledTimes(1);
  });

  it('rename failure toasts an error and keeps the target open', async () => {
    listSessionsSpy.mockResolvedValue([activeRow()]);
    renameSessionSpy.mockRejectedValue(new Error('nope'));
    mount();
    await ready();
    act(() => adapter.requestRename(adapter.visibleSessions[0]));
    await waitFor(() => expect(adapter.renameTarget).not.toBeNull());
    act(() => adapter.confirmRename('X'));
    await waitFor(() => expect(toastError).toHaveBeenCalledTimes(1));
    expect(adapter.renameTarget).not.toBeNull();
  });

  it('transfer calls api.transferSessionOwner, clears the target, toasts and invalidates', async () => {
    listSessionsSpy.mockResolvedValue([activeRow()]);
    transferSessionOwnerSpy.mockResolvedValue({ new_owner: 'vendor.02' });
    const { invalidateSpy } = mount();
    await ready();

    act(() => adapter.requestTransfer(adapter.visibleSessions[0]));
    await waitFor(() => expect(adapter.transferTarget).not.toBeNull());
    act(() => adapter.confirmTransfer('vendor.02'));

    await waitFor(() => expect(transferSessionOwnerSpy).toHaveBeenCalledWith('sess_active', 'vendor.02'));
    await waitFor(() => expect(adapter.transferTarget).toBeNull());
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['sessions'] });
  });

  it('transfer failure toasts the formatted api error', async () => {
    listSessionsSpy.mockResolvedValue([activeRow()]);
    transferSessionOwnerSpy.mockRejectedValue(new Error('denied'));
    mount();
    await ready();
    act(() => adapter.requestTransfer(adapter.visibleSessions[0]));
    await waitFor(() => expect(adapter.transferTarget).not.toBeNull());
    act(() => adapter.confirmTransfer('vendor.02'));
    await waitFor(() => expect(toastError).toHaveBeenCalledTimes(1));
  });

  it('no-op guards: confirming with no target calls no api', async () => {
    mount();
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalled());
    act(() => { adapter.confirmRevoke(); adapter.confirmRename('n'); adapter.confirmTransfer('o'); });
    expect(revokeSessionSpy).not.toHaveBeenCalled();
    expect(renameSessionSpy).not.toHaveBeenCalled();
    expect(transferSessionOwnerSpy).not.toHaveBeenCalled();
  });
});

// ─── Re-login → capture ordering (dead-session recovery) ──────────────────────

describe('useSessionsPage — re-login and capture', () => {
  it('re-login starts a session for the resolved portal, opens the capture sheet and invalidates', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    const { invalidateSpy } = mount();
    await ready();

    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });
    expect(startSessionSpy).toHaveBeenCalledWith('cqt_portal', 'https://hoadondientu.gdt.gov.vn', 'HNI', undefined);
    expect(adapter.browserSession).toEqual({ id: 'sess_new', token: 'tok_adapter', targetUrl: 'https://x' });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['sessions'] });
  });

  it('atomically blocks rapid repeat and overlapping relogin attempts before startSession', async () => {
    listSessionsSpy.mockResolvedValue([
      expiredRow({ session_id: 'sess_first' }),
      expiredRow({ session_id: 'sess_second', entity: 'HCM' }),
    ]);
    const pending = deferred<{ session_id: string; target_url: string }>();
    startSessionSpy.mockReturnValue(pending.promise);
    mount();
    await ready(2);

    let first!: Promise<void>;
    let repeated!: Promise<void>;
    let overlapping!: Promise<void>;
    act(() => {
      first = adapter.onReLogin(adapter.visibleSessions[0]);
      repeated = adapter.onReLogin(adapter.visibleSessions[0]);
      overlapping = adapter.onReLogin(adapter.visibleSessions[1]);
    });

    // All three calls happen in one render tick; only the ref-backed winner may mint NEW.
    expect(startSessionSpy).toHaveBeenCalledTimes(1);
    pending.resolve({ session_id: 'sess_new', target_url: 'https://x' });
    await act(async () => { await Promise.all([first, repeated, overlapping]); });

    expect(adapter.browserSession?.id).toBe('sess_new');
    expect(adapter.isRelogging(adapter.visibleSessions[0])).toBe(true);
    expect(adapter.isRelogging(adapter.visibleSessions[1])).toBe(false);
  });

  it('re-login with no returned id toasts an error and opens no capture sheet', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({});
    mount();
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });
    expect(toastError).toHaveBeenCalledTimes(1);
    expect(adapter.browserSession).toBeNull();
  });

  it('capture after re-login supersedes via inherit-from atomically (no separate FE revoke)', async () => {
    // R-06: inherit-from is now the atomic BE supersede (transfer + carry name + revoke,
    // one txn). The FE no longer issues a separate revokeSession — that raced the refetch.
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    revokeSessionSpy.mockResolvedValue({ ok: true });
    mount();
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });

    await act(async () => { adapter.onCaptured(); });
    await waitFor(() => expect(inheritSessionBindingsSpy).toHaveBeenCalledWith('sess_new', 'sess_expired'));
    expect(revokeSessionSpy).not.toHaveBeenCalled();
    expect(adapter.browserSession).toBeNull();
  });

  it('a FAILED inherit surfaces an error and revokes nothing (BE txn rolled back)', async () => {
    // A non-409 failure means the supersede txn rolled back on the BE → old session is
    // intact, bindings not orphaned. The FE surfaces the error and revokes nothing.
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    inheritSessionBindingsSpy.mockRejectedValue(new Error('inherit-failed'));
    mount();
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });

    await act(async () => { adapter.onCaptured(); });
    await waitFor(() => expect(inheritSessionBindingsSpy).toHaveBeenCalled());
    expect(revokeSessionSpy).not.toHaveBeenCalled();
    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });

  it('serializes bind-intent after a successful relogin supersede', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    const supersede = deferred<{ status: string; name_inherited: boolean }>();
    inheritSessionBindingsSpy.mockReturnValue(supersede.promise);
    bindSessionAgentSpy.mockResolvedValue({ status: 'bound' });
    const { getByTestId } = mount(
      '/sessions?bind_agent=agent_waiting&return=/runs/run_1',
    );
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });

    act(() => adapter.onCaptured());

    await waitFor(() => expect(inheritSessionBindingsSpy).toHaveBeenCalledWith(
      'sess_new', 'sess_expired',
    ));
    expect(bindSessionAgentSpy).not.toHaveBeenCalled();
    expect(getByTestId('loc')).toHaveTextContent('/sessions');

    await act(async () => {
      supersede.resolve({ status: 'inherited', name_inherited: false });
      await supersede.promise;
    });
    await waitFor(() => expect(bindSessionAgentSpy).toHaveBeenCalledWith(
      'sess_new', 'agent_waiting',
    ));
    await waitFor(() => expect(getByTestId('loc')).toHaveTextContent('/runs/run_1'));
  });

  it('suppresses canonical RESOURCE_CONFLICT without binding or navigating its retired NEW', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    inheritSessionBindingsSpy.mockRejectedValue(canonicalApiError('RESOURCE_CONFLICT'));
    const { invalidateSpy, getByTestId } = mount(
      '/sessions?bind_agent=agent_waiting&return=/runs/run_1',
    );
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });
    invalidateSpy.mockClear();

    act(() => adapter.onCaptured());

    await waitFor(() => expect(inheritSessionBindingsSpy).toHaveBeenCalledWith('sess_new', 'sess_expired'));
    await waitFor(() => expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['sessions'] }));
    expect(bindSessionAgentSpy).not.toHaveBeenCalled();
    expect(getByTestId('loc')).toHaveTextContent('/sessions');
    expect(toastError).not.toHaveBeenCalled();
    expect(toastSuccess).not.toHaveBeenCalled();
  });

  it.each([
    ['SOURCE_SYSTEM_MISMATCH', 409],
    ['OTHER_CONFLICT', 409],
    ['RESOURCE_CONFLICT', 400],
  ])('surfaces %s at status %i instead of treating it as idempotent success', async (code, status) => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    inheritSessionBindingsSpy.mockRejectedValue(canonicalApiError(code, status));
    mount();
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });

    act(() => adapter.onCaptured());

    await waitFor(() => expect(toastError).toHaveBeenCalledTimes(1));
    expect(toastSuccess).not.toHaveBeenCalled();
  });

  it('cancelling relogin retires only the fresh NEW row, clears the lock, and invalidates', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    revokeSessionSpy.mockResolvedValue({ ok: true });
    const { invalidateSpy } = mount();
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });
    invalidateSpy.mockClear();

    act(() => adapter.closeBrowserSheet());

    expect(adapter.browserSession).toBeNull();
    expect(adapter.isRelogging(adapter.visibleSessions[0])).toBe(false);
    await waitFor(() => expect(revokeSessionSpy).toHaveBeenCalledTimes(1));
    expect(revokeSessionSpy).toHaveBeenCalledWith('sess_new');
    expect(revokeSessionSpy).not.toHaveBeenCalledWith('sess_expired');
    await waitFor(() => expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['sessions'] }));
    expect(toastError).not.toHaveBeenCalled();
  });

  it('ignores a stale captured event queued after relogin cancellation', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    revokeSessionSpy.mockResolvedValue({ ok: true });
    mount('/sessions?bind_agent=agent_waiting');
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });

    act(() => {
      adapter.closeBrowserSheet();
      // A WebSocket message may already be queued while close unmounts BrowserView.
      adapter.onCaptured();
    });

    await waitFor(() => expect(revokeSessionSpy).toHaveBeenCalledWith('sess_new'));
    expect(inheritSessionBindingsSpy).not.toHaveBeenCalled();
    expect(bindSessionAgentSpy).not.toHaveBeenCalled();
    expect(toastSuccess).not.toHaveBeenCalled();
  });

  it('surfaces relogin cancellation cleanup failure without revoking OLD', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    revokeSessionSpy.mockRejectedValue(new Error('cleanup-failed'));
    const { invalidateSpy } = mount();
    await ready();
    await act(async () => { await adapter.onReLogin(adapter.visibleSessions[0]); });
    invalidateSpy.mockClear();

    act(() => adapter.closeBrowserSheet());

    await waitFor(() => expect(toastError).toHaveBeenCalledTimes(1));
    expect(revokeSessionSpy).toHaveBeenCalledWith('sess_new');
    expect(revokeSessionSpy).not.toHaveBeenCalledWith('sess_expired');
    await waitFor(() => expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['sessions'] }));
  });

  it('a capture with no prior re-login retires nothing and just invalidates', async () => {
    const { invalidateSpy } = mount();
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalled());
    act(() => adapter.onSessionStarted({ id: 'sess_fresh', token: 't', targetUrl: 'u' }));
    await waitFor(() => expect(adapter.sheetOpen).toBe(false));
    await act(async () => { adapter.onCaptured(); });
    expect(inheritSessionBindingsSpy).not.toHaveBeenCalled();
    expect(revokeSessionSpy).not.toHaveBeenCalled();
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['sessions'] });
  });
});

// ─── Deep links ───────────────────────────────────────────────────────────────

describe('useSessionsPage — deep links', () => {
  it('?bind_agent= auto-opens the create sheet, and capture binds then returns to ?return=', async () => {
    startSessionSpy.mockResolvedValue({ session_id: 'sess_new', target_url: 'https://x' });
    bindSessionAgentSpy.mockResolvedValue({ status: 'bound' });
    const { getByTestId } = mount('/sessions?bind_agent=frt_agent&return=/runs/run_1');
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalled());
    expect(adapter.bindAgent).toBe('frt_agent');
    expect(adapter.sheetOpen).toBe(true);

    act(() => adapter.onSessionStarted({ id: 'sess_new', token: 't', targetUrl: 'u' }));
    await act(async () => { adapter.onCaptured(); });
    await waitFor(() => expect(bindSessionAgentSpy).toHaveBeenCalledWith('sess_new', 'frt_agent'));
    await waitFor(() => expect(getByTestId('loc')).toHaveTextContent('/runs/run_1'));
  });

  it('a failed bind toasts an error and does NOT navigate away', async () => {
    bindSessionAgentSpy.mockRejectedValue(new Error('bind-failed'));
    const { getByTestId } = mount('/sessions?bind_agent=frt_agent&return=/runs/run_1');
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalled());
    act(() => adapter.onSessionStarted({ id: 'sess_new', token: 't', targetUrl: 'u' }));
    await act(async () => { adapter.onCaptured(); });
    await waitFor(() => expect(toastError).toHaveBeenCalledTimes(1));
    expect(getByTestId('loc')).toHaveTextContent('/sessions');
  });

  it('no bind-intent → sheet starts closed and open/close is caller-driven', async () => {
    mount();
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalled());
    expect(adapter.bindAgent).toBeUndefined();
    expect(adapter.sheetOpen).toBe(false);
    act(() => adapter.openSheet());
    await waitFor(() => expect(adapter.sheetOpen).toBe(true));
    act(() => adapter.closeSheet());
    await waitFor(() => expect(adapter.sheetOpen).toBe(false));
  });

  it('?highlight= matches session_id or the legacy key, and nothing when absent', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow(), { ...activeRow(), session_id: undefined, key: 'legacy_key' }]);
    mount('/sessions?highlight=legacy_key');
    await ready(2);
    expect(adapter.isHighlighted(adapter.sessions[0])).toBe(false);
    expect(adapter.isHighlighted(adapter.sessions[1])).toBe(true);
  });

  it('without ?highlight= no row is highlighted', async () => {
    listSessionsSpy.mockResolvedValue([expiredRow()]);
    mount();
    await ready();
    expect(adapter.isHighlighted(adapter.sessions[0])).toBe(false);
  });
});

// ─── Error path ───────────────────────────────────────────────────────────────

describe('useSessionsPage — list error path', () => {
  it('surfaces the query error and refetches on retry', async () => {
    listSessionsSpy.mockRejectedValueOnce(new Error('boom-network'));
    mount();
    await waitFor(() => expect(adapter.error).toBeTruthy());
    listSessionsSpy.mockResolvedValue([]);
    await act(async () => { adapter.refetch(); });
    await waitFor(() => expect(listSessionsSpy).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(adapter.error).toBeNull());
  });
});
