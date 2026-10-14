import { useEffect, useRef, useCallback } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { connectSSE } from '@/lib/sse';

interface UseSSEOptions {
  url: string;
  queryKeys: string[][];
  enabled?: boolean;
  fallbackInterval?: number;
}

/**
 * SSE hook with exponential reconnect + polling fallback.
 * Per dossier R1: backend SSE endpoints may not exist yet.
 * Falls back to queryClient refetch if SSE fails 3 times.
 */
export function useSSE({ url, queryKeys, enabled = true, fallbackInterval = 10_000 }: UseSSEOptions) {
  const queryClient = useQueryClient();
  const retriesRef = useRef(0);
  const modeRef = useRef<'sse' | 'polling'>('sse');

  const invalidate = useCallback(() => {
    queryKeys.forEach((key) => {
      queryClient.invalidateQueries({ queryKey: key, refetchType: 'active' });
    });
  }, [queryClient, queryKeys]);

  useEffect(() => {
    if (!enabled) return;

    let cleanup: (() => void) | undefined;
    let pollTimer: ReturnType<typeof setInterval> | undefined;

    function startSSE() {
      cleanup = connectSSE({
        url,
        onMessage() {
          retriesRef.current = 0;
          invalidate();
        },
        onError() {
          retriesRef.current += 1;
          if (retriesRef.current >= 3) {
            modeRef.current = 'polling';
            cleanup?.();
            startPolling();
          }
        },
      });
    }

    function startPolling() {
      pollTimer = setInterval(invalidate, fallbackInterval);
    }

    startSSE();

    return () => {
      cleanup?.();
      if (pollTimer) clearInterval(pollTimer);
    };
  }, [url, enabled, invalidate, fallbackInterval]);

  return { mode: modeRef.current };
}
