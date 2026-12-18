import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { OverviewPanel, OverviewSubheader, OverviewToolbar } from "@/components/insights/OverviewPanel";
import { platformSummary } from "@/components/insights/platform/__fixtures__/summary";
import { insightsPlatformApi } from "@/lib/insightsPlatformApi";
import { insightsTicketsApi, type InsightsDepartments, type TicketSummary } from "@/lib/insightsTicketsApi";

vi.mock("@/lib/insightsTicketsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsTicketsApi")>();
  return { ...actual, insightsTicketsApi: { departments: vi.fn(), summary: vi.fn(), items: vi.fn(), exportBlob: vi.fn() } };
});
vi.mock("@/lib/insightsPlatformApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsPlatformApi")>();
  return { ...actual, insightsPlatformApi: { summary: vi.fn() } };
});

/** Dashboard ticket tối thiểu: mọi khối `null` ("Chưa cấu hình") — đủ để biết nhánh ticket đã render. */
const TICKETS: TicketSummary = {
  department: "ams", window: "7", as_of: "2026-12-18T02:40:00Z",
  period: { from: "2026-12-12", to: "2026-12-18" }, previous: { from: "2026-12-05", to: "2026-12-11" },
  status: null, projects: null, request_types: null, reminders: null,
  approvals: { auto: 0, human: 0, previous: { auto: 0, human: 0 } },
};

const ADMIN: InsightsDepartments = {
  can_pick: true, can_all: true,
  items: [{ id: "ams", name: "AMS", configured: true }, { id: "hr", name: "HR", configured: false }],
};

function Where() {
  const loc = useLocation();
  return <p data-testid="where">{loc.pathname + loc.search}</p>;
}

function renderAt(path = "/insights/overview") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/insights/:tab" element={<><OverviewToolbar win="7" /><OverviewSubheader win="7" /><OverviewPanel win="7" /><Where /></>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const where = () => screen.getByTestId("where").textContent ?? "";
const options = (picker: HTMLElement) => [...picker.querySelectorAll("option")].map((o) => o.textContent);

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(insightsTicketsApi.departments).mockResolvedValue(ADMIN);
  vi.mocked(insightsTicketsApi.summary).mockResolvedValue(TICKETS);
  vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary());
});

describe("lựa chọn 'Tất cả' ở ô chọn phòng (R-1)", () => {
  it("admin (can_all) thấy 'Tất cả' ĐỨNG ĐẦU, id URL là all, rồi tới các phòng", async () => {
    renderAt("/insights/overview?department=ams");
    const picker = await screen.findByTestId("department-picker");
    expect(options(picker)).toEqual(["Tất cả", "AMS", "HR"]);
    expect((picker.querySelector("option") as HTMLOptionElement).value).toBe("all");
    expect((picker as HTMLSelectElement).value).toBe("ams");
  });

  it("không có can_all (lead nhiều phòng, hoặc backend cũ) ⇒ không có 'Tất cả'", async () => {
    vi.mocked(insightsTicketsApi.departments).mockResolvedValue({ can_pick: true, items: ADMIN.items });
    renderAt("/insights/overview?department=ams");
    expect(options(await screen.findByTestId("department-picker"))).toEqual(["AMS", "HR"]);
  });

  it("can_all=false ⇒ không có 'Tất cả' dù can_pick", async () => {
    vi.mocked(insightsTicketsApi.departments).mockResolvedValue({ ...ADMIN, can_all: false });
    renderAt("/insights/overview?department=ams");
    expect(options(await screen.findByTestId("department-picker"))).toEqual(["AMS", "HR"]);
  });

  it("?department=all khi KHÔNG được phép ⇒ báo như phòng lạ, không gọi số liệu nền tảng", async () => {
    vi.mocked(insightsTicketsApi.departments).mockResolvedValue({ ...ADMIN, can_all: false });
    renderAt("/insights/overview?department=all");
    expect(await screen.findByText("Bạn không xem được dashboard của phòng all.")).toBeTruthy();
    expect(insightsPlatformApi.summary).not.toHaveBeenCalled();
    expect(insightsTicketsApi.summary).not.toHaveBeenCalled();
    expect(screen.queryByTestId("platform-panel")).toBeNull();
  });

  it("?department=all khi được phép ⇒ dashboard nền tảng, ô chọn đang ở 'Tất cả', không gọi ticket, không nút Xuất Excel của ticket", async () => {
    renderAt("/insights/overview?department=all");
    await screen.findByTestId("platform-panel");
    expect((screen.getByTestId("department-picker") as HTMLSelectElement).value).toBe("all");
    expect(insightsTicketsApi.summary).not.toHaveBeenCalled();
    expect(screen.queryByTestId("overview-export")).toBeNull();
    expect(screen.queryByTestId("overview-panel")).toBeNull();
  });

  it("dòng 'Kỳ này…' + bộ lọc pháp nhân của 'Tất cả' nằm ở phần đầu dính, dùng chung MỘT lần gọi; phòng thường thì không có", async () => {
    renderAt("/insights/overview?department=all");
    await screen.findByTestId("platform-panel");
    expect(screen.getByTestId("platform-header").textContent).toContain("Kỳ này:");
    expect(screen.getByTestId("platform-tenant-filter")).toBeTruthy();
    expect(screen.getByTestId("platform-panel").textContent).not.toContain("Kỳ này:");
    expect(insightsPlatformApi.summary).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByTestId("department-picker"), { target: { value: "ams" } });
    await screen.findByTestId("overview-panel");
    expect(screen.queryByTestId("platform-header")).toBeNull();
  });
});

describe("chuyển giữa 'Tất cả' và một phòng (R-9)", () => {
  it("chọn 'Tất cả' ⇒ URL department=all và hiện dashboard nền tảng", async () => {
    renderAt("/insights/overview?department=ams");
    await screen.findByTestId("overview-panel");
    fireEvent.change(screen.getByTestId("department-picker"), { target: { value: "all" } });
    await screen.findByTestId("platform-panel");
    expect(where()).toContain("department=all");
    expect(screen.queryByTestId("overview-panel")).toBeNull();
  });

  it("chọn một phòng ⇒ dashboard ticket như cũ (gọi summary ticket của phòng đó), nút Xuất Excel trở lại", async () => {
    renderAt("/insights/overview?department=all");
    await screen.findByTestId("platform-panel");
    fireEvent.change(screen.getByTestId("department-picker"), { target: { value: "ams" } });
    await screen.findByTestId("overview-panel");
    await waitFor(() => expect(insightsTicketsApi.summary).toHaveBeenCalledWith({ department: "ams", window: "7" }));
    expect(await screen.findByTestId("overview-export")).toBeTruthy();
    expect(screen.queryByTestId("platform-panel")).toBeNull();
  });

  it("bấm thẻ phòng có dashboard trong dashboard nền tảng ⇒ mở dashboard ticket của phòng đó", async () => {
    renderAt("/insights/overview?department=all");
    fireEvent.click(await screen.findByRole("button", { name: "Mở dashboard của phòng AMS" }));
    await screen.findByTestId("overview-panel");
    expect(where()).toContain("department=ams");
    expect((screen.getByTestId("department-picker") as HTMLSelectElement).value).toBe("ams");
  });

  it("không có ?department và admin ⇒ phòng đầu tiên như trước (không tự nhảy sang 'Tất cả')", async () => {
    renderAt("/insights/overview");
    await screen.findByTestId("overview-panel");
    expect(insightsPlatformApi.summary).not.toHaveBeenCalled();
    expect((screen.getByTestId("department-picker") as HTMLSelectElement).value).toBe("ams");
  });
});
