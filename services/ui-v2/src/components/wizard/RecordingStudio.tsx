import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { v2TicketedWebSocketUrl } from "@/lib/v2ResourceUrl";
import { useBrowserStream, STREAM_W, STREAM_H, type BrowserStreamMessage } from "@/lib/useBrowserStream";
import { useSelectOverlay } from "@/lib/useSelectOverlay";
import { SelectOverlay } from "@/components/SelectOverlay";
import { RecordingSetupPanel } from "./RecordingSetupPanel";
import { RecordingStepsPanel } from "./RecordingStepsPanel";
import type { RecordingStep } from "@/lib/types";
import { Button, Card, PageHeader, ErrorNote } from "@/components/ui";
import { t, type MessageDescriptor } from "@/lib/i18n";
import { RECORDING_STUDIO_MSG as MSG } from "./RecordingStudio.messages";

/** WS close codes (khớp engine): 4010 = state ghi hình mất (api restart) → dạy lại;
 * 4003 = từ chối quyền recording.manage tại cổng stream. Không import v1 — định nghĩa cục bộ. */
const RECORDING_LOST_CLOSE_CODE = 4010;
const RECORDING_FORBIDDEN_CLOSE_CODE = 4003;

type StartError = "invalid_url" | "forbidden" | "nav_failed" | "generic";

const START_ERROR_MESSAGE: Record<StartError, MessageDescriptor> = {
  invalid_url: MSG.invalidUrl,
  forbidden: MSG.forbidden,
  nav_failed: MSG.navFailed,
  generic: MSG.generic,
};

export interface RecordingStudioProps {
  skillId: string;
  /** session_id của bản nháp — gắn recording vào phiên team (team_session_id). */
  teamSessionId?: string | null;
  /** Đã Dừng & lưu → chuyển sang review với recordingId (kèm targetUrl để hiện tên portal). */
  onStopped: (recordingId: string, meta?: { targetUrl?: string }) => void;
  /** Hủy / quay lại wizard (recording dở dang được discard qua backstop unmount). */
  onExit: () => void;
}

/**
 * Studio "Dạy portal" (ghi thao tác) — v2. Giữ logic v1 (start → live canvas → forward
 * input → stop/discard, 4010 re-record) nhưng dựng UI bằng primitive v2 + hook
 * useBrowserStream dùng chung. CHỈ gọi /v2 qua @/lib/api; không tự viết WebSocket.
 */
export function RecordingStudio({ skillId, teamSessionId, onStopped, onExit }: RecordingStudioProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const recordingIdRef = useRef<string | null>(null);
  const finalizedRef = useRef(false);
  const startingRef = useRef(false);

  const [phase, setPhase] = useState<"init" | "live">("init");
  const [targetUrl, setTargetUrl] = useState("");
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const [wsUrl, setWsUrl] = useState<string | null>(null);
  const [connectKey, setConnectKey] = useState(0);
  const [steps, setSteps] = useState<RecordingStep[]>([]);
  const [lostOnRestart, setLostOnRestart] = useState(false);
  const [startError, setStartError] = useState<StartError | null>(null);
  // Đăng nhập cổng: "new" = tự đăng nhập trong lúc ghi (mặc định) · "reuse" = dùng phiên đã lưu.
  const [loginMode, setLoginMode] = useState<"new" | "reuse">("new");
  const [sessionRef, setSessionRef] = useState("");

  // Danh sách phiên đăng nhập còn hiệu lực — chỉ nạp khi ở màn cấu hình (init).
  const sessions = useQuery({
    queryKey: ["sessions", "recording-reuse"],
    queryFn: () => api.listSessions(false),
    enabled: phase === "init",
  });

  // Overlay `<select>` native cần `send` (hook trả về) nhưng lại được tham chiếu trong callback
  // của hook → phá vòng phụ thuộc bằng sender ổn định backed-by-ref (giống v1 LiveBrowserCapture).
  const sendRef = useRef<(msg: BrowserStreamMessage) => void>(() => {});
  const stableSend = useCallback((msg: BrowserStreamMessage) => sendRef.current(msg), []);
  const selectOverlay = useSelectOverlay(stableSend);

  const { status, send, scale, disconnect } = useBrowserStream({
    wsUrl,
    canvasRef,
    connectKey,
    onClose: (code) => {
      selectOverlay.dismiss();
      if (code === RECORDING_LOST_CLOSE_CODE) {
        finalizedRef.current = true; // recording đã chết — không discard on unmount
        setLostOnRestart(true);
      } else if (code === RECORDING_FORBIDDEN_CLOSE_CODE) {
        finalizedRef.current = true;
        setStartError("forbidden");
      }
    },
    onText: (msg: BrowserStreamMessage) => {
      if (selectOverlay.handleMessage(msg)) return; // `select_open` → vẽ overlay, không phải step
      if (msg.type === "step") setSteps((prev) => [...prev, msg.step as RecordingStep]);
    },
  });
  useEffect(() => { sendRef.current = send; }, [send]);

  const startRecording = useCallback(async () => {
    if (!skillId || !targetUrl.trim() || startingRef.current) return;
    // Chuẩn hoá URL trước khi mở browser (scheme-less → prepend https, rồi hard-validate).
    let normalized = targetUrl.trim();
    if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(normalized)) normalized = `https://${normalized}`;
    try {
      const u = new URL(normalized);
      if (u.protocol !== "http:" && u.protocol !== "https:") throw new Error("scheme");
    } catch {
      setStartError("invalid_url");
      return;
    }
    if (normalized !== targetUrl.trim()) setTargetUrl(normalized);

    startingRef.current = true;
    setLostOnRestart(false);
    setStartError(null);
    setSteps([]);
    setPhase("live");
    try {
      const res = await api.recordingStart(skillId, {
        target_url: normalized,
        team_session_id: teamSessionId ?? null,
        // Dùng phiên đã lưu → truyền session_ref để engine tái dùng cookie/vault, bỏ qua đăng nhập.
        session_ref: loginMode === "reuse" && sessionRef ? sessionRef : null,
        // Luồng provisional (teach trước propose): skillId chính là source_key; BE (C3)
        // đọc source_key trong body → phải gửi kèm, nếu không sẽ 400. Trang Recording
        // Studio đứng riêng (không có phiên dạy việc) KHÔNG được gửi: BE từ chối
        // source_key thiếu team_session_id ("requires the v2 provisional recording flow").
        source_key: teamSessionId ? skillId : null,
      });
      setRecordingId(res.recording_id);
      recordingIdRef.current = res.recording_id;
      finalizedRef.current = false;

      // Chỉ chấp nhận path /v2; WS xác thực DUY NHẤT bằng vé ngắn hạn (TD-0148). Không
      // mint được vé ⇒ rơi vào catch dưới (báo lỗi), KHÔNG bao giờ gắn token đăng nhập.
      const minted = await api.recordingStreamTicket(skillId, res.recording_id);
      setWsUrl(v2TicketedWebSocketUrl(res.ws_url, minted.ticket));
      setConnectKey((k) => k + 1);
    } catch (e) {
      const httpStatus = (e as { status?: number } | null)?.status;
      setStartError(httpStatus === 403 ? "forbidden" : httpStatus === 422 ? "nav_failed" : "generic");
      setPhase("init");
    } finally {
      startingRef.current = false;
    }
  }, [skillId, targetUrl, teamSessionId, loginMode, sessionRef]);

  const handleStop = useCallback(async () => {
    const rid = recordingIdRef.current;
    if (!rid) return;
    finalizedRef.current = true; // đã lưu — không discard on unmount
    disconnect();
    try {
      await api.recordingStop(skillId, rid);
    } finally {
      onStopped(rid, { targetUrl: targetUrl.trim() });
    }
  }, [skillId, disconnect, onStopped, targetUrl]);

  const handleDiscard = useCallback(async () => {
    const rid = recordingIdRef.current;
    finalizedRef.current = true;
    disconnect();
    if (rid) {
      try {
        await api.recordingDiscard(skillId, rid);
      } catch {
        /* best-effort — unmount backstop */
      }
    }
    onExit();
  }, [skillId, disconnect, onExit]);

  const handleReRecord = useCallback(() => {
    setLostOnRestart(false);
    void startRecording();
  }, [startRecording]);

  // Backstop: rời màn khi đang ghi dở → discard để dọn binding-on-capture (giống v1).
  useEffect(() => {
    return () => {
      const rid = recordingIdRef.current;
      if (rid && !finalizedRef.current) {
        api.recordingDiscard(skillId, rid).catch(() => { /* best-effort */ });
      }
    };
  }, [skillId]);

  const statusLabel =
    status === "connected" ? t(MSG.recording) : status === "connecting" ? t(MSG.connecting) : t(MSG.stopped);

  return (
    <div>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={<Button variant="ghost" onClick={() => void handleDiscard()}>{t(MSG.back)}</Button>}
      />

      {startError && phase === "init" && (
        <div className="mb-4">
          <ErrorNote message={t(START_ERROR_MESSAGE[startError])} />
        </div>
      )}

      {phase === "init" ? (
        <RecordingSetupPanel
          targetUrl={targetUrl}
          setTargetUrl={setTargetUrl}
          loginMode={loginMode}
          setLoginMode={setLoginMode}
          sessionRef={sessionRef}
          setSessionRef={setSessionRef}
          sessions={sessions.data}
          sessionsLoading={sessions.isLoading}
          onStart={() => void startRecording()}
        />
      ) : (
        <div className="flex flex-col gap-4 lg:flex-row">
          {/* Live canvas */}
          <Card className="relative min-w-0 flex-[7] p-2">
            <div className="relative mx-auto aspect-video w-full">
              <div className="absolute inset-0 overflow-hidden rounded-xl bg-ink/90">
              <canvas
                ref={canvasRef}
                width={STREAM_W}
                height={STREAM_H}
                tabIndex={0}
                aria-label={t(MSG.canvasAria)}
                className="absolute inset-0 h-full w-full outline-none"
                onMouseDown={(e) => {
                  // Overlay `<select>` đang mở → click bất kỳ đâu đóng overlay, không forward click lạc.
                  if (selectOverlay.overlay) { selectOverlay.dismiss(); return; }
                  send({ type: "click", ...scale(e) });
                }}
                onMouseMove={(e) => send({ type: "mousemove", ...scale(e) })}
                onWheel={(e) => { e.preventDefault(); send({ type: "scroll", ...scale(e), deltaX: e.deltaX, deltaY: e.deltaY }); }}
                onKeyDown={(e) => {
                  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "v") return; // để onPaste xử lý
                  e.preventDefault();
                  send({ type: "keydown", key: e.key });
                }}
                onPaste={(e) => {
                  e.preventDefault();
                  const text = e.clipboardData?.getData("text") ?? "";
                  if (text) send({ type: "paste", text });
                }}
              />
              {status === "connecting" && !lostOnRestart && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-ink/70 text-card" role="status" aria-live="polite">
                  <span className="h-8 w-8 animate-spin rounded-full border-2 border-card border-t-transparent" aria-hidden="true" />
                  <p className="text-sm">{t(MSG.opening)}</p>
                </div>
              )}
              {lostOnRestart && (
                <div className="absolute inset-0 flex items-center justify-center bg-ink/80 p-6" role="alert">
                  <div className="w-full max-w-sm space-y-3 rounded-2xl border border-line bg-card p-6 text-center">
                    <h2 className="text-base font-semibold text-ink">{t(MSG.lostTitle)}</h2>
                    <p className="text-sm text-muted">{t(MSG.lostDesc)}</p>
                    <Button className="w-full justify-center" disabled={!targetUrl.trim()} onClick={handleReRecord}>{t(MSG.reRecord)}</Button>
                    <Button variant="ghost" className="w-full justify-center" onClick={() => void handleDiscard()}>{t(MSG.discard)}</Button>
                  </div>
                </div>
              )}
              </div>
              <SelectOverlay overlay={selectOverlay.overlay} onPick={selectOverlay.pick} />
            </div>
          </Card>

          {/* Steps + controls */}
          <RecordingStepsPanel
            steps={steps}
            status={status}
            statusLabel={statusLabel}
            canStop={!!recordingId}
            onDiscard={() => void handleDiscard()}
            onStop={() => void handleStop()}
          />
        </div>
      )}
    </div>
  );
}
