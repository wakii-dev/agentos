import { vi } from 'vitest';

const BASE = '/api';

// ── fetch stub ────────────────────────────────────────────────────────────────
type FetchCall = { url: string; init: RequestInit };
let calls: FetchCall[] = [];

/** Stub global fetch to return `body` as JSON (or as a blob when ct is not json). */
export function stubJson(body: unknown, status = 200, contentType = 'application/json') {
  calls = [];
  const f = vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push({ url, init });
    const text = typeof body === 'string' ? body : JSON.stringify(body);
    return new Response(status === 204 ? null : text, {
      status,
      statusText: status === 200 ? 'OK' : 'ERR',
      headers: { 'content-type': contentType },
    });
  });
  vi.stubGlobal('fetch', f);
  return f;
}

/** The single fetch call recorded (most methods make exactly one). */
export function lastCall(): FetchCall {
  return calls[calls.length - 1];
}
export function lastPath(): string {
  return lastCall().url.replace(BASE, '');
}
export function lastMethod(): string {
  return (lastCall().init.method as string) || 'GET';
}
export function lastBody(): unknown {
  const b = lastCall().init.body;
  if (typeof b === 'string') return JSON.parse(b);
  return b;
}
