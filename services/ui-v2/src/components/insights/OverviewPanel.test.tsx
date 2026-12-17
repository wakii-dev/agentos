import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { OverviewPanel, OverviewToolbar } from "@/components/insights/OverviewPanel";
import {
  exportFilename, insightsTicketsApi, type TicketItemsPage, type TicketListTarget, type TicketSummary,
} from "@/lib/insightsTicketsApi";
import { saveExportFile } from "@/lib/fileDownload";
import { ApiError } from "@/lib/http";

vi.mock("@/lib/insightsTicketsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsTicketsApi")>();
  return { ...actual, insightsTicketsApi: { departments: vi.fn(), summary: vi.fn(), items: vi.fn(), exportBlob: vi.fn() } };
});
vi.mock("@/lib/fileDownload", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/fileDownload")>();
  return { ...actual, saveExportFile: vi.fn() };
});

// Số minh hoạ theo lần đo trên CI ở §Context của spec (không phải số nghiệm thu).
const SUMMARY: TicketSummary = {
  department: "ams", window: "7", as_of: "2026-12-17T02:40:00Z",
  period: { from: "2026-12-11", to: "2026-12-17" }, previous: { from: "2026-12-04", to: "2026-12-10" },
  status: {
    total: 654,
    groups: [
      { id: "auto_done", count: 208 }, { id: "rerun_done", count: 12 }, { id: "manual_done", count: 2 },
      { id: "system_error", count: 101 }, { id: "needs_review", count: 7 }, { id: "running", count: 300 },
      { id: "unconcluded", count: 24 },
    ],
  },
  projects: [
    { key: "FADS", count: 248, previous: 172 }, { key: "TADS", count: 208, previous: 191 }, { key: "VADS", count: 198, previous: 117 },
  ],
  request_types: {
    top: [
      { code: "RT-01", name: "Đổi thông tin", count: 120, previous: 100 }, { code: "RT-02", name: null, count: 30, previous: 0 },
      // Tên quy trình đã chứa mã ⇒ không lặp mã; bằng kỳ trước ⇒ không có nhãn.
      { code: "RT-03", name: "RT-03 - Xuất data", count: 20, previous: 25 }, { code: "RT-04", name: "Khác", count: 7, previous: 7 },
    ],
    classified: 427, unclassified: 227,
  },
  reminders: {
    granularity: "day", last_run_at: "2026-12-17T01:00:00Z",
    points: [
      { at: "2026-12-11", tickets: 9, failed: 0 }, { at: "2026-12-12", tickets: 8, failed: 0 },
      { at: "2026-12-13", tickets: null, failed: 0 }, { at: "2026-12-14", tickets: 20, failed: 0 },
      { at: "2026-12-15", tickets: 40, failed: 0 }, { at: "2026-12-16", tickets: 52, failed: 0 },
      { at: "2026-12-17", tickets: 45, failed: 1 },
    ],
  },
  approvals: { auto: 1239, human: 794, previous: { auto: 1032, human: 605 } },
};

const PAGE: TicketItemsPage = {
  total: 52, next_cursor: null,
  items: [
    { ticket_key: "VADS-101", title: "Không đăng nhập được", ticket_url: "https://jira.example.com/browse/VADS-101", project: "VADS",
      request_type: "RT-01", state: "succeeded", at: "2026-12-16T01:00:00Z", run_id: "run-1", approval_id: null,
      workflow_name: null, step: null, decided_by: null, reason_code: null },
    { ticket_key: "FADS-7", title: null, ticket_url: null, project: "FADS", request_type: null, state: "succeeded",
      at: "2026-12-16T01:00:00Z", run_id: null, approval_id: null, workflow_name: null, step: null, decided_by: null, reason_code: null },
  ],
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
          <Route path="/insights/:tab" element={<><OverviewToolbar win="7" /><OverviewPanel win="7" /><Where /></>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const where = () => screen.getByTestId("where").textContent ?? "";

/** Nút xuất ở thanh trên: đã có `summary` thì mới bấm được (tên tệp lấy kỳ từ đó). */
async function readyExportButton(): Promise<HTMLButtonElement> {
  const button = (await screen.findByTestId("overview-export")) as HTMLButtonElement;
  await waitFor(() => expect(button.disabled).toBe(false));
  return button;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(insightsTicketsApi.departments).mockResolvedValue({ can_pick: false, items: [{ id: "ams", name: "AMS", configured: true }] });
  vi.mocked(insightsTicketsApi.summary).mockResolvedValue(SUMMARY);
  vi.mocked(insightsTicketsApi.items).mockResolvedValue(PAGE);
  vi.mocked(insightsTicketsApi.exportBlob).mockResolvedValue(new Blob(["x"]));
});

describe("bốn khối", () => {
  it("gọi summary đúng phòng + kỳ, hiện đủ 4 khối và chú thích 4 nhóm", async () => {
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(insightsTicketsApi.summary).toHaveBeenCalledWith({ department: "ams", window: "7" });
    for (const id of ["block-status", "block-projects", "block-reminders", "block-approvals"]) expect(screen.getByTestId(id)).toBeTruthy();
    expect(screen.queryByTestId("department-picker")).toBeNull();
    const status = screen.getByTestId("block-status");
    for (const g of ["Tự động hoàn toàn", "Xong sau can thiệp", "Đang lỗi", "Đang xử lý"]) expect(within(status).getByText(g)).toBeTruthy();
    // Hai loại "đang xử lý" vẽ chung một đoạn xám.
    expect(screen.queryByTestId("status-seg-unconcluded")).toBeNull();
    expect(screen.getByTestId("status-seg-running").getAttribute("aria-label")).toMatch(/Đang xử lý · 324 ticket.*Đang chạy \/ chờ người: 300 · Chưa có kết luận: 24/);
  });

  it("chỉ dự án tăng nhanh nhất có nhãn đậm, nhãn ghi ▲/▼ + %; loại có kỳ trước 0 ghi 'mới'", async () => {
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(screen.getByTestId("project-delta-VADS").className).toContain("bg-ink");
    expect(screen.getByTestId("project-delta-FADS").className).not.toContain("bg-ink");
    expect(screen.getByTestId("project-delta-FADS").textContent).toBe("▲ 44%");
    expect(within(screen.getByTestId("type-RT-02")).getByText("mới")).toBeTruthy();
    expect(screen.getByText("427 / 654 ticket đã phân loại")).toBeTruthy();
  });

  it("dự án: số kỳ này đậm + 'kỳ trước N', mỗi số mở danh sách của đúng kỳ; tiêu đề có tổng; có chú thích hai kỳ", async () => {
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(screen.getByTestId("projects-heading").textContent).toBe("Theo dự án · tổng 654, kỳ trước 480");
    expect(screen.getByTestId("project-count-FADS").textContent).toBe("248");
    expect(screen.getByTestId("project-previous-FADS").textContent).toBe("kỳ trước 172");
    const legend = screen.getByTestId("projects-legend");
    expect(within(legend).getByText("Kỳ này")).toBeTruthy();
    expect(within(legend).getByText("Kỳ trước")).toBeTruthy();
    fireEvent.click(screen.getByTestId("project-previous-FADS"));
    await waitFor(() => expect(insightsTicketsApi.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ metric: "project", value: "FADS", period: "previous" })));
    expect(where()).toContain("metric=project&value=FADS&period=previous");
  });

  it("dự án và loại yêu cầu nằm hai phần riêng của cùng thẻ, cạnh nhau từ lg", async () => {
    renderAt();
    const card = await screen.findByTestId("block-projects");
    const projects = within(card).getByTestId("projects-part");
    const types = within(card).getByTestId("types-part");
    expect(projects.parentElement).toBe(types.parentElement);
    expect(projects.parentElement?.className).toContain("lg:grid-cols-");
  });

  it("bố cục 5b: dự án và tự duyệt cùng một lưới giãn bằng đáy; nhắc ticket có hàng riêng rộng hết trang (R-13)", async () => {
    renderAt();
    const panel = await screen.findByTestId("overview-panel");
    const projects = screen.getByTestId("block-projects");
    const approvals = screen.getByTestId("block-approvals");
    const reminders = screen.getByTestId("block-reminders");
    const row = projects.parentElement as HTMLElement;
    expect(approvals.parentElement).toBe(row);
    expect(row.className).toContain("lg:grid-cols-[minmax(0,1fr)_20rem]");
    // Không `items-start`: ô lưới mặc định giãn hết hàng nên hai thẻ bằng đáy nhau.
    expect(row.className).not.toMatch(/\bitems-(start|center|end)\b/);
    expect(reminders.parentElement).toBe(panel);
    expect(row.parentElement).toBe(panel);
    expect(row.compareDocumentPosition(reminders) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("bố cục giống nhau ở cả bốn kỳ (kể cả 'Hôm nay' vẽ theo giờ)", async () => {
    for (const win of ["today", "7", "30", "90"] as const) {
      vi.mocked(insightsTicketsApi.summary).mockResolvedValue({ ...SUMMARY, window: win });
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      const { unmount } = render(
        <QueryClientProvider client={client}>
          <MemoryRouter initialEntries={[`/insights/overview?window=${win}`]}>
            <Routes><Route path="/insights/:tab" element={<OverviewPanel win={win} />} /></Routes>
          </MemoryRouter>
        </QueryClientProvider>,
      );
      const row = (await screen.findByTestId("block-projects")).parentElement as HTMLElement;
      expect(row.className, win).toContain("lg:grid-cols-[minmax(0,1fr)_20rem]");
      expect(screen.getByTestId("block-approvals").parentElement, win).toBe(row);
      expect(screen.getByTestId("block-reminders").parentElement?.getAttribute("data-testid"), win).toBe("overview-panel");
      unmount();
    }
  });

  it("tự duyệt: dưới mỗi dòng chú thích có nút 'kỳ trước N' mở danh sách phiếu của kỳ trước", async () => {
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(screen.getByTestId("approval-previous-human").textContent).toBe("kỳ trước 605");
    expect(screen.getByTestId("approval-previous-human").className).toContain("text-muted");
    fireEvent.mouseEnter(screen.getByTestId("approval-previous-auto"));
    expect(screen.getByRole("tooltip").textContent).toMatch(/^Tự duyệt · Kỳ trước \(04\/12\/2026 – 10\/12\/2026\) · 1\.?032 phiếu$/);
    fireEvent.mouseLeave(screen.getByTestId("approval-previous-auto"));
    fireEvent.click(screen.getByTestId("approval-previous-human"));
    await waitFor(() => expect(insightsTicketsApi.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ metric: "approval", value: "human", period: "previous" })));
    expect(where()).toContain("metric=approval&value=human&period=previous");
  });

  it("loại yêu cầu: mã + tên không lặp mã, chênh tuyệt đối ▲/▼, 'mới' viền, bằng nhau không nhãn", async () => {
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(screen.getByTestId("type-label-RT-01").textContent).toBe("RT-01 Đổi thông tin");
    expect(screen.getByTestId("type-label-RT-01").getAttribute("title")).toBe("RT-01 Đổi thông tin");
    expect(screen.getByTestId("type-label-RT-03").textContent).toBe("RT-03 - Xuất data");
    expect(screen.getByTestId("type-label-RT-02").textContent).toBe("RT-02");
    expect(screen.getByTestId("type-count-RT-01").textContent).toBe("120");
    expect(screen.getByTestId("type-previous-RT-01").textContent).toBe("kỳ trước 100");
    expect(screen.getByTestId("type-delta-RT-01").textContent).toBe("▲ 20");
    expect(screen.getByTestId("type-delta-RT-03").textContent).toBe("▼ 5");
    expect(screen.getByTestId("type-delta-RT-02").className).toContain("border");
    expect(screen.queryByTestId("type-delta-RT-04")).toBeNull();
    fireEvent.mouseEnter(screen.getByTestId("type-delta-RT-01"));
    expect(screen.getByRole("tooltip").textContent).toBe("Công thức: 120 so với 100, tăng 20");
    fireEvent.click(screen.getByTestId("type-previous-RT-03"));
    await waitFor(() => expect(insightsTicketsApi.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ metric: "request_type", value: "RT-03", period: "previous" })));
  });

  it("tỉ lệ tự duyệt và chênh lệch ghi bằng điểm; bấm tỉ lệ mở danh sách mọi phiếu đã quyết", async () => {
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(screen.getByTestId("approval-rate").textContent).toBe("60,9%");
    expect(screen.getByTestId("approval-delta").textContent).toBe("Giảm 2,1 điểm so với kỳ trước");
    fireEvent.click(screen.getByTestId("approval-rate"));
    await waitFor(() => expect(insightsTicketsApi.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ metric: "approval", value: "all", period: "current" })));
  });

  it("tự duyệt: tỉ lệ, thanh và chú thích đi liền từ trên xuống — không giãn ra giữa, chỗ thừa dồn xuống đáy", async () => {
    renderAt();
    const body = await screen.findByTestId("approval-body");
    expect(body.className).toContain("flex-col");
    expect(body.className).not.toMatch(/\bjustify-/);
    expect(within(body).getByTestId("approval-rate")).toBeTruthy();
    expect(within(body).getByTestId("approval-legend-human")).toBeTruthy();
  });

  it("đường nhắc: mỗi dấu '·' đi liền với mục đứng SAU nó, không xuống dòng giữa hai thứ (không bỏ dấu lẻ cuối dòng)", async () => {
    renderAt();
    const header = await screen.findByTestId("reminder-header");
    const seps = Array.from(header.querySelectorAll('[aria-hidden="true"]')).filter((el) => el.textContent === "·");
    expect(seps).toHaveLength(3);
    for (const sep of seps) {
      const pair = sep.parentElement as HTMLElement;
      expect(pair.parentElement).toBe(header);
      expect(pair.className).toContain("whitespace-nowrap");
      expect(pair.firstElementChild).toBe(sep);
      expect(pair.lastElementChild?.tagName).toBe("BUTTON");
    }
  });

  it("đường nhắc: dòng đầu 'Hôm nay HH:MM · N ticket · F lỗi · hôm qua M', mỗi số mở danh sách của nó", async () => {
    renderAt();
    const header = await screen.findByTestId("reminder-header");
    expect(within(header).getByRole("img", { name: "Có lần ghi nhắc lỗi" }).textContent).toBe("!");
    expect(screen.getByTestId("reminder-when").textContent).toMatch(/^Hôm nay \d{2}:\d{2}$/);
    expect(screen.getByTestId("reminder-latest").textContent).toBe("45 ticket");
    expect(screen.getByTestId("reminder-failed").textContent).toBe("1 lỗi");
    expect(screen.getByTestId("reminder-before").textContent).toBe("hôm qua 52");
    fireEvent.click(screen.getByTestId("reminder-before"));
    await waitFor(() => expect(insightsTicketsApi.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ metric: "reminder", value: "2026-12-16" })));
  });

  it("đường nhắc: không lỗi ⇒ dấu ✓; điểm đầu, cao nhất và cuối có nhãn số nhìn thấy", async () => {
    vi.mocked(insightsTicketsApi.summary).mockResolvedValue({
      ...SUMMARY, reminders: { ...SUMMARY.reminders!, points: SUMMARY.reminders!.points.map((p) => ({ ...p, failed: 0 })) },
    });
    renderAt();
    const header = await screen.findByTestId("reminder-header");
    expect(within(header).getByRole("img", { name: "Không có lần ghi nhắc lỗi" }).textContent).toBe("✓");
    expect(screen.getByTestId("reminder-label-2026-12-11").textContent).toBe("9");
    expect(screen.getByTestId("reminder-label-2026-12-16").textContent).toBe("52");
    expect(screen.getByTestId("reminder-label-2026-12-17").textContent).toBe("45");
    expect(screen.queryByTestId("reminder-label-2026-12-12")).toBeNull();
    expect(screen.queryByTestId("reminder-label-2026-12-15")).toBeNull();
  });
});

describe("tooltip (R-3)", () => {
  it("rê chuột và focus bàn phím đều hiện cùng tooltip; Esc ẩn; đoạn hẹp vẫn có vùng bấm 24px", async () => {
    renderAt();
    const seg = await screen.findByTestId("status-seg-needs_review");
    expect(seg.className).toContain("min-w-6");
    expect(seg.textContent).toBe("");
    fireEvent.mouseEnter(seg);
    expect(screen.getByRole("tooltip").textContent).toBe("AI chưa chắc · 7 ticket · 1,1%");
    fireEvent.mouseLeave(seg);
    expect(screen.queryByRole("tooltip")).toBeNull();
    fireEvent.focus(seg);
    expect(screen.getByRole("tooltip").textContent).toBe("AI chưa chắc · 7 ticket · 1,1%");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("mỗi điểm của đường nhắc là một nút; ngày không quét không có nút", async () => {
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(screen.queryByTestId("reminder-point-2026-12-13")).toBeNull();
    const p = screen.getByTestId("reminder-point-2026-12-16");
    expect(p.tagName).toBe("BUTTON");
    expect(p.getAttribute("aria-label")).toBe("16/12 · 52 ticket đã nhắc · 0 lần ghi lỗi. Mở danh sách nguồn.");
  });
});

describe("ngăn nguồn (R-4, R-5, R-6, R-8)", () => {
  it("bấm điểm 16/12 ⇒ xin đúng metric=reminder&value=2026-12-16, URL giữ ngăn, Esc đóng", async () => {
    renderAt();
    fireEvent.click(await screen.findByTestId("reminder-point-2026-12-16"));
    const drawer = await screen.findByTestId("source-drawer");
    await waitFor(() => expect(insightsTicketsApi.items).toHaveBeenCalledWith(
      expect.objectContaining({ department: "ams", window: "7", metric: "reminder", value: "2026-12-16", period: "current" })));
    expect(within(drawer).getByRole("heading", { name: "Ticket được nhắc 16/12" })).toBeTruthy();
    expect(where()).toContain("metric=reminder&value=2026-12-16&period=current");
    expect(await within(drawer).findByText("52 dòng")).toBeTruthy();
    expect(within(drawer).queryByTestId("source-changed")).toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("source-drawer")).toBeNull());
    expect(where()).not.toContain("metric=");
  });

  it("tổng dòng khác số trên ô ⇒ 'Số vừa thay đổi từ X thành Y'", async () => {
    vi.mocked(insightsTicketsApi.items).mockResolvedValue({ ...PAGE, total: 53 });
    renderAt("/insights/overview?metric=reminder&value=2026-12-16&period=current");
    expect((await screen.findByTestId("source-changed")).textContent).toBe("Số vừa thay đổi từ 52 thành 53.");
  });

  it("dòng: mã mở Jira tab mới (noopener), thiếu tiêu đề ⇒ 'Chưa có tiêu đề', link ca làm khi có", async () => {
    renderAt("/insights/overview?metric=reminder&value=2026-12-16&period=current");
    const jira = await screen.findByRole("link", { name: "Mở ticket VADS-101 trên Jira (tab mới)" });
    expect(jira.getAttribute("target")).toBe("_blank");
    expect(jira.getAttribute("rel")).toContain("noopener");
    expect(screen.getByText("Chưa có tiêu đề")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Mở ca làm của ticket VADS-101" }).getAttribute("href")).toBe("/runs/run-1");
    expect(screen.queryByRole("link", { name: /ticket FADS-7/ })).toBeNull();
  });

  it("tải thêm theo cursor", async () => {
    vi.mocked(insightsTicketsApi.items)
      .mockResolvedValueOnce({ ...PAGE, next_cursor: "c2" })
      .mockResolvedValueOnce({ ...PAGE, items: [{ ...PAGE.items[0], ticket_key: "TADS-9" }] });
    renderAt("/insights/overview?metric=reminder&value=2026-12-16&period=current");
    fireEvent.click(await screen.findByRole("button", { name: "Tải thêm" }));
    await waitFor(() => expect(insightsTicketsApi.items).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: "c2" })));
    expect(await screen.findByText("TADS-9")).toBeTruthy();
  });

  it("đoạn xám mở 'đang chạy', ngăn có nút chuyển sang 'chưa có kết luận'", async () => {
    renderAt();
    fireEvent.click(await screen.findByTestId("status-seg-running"));
    fireEvent.click(await screen.findByRole("button", { name: "Chưa có kết luận" }));
    await waitFor(() => expect(insightsTicketsApi.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ metric: "status", value: "unconcluded" })));
  });

  it("số 0 ở chú thích vẫn bấm được và mở ngăn trống có giải thích", async () => {
    vi.mocked(insightsTicketsApi.summary).mockResolvedValue({
      ...SUMMARY, status: { total: 0, groups: SUMMARY.status!.groups.map((g) => ({ ...g, count: 0 })) },
    });
    vi.mocked(insightsTicketsApi.items).mockResolvedValue({ total: 0, next_cursor: null, items: [] });
    renderAt();
    expect(await screen.findByText("Chưa có ticket nào trong kỳ này.")).toBeTruthy();
    fireEvent.click(screen.getByTestId("status-legend-manual_done"));
    expect(await screen.findByText("Không có dòng nào trong danh sách này.")).toBeTruthy();
    expect(screen.getByText(/Dòng lỗi mới nhất đã được người xử lý tay/)).toBeTruthy();
  });

  it("Xuất Excel trong ngăn chỉ xuất danh sách đó (tên tệp theo kỳ trước); nút cạnh kỳ xuất toàn màn", async () => {
    renderAt("/insights/overview?metric=project&value=FADS&period=previous");
    fireEvent.click(await screen.findByTestId("source-export"));
    await waitFor(() => expect(insightsTicketsApi.exportBlob).toHaveBeenCalledWith(
      { department: "ams", window: "7" }, { metric: "project", value: "FADS", period: "previous" }));
    expect(saveExportFile).toHaveBeenCalledTimes(1);
    expect(vi.mocked(saveExportFile).mock.calls[0][0].filename).toBe("ams-project-20261204-20261210.xlsx");
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("source-drawer")).toBeNull());
    fireEvent.click(await readyExportButton());
    await waitFor(() => expect(insightsTicketsApi.exportBlob).toHaveBeenLastCalledWith({ department: "ams", window: "7" }, undefined));
    await waitFor(() => expect(saveExportFile).toHaveBeenCalledTimes(2));
    expect(vi.mocked(saveExportFile).mock.calls[1][0].filename).toBe("ams-overview-20261211-20261217.xlsx");
  });

  it("nút Xuất Excel của thanh trên khoá tới khi summary về, và dùng chung MỘT lần gọi summary với bảng", async () => {
    let resolve: (s: TicketSummary) => void = () => undefined;
    vi.mocked(insightsTicketsApi.summary).mockReturnValue(new Promise<TicketSummary>((r) => { resolve = r; }));
    renderAt();
    const button = (await screen.findByTestId("overview-export")) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(insightsTicketsApi.exportBlob).not.toHaveBeenCalled();
    resolve(SUMMARY);
    await screen.findByTestId("overview-panel");
    await waitFor(() => expect(button.disabled).toBe(false));
    expect(insightsTicketsApi.summary).toHaveBeenCalledTimes(1);
  });

  it("vượt trần ⇒ hiện nguyên văn câu của server", async () => {
    vi.mocked(insightsTicketsApi.exportBlob).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: { error: "INSIGHTS_EXPORT_TOO_LARGE", detail: "Sheet Ticket có 25.000 dòng, quá trần 20.000. Hãy chọn kỳ ngắn hơn." },
    })));
    renderAt();
    fireEvent.click(await readyExportButton());
    expect(await screen.findByText(/25.000 dòng, quá trần 20.000/)).toBeTruthy();
    expect(saveExportFile).not.toHaveBeenCalled();
  });
});

describe("exportFilename — trùng tên backend: <phòng>-<loại>-<ngày đầu>-<ngày cuối>.xlsx (R-7)", () => {
  const target = (metric: TicketListTarget["metric"], value: string, period: TicketListTarget["period"] = "current"): TicketListTarget =>
    ({ metric, value, period });

  it("tệp toàn màn ⇒ overview, kỳ này", () => {
    expect(exportFilename(SUMMARY)).toBe("ams-overview-20261211-20261217.xlsx");
  });

  it("mỗi metric một tên loại; kỳ trước ⇒ khoảng ngày của kỳ trước", () => {
    expect(exportFilename(SUMMARY, target("status", "running"))).toBe("ams-status-20261211-20261217.xlsx");
    expect(exportFilename(SUMMARY, target("project", "FADS", "previous"))).toBe("ams-project-20261204-20261210.xlsx");
    expect(exportFilename(SUMMARY, target("request_type", "RT-01"))).toBe("ams-request-type-20261211-20261217.xlsx");
    expect(exportFilename(SUMMARY, target("approval", "auto", "previous"))).toBe("ams-approval-20261204-20261210.xlsx");
  });

  it("danh sách nhắc ⇒ ngày của mốc ghi hai lần (mốc giờ và '|failed' cũng chỉ lấy ngày)", () => {
    expect(exportFilename(SUMMARY, target("reminder", "2026-12-16"))).toBe("ams-reminder-20261216-20261216.xlsx");
    expect(exportFilename(SUMMARY, target("reminder", "2026-12-17T08:00|failed"))).toBe("ams-reminder-20261217-20261217.xlsx");
  });

  it("phòng lấy từ summary (phòng backend tự chọn khi scope không có), kỳ 'Hôm nay' ⇒ một ngày", () => {
    const today: TicketSummary = { ...SUMMARY, department: "hr", window: "today", period: { from: "2026-12-17", to: "2026-12-17" } };
    expect(exportFilename(today)).toBe("hr-overview-20261217-20261217.xlsx");
  });
});

describe("trạng thái khối và phòng ban (R-10, R-12)", () => {
  it("khối null ⇒ 'Chưa cấu hình' trong thẻ đó, không hiện 0", async () => {
    vi.mocked(insightsTicketsApi.summary).mockResolvedValue({ ...SUMMARY, status: null, projects: null, request_types: null, reminders: null });
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(screen.getAllByText("Chưa cấu hình")).toHaveLength(3);
    expect(screen.getByTestId("approval-rate")).toBeTruthy();
  });

  it("ngày nào cũng không quét ⇒ nói rõ, không vẽ 0", async () => {
    vi.mocked(insightsTicketsApi.summary).mockResolvedValue({
      ...SUMMARY, reminders: { ...SUMMARY.reminders!, points: SUMMARY.reminders!.points.map((p) => ({ ...p, tickets: null })) },
    });
    renderAt();
    expect(await screen.findByText("Chưa có lượt quét nào trong kỳ này.")).toBeTruthy();
  });

  it("lỗi summary ⇒ thông báo có thử lại", async () => {
    vi.mocked(insightsTicketsApi.summary).mockRejectedValueOnce(new ApiError(500, "Server Error", ""));
    renderAt();
    fireEvent.click(await screen.findByRole("button", { name: /Thử lại/ }));
    expect(await screen.findByTestId("overview-panel")).toBeTruthy();
  });

  it("phòng chưa khai dashboard ⇒ 'Phòng này chưa có dashboard'", async () => {
    vi.mocked(insightsTicketsApi.departments).mockResolvedValue({ can_pick: false, items: [{ id: "hr", name: "HR", configured: false }] });
    renderAt();
    expect(await screen.findByText("Phòng này chưa có dashboard")).toBeTruthy();
    expect(insightsTicketsApi.summary).not.toHaveBeenCalled();
    expect(screen.queryByTestId("overview-export")).toBeNull();
  });

  it("can_pick=false ⇒ không có ô chọn; can_pick=true ⇒ chọn ghi URL và gọi lại theo phòng mới", async () => {
    vi.mocked(insightsTicketsApi.departments).mockResolvedValue({
      can_pick: true,
      items: [{ id: "ams", name: "AMS", configured: true }, { id: "hr", name: "HR", configured: true }],
    });
    renderAt();
    fireEvent.change(await screen.findByTestId("department-picker"), { target: { value: "hr" } });
    await waitFor(() => expect(insightsTicketsApi.summary).toHaveBeenLastCalledWith({ department: "hr", window: "7" }));
    expect(where()).toContain("department=hr");
  });

  it("admin (can_pick=true) thấy ô chọn phòng kể cả khi mới có một phòng", async () => {
    vi.mocked(insightsTicketsApi.departments).mockResolvedValue({ can_pick: true, items: [{ id: "ams", name: "AMS", configured: true }] });
    renderAt();
    const picker = await screen.findByTestId("department-picker");
    expect([...picker.querySelectorAll("option")].map((o) => o.textContent)).toEqual(["AMS"]);
  });

  it("can_pick=false thì không có ô chọn dù backend trả nhiều phòng (FE không suy từ số phòng)", async () => {
    vi.mocked(insightsTicketsApi.departments).mockResolvedValue({
      can_pick: false,
      items: [{ id: "ams", name: "AMS", configured: true }, { id: "hr", name: "HR", configured: true }],
    });
    renderAt();
    await screen.findByTestId("overview-panel");
    expect(screen.queryByTestId("department-picker")).toBeNull();
  });

  it("mã phòng trên URL không xem được ⇒ báo rõ, không âm thầm đổi phòng", async () => {
    renderAt("/insights/overview?department=finance");
    expect(await screen.findByText("Bạn không xem được dashboard của phòng finance.")).toBeTruthy();
    expect(insightsTicketsApi.summary).not.toHaveBeenCalled();
  });
});
