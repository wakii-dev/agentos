/**
 * Nút nổi "Báo lỗi" (spec platform-feedback R-1, R-3, R-4, R-14, AD-11, AD-14): gắn MỘT lần trong
 * `AppShell`, góc phải dưới, `z-40` (dưới Modal `z-50`). Chỉ hiện khi `GET /feedback/settings` đã trả 200 —
 * lần tải đầu 404 `FEEDBACK_DISABLED` / 403 / lỗi mạng ⇒ không render gì. Refetch về sau: 404/403 ⇒ ẩn
 * (huỷ bản quay đang chạy); 5xx/mạng ⇒ giữ nguyên widget, buffer chẩn đoán và thanh quay.
 *
 * Giữ bản nháp + điều khiển chụp/quay ở đây để panel ẩn trong lúc chụp/quay mà không mất dữ liệu.
 * `captureScreenshot()` / `startRecording()` được gọi NGAY trong handler click, không `await` gì trước
 * (getDisplayMedia cần user activation — thiếu ⇒ `InvalidStateError`).
 */
import { useContext, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { QueryClientContext } from "@tanstack/react-query";
import { MessageSquareWarning, Square } from "lucide-react";
import { defineMessages, t } from "@/lib/i18n";
import type { Feedback, FeedbackLimits } from "@/lib/feedbackTypes";
import { captureScreenshot, type CaptureErrorCode } from "@/components/feedback/screenCapture";
import { startRecording, type RecordingHandle } from "@/components/feedback/screenRecorder";
import { collectContext, installDiagnostics, uninstallDiagnostics, type FeedbackContext } from "@/components/feedback/diagnostics";
import { checkFiles, fileProblemMessage } from "@/components/feedback/feedbackFiles";
import { FeedbackPanel, type FeedbackDraft } from "@/components/feedback/FeedbackPanel";
import { isFeedbackEnabled, useFeedbackSettings } from "@/components/feedback/useFeedbackSettings";

const MSG = defineMessages({
  button: { id: "feedback.button.label", defaultMessage: "Báo lỗi", description: "Chữ trên nút nổi góc phải dưới" },
  buttonAria: { id: "feedback.button.aria", defaultMessage: "Báo lỗi & góp ý cho team AI", description: "aria-label nút nổi mở panel báo lỗi" },
  recording: { id: "feedback.button.recording", defaultMessage: "Đang quay {seconds}/{max} giây", description: "Bộ đếm giây khi đang quay màn hình" },
  stop: { id: "feedback.button.stop", defaultMessage: "Dừng quay", description: "Nút dừng quay màn hình" },
});

const EMPTY_DRAFT: FeedbackDraft = { category: "bug", severity: "minor", description: "", files: [] };

type Mode = "idle" | "capturing" | "recording";

function stamp(): string {
  return new Date().toISOString().replace(/[-:]/g, "").replace(/\..*$/, "");
}

/** Không có QueryClient (vd test render AppShell trần) ⇒ không có widget; app vẫn chạy. */
/**
 * Khoảng trống cuối vùng cuộn của trang để nút nổi (`fixed bottom-5`, cao ~2,75rem ⇒ đỉnh nút cách
 * đáy màn ~4rem) không đè lên nội dung cuối trang (vd nút «Chạy» của form chạy). `AppShell` dùng
 * cho `<main>`; đổi vị trí / cỡ nút thì sửa ở đây, một chỗ.
 */
export const FAB_CLEARANCE_CLASS = "pb-24";
/** Cùng khoảng chừa nhưng chỉ từ `lg` — cho thân khung cuộn riêng (`PageFrame`), nơi `<main>` đã bỏ `pb-24` từ `lg`. */
export const FAB_CLEARANCE_LG_CLASS = "lg:pb-24";

export function FeedbackButton() {
  const client = useContext(QueryClientContext);
  return client ? <FeedbackWidget /> : null;
}

function FeedbackWidget() {
  const settings = useFeedbackSettings();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>("idle");
  const [seconds, setSeconds] = useState(0);
  const [draft, setDraft] = useState<FeedbackDraft>(EMPTY_DRAFT);
  const [context, setContext] = useState<FeedbackContext | null>(null);
  const [fileProblem, setFileProblem] = useState<string | null>(null);
  const [notice, setNotice] = useState<CaptureErrorCode | null>(null);
  const [submitted, setSubmitted] = useState<Feedback | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const recordingRef = useRef<RecordingHandle | null>(null);
  // Kết quả chụp/quay về SAU lần render của cú bấm — đọc tệp hiện tại qua ref, không qua closure cũ.
  const filesRef = useRef<File[]>(draft.files);
  useEffect(() => {
    filesRef.current = draft.files;
  }, [draft.files]);

  // Gom console/lỗi từ trước khi mở panel (AD-14), nhưng CHỈ khi tính năng bật: chưa từng có settings 200 ⇒
  // console không bị bọc; refetch về 404/403 hoặc widget gỡ ⇒ gỡ bọc (review finding 7). Refetch 5xx/mạng
  // KHÔNG đổi `enabled` ⇒ effect không chạy lại, buffer giữ nguyên (review pass 2, issue 3).
  const enabled = isFeedbackEnabled(settings);
  // `onRecord`'s `.then` đọc trạng thái MỚI NHẤT qua ref (closure của cú bấm đã cũ).
  const enabledRef = useRef(enabled);
  useEffect(() => {
    if (!enabled) return;
    installDiagnostics(); // idempotent
    return uninstallDiagnostics;
  }, [enabled]);
  // Kill switch tắt giữa chừng ⇒ widget ẩn; bản quay đang chạy không được chạy tiếp mà không có thanh quay:
  // huỷ (dừng track, bỏ dữ liệu). `done` resolve `cancelled` ⇒ mode về idle như huỷ bình thường.
  useEffect(() => {
    enabledRef.current = enabled;
    if (enabled) return;
    recordingRef.current?.cancel();
    recordingRef.current = null;
  }, [enabled]);
  // `startRecording` có thể resolve SAU khi widget gỡ (vd đăng xuất lúc bảng chọn chia sẻ đang mở) — lúc đó
  // cleanup đã chạy, nên `onRecord` tự huỷ bản quay đến muộn khi `mountedRef` là false (review finding 8).
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      recordingRef.current?.cancel();
    };
  }, []);

  if (!enabled || !settings.data) return null; // `enabled` đã hàm ý có data; nhánh thứ hai chỉ để TS thu hẹp kiểu
  const limits: FeedbackLimits = settings.data.limits;

  const addFiles = (incoming: File[]) => {
    const next = [...filesRef.current, ...incoming];
    const problem = checkFiles(next, limits);
    if (problem) {
      setFileProblem(fileProblemMessage(problem));
      return;
    }
    filesRef.current = next;
    setFileProblem(null);
    setDraft((prev) => ({ ...prev, files: next }));
  };

  const removeFile = (index: number) => {
    const next = filesRef.current.filter((_, i) => i !== index);
    filesRef.current = next;
    setFileProblem(null);
    setDraft((prev) => ({ ...prev, files: next }));
  };

  const openPanel = () => {
    setContext(collectContext(pathname));
    setOpen(true);
  };

  const closePanel = () => {
    setOpen(false);
    setSubmitted(null);
    buttonRef.current?.focus();
  };

  const onScreenshot = () => {
    setNotice(null);
    setMode("capturing");
    const pending = captureScreenshot(); // ngay trong cú bấm (user activation)
    void pending.then((result) => {
      setMode("idle");
      if (result.ok) addFiles([new File([result.blob], `screenshot-${stamp()}.png`, { type: "image/png" })]);
      else setNotice(result.code);
    });
  };

  const onRecord = () => {
    setNotice(null);
    setSeconds(0);
    setMode("capturing");
    const pending = startRecording({ maxSeconds: limits.max_recording_seconds, onTick: setSeconds }); // ngay trong cú bấm
    void pending.then((started) => {
      // Widget gỡ, hoặc kill switch tắt, trong lúc bảng chọn chia sẻ còn mở ⇒ huỷ bản quay đến muộn.
      if (!mountedRef.current || !enabledRef.current) {
        if (started.ok) started.recording.cancel();
        if (mountedRef.current) setMode("idle");
        return;
      }
      if (!started.ok) {
        setMode("idle");
        setNotice(started.code);
        return;
      }
      recordingRef.current = started.recording;
      setMode("recording");
      // `done` không bao giờ reject: kết thúc do bấm Dừng, hết giờ, hoặc "Dừng chia sẻ" của trình duyệt.
      void started.recording.done.then((outcome) => {
        recordingRef.current = null;
        setMode("idle");
        if (outcome.ok) {
          const ext = outcome.mimeType === "video/mp4" ? "mp4" : "webm";
          addFiles([new File([outcome.blob], `recording-${stamp()}.${ext}`, { type: outcome.mimeType })]);
        } else if (outcome.code === "failed") {
          setNotice("failed");
        }
      });
    });
  };

  // Kết quả đến qua `recording.done`; lỗi của chính stop() cũng được `done` báo (failed) nên bỏ qua ở đây.
  const stopRecording = () => {
    void recordingRef.current?.stop().catch(() => undefined);
  };

  return (
    <>
      {mode === "recording" ? (
        <div className="fixed bottom-5 right-5 z-40 flex items-center gap-3 rounded-full border border-line bg-card px-4 py-2 text-sm text-ink shadow-2xl">
          <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-status-err" aria-hidden="true" />
          <span role="timer">{t(MSG.recording, { seconds, max: limits.max_recording_seconds })}</span>
          <button
            type="button" onClick={stopRecording}
            className="flex items-center gap-1 rounded-full bg-status-err-bg px-3 py-1 font-semibold text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <Square className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.stop)}
          </button>
        </div>
      ) : (
        <button
          ref={buttonRef} type="button" onClick={openPanel} aria-haspopup="dialog" aria-label={t(MSG.buttonAria)}
          className="bg-gradient-ai glow-ai fixed bottom-5 right-5 z-40 flex items-center gap-2 rounded-full px-4 py-2.5 text-sm font-semibold text-on-ai transition hover:-translate-y-px focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <MessageSquareWarning className="h-4 w-4" aria-hidden="true" />
          {t(MSG.button)}
        </button>
      )}
      {open && mode === "idle" && context && (
        <FeedbackPanel
          open onClose={closePanel} draft={draft}
          onDraftChange={(patch) => setDraft((prev) => ({ ...prev, ...patch }))}
          limits={limits} context={context} fileProblem={fileProblem} notice={notice}
          onAddFiles={addFiles} onRemoveFile={removeFile} onScreenshot={onScreenshot} onRecord={onRecord}
          submitted={submitted}
          onSubmitted={(feedback) => {
            setSubmitted(feedback);
            filesRef.current = [];
            setDraft(EMPTY_DRAFT);
            setNotice(null);
          }}
          onNew={() => {
            setSubmitted(null);
            setContext(collectContext(pathname));
          }}
        />
      )}
    </>
  );
}
