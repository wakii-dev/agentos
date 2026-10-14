/**
 * useSessionNameResolver — the ONE shared session-key → display-name resolver
 * (session-name-continuity R-03/R-04, T5/T15).
 *
 * Red-path coverage for the KB2 fix specifically: a key that is NOT in the cached
 * `['sessions']` list (notably a REVOKED session, which the default /sessions list
 * omits) must still resolve to its name via a TARGETED `GET /sessions/{id}`
 * (`api.getSession`). The banner/remediation tests only exercise the fast-path
 * (cache hit) and the undefined fallback, so removing the targeted-fetch branch
 * would leave those green — this test makes that regression fail loudly.
 *
 * `@/lib/api` is mocked (no network); the hook needs a QueryClientProvider.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { SessionRow } from '@/pages-next/SessionsModel';

const { getSession } = vi.hoisted(() => ({ getSession: vi.fn() }));
vi.mock('@/lib/api', () => ({ api: { getSession } }));

import { useSessionNameResolver } from '@/pages-next/sessions/useSessionNameResolver';

function makeWrapper(sessions?: SessionRow[]) {
  // Default gcTime on purpose: the resolver reads ['sessions'] via getQueryData
  // (no useQuery subscription), so gcTime:0 would garbage-collect the seeded list
  // the moment an async tick flushes and break the fast-path mid-test.
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  if (sessions) qc.setQueryData(['sessions'], sessions);
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client: qc }, children);
  return { qc, wrapper };
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('useSessionNameResolver', () => {
  it('FAST PATH: resolves a name from the cached list without fetching', () => {
    const { wrapper } = makeWrapper([
      { session_id: 'sess_live', key: 'sess_live', name: 'Đối soát CQT HCM' },
    ] as SessionRow[]);

    const { result } = renderHook(() => useSessionNameResolver(['sess_live']), { wrapper });

    expect(result.current('sess_live')).toBe('Đối soát CQT HCM');
    // A cache hit must NOT trigger a targeted fetch.
    expect(getSession).not.toHaveBeenCalled();
  });

  it('TARGETED FETCH (KB2): resolves a REVOKED key absent from the list via getSession', async () => {
    // The revoked session is NOT in the ['sessions'] cache (the list omits revoked),
    // so the resolver must fetch it by key and surface its name.
    getSession.mockResolvedValue({ session_id: 'sess_revoked', name: 'Phiên đã thu hồi' });
    const { wrapper } = makeWrapper([]); // empty list → key is "missing"

    const { result } = renderHook(() => useSessionNameResolver(['sess_revoked']), { wrapper });

    await waitFor(() => expect(result.current('sess_revoked')).toBe('Phiên đã thu hồi'));
    expect(getSession).toHaveBeenCalledWith('sess_revoked');
  });

  it('FALLBACK: a key that resolves to no name (fetch fails / nameless) returns undefined', async () => {
    getSession.mockResolvedValue({ session_id: 'sess_x' }); // no name field
    const { wrapper } = makeWrapper([]);

    const { result } = renderHook(() => useSessionNameResolver(['sess_x']), { wrapper });

    // Give the targeted query a tick to settle, then confirm we still fall back.
    await waitFor(() => expect(getSession).toHaveBeenCalledWith('sess_x'));
    expect(result.current('sess_x')).toBeUndefined();
  });

  it('does NOT fetch keys already resolvable from the cache (bounded to misses only)', async () => {
    getSession.mockResolvedValue({ session_id: 'sess_revoked', name: 'Phiên đã thu hồi' });
    const { wrapper } = makeWrapper([
      { session_id: 'sess_live', key: 'sess_live', name: 'Live' },
    ] as SessionRow[]);

    const { result } = renderHook(
      () => useSessionNameResolver(['sess_live', 'sess_revoked']),
      { wrapper },
    );

    await waitFor(() => expect(result.current('sess_revoked')).toBe('Phiên đã thu hồi'));
    expect(result.current('sess_live')).toBe('Live');
    // Only the missing key was fetched — the cache hit was not.
    expect(getSession).toHaveBeenCalledTimes(1);
    expect(getSession).toHaveBeenCalledWith('sess_revoked');
  });
});
