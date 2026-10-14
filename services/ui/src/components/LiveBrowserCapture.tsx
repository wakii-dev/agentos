import { useRef, useCallback } from 'react';
import { useIntl } from 'react-intl';
import { RotateCw, Check } from 'lucide-react';
import {
  useBrowserStream,
  STREAM_W as W,
  STREAM_H as H,
  type BrowserStreamMessage,
} from './browser-capture/useBrowserStream';
import { useSelectOverlay } from './browser-capture/useSelectOverlay';
import { buildWsUrl } from '@/lib/runtimeConfig';

interface LiveBrowserCaptureProps {
  sessionId: string;
  token: string;
  targetUrl: string;
  onCaptured?: () => void;
}

/** Resolve a CSS custom property from :root */
function getCSSVar(name: string): string {
  if (typeof document === 'undefined') return '';
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/**
 * Live embedded-browser capture surface (the /sessions session-capture view).
 *
 * The WebSocket screencast + input forwarding + native-`<select>` overlay are the SHARED core
 * (`useBrowserStream` + `useSelectOverlay`, services/ui/src/components/browser-capture/) that the
 * recording teach studio also uses — so a portal login dropdown is selectable here, identically.
 * This component keeps only the /sessions-specific chrome: the status-text canvas painting, the
 * "Lưu phiên" capture finalize, scroll/type input, and the reconnect button.
 */
export default function LiveBrowserCapture({ sessionId, token, targetUrl, onCaptured }: LiveBrowserCaptureProps) {
  const intl = useIntl();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const onCapturedRef = useRef<(() => void) | undefined>(onCaptured);
  onCapturedRef.current = onCaptured;

  // WS endpoint from the runtime-configured base (NOT location.host) so a multi-pod /
  // split-domain deploy connects the live-capture socket to the right service.
  const wsUrl = buildWsUrl(`/sessions/${sessionId}/browser?token=${token}`);

  /** Paint a centred status message (title + optional stacked subtitle lines) onto the canvas. */
  const paintMessage = useCallback((title: string, titleColor: string, titleSize: number, subs: string[]) => {
    const ctx = canvasRef.current?.getContext('2d');
    if (!ctx) return;
    ctx.fillStyle = getCSSVar('--color-canvas-dark');
    ctx.fillRect(0, 0, W, H);
    ctx.textAlign = 'center';
    ctx.fillStyle = titleColor;
    ctx.font = `${titleSize}px -apple-system, BlinkMacSystemFont, sans-serif`;
    ctx.fillText(title, W / 2, H / 2 - (subs.length ? 12 : 0));
    ctx.fillStyle = getCSSVar('--color-text-secondary');
    ctx.font = '13px -apple-system, BlinkMacSystemFont, sans-serif';
    subs.forEach((s, i) => ctx.fillText(s, W / 2, H / 2 + 14 + i * 22));
  }, []);

  // `selectOverlay` is referenced inside the stream callbacks below but needs `send` (which the
  // stream returns). Break the cycle with a stable sender backed by a ref, so the overlay can be
  // declared first and the callbacks can close over it without a temporal-dead-zone forward ref.
  const sendRef = useRef<(msg: BrowserStreamMessage) => void>(() => {});
  const stableSend = useCallback((msg: BrowserStreamMessage) => sendRef.current(msg), []);
  const selectOverlay = useSelectOverlay(stableSend);

  const { status, setStatus, send, scale, reconnect } = useBrowserStream({
    wsUrl,
    canvasRef,
    firstFrameTimeoutMs: 15_000,
    onBeforeConnect: () => paintMessage(
      intl.formatMessage({ id: 'browser_view.status.connecting', defaultMessage: 'Connecting to browser session…' }),
      getCSSVar('--color-text-muted'), 16, [],
    ),
    onFirstFrameTimeout: () => paintMessage(
      intl.formatMessage({ id: 'browser_view.no_frames', defaultMessage: 'Server browser has not sent any frames yet.' }),
      getCSSVar('--color-status-warn'), 16,
      [
        intl.formatMessage({ id: 'browser_view.no_frames_hint', defaultMessage: 'Playwright worker may still be initializing or cannot reach the target port.' }),
        intl.formatMessage({ id: 'browser_view.no_frames_contact', defaultMessage: 'Contact Platform Eng to investigate.' }),
      ],
    ),
    onClose: (code, reason) => {
      selectOverlay.dismiss();
      paintMessage(
        intl.formatMessage({ id: 'browser_view.disconnected', defaultMessage: 'Disconnected (code {code})' }, { code }),
        getCSSVar('--color-status-err'), 16,
        [reason || intl.formatMessage({ id: 'browser_view.disconnected_hint', defaultMessage: 'Session worker may not be ready yet.' })],
      );
    },
    onText: (msg: BrowserStreamMessage) => {
      if (selectOverlay.handleMessage(msg)) return;
      if (msg.type === 'captured') {
        onCapturedRef.current?.();
      } else if (msg.type === 'status') {
        // BE boot-progress (launching → navigating → ready): a soft, MUTED note so a slow
        // cold-launch + navigation reads as "đang tải" — not the alarming red disconnect /
        // no-frames warning. The live frames overwrite this the moment the screencast starts.
        const phase = String((msg as { phase?: string }).phase ?? '');
        const id =
          phase === 'launching' ? 'browser_view.status.launching'
          : phase === 'navigating' ? 'browser_view.status.navigating'
          : phase === 'ready' ? 'browser_view.status.ready'
          : 'browser_view.status.connecting';
        paintMessage(
          intl.formatMessage({ id, defaultMessage: 'Loading browser…' }),
          getCSSVar('--color-text-muted'), 16, [],
        );
      } else if (msg.type === 'error') {
        setStatus('disconnected');
        paintMessage(
          intl.formatMessage({ id: 'browser_view.error_title', defaultMessage: 'Error from browser session:' }),
          getCSSVar('--color-status-err'), 15,
          [String(msg.message ?? intl.formatMessage({ id: 'browser_view.error_no_detail', defaultMessage: '(no details)' })).slice(0, 80)],
        );
      }
    },
  });
  sendRef.current = send;

  const lastMove = useRef(0);
  const onMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const now = Date.now();
    if (now - lastMove.current < 30) return;
    lastMove.current = now;
    send({ type: 'mousemove', ...scale(e) });
  };

  return (
    <div className="browser-view">
      <div className="flex justify-between items-center px-3 py-2 gap-2">
        <span className="text-xs text-muted-foreground overflow-hidden text-ellipsis whitespace-nowrap">{targetUrl}</span>
        <div className="flex gap-2 items-center">
          {status === 'disconnected' && (
            <button
              type="button"
              className="inline-flex items-center gap-1 text-xs px-3 py-1 rounded-lg border border-line-soft bg-paper cursor-pointer"
              onClick={reconnect}
            >
              <RotateCw className="h-3.5 w-3.5" /> {intl.formatMessage({ id: 'browser_view.reconnect', defaultMessage: 'Reconnect' })}
            </button>
          )}
          <button
            type="button"
            disabled={status !== 'connected'}
            className="inline-flex items-center gap-1 text-xs px-3 py-1 rounded-lg border-none bg-status-ok text-status-ok-ink cursor-pointer hover:opacity-90 disabled:bg-muted disabled:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50"
            onClick={() => send({ type: 'capture' })}
          >
            <Check className="h-3.5 w-3.5" />{' '}
            {status === 'connected'
              ? intl.formatMessage({ id: 'browser_view.save_session', defaultMessage: 'Save session' })
              : intl.formatMessage({ id: 'browser_view.save_session_pending', defaultMessage: 'Đang kết nối…' })}
          </button>
          <span className={`browser-status ${status}`}>
            {status === 'connecting' && intl.formatMessage({ id: 'browser_view.label.connecting', defaultMessage: 'Connecting…' })}
            {status === 'connected' && intl.formatMessage({ id: 'browser_view.label.connected', defaultMessage: 'Connected' })}
            {status === 'disconnected' && intl.formatMessage({ id: 'browser_view.label.disconnected', defaultMessage: 'Disconnected' })}
          </span>
        </div>
      </div>
      <div className="relative">
        <canvas
          ref={canvasRef}
          className="browser-canvas"
          width={W}
          height={H}
          tabIndex={0}
          onMouseDown={(e: React.MouseEvent<HTMLCanvasElement>) => {
            // A native-select overlay is open → a click anywhere cancels it (matches the
            // recording studio), instead of forwarding a stray click to the remote page.
            if (selectOverlay.overlay) { selectOverlay.dismiss(); return; }
            send({ type: 'click', ...scale(e) });
          }}
          onMouseMove={onMouseMove}
          onWheel={(e: React.WheelEvent<HTMLCanvasElement>) => { e.preventDefault(); send({ type: 'scroll', ...scale(e), deltaX: e.deltaX, deltaY: e.deltaY }); }}
          onKeyDown={(e: React.KeyboardEvent<HTMLCanvasElement>) => { e.preventDefault(); send({ type: 'keydown', key: e.key }); }}
          onClick={() => inputRef.current?.focus()}
        />
        {/* Native select overlay positioned over the remote element (% of the 1280×720 frame). */}
        {selectOverlay.overlay && (
          <ul
            data-testid="select-overlay"
            role="listbox"
            className="absolute z-20 max-h-48 overflow-y-auto rounded-md border border-line-soft bg-paper shadow-2 text-sm"
            style={{
              left: `${(selectOverlay.overlay.rect.x / W) * 100}%`,
              top: `${((selectOverlay.overlay.rect.y + selectOverlay.overlay.rect.height) / H) * 100}%`,
              minWidth: `${(selectOverlay.overlay.rect.width / W) * 100}%`,
            }}
          >
            {selectOverlay.overlay.options.map((opt, i) => (
              <li key={`${i}:${opt.value}`}>
                <button
                  type="button"
                  role="option"
                  aria-selected={opt.selected}
                  className={`block w-full px-3 py-1.5 text-left hover:bg-accent-soft ${opt.selected ? 'font-semibold text-accent' : 'text-ink'}`}
                  onClick={() => selectOverlay.pick(opt.value)}
                >
                  {opt.label}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <input
        ref={inputRef}
        className="browser-hidden-input"
        onChange={(e: React.ChangeEvent<HTMLInputElement>) => { send({ type: 'type', text: e.target.value }); e.target.value = ''; }}
      />
    </div>
  );
}
