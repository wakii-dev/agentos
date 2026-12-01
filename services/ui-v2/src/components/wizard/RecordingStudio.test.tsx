/**
 * TD-0148 — studio ghi thao tác mở WS chỉ bằng vé `stream-ticket`. Không mint được vé ⇒
 * báo lỗi và KHÔNG mở WS; tuyệt đối không rơi về `?token=<JWT>` (lọt access log).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { RecordingStudio } from "./RecordingStudio";

const seenUrls: (string | null)[] = [];

vi.mock("@/lib/useBrowserStream", () => ({
  STREAM_W: 1280,
  STREAM_H: 720,
  useBrowserStream: (opts: { wsUrl: string | null }) => {
    seenUrls.push(opts.wsUrl);
    return { status: "disconnected", send: () => {}, scale: 1, disconnect: () => {} };
  },
}));

vi.mock("@/lib/api", () => ({
  api: {
    listSessions: vi.fn(async () => []),
    recordingStart: vi.fn(),
    recordingStreamTicket: vi.fn(),
    recordingStop: vi.fn(),
    recordingDiscard: vi.fn(async () => ({})),
  },
}));

function renderStudio(teamSessionId?: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <RecordingStudio skillId="sk_1" teamSessionId={teamSessionId} onStopped={() => {}} onExit={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.change(screen.getByLabelText("URL cổng thông tin"), {
    target: { value: "https://portal.example.vn/login" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Bắt đầu ghi" }));
}

describe("RecordingStudio — WS chỉ bằng vé (TD-0148)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    seenUrls.length = 0;
    vi.mocked(api.recordingStart).mockResolvedValue({
      recording_id: "rec_1",
      ws_url: "/v2/setup/skills/sk_1/recordings/rec_1/stream",
    } as Awaited<ReturnType<typeof api.recordingStart>>);
  });

  it("mint vé ⇒ WS mang ?ticket=, không token", async () => {
    vi.mocked(api.recordingStreamTicket).mockResolvedValue({ ticket: "tk-9", expires_in: 60 } as never);
    renderStudio();
    await waitFor(() => expect(seenUrls.some((u) => u?.includes("ticket=tk-9"))).toBe(true));
    expect(seenUrls.every((u) => !u?.includes("token"))).toBe(true);
  });

  it("vé lỗi ⇒ báo lỗi, KHÔNG mở WS bằng token", async () => {
    vi.mocked(api.recordingStreamTicket).mockRejectedValue(new Error("503"));
    renderStudio();
    await waitFor(() => expect(screen.getByText(/Không bắt đầu ghi được/)).toBeTruthy());
    expect(seenUrls.every((u) => u === null)).toBe(true);
  });
});

describe("RecordingStudio — source_key chỉ gửi trong phiên dạy việc", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.recordingStart).mockResolvedValue({
      recording_id: "rec_1",
      ws_url: "/v2/setup/skills/sk_1/recordings/rec_1/stream",
    } as Awaited<ReturnType<typeof api.recordingStart>>);
    vi.mocked(api.recordingStreamTicket).mockResolvedValue({ ticket: "tk-1", expires_in: 60 } as never);
  });

  it("trang đứng riêng (không phiên) ⇒ không gửi source_key, BE không trả 400", async () => {
    renderStudio();
    await waitFor(() => expect(api.recordingStart).toHaveBeenCalled());
    const body = vi.mocked(api.recordingStart).mock.calls[0][1];
    expect(body.source_key).toBeNull();
    expect(body.team_session_id).toBeNull();
  });

  it("trong phiên dạy việc ⇒ gửi source_key = skillId kèm team_session_id", async () => {
    renderStudio("ts_9");
    await waitFor(() => expect(api.recordingStart).toHaveBeenCalled());
    const body = vi.mocked(api.recordingStart).mock.calls[0][1];
    expect(body.source_key).toBe("sk_1");
    expect(body.team_session_id).toBe("ts_9");
  });
});
