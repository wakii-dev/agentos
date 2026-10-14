import { useCallback, useEffect, useRef, useState } from "react";

/** Kích thước screencast (CDP pin viewport). */
export const STREAM_W = 1280;
export const STREAM_H = 720;

export type StreamStatus = "connecting" | "connected" | "disconnected";

export interface BrowserStreamMessage {
  type?: string;
  [k: string]: unknown;
}

interface UseBrowserStreamOptions {
  wsUrl: string | null;
  canvasRef: React.RefObject<HTMLCanvasElement | null>;
  connectKey?: number;
  firstFrameTimeoutMs?: number;
  onBeforeConnect?: () => void;
  onOpen?: () => void;
  onFirstFrameTimeout?: () => void;
  onText?: (msg: BrowserStreamMessage) => void;
  onClose?: (code: number, reason: string) => void;
  onError?: () => void;
}

/**
 * Luồng screencast trình duyệt trực tiếp — core dùng chung cho màn chụp phiên
 * (Phiên) và studio dạy portal (Record). Sở hữu đúng phần cơ chế giống nhau: vòng
 * đời WebSocket, vẽ JPEG-frame → <canvas>, gửi input, scale toạ độ, status, reconnect,
 * bỏ qua ping keepalive. Phần lane-specific để ở consumer qua callback (đọc qua ref
 * nên re-render không dựng lại socket). Port từ v1 (infra, zero-dep).
 */
export function useBrowserStream({
  wsUrl, canvasRef, connectKey = 0, firstFrameTimeoutMs,
  onBeforeConnect, onOpen, onFirstFrameTimeout, onText, onClose, onError,
}: UseBrowserStreamOptions) {
  const wsRef = useRef<WebSocket | null>(null);
  const firstFrameTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const gotFirstFrameRef = useRef(false);
  const [status, setStatus] = useState<StreamStatus>(wsUrl ? "connecting" : "disconnected");
  const [reconnectNonce, setReconnectNonce] = useState(0);

  const cb = useRef({ onBeforeConnect, onOpen, onFirstFrameTimeout, onText, onClose, onError });
  useEffect(() => {
    cb.current = { onBeforeConnect, onOpen, onFirstFrameTimeout, onText, onClose, onError };
  }, [onBeforeConnect, onOpen, onFirstFrameTimeout, onText, onClose, onError]);

  const send = useCallback((msg: BrowserStreamMessage) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
  }, []);

  const scale = useCallback((e: React.MouseEvent<HTMLCanvasElement>) => {
    const el = canvasRef.current;
    if (!el) return { x: 0, y: 0 };
    const r = el.getBoundingClientRect();
    return {
      x: Math.round(((e.clientX - r.left) * STREAM_W) / r.width),
      y: Math.round(((e.clientY - r.top) * STREAM_H) / r.height),
    };
  }, [canvasRef]);

  const reconnect = useCallback(() => {
    setStatus("connecting");
    setReconnectNonce((n) => n + 1);
  }, []);

  const disconnect = useCallback(() => {
    wsRef.current?.close();
  }, []);

  useEffect(() => {
    if (!wsUrl) return;
    cb.current.onBeforeConnect?.();
    setStatus("connecting");
    gotFirstFrameRef.current = false;

    const ws = new WebSocket(wsUrl);
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    const clearFirstFrameTimer = () => {
      if (firstFrameTimerRef.current) {
        clearTimeout(firstFrameTimerRef.current);
        firstFrameTimerRef.current = null;
      }
    };
    const armFirstFrameTimer = () => {
      if (!firstFrameTimeoutMs || gotFirstFrameRef.current) return;
      clearFirstFrameTimer();
      firstFrameTimerRef.current = setTimeout(() => cb.current.onFirstFrameTimeout?.(), firstFrameTimeoutMs);
    };

    ws.onopen = () => { setStatus("connected"); cb.current.onOpen?.(); armFirstFrameTimer(); };
    ws.onclose = (e) => { setStatus("disconnected"); cb.current.onClose?.(e.code, e.reason); };
    ws.onerror = () => { setStatus("disconnected"); cb.current.onError?.(); };
    ws.onmessage = (e) => {
      if (typeof e.data === "string") {
        let msg: BrowserStreamMessage;
        try { msg = JSON.parse(e.data); } catch { return; }
        armFirstFrameTimer();
        if (msg.type === "ping") return;
        cb.current.onText?.(msg);
      } else {
        clearFirstFrameTimer();
        gotFirstFrameRef.current = true;
        const blob = new Blob([e.data], { type: "image/jpeg" });
        const img = new Image();
        img.onload = () => {
          const ctx = canvasRef.current?.getContext("2d");
          if (ctx) ctx.drawImage(img, 0, 0, STREAM_W, STREAM_H);
          URL.revokeObjectURL(img.src);
        };
        img.src = URL.createObjectURL(blob);
      }
    };

    return () => { clearFirstFrameTimer(); ws.close(); wsRef.current = null; };
  }, [wsUrl, connectKey, reconnectNonce, firstFrameTimeoutMs, canvasRef]);

  return { status, setStatus, send, scale, reconnect, disconnect };
}
