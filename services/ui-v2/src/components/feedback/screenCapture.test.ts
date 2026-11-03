import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  captureErrorCode,
  captureScreenshot,
  displayMediaOptions,
  FRAME_TIMEOUT_MS,
  isScreenCaptureSupported,
} from "./screenCapture";

class FakeTrack extends EventTarget {
  kind = "video";
  stop = vi.fn();
}

function fakeStream(): { stream: MediaStream; tracks: FakeTrack[] } {
  const tracks = [new FakeTrack(), new FakeTrack()];
  const stream = {
    getTracks: () => tracks,
    getVideoTracks: () => tracks.slice(0, 1),
  } as unknown as MediaStream;
  return { stream, tracks };
}

function domError(name: string): DOMException {
  return new DOMException("x", name);
}

let getDisplayMedia: ReturnType<typeof vi.fn>;
let videoSize = { w: 1280, h: 720 };

beforeEach(() => {
  getDisplayMedia = vi.fn();
  Object.defineProperty(navigator, "mediaDevices", { value: { getDisplayMedia }, configurable: true });
  Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
  videoSize = { w: 1280, h: 720 };
  Object.defineProperty(HTMLVideoElement.prototype, "videoWidth", { get: () => videoSize.w, configurable: true });
  Object.defineProperty(HTMLVideoElement.prototype, "videoHeight", { get: () => videoSize.h, configurable: true });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (this: HTMLMediaElement) {
    queueMicrotask(() => this.dispatchEvent(new Event("loadeddata")));
    return Promise.resolve();
  });
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
    () => ({ drawImage: vi.fn() }) as unknown as CanvasRenderingContext2D,
  );
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((cb: BlobCallback, type?: string) =>
    cb(new Blob(["png"], { type })),
  );
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  Reflect.deleteProperty(navigator, "mediaDevices");
  Reflect.deleteProperty(window, "isSecureContext");
  Reflect.deleteProperty(HTMLVideoElement.prototype, "videoWidth");
  Reflect.deleteProperty(HTMLVideoElement.prototype, "videoHeight");
});

describe("isScreenCaptureSupported", () => {
  it("true khi có getDisplayMedia trong secure context", () => {
    expect(isScreenCaptureSupported()).toBe(true);
  });

  it("false khi không có mediaDevices / getDisplayMedia (trình duyệt di động)", () => {
    Object.defineProperty(navigator, "mediaDevices", { value: {}, configurable: true });
    expect(isScreenCaptureSupported()).toBe(false);
    Object.defineProperty(navigator, "mediaDevices", { value: undefined, configurable: true });
    expect(isScreenCaptureSupported()).toBe(false);
  });

  it("false ngoài secure context", () => {
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
    expect(isScreenCaptureSupported()).toBe(false);
  });
});

describe("captureErrorCode", () => {
  it.each([
    ["NotAllowedError", "denied"],
    ["SecurityError", "denied"],
    ["AbortError", "cancelled"],
    ["NotSupportedError", "unsupported"],
    ["NotReadableError", "failed"],
    ["InvalidStateError", "failed"],
  ])("%s ⇒ %s", (name, code) => {
    expect(captureErrorCode(domError(name))).toBe(code);
  });

  it("lỗi lạ ⇒ failed", () => {
    expect(captureErrorCode("x")).toBe("failed");
    expect(captureErrorCode(null)).toBe("failed");
  });
});

describe("displayMediaOptions", () => {
  it("chỉ thêm preferCurrentTab khi có navigator.userAgentData (Chromium)", () => {
    expect(displayMediaOptions(true)).toEqual({ video: true, audio: false });
    Object.defineProperty(navigator, "userAgentData", { value: {}, configurable: true });
    try {
      expect(displayMediaOptions(true)).toEqual({ video: true, audio: false, preferCurrentTab: true });
    } finally {
      Reflect.deleteProperty(navigator, "userAgentData");
    }
  });
});

describe("captureScreenshot", () => {
  it("trả PNG 1 khung với kích thước video và dừng mọi track", async () => {
    const { stream, tracks } = fakeStream();
    getDisplayMedia.mockResolvedValue(stream);
    const r = await captureScreenshot();
    expect(r).toMatchObject({ ok: true, width: 1280, height: 720 });
    if (!r.ok) throw new Error("unreachable");
    expect(r.blob.type).toBe("image/png");
    expect(getDisplayMedia).toHaveBeenCalledWith({ video: true, audio: false });
    for (const t of tracks) expect(t.stop).toHaveBeenCalledTimes(1);
  });

  it("không hỗ trợ ⇒ unsupported, không gọi API", async () => {
    Object.defineProperty(navigator, "mediaDevices", { value: undefined, configurable: true });
    expect(await captureScreenshot()).toEqual({ ok: false, code: "unsupported" });
  });

  it("người dùng từ chối ⇒ denied", async () => {
    getDisplayMedia.mockRejectedValue(domError("NotAllowedError"));
    expect(await captureScreenshot()).toEqual({ ok: false, code: "denied" });
  });

  it("huỷ hộp chọn ⇒ cancelled", async () => {
    getDisplayMedia.mockRejectedValue(domError("AbortError"));
    expect(await captureScreenshot()).toEqual({ ok: false, code: "cancelled" });
  });

  it("không có ngữ cảnh canvas ⇒ failed và vẫn dừng track", async () => {
    const { stream, tracks } = fakeStream();
    getDisplayMedia.mockResolvedValue(stream);
    vi.mocked(HTMLCanvasElement.prototype.getContext).mockReturnValue(null);
    expect(await captureScreenshot()).toEqual({ ok: false, code: "failed" });
    for (const t of tracks) expect(t.stop).toHaveBeenCalled();
  });

  it("khung rỗng ⇒ failed", async () => {
    const { stream, tracks } = fakeStream();
    getDisplayMedia.mockResolvedValue(stream);
    videoSize = { w: 0, h: 0 };
    expect(await captureScreenshot()).toEqual({ ok: false, code: "failed" });
    expect(tracks[0].stop).toHaveBeenCalled();
  });

  it("toBlob trả null ⇒ failed", async () => {
    getDisplayMedia.mockResolvedValue(fakeStream().stream);
    vi.mocked(HTMLCanvasElement.prototype.toBlob).mockImplementation((cb: BlobCallback) => cb(null));
    expect(await captureScreenshot()).toEqual({ ok: false, code: "failed" });
  });

  it("play() bị từ chối ⇒ failed, dừng track", async () => {
    const { stream, tracks } = fakeStream();
    getDisplayMedia.mockResolvedValue(stream);
    vi.mocked(HTMLMediaElement.prototype.play).mockRejectedValue(domError("NotAllowedError"));
    expect(await captureScreenshot()).toEqual({ ok: false, code: "failed" });
    expect(tracks[0].stop).toHaveBeenCalled();
  });

  it("không có khung trong FRAME_TIMEOUT_MS ⇒ failed", async () => {
    vi.useFakeTimers();
    const { stream, tracks } = fakeStream();
    getDisplayMedia.mockResolvedValue(stream);
    videoSize = { w: 0, h: 0 };
    vi.mocked(HTMLMediaElement.prototype.play).mockResolvedValue(undefined);
    const p = captureScreenshot();
    await vi.advanceTimersByTimeAsync(FRAME_TIMEOUT_MS + 1);
    expect(await p).toEqual({ ok: false, code: "failed" });
    expect(tracks[0].stop).toHaveBeenCalled();
  });
});
