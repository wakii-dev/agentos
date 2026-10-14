/**
 * useBuilderKinds — module-cache hook covering the builder palette kinds
 * (`GET /builder/kinds`, sot-closeout A1).
 *
 * Exercises: initial fetch → live list; the module-level cache (a second mount
 * sees the cached value with no re-fetch); the defensive "only adopt non-empty
 * arrays" guard (empty payload → fallback); and the catch → fallback path when
 * the endpoint throws. `__resetBuilderKindsCache` clears the process memo
 * between tests so each sees a fresh load.
 *
 * `@/lib/api` is mocked (no network). No rendering — `renderHook` only.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';

const { getBuilderKinds } = vi.hoisted(() => ({ getBuilderKinds: vi.fn() }));
vi.mock('@/lib/api', () => ({ api: { getBuilderKinds } }));

import {
  useBuilderKinds,
  __resetBuilderKindsCache,
  FALLBACK_OP_KINDS,
  FALLBACK_AC_KINDS,
  FALLBACK_STEP_TYPES,
} from '@/hooks/useBuilderKinds';

beforeEach(() => {
  getBuilderKinds.mockReset();
  __resetBuilderKindsCache();
});

describe('useBuilderKinds', () => {
  it('starts in loading and resolves the live API list', async () => {
    getBuilderKinds.mockResolvedValue({
      op_kinds: ['merge', 'fetch'],
      ac_kinds: ['no_nulls'],
      step_types: ['fetch', 'transform'],
    });

    const { result } = renderHook(() => useBuilderKinds());
    // Fresh (cache cleared) → starts loading.
    expect(result.current.loading).toBe(true);

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.op_kinds).toEqual(['merge', 'fetch']);
    expect(result.current.ac_kinds).toEqual(['no_nulls']);
    expect(result.current.step_types).toEqual(['fetch', 'transform']);
    expect(getBuilderKinds).toHaveBeenCalledTimes(1);
  });

  it('serves a second mount from the module cache without re-fetching', async () => {
    getBuilderKinds.mockResolvedValue({
      op_kinds: ['merge'], ac_kinds: ['no_nulls'], step_types: ['fetch'],
    });

    const first = renderHook(() => useBuilderKinds());
    await waitFor(() => expect(first.result.current.loading).toBe(false));
    expect(getBuilderKinds).toHaveBeenCalledTimes(1);

    // Second mount: cache is warm → no loading flash, no extra fetch.
    const second = renderHook(() => useBuilderKinds());
    expect(second.result.current.loading).toBe(false);
    expect(second.result.current.op_kinds).toEqual(['merge']);
    expect(getBuilderKinds).toHaveBeenCalledTimes(1);
  });

  it('keeps the fallback when the payload has EMPTY arrays (never blanks the palette)', async () => {
    getBuilderKinds.mockResolvedValue({ op_kinds: [], ac_kinds: [], step_types: [] });

    const { result } = renderHook(() => useBuilderKinds());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.op_kinds).toEqual([...FALLBACK_OP_KINDS]);
    expect(result.current.ac_kinds).toEqual([...FALLBACK_AC_KINDS]);
    expect(result.current.step_types).toEqual([...FALLBACK_STEP_TYPES]);
  });

  it('adopts a partial payload per-field (non-empty wins, empty falls back)', async () => {
    getBuilderKinds.mockResolvedValue({
      op_kinds: ['merge', 'aggregate'],
      ac_kinds: [], // empty → fallback
      step_types: ['detect'],
    });

    const { result } = renderHook(() => useBuilderKinds());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.op_kinds).toEqual(['merge', 'aggregate']);
    expect(result.current.ac_kinds).toEqual([...FALLBACK_AC_KINDS]);
    expect(result.current.step_types).toEqual(['detect']);
  });

  it('degrades to the full fallback when the endpoint throws', async () => {
    getBuilderKinds.mockRejectedValue(new Error('502 unreachable'));

    const { result } = renderHook(() => useBuilderKinds());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.op_kinds).toEqual([...FALLBACK_OP_KINDS]);
    expect(result.current.ac_kinds).toEqual([...FALLBACK_AC_KINDS]);
    expect(result.current.step_types).toEqual([...FALLBACK_STEP_TYPES]);
  });

  it('exposes the documented fallback constants', () => {
    expect(FALLBACK_OP_KINDS).toContain('merge');
    expect(FALLBACK_AC_KINDS).toContain('output_schema');
    expect(FALLBACK_STEP_TYPES).toContain('transform');
  });
});
