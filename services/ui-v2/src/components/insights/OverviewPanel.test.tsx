import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { OverviewPanel } from "@/components/insights/OverviewPanel";
import { insightsApi, type InsightsOverview } from "@/lib/insightsApi";
import { ApiError } from "@/lib/http";
import { fmtDecideTime, overviewLinks, rangeOfDays } from "@/lib/overviewLinks";

vi.mock("@/lib/insightsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsApi")>();
  return { ...actual, insightsApi: { overview: vi.fn() } };
});

const DATA: InsightsOverview = {
  window_days: 30, window_start: "2026-11-16",
  attention: { approvals_pending: 18, approvals_pending_over_24h: 5, needs_review: 7, system_errors: 3, my_tasks: 2 },
  runs: {
    succeeded: 412, failed: 21, waiting: 16, success_rate: 0.95,
    daily: [
      { day: "2026-11-17", succeeded: 13, failed: 1 },
      { day: "2026-11-18", succeeded: 10, failed: 0 },
      { day: "2026-11-19", succeeded: 0, failed: 0 },
    ],
  },
  approvals: { approved: 286, rejected: 19, cancelled: 6, avg_decide_seconds: 12000 },
  top_failing_workflows: [{ workflow_id: "wf_doi_soat", name: "Đối soát ngân hàng", failed: 9 }],
  top_failure_reasons: [{ code: "upstream_timeout", count: 8 }, { code: "read_unconfirmed", count: 2 }],
};

function renderPanel(days = 30) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><OverviewPanel days={days} /></MemoryRouter>
    </QueryClientProvider>,
  );
}

const hrefOf = (name: RegExp | string) => screen.getByRole("link", { name }).getAttribute("href");

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(insightsApi.overview).mockResolvedValue(DATA);
});

describe("OverviewPanel", () => {
  it("hiện bốn nhóm với số của backend, không tính lại", async () => {
    renderPanel();
    await screen.findByTestId("overview-panel");
    for (const name of ["Cần người xử lý ngay", "Ca làm trong 30 ngày", "Phiếu duyệt trong 30 ngày", "Gợi ý"]) {
      expect(screen.getByRole("region", { name })).toBeTruthy();
    }
    expect(screen.getByRole("link", { name: "Phiếu chờ duyệt: 18. Mở danh sách." })).toBeTruthy();
    expect(screen.getByText("5 phiếu chờ quá 24 giờ")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Thành công: 412. Mở danh sách." })).toBeTruthy();
    expect(screen.getByText("95,0%")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Thời gian duyệt trung bình: 3 giờ 20 phút. Mở danh sách." })).toBeTruthy();
  });

  it("mỗi ô mở đúng danh sách đã lọc (R-6)", async () => {
    renderPanel();
    await screen.findByTestId("overview-panel");
    expect(hrefOf(/^Phiếu chờ duyệt:/)).toBe("/approvals?tab=pending");
    expect(hrefOf("5 phiếu chờ quá 24 giờ")).toBe("/approvals?tab=pending&sort=oldest");
    expect(hrefOf(/^AI chưa chắc:/)).toBe("/approvals?tab=failed&kind=needs_review");
    expect(hrefOf(/^Lỗi hệ thống:/)).toBe("/approvals?tab=failed&kind=system");
    expect(hrefOf(/^Việc chờ tôi:/)).toBe("/tasks");
    expect(hrefOf(/^Thành công:/)).toBe("/runs?tab=team&range=30d&status=succeeded");
    expect(hrefOf(/^Lỗi: 21/)).toBe("/runs?tab=errors&range=30d");
    expect(hrefOf(/^Đang chờ:/)).toBe("/runs?tab=pending&range=30d");
    expect(hrefOf(/^Đã duyệt:/)).toBe("/approvals?tab=approved&from=2026-11-16");
    expect(hrefOf(/^Đã từ chối:/)).toBe("/approvals?tab=rejected&from=2026-11-16");
    expect(hrefOf(/^Đã huỷ:/)).toBe("/approvals?tab=all&state=cancelled&from=2026-11-16");
    expect(hrefOf(/^Đối soát ngân hàng:/)).toBe("/runs?tab=errors&range=30d&workflow=wf_doi_soat");
  });

  it("nguyên nhân lỗi là nhãn người đọc, không phải mã kỹ thuật", async () => {
    renderPanel();
    await screen.findByTestId("overview-panel");
    const list = screen.getByRole("link", { name: /^Hệ thống trả lời quá chậm/ });
    expect(list).toBeTruthy();
    expect(screen.queryByText("upstream_timeout")).toBeNull();
    expect(screen.queryByText("read_unconfirmed")).toBeNull();
  });

  it("my_tasks = null ⇒ ẩn ô Việc chờ tôi (không hiện 0)", async () => {
    vi.mocked(insightsApi.overview).mockResolvedValue({ ...DATA, attention: { ...DATA.attention, my_tasks: null } });
    renderPanel();
    await screen.findByTestId("overview-panel");
    expect(screen.queryByRole("link", { name: /^Việc chờ tôi/ })).toBeNull();
    expect(within(screen.getByRole("region", { name: "Cần người xử lý ngay" })).getAllByTestId("overview-cell")).toHaveLength(3);
  });

  it("chưa có phiếu nào được quyết ⇒ thời gian duyệt là —, không phải 0; không có lỗi ⇒ câu trống", async () => {
    vi.mocked(insightsApi.overview).mockResolvedValue({
      ...DATA, approvals: { ...DATA.approvals, avg_decide_seconds: null },
      top_failing_workflows: [], top_failure_reasons: [],
    });
    renderPanel();
    await screen.findByTestId("overview-panel");
    expect(screen.getByRole("link", { name: "Thời gian duyệt trung bình: —. Mở danh sách." })).toBeTruthy();
    expect(screen.getAllByText("Chưa có lỗi nào để gợi ý.")).toHaveLength(2);
  });

  it("đổi cửa sổ ⇒ gọi lại với số ngày mới và liên kết Ca làm đổi range", async () => {
    vi.mocked(insightsApi.overview).mockResolvedValue({ ...DATA, window_days: 90 });
    renderPanel(90);
    await screen.findByTestId("overview-panel");
    expect(insightsApi.overview).toHaveBeenCalledWith(90);
    expect(hrefOf(/^Thành công:/)).toBe("/runs?tab=team&range=90d&status=succeeded");
  });

  it("403 ⇒ nói thiếu quyền metrics.read", async () => {
    vi.mocked(insightsApi.overview).mockRejectedValue(new ApiError(403, "Forbidden", ""));
    renderPanel();
    expect(await screen.findByText(/chưa được cấp quyền metrics.read/)).toBeTruthy();
  });
});

describe("overviewLinks", () => {
  it("cửa sổ ngày → ?range= của trang Ca làm", () => {
    expect([7, 30, 90].map(rangeOfDays)).toEqual(["7d", "30d", "90d"]);
    expect(overviewLinks.runs("mine", 7)).toBe("/runs?tab=mine&range=7d");
  });

  it.each([
    [null, "—"], [20, "dưới 1 phút"], [600, "10 phút"], [3600, "1 giờ"], [12000, "3 giờ 20 phút"],
  ])("thời gian duyệt %s giây → %s", (seconds, text) => {
    expect(fmtDecideTime(seconds)).toBe(text);
  });
});
