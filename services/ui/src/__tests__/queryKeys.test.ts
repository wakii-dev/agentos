import { describe, it, expect } from 'vitest';
import { qk } from '@/lib/queryKeys';

/**
 * TD-0067 — pin the shared query-key single source of truth.
 *
 * Every producer (useSessionsPage, useRunNewSessionGate, RecordingReview, BindSessionDialog,
 * AddPortalForm, useSessionNameResolver) imports `qk` instead of re-typing a literal, so the
 * exact tuple shape here is the contract they all share. `Sessions.adapter.test` additionally
 * pins that useSessionsPage's re-exported SESSIONS_QUERY_KEY / PORTAL_CATALOG_QUERY_KEY equal
 * these values — proving the wiring, not just the shape.
 */
describe('qk — query-key single source of truth (TD-0067)', () => {
  it('sessions() is the ["sessions"] tuple', () => {
    expect(qk.sessions()).toEqual(['sessions']);
  });

  it('portalCatalog() is the ["portal-catalog"] tuple', () => {
    expect(qk.portalCatalog()).toEqual(['portal-catalog']);
  });

  it('returns a fresh structurally-equal array each call (TanStack matches by structure)', () => {
    expect(qk.sessions()).not.toBe(qk.sessions());
    expect(qk.sessions()).toEqual(qk.sessions());
  });
});
