/**
 * Catalog hooks cluster — useDepartments, useDomains, useAgentTypes, useIsMobile.
 *
 * - useDepartments: wraps GET /departments, sorts by display_order then name.
 * - useDomains: wraps GET /domains, derives a de-duplicated sorted `verticals`.
 * - useAgentTypes: wraps GET /archetypes, derives sorted unique `archetypeIds`
 *   + a type_id→display_name map.
 * - useIsMobile: reads window.matchMedia / innerWidth and flips on resize.
 *
 * The react-query hooks need a QueryClientProvider; `@/lib/api` is mocked with
 * resolved fixtures (no network). useIsMobile drives window.innerWidth +
 * matchMedia directly.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { Department, DomainMeta, Archetype } from '@/types/api';

const { listDepartments, listDomains, getArchetypes } = vi.hoisted(() => ({
  listDepartments: vi.fn(),
  listDomains: vi.fn(),
  getArchetypes: vi.fn(),
}));
vi.mock('@/lib/api', () => ({
  api: { listDepartments, listDomains, getArchetypes },
}));

import { useDepartments } from '@/hooks/useDepartments';
import { useDomains } from '@/hooks/useDomains';
import { useAgentTypes } from '@/hooks/useAgentTypes';
import { useIsMobile } from '@/hooks/use-mobile';

function makeWrapper() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client: qc }, children);
  return { qc, wrapper };
}

beforeEach(() => {
  vi.clearAllMocks();
});

// ── useDepartments ───────────────────────────────────────────────────────────
describe('useDepartments', () => {
  it('returns [] before data resolves and sorts by display_order then name', async () => {
    const fixture: Department[] = [
      { slug: 'tax', name: 'Thuế', domain: 'finance', domain_filters: ['tax'], display_order: 20 },
      { slug: 'fin', name: 'Tài chính', domain: 'finance', domain_filters: ['finance'], display_order: 10 },
      // Two with the SAME order → tie-break by name (localeCompare).
      { slug: 'b', name: 'Beta', domain: 'x', domain_filters: [], display_order: 10 },
    ];
    listDepartments.mockResolvedValue(fixture);
    const { wrapper } = makeWrapper();

    const { result } = renderHook(() => useDepartments(), { wrapper });
    // Before resolve, the derived list is empty.
    expect(result.current.departments).toEqual([]);

    await waitFor(() => expect(result.current.departments.length).toBe(3));
    // order 10 (Beta < Tài chính by locale) then order 20 (Thuế) last.
    const slugs = result.current.departments.map((d) => d.slug);
    expect(slugs).toEqual(['b', 'fin', 'tax']);
    expect(listDepartments).toHaveBeenCalledTimes(1);
  });

  it('treats a missing display_order as 100 (sorts to the end)', async () => {
    listDepartments.mockResolvedValue([
      { slug: 'noorder', name: 'Zzz', domain: 'x', domain_filters: [] },
      { slug: 'early', name: 'Aaa', domain: 'x', domain_filters: [], display_order: 5 },
    ] as Department[]);
    const { wrapper } = makeWrapper();
    const { result } = renderHook(() => useDepartments(), { wrapper });
    await waitFor(() => expect(result.current.departments.length).toBe(2));
    expect(result.current.departments.map((d) => d.slug)).toEqual(['early', 'noorder']);
  });
});

// ── useDomains ─────────────────────────────────────────────────────────────
describe('useDomains', () => {
  it('derives de-duplicated sorted verticals, filtering out blanks', async () => {
    const fixture: DomainMeta[] = [
      { slug: 'finance', display_name: 'Finance', vertical: 'retail' },
      { slug: 'tax', display_name: 'Tax', vertical: 'retail' }, // dup vertical
      { slug: 'legal', display_name: 'Legal', vertical: 'corporate' },
      { slug: 'blank', display_name: 'Blank' }, // no vertical → filtered
    ] as unknown as DomainMeta[];
    listDomains.mockResolvedValue(fixture);
    const { wrapper } = makeWrapper();

    const { result } = renderHook(() => useDomains(), { wrapper });
    expect(result.current.domains).toEqual([]); // before resolve

    await waitFor(() => expect(result.current.domains.length).toBe(4));
    expect(result.current.verticals).toEqual(['corporate', 'retail']);
    expect(listDomains).toHaveBeenCalledTimes(1);
  });

  it('returns empty verticals when no domain carries a vertical', async () => {
    listDomains.mockResolvedValue([
      { slug: 'a', display_name: 'A' },
      { slug: 'b', display_name: 'B' },
    ] as unknown as DomainMeta[]);
    const { wrapper } = makeWrapper();
    const { result } = renderHook(() => useDomains(), { wrapper });
    await waitFor(() => expect(result.current.domains.length).toBe(2));
    expect(result.current.verticals).toEqual([]);
  });
});

// ── useAgentTypes ─────────────────────────────────────────────────────────
describe('useAgentTypes', () => {
  it('derives sorted unique archetype ids and a display-name map', async () => {
    const fixture: Archetype[] = [
      { type_id: 'transform', display_name: 'Chuẩn hoá' },
      { type_id: 'automation_browser', display_name: 'Tự động trình duyệt' },
      { type_id: 'transform', display_name: 'Chuẩn hoá (dup)' }, // dup id
    ] as Archetype[];
    getArchetypes.mockResolvedValue(fixture);
    const { wrapper } = makeWrapper();

    const { result } = renderHook(() => useAgentTypes(), { wrapper });
    expect(result.current.agentTypes).toEqual([]); // before resolve

    await waitFor(() => expect(result.current.agentTypes.length).toBe(3));
    // sorted + de-duplicated.
    expect(result.current.archetypeIds).toEqual(['automation_browser', 'transform']);
    expect(result.current.displayName.get('automation_browser')).toBe('Tự động trình duyệt');
    expect(getArchetypes).toHaveBeenCalledTimes(1);
  });

  it('returns empty derived collections before the query resolves', () => {
    getArchetypes.mockReturnValue(new Promise(() => {})); // never resolves
    const { wrapper } = makeWrapper();
    const { result } = renderHook(() => useAgentTypes(), { wrapper });
    expect(result.current.agentTypes).toEqual([]);
    expect(result.current.archetypeIds).toEqual([]);
    expect(result.current.displayName.size).toBe(0);
  });
});

// ── useIsMobile ─────────────────────────────────────────────────────────────
describe('useIsMobile', () => {
  const origInnerWidth = window.innerWidth;
  const origMatchMedia = window.matchMedia;

  function stubMatchMedia(changeHandlers: Array<() => void>) {
    Object.defineProperty(window, 'matchMedia', {
      configurable: true,
      writable: true,
      value: (query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addEventListener: (_: string, cb: () => void) => changeHandlers.push(cb),
        removeEventListener: () => {},
        addListener: () => {},
        removeListener: () => {},
        dispatchEvent: () => false,
      }),
    });
  }

  function setWidth(px: number) {
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: px });
  }

  afterEach(() => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: origInnerWidth });
    Object.defineProperty(window, 'matchMedia', { configurable: true, writable: true, value: origMatchMedia });
  });

  it('reports true for a narrow viewport (< 768)', () => {
    stubMatchMedia([]);
    setWidth(500);
    const { result } = renderHook(() => useIsMobile());
    expect(result.current).toBe(true);
  });

  it('reports false for a wide viewport (>= 768)', () => {
    stubMatchMedia([]);
    setWidth(1200);
    const { result } = renderHook(() => useIsMobile());
    expect(result.current).toBe(false);
  });

  it('updates when a matchMedia change fires after a resize', () => {
    const handlers: Array<() => void> = [];
    stubMatchMedia(handlers);
    setWidth(1200);
    const { result } = renderHook(() => useIsMobile());
    expect(result.current).toBe(false);

    // Simulate a resize across the breakpoint then fire the registered handler.
    act(() => {
      setWidth(400);
      handlers.forEach((h) => h());
    });
    expect(result.current).toBe(true);
  });
});
