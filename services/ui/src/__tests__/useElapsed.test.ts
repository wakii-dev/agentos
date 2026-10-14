/**
 * useElapsed (D1) — live stopwatch hook.
 * Covers: mm:ss / h:mm:ss formatting, 1s ticking while running, freeze on
 * terminal, and empty string when there is no start time. Fake timers + a
 * fixed system clock make every assertion deterministic.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useElapsed, formatElapsed } from '@/hooks/useElapsed';

describe('formatElapsed', () => {
  it('formats mm:ss under an hour', () => {
    expect(formatElapsed(0)).toBe('00:00');
    expect(formatElapsed(5)).toBe('00:05');
    expect(formatElapsed(65)).toBe('01:05');
    expect(formatElapsed(3599)).toBe('59:59');
  });

  it('formats h:mm:ss at/over an hour', () => {
    expect(formatElapsed(3600)).toBe('1:00:00');
    expect(formatElapsed(3725)).toBe('1:02:05');
    expect(formatElapsed(36000)).toBe('10:00:00');
  });

  it('clamps negative input to zero', () => {
    expect(formatElapsed(-10)).toBe('00:00');
  });
});

describe('useElapsed', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-06-29T10:00:00.000Z'));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('returns empty string when there is no startedAt', () => {
    const { result } = renderHook(() => useElapsed(null, false));
    expect(result.current).toBe('');
    const undef = renderHook(() => useElapsed(undefined, false));
    expect(undef.result.current).toBe('');
  });

  it('ticks every second while running', () => {
    const started = '2026-06-29T09:59:55.000Z'; // 5s ago
    const { result } = renderHook(() => useElapsed(started, false));
    expect(result.current).toBe('00:05');
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(result.current).toBe('00:06');
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(result.current).toBe('00:10');
  });

  it('freezes (stops ticking) once terminal', () => {
    const started = '2026-06-29T09:59:00.000Z'; // 60s ago
    const { result, rerender } = renderHook(
      ({ term }: { term: boolean }) => useElapsed(started, term),
      { initialProps: { term: false } },
    );
    expect(result.current).toBe('01:00');
    rerender({ term: true });
    const frozen = result.current;
    expect(frozen).toBe('01:00');
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(result.current).toBe(frozen); // no further ticking after terminal
  });

  it('renders h:mm:ss past an hour', () => {
    const started = '2026-06-29T08:30:00.000Z'; // 1h30m ago
    const { result } = renderHook(() => useElapsed(started, false));
    expect(result.current).toBe('1:30:00');
  });

  it('does not tick when starting already terminal', () => {
    const started = '2026-06-29T09:58:00.000Z'; // 120s ago
    const { result } = renderHook(() => useElapsed(started, true));
    expect(result.current).toBe('02:00');
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(result.current).toBe('02:00');
  });
});
