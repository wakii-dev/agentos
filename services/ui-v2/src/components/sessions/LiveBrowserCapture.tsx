/**
 * Màn chụp trình duyệt trực tiếp (surface /sessions của v1) — dùng hook chung
 * `useBrowserStream` (@/lib/useBrowserStream) + `buildWsUrl` (đã resolve ở caller).
 * KHÔNG tự viết lại WebSocket: hook lo vòng đời socket, vẽ JPEG-frame → canvas,
 * gửi input, scale toạ độ, status, reconnect. Component này chỉ giữ phần chrome
 * riêng của màn chụp: vẽ status lên canvas, forward pointer/keyboard, nút "Lưu phiên".
 *
 * "Lưu phiên" gửi {type:'capture'} qua WS; backend chụp cookie server-side rồi trả
 * {type:'captured', state} — ta forward `state` (cookie thật) lên caller để gọi
 * api.captureSession (persist qua REST /v2). Không stub: state là cookie thật.
 */
import { useCallback, useEffect, useRef } from "react";
import { Check, RotateCw } from "lucide-react";
import {
  STREAM_H as H,
  STREAM_W as W,
  useBrowserStream,
  type BrowserStreamMessage,
} from "@/lib/useBrowserStream";
import { useSelectOverlay } from "@/lib/useSelectOverlay";
import { SelectOverlay } from "@/components/SelectOverlay";

function getCSSVar(name: string): string {
  if (typeof document === "undefined") return "";
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export function LiveBrowserCapture({
  wsUrl,
  targetUrl,
  onCaptured,
}: {
  wsUrl: string;
  targetUrl: string;
  onCaptured: (state: unknown) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  /** Vẽ thông điệp trạng thái căn giữa lên canvas (tiêu đề + dòng phụ). */
  const paintMessage = useCallback((title: string, color: string, subs: string[]) => {
    const ctx = canvasRef.current?.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = getCSSVar("--color-card-2") || "#161618";
    ctx.fillRect(0, 0, W, H);
    ctx.textAlign = "center";
    ctx.fillStyle = color || "#6e6e73";
    ctx.font = "16px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.fillText(title, W / 2, H / 2 - (subs.length ? 12 : 0));
    ctx.fillStyle = getCSSVar("--color-muted") || "#6e6e73";
    ctx.font = "13px -apple-system, BlinkMacSystemFont, sans-serif";
    subs.forEach((s, i) => ctx.fillText(s, W / 2, H / 2 + 14 + i * 22));
  }, []);

  // Overlay `<select>` native cần `send` (hook trả về) nhưng được tham chiếu trong callback của
  // hook → phá vòng phụ thuộc bằng sender ổn định backed-by-ref (giống v1).
  const sendRef = useRef<(msg: BrowserStreamMessage) => void>(() => {});
  const stableSend = useCallback((msg: BrowserStreamMessage) => sendRef.current(msg), []);
  const selectOverlay = useSelectOverlay(stableSend);

  const { status, setStatus, send, scale, reconnect } = useBrowserStream({
    wsUrl,
    canvasRef,
    firstFrameTimeoutMs: 15_000,
    onBeforeConnect: () =>
      paintMessage("Đang kết nối tới phiên trình duyệt…", getCSSVar("--color-muted"), []),
    onFirstFrameTimeout: () =>
      paintMessage("Trình duyệt chưa gửi khung hình.", getCSSVar("--color-status-warn"), [
        "Worker có thể đang khởi động hoặc chưa truy cập được cổng.",
      ]),
    onClose: (code, reason) => {
      selectOverlay.dismiss();
      paintMessage(`Mất kết nối (mã ${code})`, getCSSVar("--color-status-err"), [
        reason || "Worker phiên có thể chưa sẵn sàng.",
      ]);
    },
    onText: (msg: BrowserStreamMessage) => {
      if (selectOverlay.handleMessage(msg)) return; // `select_open` → vẽ overlay
      if (msg.type === "captured") {
        // useBrowserStream giữ callback trong ref (cb) và cập nhật mỗi render, nên
        // gọi trực tiếp onCaptured ở đây luôn dùng bản mới nhất — không cần ref riêng.
        onCaptured((msg as { state?: unknown }).state);
      } else if (msg.type === "status") {
        const phase = String((msg as { phase?: string }).phase ?? "");
        const label =
          phase === "launching"
            ? "Đang khởi động trình duyệt…"
            : phase === "navigating"
              ? "Đang mở trang đăng nhập…"
              : phase === "ready"
                ? "Sẵn sàng."
                : "Đang tải…";
        paintMessage(label, getCSSVar("--color-muted"), []);
      } else if (msg.type === "error") {
        setStatus("disconnected");
        paintMessage("Lỗi từ phiên trình duyệt:", getCSSVar("--color-status-err"), [
          String(msg.message ?? "(không có chi tiết)").slice(0, 80),
        ]);
      }
    },
  });
  useEffect(() => { sendRef.current = send; }, [send]);

  const lastMove = useRef(0);
  const onMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const now = Date.now();
    if (now - lastMove.current < 30) return;
    lastMove.current = now;
    send({ type: "mousemove", ...scale(e) });
  };

  const statusLabel =
    status === "connected" ? "Đã kết nối" : status === "connecting" ? "Đang kết nối…" : "Mất kết nối";

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <span className="min-w-0 truncate text-xs text-muted">{targetUrl}</span>
        <div className="flex items-center gap-2">
          {status === "disconnected" && (
            <button
              type="button"
              onClick={reconnect}
              className="inline-flex items-center gap-1 rounded-lg border border-line bg-card px-3 py-1 text-xs text-ink hover:bg-line-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              <RotateCw className="h-3.5 w-3.5" aria-hidden="true" /> Kết nối lại
            </button>
          )}
          <button
            type="button"
            disabled={status !== "connected"}
            onClick={() => send({ type: "capture" })}
            className="inline-flex items-center gap-1 rounded-lg bg-accent px-3 py-1 text-xs font-semibold text-accent-ink hover:opacity-90 disabled:opacity-50 disabled:pointer-events-none focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <Check className="h-3.5 w-3.5" aria-hidden="true" /> Lưu phiên
          </button>
          <span
            className="rounded-full bg-line-soft px-2.5 py-0.5 text-xs font-medium text-muted"
            role="status"
            aria-live="polite"
          >
            {statusLabel}
          </span>
        </div>
      </div>

      <div className="relative">
        <div className="overflow-hidden rounded-xl border border-line bg-card-2">
          <canvas
            ref={canvasRef}
            width={W}
            height={H}
            tabIndex={0}
            aria-label="Khung trình duyệt trực tiếp — bấm và gõ để đăng nhập"
            className="block h-auto w-full"
            onMouseDown={(e) => {
              // Overlay `<select>` đang mở → click bất kỳ đâu đóng overlay, không forward click lạc.
              if (selectOverlay.overlay) { selectOverlay.dismiss(); return; }
              send({ type: "click", ...scale(e) });
            }}
            onMouseMove={onMouseMove}
            onWheel={(e) => {
              e.preventDefault();
              send({ type: "scroll", ...scale(e), deltaX: e.deltaX, deltaY: e.deltaY });
            }}
            onKeyDown={(e) => {
              e.preventDefault();
              send({ type: "keydown", key: e.key });
            }}
            onClick={() => inputRef.current?.focus()}
          />
        </div>
        <SelectOverlay overlay={selectOverlay.overlay} onPick={selectOverlay.pick} />
      </div>
      {/* Ô nhập ẩn: gõ text được forward qua {type:'type'} (a11y: có aria-label). */}
      <input
        ref={inputRef}
        aria-label="Nhập văn bản vào trình duyệt"
        className="sr-only"
        onChange={(e) => {
          send({ type: "type", text: e.target.value });
          e.target.value = "";
        }}
      />
    </div>
  );
}
