/** Nút "Xuất Excel" của dashboard nền tảng "Tất cả" (#3399): chỉ có ở chế độ Tất cả, đúng scope + tên tệp, khoá khi chưa có số. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { OverviewPanel, OverviewSubheader, OverviewToolbar } from "@/components/insights/OverviewPanel";
import { PlatformExportButton } from "@/components/insights/platform/PlatformExportButton";
import { platformSummary } from "@/components/insights/platform/__fixtures__/summary";
import { saveExportFile } from "@/lib/fileDownload";
import { insightsPlatformApi, platformExportFilename } from "@/lib/insightsPlatformApi";
import { insightsTicketsApi, type InsightsDepartments, type TicketSummary } from "@/lib/insightsTicketsApi";

vi.mock("@/lib/insightsTicketsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsTicketsApi")>();
  return { ...actual, insightsTicketsApi: { departments: vi.fn(), summary: vi.fn(), items: vi.fn(), exportBlob: vi.fn() } };
});
vi.mock("@/lib/insightsPlatformApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsPlatformApi")>();
  return { ...actual, insightsPlatformApi: { summary: vi.fn(), exportBlob: vi.fn() } };
});
vi.mock("@/lib/fileDownload", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/fileDownload")>();
  return { ...actual, saveExportFile: vi.fn() };
});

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
const BLOB = new Blob(["xlsx"]);

function wrap(node: ReactNode, path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path="/insights/:tab" element={node} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const renderPage = (path: string) => wrap(
  <><OverviewToolbar win="7" /><OverviewSubheader win="7" /><OverviewPanel win="7" /></>, path);

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(insightsTicketsApi.departments).mockResolvedValue(ADMIN);
  vi.mocked(insightsTicketsApi.summary).mockResolvedValue(TICKETS);
  vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary());
  vi.mocked(insightsPlatformApi.exportBlob).mockResolvedValue(BLOB);
});

describe("platformExportFilename", () => {
  const period = { from: "2026-12-12", to: "2026-12-18" };

  it("tenant null ⇒ all; ngày lấy từ period, bỏ dấu '-'", () => {
    expect(platformExportFilename({ tenant: null, period })).toBe("all-platform-20261212-20261218.xlsx");
  });

  it("tenant có gạch dưới/hoa/ký tự lạ ⇒ kebab, bỏ '-' đầu cuối", () => {
    expect(platformExportFilename({ tenant: "long_chau", period })).toBe("long-chau-platform-20261212-20261218.xlsx");
    expect(platformExportFilename({ tenant: "_FPT  Shop__", period })).toBe("fpt-shop-platform-20261212-20261218.xlsx");
  });

  it("chỉ cắt 10 ký tự đầu của ngày (mốc có giờ vẫn ra YYYYMMDD)", () => {
    expect(platformExportFilename({ tenant: null, period: { from: "2026-12-12T00:00:00Z", to: "2026-12-18T23:59:59Z" } }))
      .toBe("all-platform-20261212-20261218.xlsx");
  });
});

describe("nút Xuất Excel của dashboard nền tảng", () => {
  it("chọn Tất cả ⇒ có nút; bấm ⇒ exportBlob đúng scope, saveExportFile đúng tên tệp; không có nút xuất ticket", async () => {
    renderPage("/insights/overview?department=all");
    const btn = await screen.findByTestId("platform-export");
    expect(btn.textContent).toContain("Xuất Excel");
    expect(screen.queryByTestId("overview-export")).toBeNull();
    await waitFor(() => expect((btn as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(btn);
    await waitFor(() => expect(saveExportFile).toHaveBeenCalledTimes(1));
    expect(insightsPlatformApi.exportBlob).toHaveBeenCalledWith({ window: "7" });
    expect(vi.mocked(saveExportFile).mock.calls[0][0]).toEqual({ blob: BLOB, filename: "all-platform-20261212-20261218.xlsx" });
    expect(insightsPlatformApi.summary).toHaveBeenCalledTimes(1);
  });

  it("khoảng ngày + tenant trên URL ⇒ scope gồm from/to/tenant; tên tệp theo tenant hiệu lực của phản hồi", async () => {
    vi.mocked(insightsPlatformApi.summary).mockResolvedValue(platformSummary({
      tenant: "long_chau", period: { from: "2026-12-01", to: "2026-12-10" },
    }));
    renderPage("/insights/overview?department=all&from=2026-12-01&to=2026-12-10&tenant=long_chau");
    const btn = await screen.findByTestId("platform-export");
    await waitFor(() => expect((btn as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(btn);
    await waitFor(() => expect(saveExportFile).toHaveBeenCalledTimes(1));
    expect(insightsPlatformApi.exportBlob).toHaveBeenCalledWith({ from: "2026-12-01", to: "2026-12-10", tenant: "long_chau" });
    expect(vi.mocked(saveExportFile).mock.calls[0][0].filename).toBe("long-chau-platform-20261201-20261210.xlsx");
  });

  it("phòng đơn ⇒ không có nút xuất nền tảng (có nút xuất ticket), không gọi số liệu nền tảng", async () => {
    renderPage("/insights/overview?department=ams");
    await screen.findByTestId("overview-export");
    await screen.findByTestId("overview-panel");
    expect(screen.queryByTestId("platform-export")).toBeNull();
    expect(insightsPlatformApi.summary).not.toHaveBeenCalled();
  });

  it("chuyển từ Tất cả sang một phòng ⇒ nút nền tảng biến mất", async () => {
    renderPage("/insights/overview?department=all");
    await screen.findByTestId("platform-export");
    fireEvent.change(screen.getByTestId("department-picker"), { target: { value: "ams" } });
    await screen.findByTestId("overview-panel");
    expect(screen.queryByTestId("platform-export")).toBeNull();
  });

  it("lỗi xuất ⇒ hiện thông báo, không lưu tệp", async () => {
    vi.mocked(insightsPlatformApi.exportBlob).mockRejectedValue(new Error("boom"));
    renderPage("/insights/overview?department=all");
    const btn = await screen.findByTestId("platform-export");
    await waitFor(() => expect((btn as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(btn);
    expect(await screen.findByText("Không xuất được tệp Excel.")).toBeTruthy();
    expect(saveExportFile).not.toHaveBeenCalled();
  });

  it("chưa có summary ⇒ nút khoá, bấm không gọi exportBlob", async () => {
    vi.mocked(insightsPlatformApi.summary).mockReturnValue(new Promise(() => {}));
    wrap(<PlatformExportButton win="7" />, "/insights/overview?department=all");
    const btn = (await screen.findByTestId("platform-export")) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    fireEvent.click(btn);
    expect(insightsPlatformApi.exportBlob).not.toHaveBeenCalled();
  });
});
