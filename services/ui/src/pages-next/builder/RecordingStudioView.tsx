import type { MouseEvent, RefObject } from 'react';
import { FormattedMessage, type IntlShape } from 'react-intl';
import { Square, Shield, Trash2, RotateCw, AlertTriangle, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import type { RecordingStep } from '@/types/api';
import {
  STREAM_W as W,
  STREAM_H as H,
  type BrowserStreamMessage,
} from '@/components/browser-capture/useBrowserStream';
import type { SelectOverlayState } from '@/components/browser-capture/useSelectOverlay';
import {
  RECORDING_ERROR_CONTENT,
  type RecordingPortal,
  type RecordingSessionOption,
  type RecordingStartError,
  type RecordingStatus,
} from './RecordingStudioModel';

interface RecordingStudioViewProps {
  canvasRef: RefObject<HTMLCanvasElement | null>;
  intl: IntlShape;
  lostOnRestart: boolean;
  startError: RecordingStartError | null;
  targetUrl: string;
  status: RecordingStatus;
  recognizedPortal: RecordingPortal | null;
  // R-7 (spec portal-catalog-self-service): the typed URL has a valid host that is NOT
  // in the catalog → offer to register it. onRegisterHost opens the shared AddPortalForm.
  unknownHost: boolean;
  onRegisterHost: () => void;
  sessions: RecordingSessionOption[];
  sessionRef: string;
  steps: RecordingStep[];
  selectOverlay: {
    overlay: SelectOverlayState | null;
    dismiss: () => void;
    pick: (value: string) => void;
  };
  send: (message: BrowserStreamMessage) => void;
  scale: (event: MouseEvent<HTMLCanvasElement>) => { x: number; y: number };
  onTargetUrlChange: (value: string) => void;
  onSessionRefChange: (value: string) => void;
  onStart: () => void;
  onReRecord: () => void;
  onStartErrorAction: () => void;
  onDiscard: () => void;
  onStop: () => void;
}

export function RecordingStudioView({
  canvasRef, intl, lostOnRestart, startError, targetUrl, status,
  recognizedPortal, unknownHost, onRegisterHost, sessions, sessionRef, steps,
  selectOverlay, send, scale,
  onTargetUrlChange, onSessionRefChange, onStart, onReRecord,
  onStartErrorAction, onDiscard, onStop,
}: RecordingStudioViewProps) {
  return (
    <div className="relative flex flex-col h-full">
      {lostOnRestart && (
        <div
          data-testid="recording-lost-banner"
          role="alert"
          className="absolute inset-0 z-30 flex items-center justify-center bg-canvas-dark/80 p-6"
        >
          <div className="w-full max-w-md space-y-4 rounded-lg border border-status-warn-ink/30 bg-paper p-6 text-center shadow-2">
            <AlertTriangle className="mx-auto h-8 w-8 text-status-warn-ink" />
            <h2 className="text-lg font-semibold text-ink">
              <FormattedMessage id="recording.lost_on_restart.title" defaultMessage="Phiên ghi hình đã mất" />
            </h2>
            <p className="text-sm text-muted-foreground">
              <FormattedMessage
                id="recording.lost_on_restart.body"
                defaultMessage="Hệ thống vừa khởi động lại nên phiên ghi hình trước không còn — vui lòng bấm Ghi lại."
              />
            </p>
            <Button
              variant="default"
              onClick={onReRecord}
              disabled={!targetUrl.trim()}
              className="w-full"
            >
              <RotateCw className="h-4 w-4" />
              <FormattedMessage id="recording.lost_on_restart.retry" defaultMessage="Ghi lại" />
            </Button>
          </div>
        </div>
      )}
      {startError && (
        <div
          data-testid="recording-error-banner"
          role="alert"
          className="absolute inset-0 z-30 flex items-center justify-center bg-canvas-dark/80 p-6"
        >
          <div className="w-full max-w-md space-y-4 rounded-lg border border-status-err/30 bg-paper p-6 text-center shadow-2">
            <AlertTriangle className="mx-auto h-8 w-8 text-status-err" />
            <h2 className="text-lg font-semibold text-ink">
              <FormattedMessage {...RECORDING_ERROR_CONTENT[startError].title} />
            </h2>
            <p className="text-sm text-muted-foreground">
              <FormattedMessage {...RECORDING_ERROR_CONTENT[startError].body} />
            </p>
            <Button variant="default" onClick={onStartErrorAction} className="w-full">
              <FormattedMessage {...RECORDING_ERROR_CONTENT[startError].cta} />
            </Button>
          </div>
        </div>
      )}
      {status === 'init' && (
        <div className="flex-1 flex items-center justify-center">
          <div className="w-full max-w-md space-y-4 p-6">
            <h2 className="text-lg font-semibold text-ink">
              <FormattedMessage id="recording_studio.start.title" defaultMessage="Dạy đồng đội lấy dữ liệu" />
            </h2>
            <p className="text-sm text-muted-foreground">
              <FormattedMessage id="recording_studio.start.desc" defaultMessage="Nhập URL cổng thông tin cần truy cập. Browser sẽ mở và ghi lại thao tác của bạn." />
            </p>
            <input
              type="url"
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              placeholder="https://portal.alepay.vn/login"
              value={targetUrl}
              onChange={(e) => onTargetUrlChange(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && targetUrl.trim()) onStart(); }}
              autoFocus
            />
            {recognizedPortal && (
              <p className="text-xs text-status-ok-ink" data-testid="recognized-portal">
                <FormattedMessage
                  id="recording_studio.portal_recognized"
                  defaultMessage="Đã nhận diện cổng {name} — phiên đăng nhập sẽ được tự động lưu khi bạn đăng nhập."
                  values={{ name: recognizedPortal.display_name }}
                />
              </p>
            )}
            {unknownHost && (
              <div
                className="rounded-md border border-line-soft bg-bg p-3 space-y-2"
                data-testid="unknown-host-cta"
              >
                <p className="text-xs font-medium text-ink">
                  {intl.formatMessage({ id: 'portal.recording.unknownHost.title' })}
                </p>
                <p className="text-xs text-muted-foreground">
                  {intl.formatMessage({ id: 'portal.recording.unknownHost.body' })}
                </p>
                <Button type="button" size="sm" variant="outline" onClick={onRegisterHost}>
                  {intl.formatMessage({ id: 'portal.recording.unknownHost.cta' })}
                </Button>
              </div>
            )}
            {sessions.length > 0 && (
              <div>
                <label htmlFor="rs-session" className="text-xs text-muted-foreground">
                  <FormattedMessage id="recording_studio.reuse_session" defaultMessage="Dùng phiên đăng nhập đã lưu (bỏ qua bước login)" />
                </label>
                <select
                  id="rs-session"
                  data-testid="reuse-session-select"
                  className="mt-1 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                  value={sessionRef}
                  onChange={(e) => onSessionRefChange(e.target.value)}
                >
                  <option value="">— Không dùng (đăng nhập trong lúc ghi) —</option>
                  {sessions.map((session) => (
                    <option key={session.key} value={session.key}>
                      {(session.name || session.source_system || session.key) +
                        (session.expiry_unknown
                          ? intl.formatMessage({ id: 'sessions.expiryUnknownSuffix' })
                          : '')}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <button
              className="w-full rounded-md bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent/90 disabled:opacity-50"
              onClick={onStart}
              disabled={!targetUrl.trim()}
            >
              <FormattedMessage id="recording_studio.start.button" defaultMessage="Bắt đầu ghi" />
            </button>
          </div>
        </div>
      )}

      {status !== 'init' && (<>
        <div className="flex flex-1 min-h-0">
          <div className="flex-[7] min-w-0 min-h-0 flex items-center justify-center border-r border-line-soft bg-canvas-dark p-1">
            <div className="relative w-full max-w-full max-h-full aspect-video">
              <canvas
                ref={canvasRef}
                className="absolute inset-0 h-full w-full"
                width={W}
                height={H}
                tabIndex={0}
                onMouseDown={(e) => {
                  if (selectOverlay.overlay) { selectOverlay.dismiss(); return; }
                  send({ type: 'click', ...scale(e) });
                }}
                onMouseMove={(e) => send({ type: 'mousemove', ...scale(e) })}
                onKeyDown={(e) => {
                  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'v') return;
                  e.preventDefault();
                  send({ type: 'keydown', key: e.key });
                }}
                onPaste={(e) => {
                  e.preventDefault();
                  const text = e.clipboardData?.getData('text') ?? '';
                  if (text) send({ type: 'paste', text });
                }}
              />
              {status === 'connecting' && (
                <div
                  data-testid="recording-connecting"
                  className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-canvas-dark/80 text-white"
                >
                  <Loader2 className="h-8 w-8 animate-spin" />
                  <p className="text-sm">
                    <FormattedMessage id="recording_studio.status.opening" defaultMessage="Đang mở trình duyệt ghi hình…" />
                  </p>
                </div>
              )}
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
                  {selectOverlay.overlay.options.map((option, index) => (
                    <li key={`${index}:${option.value}`}>
                      <button
                        type="button"
                        role="option"
                        aria-selected={option.selected}
                        className={`block w-full px-3 py-1.5 text-left hover:bg-accent-soft ${option.selected ? 'font-semibold text-accent' : 'text-ink'}`}
                        onClick={() => selectOverlay.pick(option.value)}
                      >
                        {option.label}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className="flex-[3] flex flex-col overflow-y-auto p-4">
            <h2 className="text-sm font-semibold text-ink mb-3">
              <FormattedMessage id="recording_studio.steps_header" defaultMessage="Các bước đã ghi" />
            </h2>
            {steps.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                <FormattedMessage id="recording_studio.empty" defaultMessage="Bắt đầu tương tác với browser để ghi bước..." />
              </p>
            ) : (
              <ul className="space-y-2" role="list">
                {steps.map((step) => (
                  <li key={step.seq} className="flex items-start gap-2 text-xs border-b border-line-soft pb-2">
                    <span className="font-mono text-muted-foreground w-5 shrink-0">{step.seq}</span>
                    <span className="flex-1 text-ink">{step.description_auto}</span>
                    {step.sensitive && (
                      <span className="inline-flex items-center gap-0.5 text-status-warn-ink bg-status-warn-bg px-1.5 py-0.5 rounded text-[11px]">
                        <Shield className="h-3 w-3" />
                        <FormattedMessage id="recording_studio.sensitive" defaultMessage="Sensitive" />
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div className="flex items-center justify-end gap-3 px-4 py-3 border-t border-line-soft">
          <span className="text-xs text-muted-foreground mr-auto">
            {status === 'connected' && <FormattedMessage id="recording_studio.status.recording" defaultMessage="Đang ghi..." />}
            {status === 'connecting' && <FormattedMessage id="recording_studio.status.connecting" defaultMessage="Đang kết nối..." />}
            {status === 'stopped' && <FormattedMessage id="recording_studio.status.stopped" defaultMessage="Đã dừng" />}
          </span>
          <Button
            variant="ghost"
            onClick={onDiscard}
            disabled={status === 'stopped'}
            aria-label={intl.formatMessage({ id: 'recording_studio.discard', defaultMessage: 'Huỷ ghi' })}
            className="text-muted-foreground hover:text-status-err"
          >
            <Trash2 className="h-4 w-4" />
            <FormattedMessage id="recording_studio.discard" defaultMessage="Huỷ ghi" />
          </Button>
          <Button
            variant="destructive"
            onClick={onStop}
            disabled={status === 'stopped'}
            aria-label={intl.formatMessage({ id: 'recording_studio.stop', defaultMessage: 'Dừng ghi' })}
          >
            <Square className="h-4 w-4" />
            <FormattedMessage id="recording_studio.stop" defaultMessage="Dừng ghi" />
          </Button>
        </div>
      </>)}
    </div>
  );
}
