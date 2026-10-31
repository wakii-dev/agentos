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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  connecting: { id: "work.sessions.capture.connecting", defaultMessage: "Đang kết nối tới phiên trình duyệt…", description: "Thông điệp vẽ trên khung khi đang kết nối tới trình duyệt" },
  noFrame: { id: "work.sessions.capture.no-frame", defaultMessage: "Trình duyệt chưa gửi khung hình.", description: "Khi trình duyệt chưa gửi khung hình nào sau thời gian chờ" },
  noFrameHint: { id: "work.sessions.capture.no-frame-hint", defaultMessage: "Worker có thể đang khởi động hoặc chưa truy cập được cổng.", description: "Dòng phụ: dịch vụ trình duyệt có thể đang khởi động hoặc không tới được cổng" },
  lost: { id: "work.sessions.capture.lost", defaultMessage: "Mất kết nối (mã {code})", description: "Mất kết nối WebSocket; {code} là mã đóng" },
  lostHint: { id: "work.sessions.capture.lost-hint", defaultMessage: "Worker phiên có thể chưa sẵn sàng.", description: "Dòng phụ khi mất kết nối mà máy chủ không nêu lý do" },
  launching: { id: "work.sessions.capture.launching", defaultMessage: "Đang khởi động trình duyệt…", description: "Trạng thái: đang khởi động trình duyệt" },
  navigating: { id: "work.sessions.capture.navigating", defaultMessage: "Đang mở trang đăng nhập…", description: "Trạng thái: đang mở trang đăng nhập" },
  ready: { id: "work.sessions.capture.ready", defaultMessage: "Sẵn sàng.", description: "Trạng thái: trình duyệt sẵn sàng" },
  loading: { id: "work.sessions.capture.loading", defaultMessage: "Đang tải…", description: "Trạng thái: đang tải" },
  remoteError: { id: "work.sessions.capture.remote-error", defaultMessage: "Lỗi từ phiên trình duyệt:", description: "Tiêu đề khi phiên trình duyệt báo lỗi (chi tiết ở dòng dưới)" },
  noDetail: { id: "work.sessions.capture.no-detail", defaultMessage: "(không có chi tiết)", description: "Khi lỗi không kèm chi tiết" },
  connected: { id: "work.sessions.capture.connected", defaultMessage: "Đã kết nối", description: "Nhãn trạng thái kết nối: đã kết nối" },
  connectingShort: { id: "work.sessions.capture.connecting-short", defaultMessage: "Đang kết nối…", description: "Nhãn trạng thái kết nối: đang kết nối" },
  disconnected: { id: "work.sessions.capture.disconnected", defaultMessage: "Mất kết nối", description: "Nhãn trạng thái kết nối: mất kết nối" },
  reconnect: { id: "work.sessions.capture.reconnect", defaultMessage: "Kết nối lại", description: "Nút kết nối lại trình duyệt" },
  save: { id: "work.sessions.capture.save", defaultMessage: "Lưu phiên", description: "Nút chụp và lưu phiên đăng nhập" },
  canvasAria: { id: "work.sessions.capture.canvas-aria", defaultMessage: "Khung trình duyệt trực tiếp — bấm và gõ để đăng nhập", description: "aria-label khung trình duyệt trực tiếp" },
  inputAria: { id: "work.sessions.capture.input-aria", defaultMessage: "Nhập văn bản vào trình duyệt", description: "aria-label ô nhập ẩn chuyển chữ vào trình duyệt" },
});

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
      paintMessage(t(MSG.connecting), getCSSVar("--color-muted"), []),
    onFirstFrameTimeout: () =>
      paintMessage(t(MSG.noFrame), getCSSVar("--color-status-warn"), [
        t(MSG.noFrameHint),
      ]),
    onClose: (code, reason) => {
      selectOverlay.dismiss();
      paintMessage(t(MSG.lost, { code }), getCSSVar("--color-status-err"), [
        reason || t(MSG.lostHint),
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
            ? t(MSG.launching)
            : phase === "navigating"
              ? t(MSG.navigating)
              : phase === "ready"
                ? t(MSG.ready)
                : t(MSG.loading);
        paintMessage(label, getCSSVar("--color-muted"), []);
      } else if (msg.type === "error") {
        setStatus("disconnected");
        paintMessage(t(MSG.remoteError), getCSSVar("--color-status-err"), [
          String(msg.message ?? t(MSG.noDetail)).slice(0, 80),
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
    t(status === "connected" ? MSG.connected : status === "connecting" ? MSG.connectingShort : MSG.disconnected);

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
              <RotateCw className="h-3.5 w-3.5" aria-hidden="true" /> {t(MSG.reconnect)}
            </button>
          )}
          <button
            type="button"
            disabled={status !== "connected"}
            onClick={() => send({ type: "capture" })}
            className="inline-flex items-center gap-1 rounded-lg bg-accent px-3 py-1 text-xs font-semibold text-accent-ink hover:opacity-90 disabled:opacity-50 disabled:pointer-events-none focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <Check className="h-3.5 w-3.5" aria-hidden="true" /> {t(MSG.save)}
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
            aria-label={t(MSG.canvasAria)}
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
        aria-label={t(MSG.inputAria)}
        className="sr-only"
        onChange={(e) => {
          send({ type: "type", text: e.target.value });
          e.target.value = "";
        }}
      />
    </div>
  );
}
