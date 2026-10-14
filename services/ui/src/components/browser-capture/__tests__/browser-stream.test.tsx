import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useRef } from 'react';
import { useBrowserStream, type BrowserStreamMessage } from '../useBrowserStream';
import { useSelectOverlay } from '../useSelectOverlay';

// A WebSocket stand-in the tests drive by hand (mirrors RecordingStudio.test.tsx).
class MockWebSocket {
  static instances: MockWebSocket[] = [];
  static OPEN = 1;
  binaryType = 'arraybuffer';
  readyState = 1;
  url: string;
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: unknown }) => void) | null = null;
  onclose: ((e: { code: number; reason?: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  close = vi.fn();
  send = vi.fn();
  constructor(url: string) { this.url = url; MockWebSocket.instances.push(this); }
}

interface HarnessProps {
  wsUrl: string | null;
  connectKey?: number;
  firstFrameTimeoutMs?: number;
  onText?: (m: BrowserStreamMessage) => void;
  onOpen?: () => void;
  onClose?: (code: number, reason: string) => void;
  onFirstFrameTimeout?: () => void;
}

function useHarness(props: HarnessProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  return useBrowserStream({ canvasRef, ...props });
}

describe('useBrowserStream', () => {
  beforeEach(() => {
    MockWebSocket.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocket);
  });

  it('does NOT connect while wsUrl is null, connects once it is set', () => {
    const { rerender } = renderHook((p: HarnessProps) => useHarness(p), {
      initialProps: { wsUrl: null, connectKey: 0 } as HarnessProps,
    });
    expect(MockWebSocket.instances.length).toBe(0);
    rerender({ wsUrl: 'ws://x/1', connectKey: 1 });
    expect(MockWebSocket.instances.length).toBe(1);
    expect(MockWebSocket.instances[0].url).toBe('ws://x/1');
  });

  it('forwards text messages to onText and ignores ping keepalives', () => {
    const onText = vi.fn();
    renderHook(() => useHarness({ wsUrl: 'ws://x/1', connectKey: 1, onText }));
    const ws = MockWebSocket.instances[0];
    act(() => { ws.onmessage?.({ data: JSON.stringify({ type: 'select_open', rect: {}, options: [] }) }); });
    act(() => { ws.onmessage?.({ data: JSON.stringify({ type: 'ping' }) }); });
    act(() => { ws.onmessage?.({ data: JSON.stringify({ type: 'step', step: { seq: 0 } }) }); });
    expect(onText).toHaveBeenCalledTimes(2); // ping dropped
    expect(onText).toHaveBeenCalledWith(expect.objectContaining({ type: 'select_open' }));
    expect(onText).toHaveBeenCalledWith(expect.objectContaining({ type: 'step' }));
  });

  it('reflects status and reports the close code to onClose', () => {
    const onOpen = vi.fn();
    const onClose = vi.fn();
    const { result } = renderHook(() => useHarness({ wsUrl: 'ws://x/1', connectKey: 1, onOpen, onClose }));
    const ws = MockWebSocket.instances[0];
    act(() => { ws.onopen?.(); });
    expect(result.current.status).toBe('connected');
    expect(onOpen).toHaveBeenCalledTimes(1);
    act(() => { ws.onclose?.({ code: 4010, reason: 'lost' }); });
    expect(result.current.status).toBe('disconnected');
    expect(onClose).toHaveBeenCalledWith(4010, 'lost');
  });

  it('reconnects on a connectKey bump even when wsUrl is unchanged (re-record)', () => {
    const { rerender } = renderHook((p: HarnessProps) => useHarness(p), {
      initialProps: { wsUrl: 'ws://x/1', connectKey: 1 } as HarnessProps,
    });
    expect(MockWebSocket.instances.length).toBe(1);
    rerender({ wsUrl: 'ws://x/1', connectKey: 2 });
    expect(MockWebSocket.instances.length).toBe(2);
    expect(MockWebSocket.instances[0].close).toHaveBeenCalled(); // old socket torn down
  });

  it('send() serializes to the open socket', () => {
    const { result } = renderHook(() => useHarness({ wsUrl: 'ws://x/1', connectKey: 1 }));
    const ws = MockWebSocket.instances[0];
    act(() => { ws.onopen?.(); });
    act(() => { result.current.send({ type: 'click', x: 1, y: 2 }); });
    expect(ws.send).toHaveBeenCalledWith(JSON.stringify({ type: 'click', x: 1, y: 2 }));
  });

  it('fires onFirstFrameTimeout after firstFrameTimeoutMs of total silence', () => {
    vi.useFakeTimers();
    try {
      const onFirstFrameTimeout = vi.fn();
      renderHook(() => useHarness({ wsUrl: 'ws://x/1', connectKey: 1, firstFrameTimeoutMs: 1000, onFirstFrameTimeout }));
      const ws = MockWebSocket.instances[0];
      act(() => { ws.onopen?.(); });
      act(() => { vi.advanceTimersByTime(999); });
      expect(onFirstFrameTimeout).not.toHaveBeenCalled();
      act(() => { vi.advanceTimersByTime(1); });
      expect(onFirstFrameTimeout).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it('re-arms the first-frame countdown on every server text frame (ping/status) — a slow boot never false-alarms', () => {
    vi.useFakeTimers();
    try {
      const onFirstFrameTimeout = vi.fn();
      renderHook(() => useHarness({ wsUrl: 'ws://x/1', connectKey: 1, firstFrameTimeoutMs: 1000, onFirstFrameTimeout }));
      const ws = MockWebSocket.instances[0];
      act(() => { ws.onopen?.(); });
      // Heartbeat + status frames keep arriving under the 1000ms deadline → timer keeps resetting.
      act(() => { vi.advanceTimersByTime(800); ws.onmessage?.({ data: JSON.stringify({ type: 'ping' }) }); });
      act(() => { vi.advanceTimersByTime(800); ws.onmessage?.({ data: JSON.stringify({ type: 'status', phase: 'navigating' }) }); });
      act(() => { vi.advanceTimersByTime(800); });
      expect(onFirstFrameTimeout).not.toHaveBeenCalled(); // 2400ms elapsed, but never 1000ms of silence
      // Now the worker goes silent → the countdown finally elapses.
      act(() => { vi.advanceTimersByTime(1000); });
      expect(onFirstFrameTimeout).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it('retires the countdown after the first binary frame — later text frames do not re-arm it', () => {
    vi.useFakeTimers();
    const realCreate = (globalThis.URL as { createObjectURL?: unknown }).createObjectURL;
    const realRevoke = (globalThis.URL as { revokeObjectURL?: unknown }).revokeObjectURL;
    (globalThis.URL as unknown as { createObjectURL: () => string }).createObjectURL = () => 'blob:x';
    (globalThis.URL as unknown as { revokeObjectURL: () => void }).revokeObjectURL = () => {};
    const RealImage = (globalThis as { Image?: unknown }).Image;
    (globalThis as unknown as { Image: unknown }).Image = class { onload: (() => void) | null = null; set src(_v: string) {} };
    try {
      const onFirstFrameTimeout = vi.fn();
      renderHook(() => useHarness({ wsUrl: 'ws://x/1', connectKey: 1, firstFrameTimeoutMs: 1000, onFirstFrameTimeout }));
      const ws = MockWebSocket.instances[0];
      act(() => { ws.onopen?.(); });
      act(() => { ws.onmessage?.({ data: new ArrayBuffer(8) }); });            // first frame paints
      act(() => { ws.onmessage?.({ data: JSON.stringify({ type: 'ping' }) }); }); // would re-arm if not retired
      act(() => { vi.advanceTimersByTime(5000); });
      expect(onFirstFrameTimeout).not.toHaveBeenCalled();
    } finally {
      (globalThis.URL as unknown as { createObjectURL: unknown }).createObjectURL = realCreate;
      (globalThis.URL as unknown as { revokeObjectURL: unknown }).revokeObjectURL = realRevoke;
      (globalThis as unknown as { Image: unknown }).Image = RealImage;
      vi.useRealTimers();
    }
  });
});

describe('useSelectOverlay', () => {
  it('opens on select_open, picks (sends + closes), and dismisses', () => {
    const sent: unknown[] = [];
    const { result } = renderHook(() => useSelectOverlay((m) => sent.push(m)));

    let consumed = false;
    act(() => {
      consumed = result.current.handleMessage({
        type: 'select_open',
        options: [{ value: 'a', label: 'A', selected: false }],
        rect: { x: 0, y: 0, width: 10, height: 10 },
      });
    });
    expect(consumed).toBe(true);
    expect(result.current.overlay?.options).toHaveLength(1);

    act(() => { result.current.pick('a'); });
    expect(sent).toEqual([{ type: 'select_option', value: 'a' }]);
    expect(result.current.overlay).toBeNull();
  });

  it('ignores non-select messages and dismiss() clears', () => {
    const { result } = renderHook(() => useSelectOverlay(() => {}));
    let consumed = true;
    act(() => { consumed = result.current.handleMessage({ type: 'step' }); });
    expect(consumed).toBe(false);
    act(() => {
      result.current.handleMessage({ type: 'select_open', options: [], rect: { x: 0, y: 0, width: 1, height: 1 } });
    });
    expect(result.current.overlay).not.toBeNull();
    act(() => { result.current.dismiss(); });
    expect(result.current.overlay).toBeNull();
  });
});
