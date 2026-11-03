import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  baseMime,
  isScreenRecordingSupported,
  MAX_RECORDING_SECONDS,
  pickRecorderMime,
  RECORDER_BITS_PER_SECOND,
  RecordingError,
  RECORDING_VIDEO_CONSTRAINTS,
  startRecording,
} from "./screenRecorder";

class FakeTrack extends EventTarget {
  kind = "video";
  stop = vi.fn();
}

function fakeStream(): { stream: MediaStream; tracks: FakeTrack[] } {
  const tracks = [new FakeTrack(), new FakeTrack()];
  const stream = { getTracks: () => tracks, getVideoTracks: () => tracks.slice(0, 1) } as unknown as MediaStream;
  return { stream, tracks };
}

let supported = new Set<string>();
let emitData = true;
let instances: FakeRecorder[] = [];

class FakeRecorder extends EventTarget {
  static isTypeSupported = vi.fn((m: string) => supported.has(m));
  state: RecordingState = "inactive";
  mimeType: string;
  constructor(
    public stream: MediaStream,
    public options: MediaRecorderOptions = {},
  ) {
    super();
    this.mimeType = options.mimeType ?? "";
    instances.push(this);
  }
  start = vi.fn(() => {
    this.state = "recording";
  });
  stop = vi.fn(() => {
    this.state = "inactive";
    queueMicrotask(() => {
      const ev = new Event("dataavailable") as BlobEvent;
      Object.defineProperty(ev, "data", { value: new Blob(emitData ? ["vid"] : []) });
      this.dispatchEvent(ev);
      this.dispatchEvent(new Event("stop"));
    });
  });
}

let getDisplayMedia: ReturnType<typeof vi.fn>;

beforeEach(() => {
  supported = new Set(["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm", "video/mp4"]);
  emitData = true;
  instances = [];
  getDisplayMedia = vi.fn();
  Object.defineProperty(navigator, "mediaDevices", { value: { getDisplayMedia }, configurable: true });
  Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
  vi.stubGlobal("MediaRecorder", FakeRecorder);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "mediaDevices");
  Reflect.deleteProperty(window, "isSecureContext");
});

async function started(opts?: Parameters<typeof startRecording>[0]) {
  const s = fakeStream();
  getDisplayMedia.mockResolvedValue(s.stream);
  const r = await startRecording(opts);
  if (!r.ok) throw new Error(`start failed: ${r.code}`);
  return { ...s, rec: r.recording, mr: instances[0] };
}

describe("support + mime", () => {
  it("isScreenRecordingSupported cần cả getDisplayMedia và MediaRecorder", () => {
    expect(isScreenRecordingSupported()).toBe(true);
    vi.stubGlobal("MediaRecorder", undefined);
    expect(isScreenRecordingSupported()).toBe(false);
  });

  it.each([
    [["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm", "video/mp4"], "video/webm;codecs=vp9"],
    [["video/webm;codecs=vp8", "video/mp4"], "video/webm;codecs=vp8"],
    [["video/webm", "video/mp4"], "video/webm"],
    [["video/mp4"], "video/mp4"],
    [[], null],
  ])("pickRecorderMime theo thứ tự vp9 → vp8 → webm → mp4 (%j)", (list, expected) => {
    supported = new Set(list);
    expect(pickRecorderMime()).toBe(expected);
  });

  it("baseMime bỏ codecs", () => {
    expect(baseMime("video/webm;codecs=vp9")).toBe("video/webm");
    expect(baseMime("Video/MP4")).toBe("video/mp4");
  });
});

describe("startRecording", () => {
  it("không hỗ trợ ⇒ unsupported", async () => {
    vi.stubGlobal("MediaRecorder", undefined);
    expect(await startRecording()).toEqual({ ok: false, code: "unsupported" });
    expect(getDisplayMedia).not.toHaveBeenCalled();
  });

  it("từ chối / huỷ chọn ⇒ denied / cancelled", async () => {
    getDisplayMedia.mockRejectedValueOnce(new DOMException("x", "NotAllowedError"));
    expect(await startRecording()).toEqual({ ok: false, code: "denied" });
    getDisplayMedia.mockRejectedValueOnce(new DOMException("x", "AbortError"));
    expect(await startRecording()).toEqual({ ok: false, code: "cancelled" });
  });

  it("dùng ràng buộc 720p/15fps, 1,5 Mbps, mime đã chọn, timeslice 1 s", async () => {
    const { rec, mr } = await started();
    expect(getDisplayMedia).toHaveBeenCalledWith({ video: RECORDING_VIDEO_CONSTRAINTS, audio: false });
    expect(RECORDING_VIDEO_CONSTRAINTS).toEqual({
      width: { ideal: 1280, max: 1280 },
      height: { ideal: 720, max: 720 },
      frameRate: { ideal: 15, max: 15 },
    });
    expect(mr.options).toEqual({ videoBitsPerSecond: RECORDER_BITS_PER_SECOND, mimeType: "video/webm;codecs=vp9" });
    expect(RECORDER_BITS_PER_SECOND).toBe(1_500_000);
    expect(mr.start).toHaveBeenCalledWith(1000);
    expect(rec.mimeType).toBe("video/webm");
    rec.cancel();
  });

  it("không mime nào hỗ trợ ⇒ để trình duyệt chọn, blob mặc định video/webm", async () => {
    supported = new Set();
    const { rec, mr } = await started();
    expect(mr.options).toEqual({ videoBitsPerSecond: RECORDER_BITS_PER_SECOND });
    const blob = await rec.stop();
    expect(blob.type).toBe("video/webm");
  });

  it("stop() trả Blob mime gốc, dừng mọi track, done ok reason=stopped", async () => {
    supported = new Set(["video/mp4"]);
    const { rec, tracks } = await started();
    const blob = await rec.stop();
    expect(blob.type).toBe("video/mp4");
    expect(blob.size).toBeGreaterThan(0);
    for (const t of tracks) expect(t.stop).toHaveBeenCalled();
    expect(await rec.done).toMatchObject({ ok: true, reason: "stopped", mimeType: "video/mp4" });
  });

  it("onTick mỗi giây và tự dừng ở 60 s", async () => {
    vi.useFakeTimers();
    const onTick = vi.fn();
    const { rec, tracks } = await started({ onTick });
    await vi.advanceTimersByTimeAsync(59_000);
    expect(onTick).toHaveBeenCalledTimes(59);
    expect(tracks[0].stop).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1000);
    const out = await rec.done;
    expect(out).toMatchObject({ ok: true, reason: "limit", seconds: MAX_RECORDING_SECONDS });
    expect(onTick).toHaveBeenLastCalledWith(60);
    expect(tracks[0].stop).toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(5000);
    expect(onTick).toHaveBeenCalledTimes(60);
  });

  it("maxSeconds bị kẹp về [1, 60]", async () => {
    vi.useFakeTimers();
    const { rec } = await started({ maxSeconds: 3 });
    await vi.advanceTimersByTimeAsync(3000);
    expect(await rec.done).toMatchObject({ ok: true, reason: "limit", seconds: 3 });
    const big = await started({ maxSeconds: 999 });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(await big.rec.done).toMatchObject({ seconds: 60 });
  });

  it("người dùng bấm 'Dừng chia sẻ' (track ended) ⇒ tự dừng", async () => {
    const { rec, tracks } = await started();
    tracks[0].dispatchEvent(new Event("ended"));
    expect(await rec.done).toMatchObject({ ok: true, reason: "track_ended" });
    expect(tracks[1].stop).toHaveBeenCalled();
  });

  it("cancel() ⇒ done cancelled, stop() reject RecordingError(cancelled), dừng track", async () => {
    const { rec, tracks } = await started();
    rec.cancel();
    expect(await rec.done).toEqual({ ok: false, code: "cancelled" });
    await expect(rec.stop()).rejects.toEqual(new RecordingError("cancelled"));
    await expect(rec.stop()).rejects.toMatchObject({ code: "cancelled" });
    expect(tracks[0].stop).toHaveBeenCalled();
  });

  it("không có dữ liệu ⇒ failed", async () => {
    emitData = false;
    const { rec } = await started();
    await expect(rec.stop()).rejects.toMatchObject({ code: "failed" });
    expect(await rec.done).toEqual({ ok: false, code: "failed" });
  });

  it("recorder 'error' ⇒ failed", async () => {
    const { rec, mr } = await started();
    mr.dispatchEvent(new Event("error"));
    expect(await rec.done).toEqual({ ok: false, code: "failed" });
  });

  it("stop() gọi 2 lần chỉ dừng recorder 1 lần, cùng kết quả", async () => {
    const { rec, mr } = await started();
    const [a, b] = await Promise.all([rec.stop(), rec.stop()]);
    expect(a).toBe(b);
    expect(mr.stop).toHaveBeenCalledTimes(1);
  });

  it("MediaRecorder ném khi khởi tạo ⇒ failed, dừng track", async () => {
    vi.stubGlobal(
      "MediaRecorder",
      Object.assign(
        function () {
          throw new DOMException("x", "NotSupportedError");
        },
        { isTypeSupported: () => false },
      ),
    );
    const s = fakeStream();
    getDisplayMedia.mockResolvedValue(s.stream);
    expect(await startRecording()).toEqual({ ok: false, code: "failed" });
    expect(s.tracks[0].stop).toHaveBeenCalled();
  });
});
