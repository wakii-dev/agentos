/**
 * Quay màn hình ≤ 60 s, ~720p/15 fps, ~1,5 Mbps (~11 MB/60 s) qua `getDisplayMedia` + `MediaRecorder`
 * (spec platform-feedback R-4). Tự dừng ở `maxSeconds` hoặc khi người dùng bấm "Dừng chia sẻ" của
 * trình duyệt (track `ended`). Không có chữ hiển thị: lỗi trả mã `CaptureErrorCode`.
 *
 * Mime chọn bằng `MediaRecorder.isTypeSupported` theo thứ tự `RECORDER_MIME_CANDIDATES`
 * (Safari < 18.4 chỉ ghi mp4). `Blob.type` trả về là mime gốc không kèm `codecs=` để khớp
 * danh sách loại tệp server chấp nhận (`video/webm`, `video/mp4`).
 */
import {
  captureErrorCode,
  displayMediaOptions,
  isScreenCaptureSupported,
  stopStream,
  type CaptureErrorCode,
} from "./screenCapture";

export const MAX_RECORDING_SECONDS = 60;
export const RECORDER_BITS_PER_SECOND = 1_500_000;
export const RECORDER_MIME_CANDIDATES = [
  "video/webm;codecs=vp9",
  "video/webm;codecs=vp8",
  "video/webm",
  "video/mp4",
] as const;

/** Ràng buộc video: chỉ `ideal`/`max` (MDN: `min`/`exact` bị cấm với getDisplayMedia). */
export const RECORDING_VIDEO_CONSTRAINTS: MediaTrackConstraints = {
  width: { ideal: 1280, max: 1280 },
  height: { ideal: 720, max: 720 },
  frameRate: { ideal: 15, max: 15 },
};

export type RecordingEndReason = "stopped" | "limit" | "track_ended";

export type RecordingOutcome =
  | { ok: true; blob: Blob; mimeType: string; seconds: number; reason: RecordingEndReason }
  | { ok: false; code: Extract<CaptureErrorCode, "cancelled" | "failed"> };

export interface RecordingHandle {
  /** Mime đã chọn (không kèm codecs) — vd `video/webm`. */
  readonly mimeType: string;
  /** Dừng và trả video. Reject `RecordingError` nếu đã huỷ hoặc ghi lỗi/rỗng. */
  stop(): Promise<Blob>;
  /** Huỷ: dừng track, bỏ dữ liệu; `done` resolve `{ok:false, code:"cancelled"}`. */
  cancel(): void;
  /** Resolve (không bao giờ reject) khi phiên kết thúc vì bất kỳ lý do nào — dùng cho tự dừng. */
  readonly done: Promise<RecordingOutcome>;
}

export type StartRecordingResult =
  | { ok: true; recording: RecordingHandle }
  | { ok: false; code: CaptureErrorCode };

export interface StartRecordingOptions {
  /** Kẹp về [1, 60]; mặc định 60. */
  maxSeconds?: number;
  /** Gọi mỗi giây với số giây đã quay (1, 2, …). */
  onTick?: (seconds: number) => void;
}

export class RecordingError extends Error {
  readonly code: Extract<CaptureErrorCode, "cancelled" | "failed">;
  constructor(code: Extract<CaptureErrorCode, "cancelled" | "failed">) {
    super(`recording_${code}`);
    this.name = "RecordingError";
    this.code = code;
  }
}

export function isScreenRecordingSupported(): boolean {
  return isScreenCaptureSupported() && typeof MediaRecorder !== "undefined";
}

/** Mime đầu tiên trình duyệt ghi được; `null` ⇒ để trình duyệt tự chọn mặc định. */
export function pickRecorderMime(): string | null {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") return null;
  for (const mime of RECORDER_MIME_CANDIDATES) {
    if (MediaRecorder.isTypeSupported(mime)) return mime;
  }
  return null;
}

/** `video/webm;codecs=vp9` ⇒ `video/webm`. */
export function baseMime(mime: string): string {
  return mime.split(";", 1)[0].trim().toLowerCase();
}

function clampSeconds(n: number | undefined): number {
  if (n === undefined || !Number.isFinite(n)) return MAX_RECORDING_SECONDS;
  return Math.min(MAX_RECORDING_SECONDS, Math.max(1, Math.floor(n)));
}

export async function startRecording(options: StartRecordingOptions = {}): Promise<StartRecordingResult> {
  if (!isScreenRecordingSupported()) return { ok: false, code: "unsupported" };
  const maxSeconds = clampSeconds(options.maxSeconds);
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getDisplayMedia(displayMediaOptions(RECORDING_VIDEO_CONSTRAINTS));
  } catch (err) {
    return { ok: false, code: captureErrorCode(err) };
  }

  const picked = pickRecorderMime();
  let recorder: MediaRecorder;
  try {
    const init: MediaRecorderOptions = { videoBitsPerSecond: RECORDER_BITS_PER_SECOND };
    if (picked) init.mimeType = picked;
    recorder = new MediaRecorder(stream, init);
  } catch {
    stopStream(stream);
    return { ok: false, code: "failed" };
  }
  const mimeType = baseMime(recorder.mimeType || picked || "video/webm");

  const chunks: Blob[] = [];
  let seconds = 0;
  let reason: RecordingEndReason = "stopped";
  let cancelled = false;
  let failed = false;
  let settled = false;
  let stopping = false;
  let resolveDone!: (o: RecordingOutcome) => void;
  const done = new Promise<RecordingOutcome>((r) => {
    resolveDone = r;
  });

  const tick = setInterval(() => {
    seconds += 1;
    options.onTick?.(seconds);
    if (seconds >= maxSeconds) finish("limit");
  }, 1000);

  const onTrackEnded = () => finish("track_ended");
  const videoTracks = stream.getVideoTracks();
  for (const track of videoTracks) track.addEventListener("ended", onTrackEnded);

  function settle(outcome: RecordingOutcome): void {
    if (settled) return;
    settled = true;
    clearInterval(tick);
    for (const track of videoTracks) track.removeEventListener("ended", onTrackEnded);
    stopStream(stream);
    resolveDone(outcome);
  }

  function finish(why: RecordingEndReason): void {
    // Chỉ lần gọi đầu có hiệu lực: sau `recorder.stop()` còn chờ `dataavailable` cuối + `stop`.
    if (settled || stopping) return;
    stopping = true;
    reason = why;
    if (recorder.state === "inactive") {
      onStop();
      return;
    }
    try {
      recorder.stop();
    } catch {
      failed = true;
      onStop();
    }
  }

  function onStop(): void {
    if (cancelled) return settle({ ok: false, code: "cancelled" });
    const blob = new Blob(chunks, { type: mimeType });
    if (failed || blob.size === 0) return settle({ ok: false, code: "failed" });
    settle({ ok: true, blob, mimeType, seconds, reason });
  }

  recorder.addEventListener("dataavailable", (ev: BlobEvent) => {
    if (!cancelled && ev.data && ev.data.size > 0) chunks.push(ev.data);
  });
  recorder.addEventListener("stop", onStop);
  recorder.addEventListener("error", () => {
    failed = true;
    if (stopping) onStop();
    else finish(reason);
  });

  try {
    // timeslice 1 s ⇒ dữ liệu không dồn hết vào lần flush cuối.
    recorder.start(1000);
  } catch {
    failed = true;
    settle({ ok: false, code: "failed" });
    return { ok: false, code: "failed" };
  }

  const handle: RecordingHandle = {
    mimeType,
    done,
    stop() {
      finish("stopped");
      return done.then((o) => (o.ok ? o.blob : Promise.reject(new RecordingError(o.code))));
    },
    cancel() {
      if (settled) return;
      cancelled = true;
      chunks.length = 0;
      finish("stopped");
    },
  };
  return { ok: true, recording: handle };
}
