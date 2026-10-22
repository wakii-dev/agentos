import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RunLiveView } from "@/components/runs/RunLiveView";
import { EMPTY_LIVE, type RunLiveState } from "@/components/runs/runLiveModel";
import { deviceProbesApi } from "@/lib/deviceProbesApi";
import { ApiError } from "@/lib/http";

vi.mock("@/lib/deviceProbesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/deviceProbesApi")>();
  return { ...actual, deviceProbesApi: { create: vi.fn(), openLogin: vi.fn(), retryJob: vi.fn() } };
});

const LIVE: RunLiveState = {
  ...EMPTY_LIVE,
  lastSeq: 9,
  maps: { map_0: { total: 3, items: {
    0: { step_id: "map_0", index: 0, total: 3, status: "ok", row_label: "Hà Nội" },
    1: { step_id: "map_0", index: 1, total: 3, status: "awaiting_login", row_label: "Đà Nẵng" },
  } } },
  waits: [{ step_id: "fetch_0__device_1", origin: "https://p.example", profile_mode: "isolated", profile_key: "ab", job_id: "job_7", row_label: "Đà Nẵng" }],
};

function renderView(live: RunLiveState = LIVE) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><RunLiveView live={live} connection="open" workflowId="wf_1" /></QueryClientProvider>);
}

beforeEach(() => vi.clearAllMocks());

describe("RunLiveView (R-16)", () => {
  it("hiện từng lượt map i/N với nhãn dòng + trạng thái", () => {
    renderView();
    const list = screen.getByRole("region", { name: "Các lượt của bước map_0" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows.map((r) => r.textContent)).toEqual(["1/3Hà NộiXong", "2/3Đà NẵngChờ đăng nhập", "3/3Lượt 3Chờ"]);
    expect(screen.getByText(/xong 1\/3 lượt/)).toBeTruthy();
  });

  it("'Tôi đã đăng nhập' gọi route có sẵn với job đang chờ", async () => {
    vi.mocked(deviceProbesApi.retryJob).mockResolvedValue({ status: "queued" });
    renderView();
    expect(screen.getByText("Đăng nhập cho: Đà Nẵng")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Tôi đã đăng nhập" }));
    await waitFor(() => expect(deviceProbesApi.retryJob).toHaveBeenCalledWith("job_7"));
    expect(await screen.findByRole("button", { name: "Đã báo — đang chạy tiếp" })).toBeTruthy();
  });

  it("'Mở trang đăng nhập' kiểm phiên rồi mở ĐÚNG hồ sơ của dòng (origin + profile_key)", async () => {
    vi.mocked(deviceProbesApi.create).mockResolvedValue({ items: [
      { probe_id: "dsp_aaaa1111", device_id: "d", origin: "https://p.example", profile_mode: "default", result: "pending", created_at: "" },
      { probe_id: "dsp_bbbb2222", device_id: "d", origin: "https://p.example", profile_mode: "isolated", profile_key: "ab", result: "pending", created_at: "" },
    ] });
    vi.mocked(deviceProbesApi.openLogin).mockResolvedValue({ probe_id: "dsp_bbbb2222", job_id: "j" });
    renderView();
    fireEvent.click(screen.getByRole("button", { name: "Mở trang đăng nhập trên máy" }));
    await waitFor(() => expect(deviceProbesApi.openLogin).toHaveBeenCalledWith("dsp_bbbb2222"));
    expect(deviceProbesApi.create).toHaveBeenCalledWith({ workflow_id: "wf_1" });
    expect(await screen.findByText(/Đã mở trang đăng nhập trên máy/)).toBeTruthy();
  });

  it("người không phải chủ máy ⇒ 404 thành câu dễ hiểu", async () => {
    vi.mocked(deviceProbesApi.retryJob).mockRejectedValue(new ApiError(404, "Not Found", ""));
    renderView();
    fireEvent.click(screen.getByRole("button", { name: "Tôi đã đăng nhập" }));
    expect(await screen.findByText(/Chỉ chủ máy chạy bước này/)).toBeTruthy();
  });

  it("không có gì sống ⇒ không hiện thẻ", () => {
    const { container } = render(<RunLiveView live={EMPTY_LIVE} connection="open" workflowId="wf_1" />);
    expect(container.textContent).toBe("");
  });
});
