import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DateRangePicker } from "@/components/insights/DateRangePicker";
import { isIsoDay, rangeFromParams } from "@/components/insights/overviewUrl";
import { InsightsPage } from "@/pages/Insights";
import { insightsTicketsApi, type TicketSummary } from "@/lib/insightsTicketsApi";

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: () => true, resolved: true, loading: false }),
  useCapability: () => ({ allowed: true, resolved: true, loading: false }),
}));
vi.mock("@/lib/insightsTicketsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsTicketsApi")>();
  return { ...actual, insightsTicketsApi: { departments: vi.fn(), summary: vi.fn(), items: vi.fn(), exportBlob: vi.fn() } };
});

const SUMMARY: TicketSummary = {
  department: "ams", window: "7", as_of: "2026-12-17T02:40:00Z",
  period: { from: "2026-12-11", to: "2026-12-17" }, previous: { from: "2026-12-04", to: "2026-12-10" },
  status: null, projects: null, request_types: null, reminders: null,
  approvals: { auto: 0, human: 0, previous: { auto: 0, human: 0 } },
};

/** Nhập vào ô ngày của DatePicker (hiển thị dd/mm/yyyy, giá trị ra là ISO). */
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const toggle = () => screen.getByRole("button", { name: "Khoảng ngày" });

describe("DateRangePicker (R-18)", () => {
  it("gõ liên tục từng phím 01012025 vào hai ô trống ⇒ 01/01/2025 và áp dụng được", async () => {
    const onApply = vi.fn();
    render(<DateRangePicker range={null} onApply={onApply} />);
    fireEvent.click(toggle());
    const from = screen.getByLabelText("Từ ngày") as HTMLInputElement;
    const to = screen.getByLabelText("Đến ngày") as HTMLInputElement;
    await userEvent.type(from, "01012025");
    expect(from.value).toBe("01/01/2025");
    await userEvent.type(to, "31012025");
    expect(to.value).toBe("31/01/2025");
    fireEvent.click(screen.getByTestId("date-range-apply"));
    expect(onApply).toHaveBeenCalledWith({ from: "2025-01-01", to: "2025-01-31" });
  });

  it("mở hộp hai ô ngày; aria-expanded theo trạng thái; Esc đóng và trả focus về nút", () => {
    render(<DateRangePicker range={null} onApply={vi.fn()} />);
    expect(toggle().getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByTestId("date-range-panel")).toBeNull();
    fireEvent.click(toggle());
    expect(toggle().getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByLabelText("Từ ngày")).toBeTruthy();
    expect(screen.getByLabelText("Đến ngày")).toBeTruthy();
    fireEvent.keyDown(screen.getByTestId("date-range-panel"), { key: "Escape" });
    expect(screen.queryByTestId("date-range-panel")).toBeNull();
    expect(document.activeElement).toBe(toggle());
  });

  it("từ ngày sau đến ngày ⇒ báo lỗi tại chỗ và KHÔNG gọi onApply", () => {
    const onApply = vi.fn();
    render(<DateRangePicker range={null} onApply={onApply} />);
    fireEvent.click(toggle());
    type("Từ ngày", "17/12/2026");
    type("Đến ngày", "01/12/2026");
    fireEvent.click(screen.getByTestId("date-range-apply"));
    expect(screen.getByTestId("date-range-error").textContent).toBe("Ngày bắt đầu không được sau ngày kết thúc.");
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(onApply).not.toHaveBeenCalled();
    expect(screen.getByTestId("date-range-panel")).toBeTruthy();
    // sửa lại ô ⇒ lỗi biến mất
    type("Đến ngày", "20/12/2026");
    expect(screen.queryByTestId("date-range-error")).toBeNull();
  });

  it("thiếu một ngày ⇒ báo lỗi, không gọi onApply", () => {
    const onApply = vi.fn();
    render(<DateRangePicker range={null} onApply={onApply} />);
    fireEvent.click(toggle());
    type("Từ ngày", "01/12/2026");
    fireEvent.click(screen.getByTestId("date-range-apply"));
    expect(screen.getByTestId("date-range-error").textContent).toBe("Hãy chọn đủ ngày bắt đầu và ngày kết thúc.");
    expect(onApply).not.toHaveBeenCalled();
  });

  it("hợp lệ ⇒ gọi onApply với ISO YYYY-MM-DD và đóng hộp; không giới hạn độ dài (hơn hai năm)", () => {
    const onApply = vi.fn();
    render(<DateRangePicker range={null} onApply={onApply} />);
    fireEvent.click(toggle());
    type("Từ ngày", "01/01/2024");
    type("Đến ngày", "17/12/2026");
    fireEvent.click(screen.getByTestId("date-range-apply"));
    expect(onApply).toHaveBeenCalledWith({ from: "2024-01-01", to: "2026-12-17" });
    expect(screen.queryByTestId("date-range-panel")).toBeNull();
  });

  it("một ngày duy nhất (từ = đến) là hợp lệ", () => {
    const onApply = vi.fn();
    render(<DateRangePicker range={null} onApply={onApply} />);
    fireEvent.click(toggle());
    type("Từ ngày", "16/12/2026");
    type("Đến ngày", "16/12/2026");
    fireEvent.click(screen.getByTestId("date-range-apply"));
    expect(onApply).toHaveBeenCalledWith({ from: "2026-12-16", to: "2026-12-16" });
  });

  it("đang có khoảng ngày ⇒ nút ở trạng thái bấm (aria-pressed) và hộp điền sẵn hai ngày", () => {
    render(<DateRangePicker range={{ from: "2026-11-01", to: "2026-12-17" }} onApply={vi.fn()} />);
    expect(toggle().getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(toggle());
    expect((screen.getByLabelText("Từ ngày") as HTMLInputElement).value).toBe("01/11/2026");
    expect((screen.getByLabelText("Đến ngày") as HTMLInputElement).value).toBe("17/12/2026");
  });
});

describe("khoảng ngày trên URL", () => {
  it("isIsoDay chỉ nhận ngày lịch có thật", () => {
    expect(isIsoDay("2026-12-17")).toBe(true);
    expect(isIsoDay("2024-02-29")).toBe(true);
    for (const bad of ["2026-02-30", "2026-13-01", "17/12/2026", "2026-1-1", "", null, undefined]) expect(isIsoDay(bad)).toBe(false);
  });

  it("rangeFromParams cần đủ hai ngày hợp lệ và từ ≤ đến; còn lại ⇒ null", () => {
    const p = (q: string) => new URLSearchParams(q);
    expect(rangeFromParams(p("from=2026-11-01&to=2026-12-17"))).toEqual({ from: "2026-11-01", to: "2026-12-17" });
    expect(rangeFromParams(p("from=2026-12-17&to=2026-12-17"))).toEqual({ from: "2026-12-17", to: "2026-12-17" });
    expect(rangeFromParams(p("from=2026-12-18&to=2026-12-17"))).toBeNull();
    expect(rangeFromParams(p("from=2026-12-01"))).toBeNull();
    expect(rangeFromParams(p("to=2026-12-01"))).toBeNull();
    expect(rangeFromParams(p("from=abc&to=2026-12-01"))).toBeNull();
  });
});

describe("trang Giá trị & điểm nghẽn — khoảng ngày nằm trên URL", () => {
  function Where() {
    const loc = useLocation();
    return <p data-testid="where">{loc.pathname + loc.search}</p>;
  }
  function renderAt(path: string) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/insights/:tab" element={<><InsightsPage /><Where /></>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }
  const where = () => screen.getByTestId("where").textContent;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(insightsTicketsApi.departments).mockResolvedValue({ can_pick: false, items: [{ id: "ams", name: "AMS", configured: true }] });
    vi.mocked(insightsTicketsApi.summary).mockResolvedValue(SUMMARY);
  });

  it("chọn khoảng ngày ⇒ URL có from/to (bỏ window, giữ phòng), summary gọi theo from/to, không nút kỳ nào được bấm", async () => {
    renderAt("/insights/overview?department=ams&window=30");
    await screen.findByTestId("overview-panel");
    fireEvent.click(toggle());
    type("Từ ngày", "01/11/2026");
    type("Đến ngày", "17/12/2026");
    fireEvent.click(screen.getByTestId("date-range-apply"));
    await waitFor(() => expect(insightsTicketsApi.summary).toHaveBeenLastCalledWith({ department: "ams", from: "2026-11-01", to: "2026-12-17" }));
    expect(where()).toBe("/insights/overview?department=ams&from=2026-11-01&to=2026-12-17");
    for (const name of ["Hôm nay", "7 ngày", "30 ngày", "90 ngày"]) {
      expect(screen.getByRole("button", { name }).getAttribute("aria-pressed")).toBe("false");
    }
    expect(toggle().getAttribute("aria-pressed")).toBe("true");
  });

  it("từ > đến ⇒ lỗi tại chỗ, URL không đổi và summary không được gọi thêm", async () => {
    renderAt("/insights/overview");
    await screen.findByTestId("overview-panel");
    const before = vi.mocked(insightsTicketsApi.summary).mock.calls.length;
    fireEvent.click(toggle());
    type("Từ ngày", "17/12/2026");
    type("Đến ngày", "01/12/2026");
    fireEvent.click(screen.getByTestId("date-range-apply"));
    expect(screen.getByTestId("date-range-error")).toBeTruthy();
    expect(where()).toBe("/insights/overview");
    expect(vi.mocked(insightsTicketsApi.summary).mock.calls.length).toBe(before);
  });

  it("F5 / gửi link: URL có from/to ⇒ gọi summary theo khoảng đó, nút 'Khoảng ngày' ở trạng thái bấm", async () => {
    renderAt("/insights/overview?from=2026-11-01&to=2026-12-17");
    await screen.findByTestId("overview-panel");
    expect(insightsTicketsApi.summary).toHaveBeenCalledWith({ department: "ams", from: "2026-11-01", to: "2026-12-17" });
    expect(toggle().getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "7 ngày" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("đang ở khoảng ngày, bấm lại nút '30 ngày' ⇒ URL về window=30, bỏ from/to", async () => {
    renderAt("/insights/overview?from=2026-11-01&to=2026-12-17");
    await screen.findByTestId("overview-panel");
    fireEvent.click(screen.getByRole("button", { name: "30 ngày" }));
    await waitFor(() => expect(insightsTicketsApi.summary).toHaveBeenLastCalledWith({ department: "ams", window: "30" }));
    expect(where()).toBe("/insights/overview?window=30");
    expect(toggle().getAttribute("aria-pressed")).toBe("false");
  });
});
