import { useCallback, useEffect, useRef, useState } from 'react';

/** Remote screencast frame size (CDP screencast is pinned to this viewport). */
export const STREAM_W = 1280;
export const STREAM_H = 720;

export type StreamStatus = 'connecting' | 'connected' | 'disconnected';

export interface BrowserStreamMessage {
  type?: string;
  [k: string]: unknown;
}

interface UseBrowserStreamOptions {
  /** WS URL to connect to, or `null` to stay idle (the recording studio before "start"). */
  wsUrl: string | null;
  /** Canvas the JPEG frames paint into. */
  canvasRef: React.RefObject<HTMLCanvasElement | null>;
  /**
   * Bump to force a fresh connection even when `wsUrl` is unchanged — the recording studio's
   * re-record reuses the same `ws_url` string, so a value change alone wouldn't re-fire the
   * connect effect. (Independent of the built-in `reconnect()` nonce.)
   */
  connectKey?: number;
  /** Paint a "no frames yet" hint if no binary frame arrives within N ms of open (optional). */
  firstFrameTimeoutMs?: number;
  /** Fires synchronously just before the WS is created (e.g. paint a "connecting" placeholder). */
  onBeforeConnect?: () => void;
  /** Fires when the socket opens (e.g. flip a lane-specific lifecycle status to 'connected'). */
  onOpen?: () => void;
  /** Fires if `firstFrameTimeoutMs` elapses with no frame. */
  onFirstFrameTimeout?: () => void;
  /** Fires for every inbound text message except `ping` (select_open / captured / error / step…). */
  onText?: (msg: BrowserStreamMessage) => void;
  /** Fires on socket close with the close code + reason (lane-specific: disconnect paint / 4010). */
  onClose?: (code: number, reason: string) => void;
  /** Fires on socket error. */
  onError?: () => void;
}

/**
 * The shared live-browser screencast stream — one core for the /sessions capture surface
 * (`LiveBrowserCapture`) and the recording teach studio (`RecordingStudio`).
 *
 * Owns ONLY the genuinely-identical mechanism: the WebSocket lifecycle, JPEG-frame → `<canvas>`
 * paint, input `send`, viewport `scale`, status, reconnect, the optional first-frame timeout, and
 * ignoring server `ping` keepalives. Everything lane-specific (status-text painting, the recorder
 * step list, the close-code-4010 re-record banner, the "Lưu phiên" capture, the native-`<select>`
 * overlay) stays in the consumer via the callbacks above — so this is a shared core, not a
 * fork-by-mode mega-hook. Callbacks are read through refs, so re-rendering with new closures does
 * NOT tear down and rebuild the socket.
 */
export function useBrowserStream({
  wsUrl,
  canvasRef,
  connectKey = 0,
  firstFrameTimeoutMs,
  onBeforeConnect,
  onOpen,
  onFirstFrameTimeout,
  onText,
  onClose,
  onError,
}: UseBrowserStreamOptions) {
  const wsRef = useRef<WebSocket | null>(null);
  const firstFrameTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Once the first binary frame paints, the "no frames yet" countdown is retired for
  // good — later server text frames (keepalive pings) must NOT re-arm it.
  const gotFirstFrameRef = useRef(false);
  const [status, setStatus] = useState<StreamStatus>(wsUrl ? 'connecting' : 'disconnected');
  const [reconnectNonce, setReconnectNonce] = useState(0);

  // Keep callbacks in refs so the connect effect doesn't depend on (and re-fire for) them.
  const cb = useRef({ onBeforeConnect, onOpen, onFirstFrameTimeout, onText, onClose, onError });
  useEffect(() => {
    cb.current = { onBeforeConnect, onOpen, onFirstFrameTimeout, onText, onClose, onError };
  }, [onBeforeConnect, onOpen, onFirstFrameTimeout, onText, onClose, onError]);

  const send = useCallback((msg: BrowserStreamMessage) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
  }, []);

  /** Convert a canvas mouse event to remote (1280×720) coordinates. */
  const scale = useCallback((e: React.MouseEvent<HTMLCanvasElement>) => {
    const el = canvasRef.current;
    if (!el) return { x: 0, y: 0 };
    const r = el.getBoundingClientRect();
    return {
      x: Math.round((e.clientX - r.left) * STREAM_W / r.width),
      y: Math.round((e.clientY - r.top) * STREAM_H / r.height),
    };
  }, [canvasRef]);

  const reconnect = useCallback(() => {
    setStatus('connecting');
    setReconnectNonce((n) => n + 1);
  }, []);

  /** Close the current socket now (e.g. on a user-initiated stop), without auto-reconnecting. */
  const disconnect = useCallback(() => {
    wsRef.current?.close();
  }, []);

  useEffect(() => {
    if (!wsUrl) return;
    cb.current.onBeforeConnect?.();
    setStatus('connecting');
    gotFirstFrameRef.current = false;

    const ws = new WebSocket(wsUrl);
    ws.binaryType = 'arraybuffer';
    wsRef.current = ws;

    const clearFirstFrameTimer = () => {
      if (firstFrameTimerRef.current) {
        clearTimeout(firstFrameTimerRef.current);
        firstFrameTimerRef.current = null;
      }
    };

    // (Re)start the "no frames yet" countdown. Called on open and re-armed by every
    // inbound server text frame (keepalive ping / status-progress), so the timeout
    // fires only on TOTAL silence — a wedged worker — not while a slow cold-launch +
    // navigation is legitimately streaming progress. Inert once the first frame paints.
    const armFirstFrameTimer = () => {
      if (!firstFrameTimeoutMs || gotFirstFrameRef.current) return;
      clearFirstFrameTimer();
      firstFrameTimerRef.current = setTimeout(() => {
        cb.current.onFirstFrameTimeout?.();
      }, firstFrameTimeoutMs);
    };

    ws.onopen = () => {
      setStatus('connected');
      cb.current.onOpen?.();
      armFirstFrameTimer();
    };

    ws.onclose = (e: CloseEvent) => {
      setStatus('disconnected');
      cb.current.onClose?.(e.code, e.reason);
    };

    ws.onerror = () => {
      setStatus('disconnected');
      cb.current.onError?.();
    };

    ws.onmessage = (e: MessageEvent) => {
      if (typeof e.data === 'string') {
        let msg: BrowserStreamMessage;
        try {
          msg = JSON.parse(e.data);
        } catch {
          return;
        }
        // Any server text frame proves the worker is alive and working (a keepalive
        // ping or a status-progress frame), so push the first-frame countdown back
        // rather than let a slow-but-healthy boot trip the false "no frames" warning.
        armFirstFrameTimer();
        if (msg.type === 'ping') return; // server keepalive — ignore (timer already reset)
        cb.current.onText?.(msg);
      } else {
        clearFirstFrameTimer();
        gotFirstFrameRef.current = true;
        const blob = new Blob([e.data], { type: 'image/jpeg' });
        const img = new Image();
        img.onload = () => {
          const ctx = canvasRef.current?.getContext('2d');
          if (ctx) ctx.drawImage(img, 0, 0, STREAM_W, STREAM_H);
          URL.revokeObjectURL(img.src);
        };
        img.src = URL.createObjectURL(blob);
      }
    };

    return () => {
      clearFirstFrameTimer();
      ws.close();
      wsRef.current = null;
    };
  }, [wsUrl, connectKey, reconnectNonce, firstFrameTimeoutMs, canvasRef]);

  // `setStatus` is exposed so a consumer can reflect a lane-specific terminal signal that the
  // socket events don't (e.g. LiveBrowserCapture flips to 'disconnected' on a `{type:'error'}`
  // text frame before the socket actually closes).
  return { status, setStatus, send, scale, reconnect, disconnect };
}
