import { fetchEventSource } from '@microsoft/fetch-event-source';
import { authToken } from './authToken'; // TD-0071a: shared bearer accessor

interface SSEOptions {
  url: string;
  // Optional: some consumers only care about connection state, not per-event payloads.
  onMessage?: (event: { event?: string; data: string }) => void;
  onError?: (err: unknown) => void;
  onConnectionStateChange?: (state: 'connected' | 'reconnecting' | 'offline') => void;
  signal?: AbortSignal;
}

// R-08/T-11: Exponential backoff for transient SSE failures.
// Sequence: 1s → 2s → 4s → 8s → 16s → 30s (capped).
const RETRY_DELAYS_MS = [1000, 2000, 4000, 8000, 16000, 30000];
const OFFLINE_THRESHOLD = 3; // emit `offline` after this many consecutive failed retries

// Non-retryable HTTP statuses for SSE open — per @microsoft/fetch-event-source
// recommendation, throw FatalError so the library stops retrying. 429 IS retryable.
class FatalSSEError extends Error {
  constructor(message: string) { super(message); this.name = 'FatalSSEError'; }
}

export function connectSSE({ url, onMessage, onError, onConnectionStateChange, signal }: SSEOptions) {
  // The bearer is read via the shared accessor (TD-0071a); it is stored under
  // `agentops.token`. (Reading a different key here previously meant SSE requests went
  // unauthenticated.)
  const token = authToken() ?? '';
  const ctrl = new AbortController();
  let retryCount = 0;

  if (signal) {
    signal.addEventListener('abort', () => ctrl.abort());
  }

  fetchEventSource(url, {
    headers: { Authorization: `Bearer ${token}` },
    signal: ctrl.signal,
    onopen: async (res) => {
      // Successful (re)connection — reset backoff and announce state.
      if (res.ok && res.headers.get('content-type')?.startsWith('text/event-stream')) {
        if (retryCount > 0) onConnectionStateChange?.('connected');
        retryCount = 0;
        return;
      }
      // Client errors (4xx except 429) are permanent — stop retrying.
      // Per @microsoft/fetch-event-source docs, throwing from onopen + rethrowing
      // from onerror stops the loop. 429 (rate-limited) and 5xx are retryable.
      if (res.status >= 400 && res.status < 500 && res.status !== 429) {
        throw new FatalSSEError(`SSE open failed: ${res.status} ${res.statusText}`);
      }
      throw new Error(`SSE open failed: ${res.status} ${res.statusText}`);
    },
    onmessage(ev) {
      onMessage?.({ event: ev.event, data: ev.data });
    },
    onerror(err) {
      onError?.(err);
      // Fatal — stop retrying entirely (e.g. 401/403/404 from server).
      if (err instanceof FatalSSEError) {
        onConnectionStateChange?.('offline');
        throw err;
      }
      // Pick delay from the backoff ladder; clamp at the last entry.
      const delay = RETRY_DELAYS_MS[Math.min(retryCount, RETRY_DELAYS_MS.length - 1)];
      retryCount += 1;
      if (retryCount >= OFFLINE_THRESHOLD) {
        onConnectionStateChange?.('offline');
      } else {
        onConnectionStateChange?.('reconnecting');
      }
      return delay;
    },
    openWhenHidden: true,
  });

  return () => ctrl.abort();
}
