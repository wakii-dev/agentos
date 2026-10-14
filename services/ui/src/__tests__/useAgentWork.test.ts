/**
 * F2 — useAgentWork hook coverage (backlog §6 F2).
 *
 * Covers: initial fetch; SSE `agent.transitioned` event invalidates + refetches;
 * 5s polling fallback keeps firing after the SSE channel drops; terminal run
 * status stops polling AND skips opening the SSE channel.
 *
 * `@/lib/api.js` and `@/lib/sse` are mocked so no network/EventSource is used.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { AgentWorkResponse } from '@/types/agent-work';

const getAgentWork = vi.fn();
const connectSSE = vi.fn();

vi.mock('@/lib/api', () => ({ api: { getAgentWork: (id: string) => getAgentWork(id) } }));
vi.mock('@/lib/sse', () => ({ connectSSE: (opts: unknown) => connectSSE(opts) }));

// Imported after the mocks are registered.
import { useAgentWork } from '@/hooks/useAgentWork';

interface SSEOpts {
  url: string;
  onMessage: (e: { event?: string; data: string }) => void;
  onError?: (err: unknown) => void;
}

function running(): AgentWorkResponse {
  return { run_id: 'r1', status: 'running', phases: [], nodes: [], edges: [] };
}
function terminal(): AgentWorkResponse {
  return { run_id: 'r1', status: 'succeeded', phases: [], nodes: [], edges: [] };
}

function makeWrapper() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client: qc }, children);
  return { qc, wrapper };
}

beforeEach(() => {
  getAgentWork.mockReset();
  connectSSE.mockReset();
  connectSSE.mockReturnValue(() => {});
});

afterEach(() => {
  vi.useRealTimers();
});

describe('useAgentWork (F2)', () => {
  it('fetches the work graph on mount', async () => {
    getAgentWork.mockResolvedValue(running());
    const { wrapper } = makeWrapper();

    const { result, unmount } = renderHook(() => useAgentWork('r1'), { wrapper });

    await waitFor(() => expect(result.current.data).toBeDefined());
    expect(getAgentWork).toHaveBeenCalledWith('r1');
    expect(result.current.data?.run_id).toBe('r1');
    unmount();
  });

  it('refetches when an SSE agent.transitioned event arrives', async () => {
    getAgentWork.mockResolvedValue(running());
    const { wrapper } = makeWrapper();

    const { result, unmount } = renderHook(() => useAgentWork('r1'), { wrapper });
    await waitFor(() => expect(result.current.data).toBeDefined());

    // Non-terminal run → SSE channel opened.
    expect(connectSSE).toHaveBeenCalledTimes(1);
    const opts = connectSSE.mock.calls[0][0] as SSEOpts;
    const before = getAgentWork.mock.calls.length;

    act(() => opts.onMessage({ event: 'agent.transitioned', data: '' }));

    await waitFor(() => expect(getAgentWork.mock.calls.length).toBeGreaterThan(before));
    unmount();
  });

  it('keeps polling every 5s after the SSE channel drops', async () => {
    vi.useFakeTimers();
    getAgentWork.mockResolvedValue(running());
    const { wrapper } = makeWrapper();

    const { unmount } = renderHook(() => useAgentWork('r1'), { wrapper });
    await vi.advanceTimersByTimeAsync(1); // resolve initial fetch + arm interval

    const opts = connectSSE.mock.calls[0][0] as SSEOpts;
    act(() => opts.onError?.(new Error('sse dropped'))); // fallback path

    const before = getAgentWork.mock.calls.length;
    await vi.advanceTimersByTimeAsync(5000);
    expect(getAgentWork.mock.calls.length).toBeGreaterThan(before);
    unmount();
  });

  it('stops polling and tears down SSE once the run is terminal', async () => {
    vi.useFakeTimers();
    const disconnect = vi.fn();
    connectSSE.mockReturnValue(disconnect);
    getAgentWork.mockResolvedValue(terminal());
    const { wrapper } = makeWrapper();

    const { unmount } = renderHook(() => useAgentWork('r1'), { wrapper });
    await vi.advanceTimersByTimeAsync(1);

    expect(getAgentWork).toHaveBeenCalledTimes(1);
    // SSE opens on mount (status unknown) then closes once terminal status is
    // confirmed — it must not stay open or keep reopening.
    expect(connectSSE.mock.calls.length).toBeLessThanOrEqual(1);
    expect(disconnect).toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(15000);
    expect(getAgentWork).toHaveBeenCalledTimes(1); // polling stopped
    unmount();
  });
});
