/**
 * platform-feedback R-1, R-3, R-4, R-14 — nút nổi: hiện khi settings 200, ẩn khi 404/403/lỗi mạng; gắn
 * trong AppShell với ErrorBoundary riêng (widget lỗi ⇒ trang vẫn chạy, nút biến mất); chụp gọi ngay trong
 * cú bấm và ẩn panel lúc chụp (bản nháp giữ nguyên); quay có bộ đếm giây + nút dừng.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "@/lib/http";
import type { FeedbackSettings } from "@/lib/feedbackTypes";
import type { RecordingOutcome } from "@/components/feedback/screenRecorder";

const h = vi.hoisted(() => ({ throwOnInstall: false }));

vi.mock("@/lib/feedbackApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/feedbackApi")>();
  return { ...actual, feedbackApi: { ...actual.feedbackApi, settings: vi.fn(), submit: vi.fn() } };
});
vi.mock("@/components/feedback/screenCapture", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/components/feedback/screenCapture")>();
  return { ...actual, isScreenCaptureSupported: vi.fn(() => true), captureScreenshot: vi.fn() };
});
vi.mock("@/components/feedback/screenRecorder", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/components/feedback/screenRecorder")>();
  return { ...actual, isScreenRecordingSupported: vi.fn(() => true), startRecording: vi.fn() };
});
vi.mock("@/components/feedback/diagnostics", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/components/feedback/diagnostics")>();
  return {
    ...actual,
    // Gọi bản thật (bọc console thật) để test được "tắt ⇒ console không bị bọc" (review finding 7).
    installDiagnostics: vi.fn(() => {
      if (h.throwOnInstall) throw new Error("widget hỏng");
      actual.installDiagnostics();
    }),
  };
});
vi.mock("@/lib/useCapability", () => ({ useCapabilitySet: () => ({ can: () => true, loading: false }) }));
vi.mock("@/lib/api", () => ({ api: { currentUser: () => ({ username: "u", name: "U" }), logout: vi.fn() } }));

const { feedbackApi } = await import("@/lib/feedbackApi");
const { captureScreenshot, isScreenCaptureSupported } = await import("@/components/feedback/screenCapture");
const { startRecording } = await import("@/components/feedback/screenRecorder");
const { consoleEntries, installDiagnostics, isDiagnosticsInstalled, uninstallDiagnostics } = await import("@/components/feedback/diagnostics");
const { FeedbackButton } = await import("@/components/feedback/FeedbackButton");
const { FEEDBACK_KEYS } = await import("@/components/feedback/useFeedbackSettings");
const { AppShell } = await import("@/components/AppShell");

const SETTINGS: FeedbackSettings = {
  enabled: true,
  transitions: {},
  limits: {
    max_files: 5, max_total_bytes: 52428800, max_description: 4000, max_reply: 4000, max_recording_seconds: 60,
    attachment_retention_days: 90, closed_retention_days: 30,
    allowed_types: ["image/png", "image/jpeg", "image/gif", "image/webp", "video/webm", "video/mp4", "text/plain", "application/json", ".log"],
  },
};

function renderWith(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const result = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/overview"]}>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...result, client };
}

/** Refetch settings với lỗi cho trước (vd mở chi tiết sau 5 phút / mạng nối lại) và chờ query lắng. */
async function refetchSettingsWith(client: QueryClient, error: Error) {
  vi.mocked(feedbackApi.settings).mockRejectedValue(error);
  await act(async () => {
    await client.refetchQueries({ queryKey: FEEDBACK_KEYS.settings });
  });
  expect(client.getQueryState(FEEDBACK_KEYS.settings)?.error).toBe(error);
  // react-query báo observer qua notifyManager (setTimeout 0) ⇒ chờ một vòng để component render lại.
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

const DISABLED_404 = () => new ApiError(404, "Not Found", JSON.stringify({ detail: { error: "FEEDBACK_DISABLED", detail: "tắt" } }));

const button = () => screen.findByRole("button", { name: /Báo lỗi & góp ý/ });

beforeEach(() => {
  vi.clearAllMocks();
  h.throwOnInstall = false;
  vi.mocked(feedbackApi.settings).mockResolvedValue(SETTINGS);
  vi.mocked(isScreenCaptureSupported).mockReturnValue(true);
});
afterEach(() => {
  vi.useRealTimers();
  uninstallDiagnostics();
});

describe("hiện / ẩn theo settings (R-14)", () => {
  it("settings 200 ⇒ nút nổi có aria-label, fixed góc phải dưới, z-40", async () => {
    renderWith(<FeedbackButton />);
    const btn = await button();
    expect(btn.textContent).toContain("Báo lỗi");
    expect(btn.className).toMatch(/\bfixed\b/);
    expect(btn.className).toMatch(/\bbottom-5\b/);
    expect(btn.className).toMatch(/\bright-5\b/);
    expect(btn.className).toMatch(/\bz-40\b/);
    expect(installDiagnostics).toHaveBeenCalled();
  });

  it.each([
    ["404 FEEDBACK_DISABLED", new ApiError(404, "Not Found", JSON.stringify({ detail: { error: "FEEDBACK_DISABLED", detail: "tắt" } }))],
    ["403", new ApiError(403, "Forbidden", "")],
    ["lỗi mạng", new TypeError("Failed to fetch")],
  ])("%s ⇒ không render nút", async (_label, error) => {
    vi.mocked(feedbackApi.settings).mockRejectedValue(error);
    const { container } = renderWith(<FeedbackButton />);
    await waitFor(() => expect(feedbackApi.settings).toHaveBeenCalled());
    await act(async () => {});
    expect(screen.queryByRole("button", { name: /Báo lỗi/ })).toBeNull();
    expect(container.innerHTML).toBe("");
  });
});

describe("chẩn đoán chỉ bật khi tính năng bật (review finding 7)", () => {
  it("settings 404 ⇒ không bọc console.error/warn", async () => {
    const originalError = console.error;
    const originalWarn = console.warn;
    vi.mocked(feedbackApi.settings).mockRejectedValue(
      new ApiError(404, "Not Found", JSON.stringify({ detail: { error: "FEEDBACK_DISABLED", detail: "tắt" } })),
    );
    renderWith(<FeedbackButton />);
    await waitFor(() => expect(feedbackApi.settings).toHaveBeenCalled());
    await act(async () => {});
    expect(installDiagnostics).not.toHaveBeenCalled();
    expect(isDiagnosticsInstalled()).toBe(false);
    expect(console.error).toBe(originalError);
    expect(console.warn).toBe(originalWarn);
  });

  it("settings 200 ⇒ bọc; widget gỡ ⇒ trả console gốc", async () => {
    const originalError = console.error;
    const { unmount } = renderWith(<FeedbackButton />);
    await button();
    expect(isDiagnosticsInstalled()).toBe(true);
    expect(console.error).not.toBe(originalError);
    unmount();
    expect(isDiagnosticsInstalled()).toBe(false);
    expect(console.error).toBe(originalError);
  });
});

describe("refetch settings lỗi sau khi đã bật (review pass 2, issue 3)", () => {
  it("success rồi refetch 500 ⇒ nút vẫn hiện, console vẫn bọc, buffer giữ nguyên", async () => {
    // Câm console gốc TRƯỚC khi widget bọc ⇒ wrapper vẫn ghi buffer nhưng không in ra output test.
    const silenced = vi.spyOn(console, "error").mockImplementation(() => {});
    const originalError = console.error;
    const { client, unmount } = renderWith(<FeedbackButton />);
    await button();
    console.error("loi truoc refetch");
    expect(consoleEntries().map((e) => e.message)).toContain("loi truoc refetch");
    const wrapped = console.error;
    expect(wrapped).not.toBe(originalError);
    await refetchSettingsWith(client, new ApiError(500, "Internal Server Error", ""));
    expect(client.getQueryState(FEEDBACK_KEYS.settings)?.status).toBe("error");
    expect(screen.getByRole("button", { name: /Báo lỗi & góp ý/ })).toBeTruthy();
    expect(isDiagnosticsInstalled()).toBe(true);
    expect(console.error).toBe(wrapped);
    expect(consoleEntries().map((e) => e.message)).toContain("loi truoc refetch");
    unmount();
    silenced.mockRestore();
  });

  it("success rồi refetch lỗi mạng ⇒ nút vẫn hiện", async () => {
    const { client } = renderWith(<FeedbackButton />);
    await button();
    await refetchSettingsWith(client, new TypeError("Failed to fetch"));
    expect(screen.getByRole("button", { name: /Báo lỗi & góp ý/ })).toBeTruthy();
    expect(isDiagnosticsInstalled()).toBe(true);
  });

  it.each([
    ["404 FEEDBACK_DISABLED", DISABLED_404],
    ["403", () => new ApiError(403, "Forbidden", "")],
  ])("success rồi refetch %s ⇒ nút ẩn, console trả về bản gốc", async (_label, makeError) => {
    const originalError = console.error;
    const { client } = renderWith(<FeedbackButton />);
    await button();
    expect(console.error).not.toBe(originalError);
    await refetchSettingsWith(client, makeError());
    expect(screen.queryByRole("button", { name: /Báo lỗi/ })).toBeNull();
    expect(isDiagnosticsInstalled()).toBe(false);
    expect(console.error).toBe(originalError);
  });

  it("đang quay rồi refetch 404 ⇒ huỷ bản quay (dừng track), thanh quay biến mất", async () => {
    const cancel = vi.fn();
    vi.mocked(startRecording).mockResolvedValue({
      ok: true,
      recording: { mimeType: "video/webm", stop: vi.fn(), cancel, done: new Promise<RecordingOutcome>(() => {}) },
    });
    const { client } = renderWith(<FeedbackButton />);
    fireEvent.click(await button());
    fireEvent.click(screen.getByRole("button", { name: /Quay màn hình/ }));
    await screen.findByRole("timer");
    await refetchSettingsWith(client, DISABLED_404());
    expect(cancel).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("timer")).toBeNull();
  });

  it("đang quay rồi refetch 500 ⇒ không huỷ, thanh quay vẫn còn", async () => {
    const cancel = vi.fn();
    vi.mocked(startRecording).mockResolvedValue({
      ok: true,
      recording: { mimeType: "video/webm", stop: vi.fn(), cancel, done: new Promise<RecordingOutcome>(() => {}) },
    });
    const { client } = renderWith(<FeedbackButton />);
    fireEvent.click(await button());
    fireEvent.click(screen.getByRole("button", { name: /Quay màn hình/ }));
    await screen.findByRole("timer");
    await refetchSettingsWith(client, new ApiError(502, "Bad Gateway", ""));
    expect(cancel).not.toHaveBeenCalled();
    expect(screen.getByRole("timer")).toBeTruthy();
  });

  it("bảng chọn chia sẻ đang mở rồi refetch 404 ⇒ bản quay đến muộn bị huỷ", async () => {
    let resolveStart!: (v: Awaited<ReturnType<typeof startRecording>>) => void;
    vi.mocked(startRecording).mockReturnValue(new Promise((r) => { resolveStart = r; }));
    const cancel = vi.fn();
    const { client } = renderWith(<FeedbackButton />);
    fireEvent.click(await button());
    fireEvent.click(screen.getByRole("button", { name: /Quay màn hình/ }));
    await refetchSettingsWith(client, DISABLED_404());
    await act(async () => {
      resolveStart({ ok: true, recording: { mimeType: "video/webm", stop: vi.fn(), cancel, done: new Promise<RecordingOutcome>(() => {}) } });
    });
    expect(cancel).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("timer")).toBeNull();
  });
});

describe("gắn trong AppShell (R-1)", () => {
  it("AppShell có nút nổi", async () => {
    renderWith(<AppShell><div>noi-dung</div></AppShell>);
    expect(await button()).toBeTruthy();
    expect(screen.getByText("noi-dung")).toBeTruthy();
  });

  it("widget ném lỗi ⇒ trang vẫn render, nút biến mất, không hiện khung lỗi toàn app", async () => {
    h.throwOnInstall = true;
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    renderWith(<AppShell><div>noi-dung</div></AppShell>);
    await waitFor(() => expect(installDiagnostics).toHaveBeenCalled());
    await act(async () => {});
    expect(screen.getByText("noi-dung")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Báo lỗi/ })).toBeNull();
    expect(screen.queryByText("Đã xảy ra lỗi hiển thị")).toBeNull();
    spy.mockRestore();
  });

  it("không có QueryClient ⇒ không có widget, shell vẫn chạy", () => {
    render(<MemoryRouter><AppShell><div>noi-dung</div></AppShell></MemoryRouter>);
    expect(screen.getByText("noi-dung")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Báo lỗi/ })).toBeNull();
  });
});

describe("chụp màn hình (R-3)", () => {
  async function openAndType() {
    renderWith(<FeedbackButton />);
    fireEvent.click(await button());
    fireEvent.change(screen.getByLabelText(/^Mô tả/), { target: { value: "Bảng không tải" } });
  }

  it("gọi captureScreenshot ngay trong cú bấm, ẩn panel lúc chụp, ảnh vào danh sách, mô tả giữ nguyên", async () => {
    let resolve!: (v: Awaited<ReturnType<typeof captureScreenshot>>) => void;
    vi.mocked(captureScreenshot).mockReturnValue(new Promise((r) => { resolve = r; }));
    await openAndType();
    fireEvent.click(screen.getByRole("button", { name: "Chụp màn hình" }));
    expect(captureScreenshot).toHaveBeenCalledTimes(1); // đồng bộ, trong handler
    expect(screen.queryByRole("dialog")).toBeNull(); // panel tạm ẩn
    await act(async () => resolve({ ok: true, blob: new Blob(["png"], { type: "image/png" }), width: 10, height: 10 }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toBeTruthy();
    expect((screen.getByLabelText(/^Mô tả/) as HTMLTextAreaElement).value).toBe("Bảng không tải");
    expect(screen.getByRole("list", { name: "Tệp sẽ gửi" }).textContent).toMatch(/screenshot-.*\.png/);
  });

  it("từ chối ⇒ thông báo + nút 'Tải ảnh lên'", async () => {
    vi.mocked(captureScreenshot).mockResolvedValue({ ok: false, code: "denied" });
    await openAndType();
    expect(screen.queryByRole("button", { name: "Tải ảnh lên" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Chụp màn hình" }));
    expect(await screen.findByText(/Chưa được cho phép chụp màn hình/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Tải ảnh lên" })).toBeTruthy();
  });

  it("trình duyệt không hỗ trợ ⇒ không có nút chụp, có 'Tải ảnh lên'", async () => {
    vi.mocked(isScreenCaptureSupported).mockReturnValue(false);
    renderWith(<FeedbackButton />);
    fireEvent.click(await button());
    expect(screen.queryByRole("button", { name: "Chụp màn hình" })).toBeNull();
    expect(screen.getByRole("button", { name: "Tải ảnh lên" })).toBeTruthy();
  });
});

describe("quay màn hình (R-4)", () => {
  it("đếm giây, nút Dừng gọi stop(), video vào danh sách", async () => {
    let tick: (s: number) => void = () => {};
    let finish!: (o: RecordingOutcome) => void;
    const stop = vi.fn(() => Promise.resolve(new Blob()));
    vi.mocked(startRecording).mockImplementation(async (opts) => {
      tick = opts?.onTick ?? tick;
      return {
        ok: true,
        recording: { mimeType: "video/webm", stop, cancel: vi.fn(), done: new Promise<RecordingOutcome>((r) => { finish = r; }) },
      };
    });
    renderWith(<FeedbackButton />);
    fireEvent.click(await button());
    fireEvent.click(screen.getByRole("button", { name: /Quay màn hình \(tối đa 60 giây\)/ }));
    expect(startRecording).toHaveBeenCalledWith(expect.objectContaining({ maxSeconds: 60 }));
    expect(screen.queryByRole("dialog")).toBeNull();
    const timer = await screen.findByRole("timer");
    act(() => tick(12));
    expect(timer.textContent).toBe("Đang quay 12/60 giây");
    fireEvent.click(screen.getByRole("button", { name: "Dừng quay" }));
    expect(stop).toHaveBeenCalled();
    await act(async () => finish({ ok: true, blob: new Blob(["v"], { type: "video/webm" }), mimeType: "video/webm", seconds: 12, reason: "stopped" }));
    await screen.findByRole("dialog");
    expect(screen.getByRole("list", { name: "Tệp sẽ gửi" }).textContent).toMatch(/recording-.*\.webm/);
  });

  it("widget gỡ trước khi startRecording xong ⇒ huỷ bản quay đến muộn (review finding 8)", async () => {
    let resolveStart!: (v: Awaited<ReturnType<typeof startRecording>>) => void;
    vi.mocked(startRecording).mockReturnValue(new Promise((r) => { resolveStart = r; }));
    const cancel = vi.fn();
    const { unmount } = renderWith(<FeedbackButton />);
    fireEvent.click(await button());
    fireEvent.click(screen.getByRole("button", { name: /Quay màn hình/ }));
    expect(startRecording).toHaveBeenCalledTimes(1);
    unmount(); // vd đăng xuất trong lúc bảng chọn chia sẻ đang mở
    await act(async () => {
      resolveStart({ ok: true, recording: { mimeType: "video/webm", stop: vi.fn(), cancel, done: new Promise<RecordingOutcome>(() => {}) } });
    });
    expect(cancel).toHaveBeenCalledTimes(1);
  });

  it("không bắt đầu được ⇒ panel quay lại với thông báo", async () => {
    vi.mocked(startRecording).mockResolvedValue({ ok: false, code: "unsupported" });
    renderWith(<FeedbackButton />);
    fireEvent.click(await button());
    fireEvent.click(screen.getByRole("button", { name: /Quay màn hình/ }));
    expect(await screen.findByText(/không hỗ trợ chụp hoặc quay/)).toBeTruthy();
  });
});
