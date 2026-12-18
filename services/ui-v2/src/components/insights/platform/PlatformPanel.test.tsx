import { beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { PlatformHeader } from "@/components/insights/platform/PlatformHeader";
import { PlatformPanel } from "@/components/insights/platform/PlatformPanel";
import { platformSummary } from "@/components/insights/platform/__fixtures__/summary";
import { ApiError } from "@/lib/http";
import { insightsPlatformApi, type PlatformScope, type PlatformSummary } from "@/lib/insightsPlatformApi";

vi.mock("@/lib/insightsPlatformApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsPlatformApi")>();
  return { ...actual, insightsPlatformApi: { summary: vi.fn() } };
});

function Where() {
  const loc = useLocation();
  return <p data-testid="where">{loc.pathname + loc.search}</p>;
}

function renderAt(path = "/insights/overview?department=all") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/insights/:tab" element={<><PlatformHeader win="7" /><PlatformPanel win="7" /><Where /></>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const where = () => screen.getByTestId("where").textContent ?? "";
const text = (id: string) => screen.getByTestId(id).textContent ?? "";
const tip = (el: HTMLElement) => el.querySelector("title")?.textContent;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(insightsPlatformApi.summary).mockImplementation(async (scope: PlatformScope) => platformSummary({ tenant: scope.tenant ?? null }));
});

describe("các khối của dashboard nền tảng (R-9)", () => {
  it("gọi summary đúng kỳ và hiện đủ các khối", async () => {
    renderAt();
    await screen.findByTestId("platform-panel");
    expect(insightsPlatformApi.summary).toHaveBeenCalledWith({ window: "7" });
    for (const id of [
      "platform-kpis", "platform-runs", "platform-outcomes", "platform-timing", "platform-header",
      "platform-departments", "platform-growth", "platform-top-auto", "platform-top-manual", "platform-heatmap", "platform-cards", "platform-attention",
    ]) expect(screen.getByTestId(id), id).toBeTruthy();
    expect(screen.queryByTestId("platform-timing-workflows")).toBeNull();
    expect(screen.getByRole("heading", { name: "Tổng quan nền tảng", hidden: true })).toBeTruthy();
    expect(screen.getByText(/Kỳ này: 12\/12\/2026 – 18\/12\/2026 · so với kỳ trước: 05\/12\/2026 – 11\/12\/2026/)).toBeTruthy();
  });

  it("sáu ô số: số kỳ này, phụ đề và đường xu hướng; không có số quy đổi làm tay hay giờ tiết kiệm", async () => {
    renderAt();
    await screen.findByTestId("platform-kpis");
    expect(text("kpi-workers-value")).toBe("24");
    expect(text("kpi-workers")).toContain("24 có chạy trong kỳ / 31 đã tạo");
    expect(text("kpi-workers")).not.toContain("đang hoạt động");
    expect(text("kpi-workflows-value")).toBe("29 / 38");
    expect(text("kpi-runs-value")).toMatch(/^1\.?000$/);
    expect(text("kpi-full-auto-value")).toBe("71%");
    expect(text("kpi-duration-value")).toBe("4′10″");
    expect(text("kpi-duration")).toContain("máy 1′50″ + chờ 2′20″");
    expect(text("kpi-errors-value")).toBe("3,2%");
    expect(within(screen.getByTestId("platform-kpis")).getAllByRole("img")).toHaveLength(6);
    expect(screen.queryByText(/giờ công|tiết kiệm|làm tay/i)).toBeNull();
  });

  it("so với kỳ trước: màu theo nghĩa (lỗi tăng = xấu, thời gian giảm = tốt), không theo chiều của số", async () => {
    renderAt();
    await screen.findByTestId("platform-kpis");
    expect(text("kpi-runs-delta")).toContain("Tăng 25% so với kỳ trước");
    expect(text("kpi-full-auto-delta")).toContain("Tăng 4 điểm so với kỳ trước");
    expect(screen.getByTestId("kpi-full-auto-delta").className).toContain("text-status-ok");
    expect(text("kpi-errors-delta")).toContain("Tăng 0,6 điểm so với kỳ trước");
    expect(screen.getByTestId("kpi-errors-delta").className).toContain("text-status-err");
    expect(text("kpi-duration-delta")).toContain("Giảm 35″ so với kỳ trước");
    expect(screen.getByTestId("kpi-duration-delta").className).toContain("text-status-ok");
    expect(text("kpi-workers-delta")).toContain("Tăng 5 so với kỳ trước");
  });

  it("cột chồng lượt chạy: mỗi mốc một cột có tooltip, mô tả nêu tổng và mốc cao nhất", async () => {
    renderAt();
    const plot = await screen.findByTestId("platform-runs-plot");
    expect(plot.getAttribute("role")).toBe("img");
    expect(plot.getAttribute("aria-label")).toMatch(/^Lượt chạy theo ngày: tổng 1\.?000, cao nhất 175 vào 13\/12$/);
    expect(tip(screen.getByTestId("platform-runs-bar-2026-12-12"))).toBe("12/12: 120 trọn luồng, 40 có người, 5 đang chạy, 4 lỗi");
    expect(screen.getByTestId("platform-runs-plot").querySelectorAll("g[data-testid^='platform-runs-bar-']")).toHaveLength(7);
  });

  it("kỳ Hôm nay vẽ theo giờ", async () => {
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({
      hourly: true, granularity: "hour", window: "today", buckets: ["2026-12-18T08:00", "2026-12-18T09:00"],
      runs_by_bucket: [
        { bucket: "2026-12-18T08:00", full_auto: 3, human: 1, failed: 0, running: 0 },
        { bucket: "2026-12-18T09:00", full_auto: 5, human: 2, failed: 1, running: 1 },
      ],
    }));
    renderAt();
    const plot = await screen.findByTestId("platform-runs-plot");
    expect(plot.getAttribute("aria-label")).toContain("Lượt chạy theo giờ: tổng 13, cao nhất 9 vào 09:00");
    expect(screen.getByRole("heading", { name: "Lượt chạy theo giờ" })).toBeTruthy();
  });

  it("kỳ dài vẽ theo tuần (nhãn 'Tuần dd/MM') hoặc theo tháng (nhãn 'MM/yyyy'), tiêu đề và phụ đề đổi theo", async () => {
    const weeks = ["2026-11-30", "2026-12-07", "2026-12-14"];
    const row = (bucket: string, full_auto: number) => ({ bucket, full_auto, human: 0, failed: 0, running: 0 });
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({
      granularity: "week", buckets: weeks, runs_by_bucket: weeks.map((b, i) => row(b, 10 * (i + 1))),
      timing_by_bucket: weeks.map((bucket) => ({ bucket, machine_p50_s: 60, wait_p50_s: 30, total_p90_s: 200 })),
    }));
    renderAt();
    const plot = await screen.findByTestId("platform-runs-plot");
    expect(plot.getAttribute("aria-label")).toBe("Lượt chạy theo tuần: tổng 60, cao nhất 30 vào Tuần 14/12");
    expect(tip(screen.getByTestId("platform-runs-bar-2026-12-07"))).toContain("Tuần 07/12: 20 trọn luồng");
    expect([...plot.querySelectorAll("text")].map((x) => x.textContent)).toContain("Tuần 14/12");
    expect(within(screen.getByTestId("platform-timing")).getByText("p50 và p90, theo tuần")).toBeTruthy();
    expect(tip(screen.getByTestId("platform-timing-bar-2026-12-07"))).toContain("Tuần 07/12: máy 1′00″");
  });

  it("kỳ rất dài vẽ theo tháng", async () => {
    const months = ["2026-10", "2026-11", "2026-12"];
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({
      granularity: "month", buckets: months,
      runs_by_bucket: months.map((bucket, i) => ({ bucket, full_auto: 100 * (i + 1), human: 0, failed: 0, running: 0 })),
      timing_by_bucket: months.map((bucket) => ({ bucket, machine_p50_s: 60, wait_p50_s: null, total_p90_s: 90 })),
    }));
    renderAt();
    const plot = await screen.findByTestId("platform-runs-plot");
    expect(plot.getAttribute("aria-label")).toBe("Lượt chạy theo tháng: tổng 600, cao nhất 300 vào 12/2026");
    expect([...plot.querySelectorAll("text")].map((x) => x.textContent)).toContain("12/2026");
    expect(within(screen.getByTestId("platform-timing")).getByText("p50 và p90, theo tháng")).toBeTruthy();
  });

  it("kỳ không có lượt nào ⇒ nói rõ, không vẽ cột 0", async () => {
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({
      outcomes: { full_auto: 0, human: 0, failed: 0, running: 0 },
      runs_by_bucket: platformSummary().runs_by_bucket.map((r) => ({ ...r, full_auto: 0, human: 0, failed: 0, running: 0 })),
    }));
    renderAt();
    await screen.findByTestId("platform-panel");
    expect(within(screen.getByTestId("platform-runs")).getByText("Chưa có lượt chạy trong kỳ này.")).toBeTruthy();
    expect(within(screen.getByTestId("platform-outcomes")).getByText("Chưa có lượt chạy trong kỳ này.")).toBeTruthy();
    expect(screen.queryByTestId("platform-runs-plot")).toBeNull();
  });

  it("vòng kết quả: bốn nhóm cộng đúng tổng, ở giữa là tỉ lệ trọn luồng", async () => {
    renderAt();
    const donut = await screen.findByTestId("platform-donut");
    expect(donut.textContent).toContain("71%");
    expect(donut.textContent).toContain("trọn luồng");
    expect(donut.getAttribute("aria-label")).toContain("Máy tự làm hết: 710 (71%)");
    expect(text("platform-outcome-human")).toContain("22%");
    expect(text("platform-outcome-running")).toContain("3,8%");
    expect(text("platform-outcome-failed")).toContain("3,2%");
    expect(donut.querySelectorAll("circle")).toHaveLength(4);
  });

  it("thời gian: mốc không có số để trống", async () => {
    renderAt();
    await screen.findByTestId("platform-timing-plot");
    expect(screen.getByTestId("platform-timing-bar-2026-12-14").querySelectorAll("rect")).toHaveLength(0);
    expect(screen.getByTestId("platform-timing-bar-2026-12-12").querySelectorAll("rect")).toHaveLength(2);
    expect(tip(screen.getByTestId("platform-timing-bar-2026-12-12"))).toBe("12/12: máy 1′40″, chờ 2′10″, tổng p90 11′40″");
  });

  it("theo phòng ban: thanh có lượt và tỉ lệ trọn luồng; phòng 0 lượt ghi 'chưa chạy'", async () => {
    renderAt();
    await screen.findByTestId("platform-departments");
    expect(text("platform-dept-row-ams")).toContain("600");
    expect(text("platform-dept-row-ams")).toContain("78%");
    expect(text("platform-dept-row-hr")).toContain("chưa chạy");
    expect(text("platform-dept-row-hr")).toContain("—");
  });

  it("đà tăng: hai đường 12 tháng, mô tả đọc tháng cuối", async () => {
    renderAt();
    const plot = await screen.findByTestId("platform-growth-plot");
    expect(plot.getAttribute("aria-label")).toBe("Nhân viên số & quy trình theo tháng: tháng 12/26 có 30 nhân viên số và 39 quy trình");
    expect(tip(screen.getByTestId("platform-growth-2026-04"))).toBe("04/26: 14 nhân viên số, 15 quy trình");
  });

  it("top quy trình: hai ô riêng, mỗi ô đúng dữ liệu của mình; tên phòng và pháp nhân tra từ bảng của phản hồi", async () => {
    renderAt();
    const auto = await screen.findByTestId("platform-top-auto");
    const manual = screen.getByTestId("platform-top-manual");
    expect(within(auto).getByRole("heading", { name: "Top quy trình chạy tự động" })).toBeTruthy();
    expect(within(manual).getByRole("heading", { name: "Top quy trình kích hoạt" })).toBeTruthy();
    expect(within(auto).getAllByRole("listitem").map((li) => li.getAttribute("data-testid"))).toEqual(["platform-top-auto-wf-1", "platform-top-auto-wf-3"]);
    expect(within(manual).getAllByRole("listitem").map((li) => li.getAttribute("data-testid"))).toEqual([
      "platform-top-manual-wf-2", "platform-top-manual-wf-1", "platform-top-manual-wf-5",
    ]);
    expect(text("platform-top-auto-wf-1")).toContain("AMS · FPTShop");
    expect(text("platform-top-auto-wf-1")).toContain("320");
    expect(text("platform-top-manual-wf-1")).toContain("80");
    expect(text("platform-top-manual-wf-2")).toContain("Kế toán · Long Châu");
    expect(screen.getByTestId("platform-top-auto-wf-1").getAttribute("title")).toBe("Phân loại ticket: 320 lượt, 260 trọn luồng, 40 có người duyệt, 10 lỗi");
    expect(screen.queryByTestId("platform-top")).toBeNull();
  });

  it("top quy trình: mỗi ô có trạng thái rỗng riêng", async () => {
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({ top_workflows_auto: [] }));
    renderAt();
    const auto = await screen.findByTestId("platform-top-auto");
    expect(within(auto).getByText("Chưa có lượt chạy theo lịch trong kỳ này.")).toBeTruthy();
    expect(within(auto).queryByRole("list")).toBeNull();
    expect(within(screen.getByTestId("platform-top-manual")).getAllByRole("listitem")).toHaveLength(3);

    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({ top_workflows_manual: [] }));
    cleanup();
    renderAt();
    const manual = await screen.findByTestId("platform-top-manual");
    expect(within(manual).getByText("Chưa có lượt kích hoạt trong kỳ này.")).toBeTruthy();
    expect(within(screen.getByTestId("platform-top-auto")).getAllByRole("listitem")).toHaveLength(2);
  });

  it("các hàng lưới lấp đầy chiều ngang và cao bằng nhau (items-stretch)", async () => {
    renderAt();
    await screen.findByTestId("platform-panel");
    for (const id of ["platform-row-runs", "platform-row-trends", "platform-row-departments", "platform-row-top"]) {
      expect(screen.getByTestId(id).className, id).toContain("items-stretch");
      expect(screen.getByTestId(id).className, id).toContain("grid");
    }
    expect(screen.getByTestId("platform-row-trends").children).toHaveLength(2);
    expect(screen.getByTestId("platform-row-departments").children).toHaveLength(2);
    expect(screen.getByTestId("platform-row-top").children).toHaveLength(2);
  });

  it("giờ cao điểm: mô tả nêu ô cao nhất, mỗi ô có số lượt", async () => {
    renderAt();
    const grid = await screen.findByTestId("platform-heatmap-grid");
    expect(grid.getAttribute("aria-label")).toBe("Giờ cao điểm: cao nhất 28 lượt vào T2, 18h");
    expect(tip(screen.getByTestId("platform-heat-0-18"))).toBe("T2, 18h: 28 lượt");
    expect(tip(screen.getByTestId("platform-heat-6-3"))).toBe("CN, 3h: 0 lượt");
    expect(grid.querySelectorAll("rect")).toHaveLength(7 * 24);
  });

  it("cần chú ý: quy trình không có lượt gộp một ô có số đếm, phòng và quy trình lỗi mỗi mục một ô", async () => {
    renderAt();
    await screen.findByTestId("platform-attention");
    const idle = screen.getByTestId("platform-attention-idle-workflows");
    expect(idle.textContent).toContain("2 quy trình đã phát hành nhưng 0 lượt trong kỳ");
    expect(within(idle).getByText("Tra cứu chính sách")).toBeTruthy();
    expect(text("platform-attention-department-hr")).toBe("HR chưa có lượt chạy nào trong kỳ");
    expect(text("platform-attention-error-wf-7")).toBe("Đối chiếu hoá đơn NCC: lỗi 15%");
  });

  it("không có gì cần chú ý ⇒ nói rõ", async () => {
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({ attention: [] }));
    renderAt();
    expect(await screen.findByText("Không có gì cần chú ý trong kỳ này.")).toBeTruthy();
  });
});

describe("thẻ từng phòng (R-6, R-9)", () => {
  it("thẻ của phòng có dashboard là nút; bấm ghi ?department=<id> và giữ kỳ", async () => {
    renderAt("/insights/overview?department=all&window=30");
    fireEvent.click(await screen.findByRole("button", { name: "Mở dashboard của phòng AMS" }));
    await waitFor(() => expect(where()).toContain("department=ams"));
    expect(where()).toContain("window=30");
  });

  it("thẻ của phòng chưa có dashboard không phải nút, bấm không đổi URL", async () => {
    renderAt();
    const card = await screen.findByTestId("platform-card-ketoan");
    expect(card.tagName).toBe("DIV");
    expect(screen.queryByRole("button", { name: /Kế toán/ })).toBeNull();
    fireEvent.click(card);
    expect(where()).toContain("department=all");
    expect(card.textContent).toContain("chưa có dashboard riêng");
  });

  it("phòng chưa chạy lượt nào vẫn có thẻ: 'chưa có lượt chạy', không biểu đồ giả", async () => {
    renderAt();
    const card = await screen.findByTestId("platform-card-hr");
    expect(within(card).getByText("chưa có lượt chạy")).toBeTruthy();
    expect(within(card).queryByRole("img")).toBeNull();
    expect(card.textContent).toContain("2 nhân viên số · 3 quy trình · 0 lượt · p50 —");
  });

  it("thẻ có số liệu của phòng, pháp nhân tra từ bảng tenants và tỉ lệ kết quả", async () => {
    renderAt();
    const card = await screen.findByTestId("platform-card-ams");
    expect(card.textContent).toContain("FPTShop · Long Châu");
    expect(card.textContent).toContain("6 nhân viên số · 11 quy trình · 600 lượt · p50 3′05″");
    expect(card.textContent).toContain("Trọn luồng 78% · có người 19% · lỗi 3%");
    expect(within(card).getByRole("img", { name: "Số lượt của AMS theo từng mốc trong kỳ" })).toBeTruthy();
  });
});

describe("lọc pháp nhân và kỳ (R-2, R-11)", () => {
  it("'Tất cả' + các tenant của phản hồi; chọn một tenant gọi lại và ghi URL, 'Tất cả' bỏ tham số", async () => {
    renderAt();
    await screen.findByTestId("platform-panel");
    const filter = screen.getByRole("group", { name: "Lọc theo pháp nhân" });
    expect([...filter.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Tất cả", "FPTShop", "Long Châu"]);
    expect(screen.getByTestId("platform-tenant-all").getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByTestId("platform-tenant-fptshop"));
    await waitFor(() => expect(insightsPlatformApi.summary).toHaveBeenLastCalledWith({ window: "7", tenant: "fptshop" }));
    expect(where()).toContain("tenant=fptshop");
    await waitFor(() => expect(screen.getByTestId("platform-tenant-fptshop").getAttribute("aria-pressed")).toBe("true"));

    fireEvent.click(screen.getByTestId("platform-tenant-all"));
    await waitFor(() => expect(insightsPlatformApi.summary).toHaveBeenLastCalledWith({ window: "7" }));
    expect(where()).not.toContain("tenant=");
  });

  it("chỉ MỘT tenant trong phản hồi ⇒ không hiện bộ lọc pháp nhân (người thuộc một tenant không có gì để đổi)", async () => {
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({ tenants: [{ id: "fptshop", name: "FPTShop" }] }));
    renderAt();
    await screen.findByTestId("platform-panel");
    expect(screen.getByTestId("platform-header").textContent).toContain("Kỳ này:");
    expect(screen.queryByTestId("platform-tenant-filter")).toBeNull();
    expect(screen.queryByRole("group", { name: "Lọc theo pháp nhân" })).toBeNull();
  });

  it("không có tenant nào ⇒ không hiện bộ lọc; từ hai tenant trở lên ⇒ hiện", async () => {
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({ tenants: [] }));
    renderAt();
    await screen.findByTestId("platform-panel");
    expect(screen.queryByTestId("platform-tenant-filter")).toBeNull();
    cleanup();

    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary());
    renderAt();
    await screen.findByTestId("platform-panel");
    expect(screen.getByTestId("platform-tenant-filter")).toBeTruthy();
  });

  it("khoảng ngày trên URL thay cho kỳ có sẵn; tenant trên URL được gửi kèm", async () => {
    renderAt("/insights/overview?department=all&from=2026-12-01&to=2026-12-10&tenant=longchau");
    await screen.findByTestId("platform-panel");
    expect(insightsPlatformApi.summary).toHaveBeenCalledWith({ from: "2026-12-01", to: "2026-12-10", tenant: "longchau" });
    expect(screen.getByTestId("platform-tenant-longchau").getAttribute("aria-pressed")).toBe("true");
  });

  it("tenant lạ (lỗi) ⇒ báo lỗi có thử lại và vẫn còn nút 'Tất cả' để thoát", async () => {
    vi.mocked(insightsPlatformApi.summary).mockImplementation(async (scope: PlatformScope): Promise<PlatformSummary> => {
      if (scope.tenant === "zzz") throw new ApiError(422, "Unprocessable", "");
      return platformSummary();
    });
    renderAt("/insights/overview?department=all&tenant=zzz");
    expect(await screen.findByRole("button", { name: /Thử lại/ })).toBeTruthy();
    fireEvent.click(screen.getByTestId("platform-tenant-all"));
    expect(await screen.findByTestId("platform-panel")).toBeTruthy();
    expect(where()).not.toContain("tenant=");
  });

  it("lỗi tải ⇒ thông báo có thử lại, bấm thử lại tải lại được", async () => {
    vi.mocked(insightsPlatformApi.summary).mockRejectedValueOnce(new ApiError(500, "Server Error", ""));
    renderAt();
    fireEvent.click(await screen.findByRole("button", { name: /Thử lại/ }));
    expect(await screen.findByTestId("platform-panel")).toBeTruthy();
  });
});
