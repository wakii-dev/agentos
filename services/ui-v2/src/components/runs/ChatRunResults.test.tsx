/**
 * Bảng kết quả trong tin chat (spec chat-run-result-tables R-4 / §5): bảng 1 "Kết luận" + trường
 * chính có nhãn, bảng 2 đủ cột, bảng 3+ thu gọn, ≤ 20 dòng + "Còn N dòng — xem chi tiết",
 * bảng quá trần ⇒ "xem ở trang lượt chạy". Dữ liệu tổng hợp giả.
 */
import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { CHAT_RESULT_MAX_ROWS, ChatRunResults } from "@/components/runs/ChatRunResults";
import type { RunSummaryResultTable } from "@/lib/teachRunResultApi";

function table(over: Partial<RunSummaryResultTable>): RunSummaryResultTable {
  return { step_id: "s1", title: "Bảng", status: "succeeded", columns: [], rows: [],
    row_count: 0, truncated: false, ...over };
}

const REASON = "Đơn đã thu đủ 2 mã thanh toán, tổng 1.500.000 khớp hoá đơn.";

const CONCLUSION = table({
  step_id: "s_detect", title: "Kết luận kiểm tra",
  columns: ["check_id", "reason", "order_status", "total_bill", "paid", "severity"],
  column_labels: ["Kết quả kiểm", "Lý do", "Trạng thái đơn", "Tổng hoá đơn", "Đã thu", null],
  value_labels: { check_id: { paid: "Đã thu đủ", not_paid: "Chưa thu" } },
  headline_column: "reason",
  key_columns: ["check_id", "order_status", "total_bill", "paid"],
  rows: [["paid", REASON, "Completed", 1500000, 2, "info"]], row_count: 1,
});

const TOTALS = table({ step_id: "s_totals", title: "Tổng thanh toán",
  columns: ["Tổng đã thu", "Tổng còn thiếu"], rows: [[1500000, 0]], row_count: 1 });

function rows(n: number): unknown[][] {
  return Array.from({ length: n }, (_, i) => [`M${i + 1}`]);
}

function renderResults(results: RunSummaryResultTable[] | undefined, runId = "run_1") {
  return render(<MemoryRouter><ChatRunResults results={results} runId={runId} /></MemoryRouter>);
}

describe("ChatRunResults column_sources (cowork-untrusted-page-content R-5)", () => {
  it("trường chính của bảng kết luận đọc từ trang ⇒ <dt> kèm 'từ trang web'; bảng thường cũng có", () => {
    const sources = [null, null, null, "page", null, null];
    renderResults([{ ...CONCLUSION, column_sources: sources },
      { ...TOTALS, column_sources: ["page", null] }]);
    const terms = screen.getAllByRole("term").map((el) => el.textContent);
    expect(terms).toEqual(["Kết quả kiểm", "Trạng thái đơn", "Tổng hoá đơntừ trang web", "Đã thu"]);
    const totals = screen.getByRole("region", { name: "Tổng thanh toán" });
    expect(within(totals).getAllByRole("columnheader").map((h) => h.textContent))
      .toEqual(["Tổng đã thutừ trang web", "Tổng còn thiếu"]);
    expect(screen.getAllByTestId("result-page-source")).toHaveLength(2);
  });

  it("không có trường (server cũ) ⇒ không nhãn", () => {
    renderResults([CONCLUSION, TOTALS]);
    expect(screen.queryByTestId("result-page-source")).toBeNull();
  });
});

describe("ChatRunResults", () => {
  it("bảng 1 khai cột kết luận ⇒ 'Kết luận: <ô>' nguyên văn + trường chính có nhãn và nhãn giá trị", () => {
    renderResults([CONCLUSION]);
    const region = screen.getByRole("region", { name: "Kết quả trong tin" });
    expect(within(region).getByText(`Kết luận: ${REASON}`)).toBeTruthy();
    const terms = within(region).getAllByRole("term").map((el) => el.textContent);
    expect(terms).toEqual(["Kết quả kiểm", "Trạng thái đơn", "Tổng hoá đơn", "Đã thu"]);
    const values = within(region).getAllByRole("definition").map((el) => el.textContent);
    expect(values).toEqual(["Đã thu đủ", "Completed", "1.500.000", "2"]);
    // Bảng kết luận không vẽ thành bảng; cột ngoài trường chính (severity) không hiện.
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText("info")).toBeNull();
  });

  it("bảng kết luận thành công nhưng không có dòng ⇒ câu 'Bảng không có dòng nào.' (cùng luật Cowork)", () => {
    renderResults([{ ...CONCLUSION, rows: [], row_count: 0 }]);
    expect(screen.getByText("Bảng không có dòng nào.")).toBeTruthy();
    expect(screen.queryByText(/^Kết luận:/)).toBeNull();
  });

  it("bảng 2 đủ cột; bảng 3–4 thu gọn trong <details> gốc (bàn phím do trình duyệt), bấm ⇒ mở", async () => {
    const third = table({ step_id: "s3", title: "Từng mã thanh toán", columns: ["code"], rows: [["A1"]], row_count: 1 });
    const fourth = table({ step_id: "s4", title: "Đối chiếu OMS", columns: ["code"], rows: [["B1"]], row_count: 1 });
    renderResults([CONCLUSION, TOTALS, third, fourth]);
    const totals = screen.getByRole("region", { name: "Tổng thanh toán" });
    expect(within(totals).getAllByRole("columnheader").map((h) => h.textContent))
      .toEqual(["Tổng đã thu", "Tổng còn thiếu"]);
    const summary = screen.getByText("Xem thêm 2 bảng");
    const details = summary.closest("details");
    expect(details?.open).toBe(false);
    expect(within(details as HTMLElement).getByRole("heading", { name: "Từng mã thanh toán", hidden: true })).toBeTruthy();
    await userEvent.click(summary);
    expect(details?.open).toBe(true);
  });

  it("chỉ 1 bảng ⇒ không có phần thu gọn", () => {
    renderResults([TOTALS]);
    expect(screen.queryByText(/Xem thêm/)).toBeNull();
    expect(screen.getByRole("table")).toBeTruthy();
  });

  it("bảng 25 dòng ⇒ 20 dòng + 'Còn 5 dòng — xem chi tiết' tới /runs/:id", () => {
    renderResults([TOTALS, table({ step_id: "s_rows", title: "Từng mã", columns: ["code"],
      rows: rows(25), row_count: 25 })], "run 7");
    const region = screen.getByRole("region", { name: "Từng mã" });
    expect(within(region).getAllByRole("row")).toHaveLength(CHAT_RESULT_MAX_ROWS + 1);
    const link = screen.getByRole("link", { name: "Còn 5 dòng — xem chi tiết" });
    expect(link.getAttribute("href")).toBe("/runs/run%207");
  });

  it("dữ liệu từ GET …/summary (200 dòng, tổng 230) ⇒ hiện 20, 'Còn 210 dòng'", () => {
    renderResults([TOTALS, table({ step_id: "s_rows", title: "Từng mã", columns: ["code"],
      rows: rows(200), row_count: 230, truncated: true })]);
    expect(screen.getByRole("link", { name: "Còn 210 dòng — xem chi tiết" })).toBeTruthy();
    expect(screen.queryByText(/Chỉ hiện/)).toBeNull();
  });

  it("bảng kết luận dư dòng ⇒ 20 dòng kết luận + link", () => {
    const many = { ...CONCLUSION, rows: Array.from({ length: 22 }, () => CONCLUSION.rows[0]), row_count: 22 };
    renderResults([many]);
    expect(screen.getAllByText(`Kết luận: ${REASON}`)).toHaveLength(CHAT_RESULT_MAX_ROWS);
    expect(screen.getByRole("link", { name: "Còn 2 dòng — xem chi tiết" })).toBeTruthy();
  });

  it("bảng quá trần (too_large_for_chat) ⇒ 'xem ở trang lượt chạy' có link, không dòng", () => {
    renderResults([CONCLUSION, table({ step_id: "s_big", title: "Bảng lớn", status: "too_large_for_chat",
      columns: ["code"], row_count: 999 })]);
    const link = screen.getByRole("link", { name: "Bảng này lớn — xem ở trang lượt chạy." });
    expect(link.getAttribute("href")).toBe("/runs/run_1");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("dòng 'Kết luận' NGUYÊN VĂN ô kết luận — không áp nhãn giá trị (R-3); trường chính số nguyên khớp nhãn theo chuỗi", () => {
    renderResults([{ ...CONCLUSION,
      value_labels: { reason: { [REASON]: "KHÔNG ĐƯỢC HIỆN" }, paid: { "2": "Hai mã" }, check_id: { PAID: "sai hoa thường" } } }]);
    expect(screen.getByText(`Kết luận: ${REASON}`)).toBeTruthy();
    expect(screen.queryByText(/KHÔNG ĐƯỢC HIỆN/)).toBeNull();
    const values = screen.getAllByRole("definition").map((el) => el.textContent);
    expect(values).toEqual(["paid", "Completed", "1.500.000", "Hai mã"]);
  });

  it("bảng 1 không khai cột kết luận ⇒ vẽ như bảng thường; trạng thái dùng câu của trang lượt chạy", () => {
    renderResults([
      table({ step_id: "a", title: "Bảng A", columns: ["x"], rows: [["1"]], row_count: 1 }),
      table({ step_id: "b", title: "Bảng B", status: "skipped" }),
    ]);
    expect(screen.queryByText(/Kết luận:/)).toBeNull();
    expect(screen.getByRole("table")).toBeTruthy();
    expect(screen.getByText("Bước này được bỏ qua trong lượt chạy này.")).toBeTruthy();
  });

  it("bảng kết luận bị lỗi ⇒ câu trạng thái, không 'Kết luận'", () => {
    renderResults([{ ...CONCLUSION, status: "failed", rows: [], row_count: 0 }]);
    expect(screen.queryByText(/Kết luận:/)).toBeNull();
    expect(screen.getByText("Bước này bị lỗi nên không có bảng kết quả.")).toBeTruthy();
  });

  it("không có `results` ⇒ không vẽ gì", () => {
    const { container } = renderResults(undefined);
    expect(container.innerHTML).toBe("");
    renderResults([]);
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("hai tin cùng trang ⇒ id tiêu đề không trùng, vùng bảng trỏ đúng tiêu đề của nó", () => {
    render(
      <MemoryRouter>
        <ChatRunResults results={[table({ step_id: "s", title: "Tin 1", columns: ["x"], rows: [["a"]], row_count: 1 })]} runId="r1" />
        <ChatRunResults results={[table({ step_id: "s", title: "Tin 2", columns: ["x"], rows: [["b"]], row_count: 1 })]} runId="r2" />
      </MemoryRouter>,
    );
    expect(within(screen.getByRole("region", { name: "Tin 1" })).getByText("a")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Tin 2" })).getByText("b")).toBeTruthy();
  });
});
