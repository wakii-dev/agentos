/**
 * T-15 (spec ams-inc-08-1-aegis, OQ-11): thẻ "Kết quả" chung — bảng của các bước quy trình
 * khai `result_steps`, đọc từ `GET /runs/{id}/summary` (`results`). Dữ liệu tổng hợp giả.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RESULT_CELL_MAX_ITEMS, RunResultTables, formatResultCell, resultCellClass } from "@/components/runs/RunResultTables";
import { teachRunResultApi, type RunSummary, type RunSummaryResultTable } from "@/lib/teachRunResultApi";

vi.mock("@/lib/teachRunResultApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/teachRunResultApi")>();
  return { ...actual, teachRunResultApi: { ...actual.teachRunResultApi, summary: vi.fn() } };
});

const BASE: RunSummary = { run_id: "run_1", narrative: null, narrative_status: "none", numbers: { counts: {} } };

function table(over: Partial<RunSummaryResultTable>): RunSummaryResultTable {
  return { step_id: "s1", title: "Bảng thanh toán", status: "succeeded", columns: [], rows: [],
    row_count: 0, truncated: false, ...over };
}

function renderCard(ready = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RunResultTables runId="run_1" ready={ready} />
    </QueryClientProvider>,
  );
  return client;
}

beforeEach(() => vi.clearAllMocks());

describe("formatResultCell", () => {
  it("số có dấu phân cách hàng nghìn, ô vắng = 'chưa có', đúng/sai = Có/Không, chuỗi nguyên văn", () => {
    expect(formatResultCell(1500000)).toBe("1.500.000");
    expect(formatResultCell(0)).toBe("0");
    expect(formatResultCell(1234.56789)).toBe("1.234,56789");
    for (const empty of [null, undefined, ""]) expect(formatResultCell(empty)).toBe("chưa có");
    expect(formatResultCell(true)).toBe("Có");
    expect(formatResultCell(false)).toBe("Không");
    expect(formatResultCell("PAID")).toBe("PAID");
  });

  // #1826 — ô là danh sách / đối tượng: chữ đọc được, không JSON thô, không "[object Object]".
  // Fixture tổng hợp cùng HÌNH với cột `methods` của bước đối soát OMS (không dữ liệu thật).
  it("danh sách đối tượng = mỗi mục một dòng, các giá trị nối ' · ', lồng trong '(…)'", () => {
    const methods = [
      { name: "Tiền mặt", amount: [16055000], details: [{ amount: 16055000, createdDate: "2026-11-02T04:31:43Z" }],
        paymentMethodId: 1, paymentRequestCode: "REQ-1" },
      { name: "Thẻ", amount: [500.5], details: [], paymentMethodId: 2, paymentRequestCode: null },
    ];
    expect(formatResultCell(methods)).toBe(
      "Tiền mặt · 16.055.000 · (16.055.000 · 2026-11-02T04:31:43Z) · 1 · REQ-1\nThẻ · 500,5 · 2");
  });

  it("danh sách giá trị đơn nối ', '; đối tượng = giá trị nối ' · '; rỗng = 'chưa có'", () => {
    expect(formatResultCell([1500000, "A", true])).toBe("1.500.000, A, Có");
    expect(formatResultCell({ name: "Ví", amount: 2000, note: "" })).toBe("Ví · 2.000");
    for (const empty of [[], {}, [null, ""], { a: null }]) expect(formatResultCell(empty)).toBe("chưa có");
  });

  it("có trần: tối đa RESULT_CELL_MAX_ITEMS mục + '(+N mục)', lồng quá RESULT_CELL_MAX_DEPTH tầng = '…'", () => {
    const many = Array.from({ length: RESULT_CELL_MAX_ITEMS + 3 }, (_, i) => i);
    expect(formatResultCell(many)).toBe(`${many.slice(0, RESULT_CELL_MAX_ITEMS).join(", ")} (+3 mục)`);
    const rows = Array.from({ length: RESULT_CELL_MAX_ITEMS + 2 }, (_, i) => ({ k: `r${i}` }));
    const lines = formatResultCell(rows).split("\n");
    expect(lines).toHaveLength(RESULT_CELL_MAX_ITEMS + 1);
    expect(lines.at(-1)).toBe("(+2 mục)");
    expect(formatResultCell({ a: { b: { c: { d: { e: 1 } } } } })).toBe("(((…)))");
    for (const v of [many, rows, { a: { b: 1 } }]) {
      expect(formatResultCell(v)).not.toMatch(/\[object Object\]|[{}"]/);
    }
  });
});

describe("RunResultTables (T-15)", () => {
  it("vẽ mỗi bước kết quả thành một bảng, theo thứ tự server gửi", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      ...BASE,
      results: [
        table({ step_id: "s2", title: "Kết luận", columns: ["check_id", "amount", "paid", "note"],
          rows: [["not_paid", 2500000, false, null]], row_count: 1 }),
        table({ step_id: "s1", title: "Bảng thanh toán", columns: ["key"], rows: [["A1"]], row_count: 1 }),
      ],
    });
    renderCard();
    expect(await screen.findByRole("heading", { name: "Kết quả" })).toBeTruthy();
    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(headings).toEqual(["Kết luận", "Bảng thanh toán"]);
    const first = screen.getByRole("region", { name: "Kết luận" });
    expect(within(first).getByRole("columnheader", { name: "amount" })).toBeTruthy();
    const cells = within(first).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual(["not_paid", "2.500.000", "Không", "chưa có"]);
  });

  it("ô danh sách đối tượng (#1826) ⇒ mỗi mục một dòng, giữ xuống dòng, không JSON", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      ...BASE, results: [table({ columns: ["code", "methods"], row_count: 1,
        rows: [["P1", [{ name: "Tiền mặt", amount: 29190000 }, { name: "Thẻ", amount: 10 }]]] })],
    });
    renderCard();
    const region = await screen.findByRole("region", { name: "Bảng thanh toán" });
    const cell = within(region).getAllByRole("cell")[1];
    expect(cell.textContent).toBe("Tiền mặt · 29.190.000\nThẻ · 10");
    expect(cell.className).toContain("whitespace-pre-line");
  });

  it("bảng bị cắt ⇒ nói rõ số dòng hiện / tổng", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      ...BASE, results: [table({ columns: ["i"], rows: [[1], [2]], row_count: 1234, truncated: true })],
    });
    renderCard();
    expect(await screen.findByText("Chỉ hiện 2 dòng đầu trên tổng 1.234 dòng.")).toBeTruthy();
  });

  it("bước bỏ qua / lỗi / không có bảng / bảng rỗng ⇒ câu trạng thái, không bảng", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      ...BASE,
      results: [
        table({ step_id: "a", title: "A", status: "skipped" }),
        table({ step_id: "b", title: "B", status: "failed" }),
        table({ step_id: "c", title: "C", status: "no_table" }),
        table({ step_id: "d", title: "D", status: "pending" }),
        table({ step_id: "e", title: "E", columns: ["x"] }),
      ],
    });
    renderCard();
    expect(await screen.findByText("Bước này được bỏ qua trong lượt chạy này.")).toBeTruthy();
    expect(screen.getByText("Bước này bị lỗi nên không có bảng kết quả.")).toBeTruthy();
    expect(screen.getByText("Bước này không trả về bảng.")).toBeTruthy();
    expect(screen.getByText("Bước này chưa có kết quả.")).toBeTruthy();
    expect(screen.getByText("Bảng không có dòng nào.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("không có `results` (quy trình không khai result_steps) ⇒ không vẽ thẻ", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue(BASE);
    const client = renderCard();
    await waitFor(() => expect(client.getQueryState(["run-summary", "run_1"])?.status).toBe("success"));
    expect(screen.queryByText("Kết quả")).toBeNull();
  });

  it("nhãn cột (`column_labels`) + nhãn giá trị (`value_labels`) khai ⇒ trang lượt chạy hiện nhãn (chat-run-result-tables)", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      ...BASE,
      results: [table({ step_id: "s2", title: "Kết luận", columns: ["check_id", "amount", "reason"],
        column_labels: ["Kết quả kiểm", null, "Lý do"],
        value_labels: { check_id: { paid: "Đã thu đủ" } }, headline_column: "reason",
        key_columns: ["check_id"], rows: [["paid", 10, "Đủ"], ["other", 5, "x"]], row_count: 2 })],
    });
    renderCard();
    const region = await screen.findByRole("region", { name: "Kết luận" });
    expect(within(region).getAllByRole("columnheader").map((h) => h.textContent))
      .toEqual(["Kết quả kiểm", "amount", "Lý do"]);
    const cells = within(region).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual(["Đã thu đủ", "10", "Đủ", "other", "5", "x"]);
    // Trang lượt chạy giữ bảng đầy đủ — không vẽ dạng "Kết luận:" của tin chat.
    expect(screen.queryByText(/Kết luận:/)).toBeNull();
  });

  it("cột server đánh `column_sources = page` ⇒ tên cột kèm 'từ trang web'; vắng trường ⇒ như cũ (cowork-untrusted-page-content R-5)", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      ...BASE,
      results: [
        table({ step_id: "s_page", title: "Đọc trang", columns: ["key", "likes"], column_sources: [null, "page"],
          rows: [["r1", 12]], row_count: 1 }),
        table({ step_id: "s_old", title: "Bảng cũ", columns: ["key", "likes"], rows: [["r1", 12]], row_count: 1 }),
      ],
    });
    renderCard();
    const page = await screen.findByRole("region", { name: "Đọc trang" });
    expect(within(page).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["key", "likestừ trang web"]);
    expect(within(page).getAllByTestId("result-page-source")).toHaveLength(1);
    const old = screen.getByRole("region", { name: "Bảng cũ" });
    expect(within(old).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["key", "likes"]);
    expect(within(old).queryByTestId("result-page-source")).toBeNull();
  });

  it("trang lượt chạy hiện mọi dòng server gửi (không cắt 20 dòng của tin chat)", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      ...BASE, results: [table({ columns: ["i"], rows: Array.from({ length: 25 }, (_, i) => [i]), row_count: 25 })],
    });
    renderCard();
    const region = await screen.findByRole("region", { name: "Bảng thanh toán" });
    expect(within(region).getAllByRole("row")).toHaveLength(26);
    expect(screen.queryByText(/xem chi tiết/)).toBeNull();
  });

  it("lượt chưa kết thúc ⇒ chưa gọi tóm tắt", () => {
    renderCard(false);
    expect(teachRunResultApi.summary).not.toHaveBeenCalled();
  });
});

describe("resultCellClass (cột chữ dài)", () => {
  it("chuỗi dài có min-width và xuống dòng", () => {
    const cls = resultCellClass("RSA không trả đơn cho mã này nên không thể đối chiếu thanh toán");
    expect(cls).toContain("min-w-[16rem]");
    expect(cls).toContain("max-w-");
    expect(cls).toContain("whitespace-normal");
    expect(cls).toContain("break-words");
  });
  it("số và chuỗi ngắn giữ nguyên", () => {
    expect(resultCellClass(12)).not.toContain("min-w-");
    expect(resultCellClass("Có")).toBe("px-2 py-1 text-ink");
  });
  it("ô có cấu trúc vẫn giữ xuống dòng giữa các mục", () => {
    expect(resultCellClass(["a", "b"])).toContain("whitespace-pre-line");
  });
});
