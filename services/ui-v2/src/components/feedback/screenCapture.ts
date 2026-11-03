/**
 * Chụp 1 khung màn hình qua `getDisplayMedia` ⇒ PNG (spec platform-feedback R-3).
 *
 * - Chỉ chạy trong secure context và phải gọi từ thao tác người dùng (transient activation, MDN);
 *   trình duyệt di động không có API ⇒ `isScreenCaptureSupported()` false ⇒ UI dùng "Tải ảnh lên".
 * - Không có chữ hiển thị: lỗi trả mã `CaptureErrorCode`, tầng UI map sang thông báo.
 * - Luôn dừng mọi track (finally) để chỉ báo "đang chia sẻ" của trình duyệt tắt ngay.
 */

export type CaptureErrorCode = "unsupported" | "denied" | "cancelled" | "failed";

export type ScreenshotResult =
  | { ok: true; blob: Blob; width: number; height: number }
  | { ok: false; code: CaptureErrorCode };

/** Chờ khung hình đầu tiên tối đa bấy nhiêu ms trước khi coi là lỗi. */
export const FRAME_TIMEOUT_MS = 5000;

type DisplayMediaOptions = DisplayMediaStreamOptions & { preferCurrentTab?: boolean };

export function isScreenCaptureSupported(): boolean {
  if (typeof window === "undefined" || typeof navigator === "undefined") return false;
  if (window.isSecureContext === false) return false;
  const md = navigator.mediaDevices as MediaDevices | undefined;
  return !!md && typeof md.getDisplayMedia === "function";
}

/**
 * `preferCurrentTab` chỉ Chromium hiểu; trình duyệt khác bỏ qua khoá lạ của dictionary nhưng vẫn
 * chỉ thêm khi phát hiện Chromium (`navigator.userAgentData`, API chỉ Chromium có).
 */
export function displayMediaOptions(video: MediaTrackConstraints | boolean): DisplayMediaOptions {
  const opts: DisplayMediaOptions = { video, audio: false };
  if (typeof navigator !== "undefined" && "userAgentData" in navigator) opts.preferCurrentTab = true;
  return opts;
}

/** Map lỗi của `getDisplayMedia` (DOMException.name theo MDN) sang mã typed. */
export function captureErrorCode(err: unknown): CaptureErrorCode {
  const name = typeof err === "object" && err !== null && "name" in err ? String((err as { name: unknown }).name) : "";
  if (name === "NotAllowedError" || name === "SecurityError") return "denied";
  if (name === "AbortError") return "cancelled";
  if (name === "NotSupportedError") return "unsupported";
  return "failed";
}

export function stopStream(stream: MediaStream | null | undefined): void {
  if (!stream) return;
  for (const track of stream.getTracks()) {
    try {
      track.stop();
    } catch {
      // track đã dừng — bỏ qua
    }
  }
}

function waitForVideo(video: HTMLVideoElement): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("frame_timeout")), FRAME_TIMEOUT_MS);
    const done = () => {
      clearTimeout(timer);
      resolve();
    };
    if (video.readyState >= 2 && video.videoWidth > 0) {
      done();
      return;
    }
    video.addEventListener("loadeddata", done, { once: true });
    video.addEventListener("error", () => {
      clearTimeout(timer);
      reject(new Error("video_error"));
    }, { once: true });
  });
}

function canvasToPng(canvas: HTMLCanvasElement): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob((b) => resolve(b), "image/png"));
}

/** Vẽ khung hiện tại của stream lên canvas ⇒ PNG. Ném lỗi nếu không có khung/ngữ cảnh 2D. */
export async function grabFrame(stream: MediaStream): Promise<{ blob: Blob; width: number; height: number }> {
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.srcObject = stream;
  try {
    const ready = waitForVideo(video);
    await video.play();
    await ready;
    const width = video.videoWidth;
    const height = video.videoHeight;
    if (!width || !height) throw new Error("empty_frame");
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("no_canvas_context");
    ctx.drawImage(video, 0, 0, width, height);
    const blob = await canvasToPng(canvas);
    if (!blob) throw new Error("encode_failed");
    return { blob, width, height };
  } finally {
    video.pause();
    video.srcObject = null;
  }
}

/** Hỏi người dùng chọn màn hình/tab, lấy 1 khung ⇒ PNG; mọi track được dừng dù thành công hay lỗi. */
export async function captureScreenshot(): Promise<ScreenshotResult> {
  if (!isScreenCaptureSupported()) return { ok: false, code: "unsupported" };
  let stream: MediaStream | null = null;
  try {
    stream = await navigator.mediaDevices.getDisplayMedia(displayMediaOptions(true));
  } catch (err) {
    return { ok: false, code: captureErrorCode(err) };
  }
  try {
    const frame = await grabFrame(stream);
    return { ok: true, ...frame };
  } catch {
    return { ok: false, code: "failed" };
  } finally {
    stopStream(stream);
  }
}
