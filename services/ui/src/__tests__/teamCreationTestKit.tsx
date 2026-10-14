import { render } from '@testing-library/react';
import { vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { IntlProvider } from 'react-intl';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';
import { connectSSE } from '@/lib/sse';
import TeamCreation from '@/pages-next/TeamCreation';

// ─── Shared, MOCK-FREE test helpers for the TeamCreation spec family ─────────
// NOTE: do NOT place `vi.mock('@/lib/api', …)` / `vi.mock('@/lib/sse', …)` here.
// Vitest hoists `vi.mock(…)` to the TOP of the importing spec file and runs it
// BEFORE imports, so the factories must live inline in each spec (see the specs).
// These helpers only READ the (spec-installed) mocks — e.g. lastSSEOnMessage reads
// connectSSE.mock.calls — which resolves to the per-file mock at call time.

// Pull the onMessage handler the page registered with connectSSE so a test can
// drive server-sent events (trial progress, draft_updated) synchronously.
export function lastSSEOnMessage(): ((ev: { event?: string; data: string }) => void) | undefined {
  const calls = (connectSSE as ReturnType<typeof vi.fn>).mock.calls;
  for (let i = calls.length - 1; i >= 0; i--) {
    const opts = calls[i]?.[0] as { onMessage?: (ev: { event?: string; data: string }) => void } | undefined;
    if (opts?.onMessage) return opts.onMessage;
  }
  return undefined;
}

// Build an SSE frame EXACTLY as the server sends it on the session topic: the
// `data:` field carries the FULL ADR-0005 bus envelope {event, data, ts} — see
// services/api/sse_drain.py drain_subscription. Faking the bare inner payload
// here would mask a wire-shape regression (the FE must unwrap `.data`).
export function busFrame(event: string, data: Record<string, unknown>) {
  return { event, data: JSON.stringify({ event, data, ts: '2026-06-12T00:00:00.000Z' }) };
}

// ─── Helpers ─────────────────────────────────────────────────────────────────

export function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={['/teams/new']}>
          {children}
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

// teams-unified-flow R-01: the binary entry-mode SELECTOR was dropped — a fresh
// /teams/new now opens directly on the single unified step-1 screen (quick-start
// intro + the recruit form). This helper is just `render` now; it is kept as the
// established alias the many step-1 tests call so they read unchanged.
export function renderWizardStart(w: ({ children }: { children: React.ReactNode }) => React.ReactElement = wrapper) {
  return render(<TeamCreation />, { wrapper: w });
}
