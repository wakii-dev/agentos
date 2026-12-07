/**
 * RunResultTablesView (spec chat-run-result-tables R-3/R-4/R-7, T-4): bảng 1 "Kết luận: …"
 * + trường chính, bảng 2 đủ cột, bảng 3+ thu gọn, ≤ 20 dòng + "Còn N dòng — xem chi tiết",
 * câu trạng thái như trang lượt chạy, too_large_for_chat ⇒ "xem ở trang lượt chạy".
 * Fixture tổng hợp (không dữ liệu thật).
 */
import { cleanup, fireEvent, render, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const portalOpen = vi.fn(async (_path: string) => {});
vi.mock("../ipc", async (orig) => ({
  ...(await orig<typeof import("../ipc")>()),
  portalOpen: (path: string) => portalOpen(path),
}));

import type { RunResultTable } from "../cards";
import {
  CHAT_RESULT_MAX_ROWS,
  PAGE_SOURCE_LABEL,
  RESULT_CELL_MAX_ITEMS,
  RunResultTablesView,
  formatCell,
  isPageColumn,
  resultCellText,
  resultHeader,
} from "./RunResultTablesView";

afterEach(() => {
  cleanup();
  portalOpen.mockClear();
  delete (window as unknown as Record<string, unknown>).isTauri;
});

const REASON = "Đơn đã thu đủ 2/2 mã thanh toán, tổng 1.500.000.";

const detect: RunResultTable = {
  step_id: "s_detect",
  title: "Kết luận",
  status: "succeeded",
  columns: ["check_id", "reason", "total_bill", "paid"],
  column_labels: ["Kết quả kiểm", "Lý do", "Tổng hoá đơn", null],
  value_labels: { check_id: { paid: "Đã thu đủ" } },
  headline_column: "reason",
  key_columns: ["check_id", "total_bill", "paid"],
  rows: [["paid", REASON, 1500000, 2]],
  row_count: 1,
  truncated: false,
};

function plain(step: string, rows: number, rowCount = rows, extra: Partial<RunResultTable> = {}): RunResultTable {
  return {
    step_id: step,
    title: `Bảng ${step}`,
    status: "succeeded",
    columns: ["code", "amount"],
    rows: Array.from({ length: rows }, (_, i) => [`m${i}`, i]),
    row_count: rowCount,
    truncated: rowCount > rows,
    ...extra,
  };
}

describe("RunResultTablesView column_sources (cowork-untrusted-page-content R-5)", () => {
  it("cột server đánh 'page' ⇒ tên cột kèm nhãn 'từ trang web'; cột khác không", () => {
    const table = plain("read", 1, 1, { column_sources: [null, "page"] });
    const { container } = render(<RunResultTablesView results={[table]} runId="run_1" />);
    const heads = [...container.querySelectorAll("th")];
    expect(heads.map((th) => th.textContent)).toEqual(["code", `amount${PAGE_SOURCE_LABEL}`]);
    expect(within(heads[1]).getByTestId("run-results-page-source").textContent).toBe("từ trang web");
    expect(within(heads[0]).queryByTestId("run-results-page-source")).toBeNull();
  });

  it("trường chính của bảng kết luận cũng có nhãn", () => {
    const { container } = render(<RunResultTablesView
      results={[{ ...detect, column_sources: [null, null, "page", null] }]} runId="run_1" />);
    const tags = within(container).getAllByTestId("run-results-page-source");
    expect(tags).toHaveLength(1);
    expect(tags[0].closest("dt")?.textContent).toBe(`Tổng hoá đơn${PAGE_SOURCE_LABEL}`);
  });

  it("không có trường (server cũ) ⇒ vẽ như trước, không nhãn", () => {
    const { container } = render(<RunResultTablesView results={[detect, plain("t", 2)]} runId="run_1" />);
    expect(within(container).queryByTestId("run-results-page-source")).toBeNull();
    expect(isPageColumn(plain("t", 1), 0)).toBe(false);
  });
});

describe("RunResultTablesView layout", () => {
  it("bảng 1 có headline ⇒ 'Kết luận: <ô nguyên văn>' + trường chính có nhãn và nhãn giá trị", () => {
    const { container } = render(<RunResultTablesView results={[detect]} runId="run_1" />);
    const view = within(container);
    expect(view.getByTestId("run-results-conclusion").textContent).toBe(`Kết luận: ${REASON}`);
    const dl = container.querySelector("dl");
    expect(dl?.textContent).toContain("Kết quả kiểm");
    expect(container.querySelector('[data-key-column="check_id"]')?.textContent).toBe("Đã thu đủ");
    expect(container.querySelector('[data-key-column="total_bill"]')?.textContent).toBe("1.500.000");
    // null label ⇒ the column name.
    expect(dl?.textContent).toContain("paid");
    expect(container.querySelector("table")).toBeNull();
  });

  it("bảng 1 không khai headline ⇒ vẽ như bảng thường", () => {
    const { headline_column: _h, key_columns: _k, ...bare } = detect;
    const { container } = render(<RunResultTablesView results={[bare]} runId="run_1" />);
    expect(within(container).queryByTestId("run-results-conclusion")).toBeNull();
    const heads = [...container.querySelectorAll("th")].map((th) => th.textContent);
    expect(heads).toEqual(["Kết quả kiểm", "Lý do", "Tổng hoá đơn", "paid"]);
    expect(container.querySelector("td")?.textContent).toBe("Đã thu đủ");
  });

  it("2 bảng ⇒ bảng 2 đủ cột, không có phần thu gọn", () => {
    const { container } = render(<RunResultTablesView results={[detect, plain("t", 3)]} runId="run_1" />);
    const sections = within(container).getAllByTestId("run-results-table");
    expect(sections).toHaveLength(2);
    expect(sections[1].querySelectorAll("th")).toHaveLength(2);
    expect(within(container).queryByTestId("run-results-more-tables")).toBeNull();
  });

  it("4 bảng ⇒ bảng 3–4 trong <details> 'Xem thêm 2 bảng'", () => {
    const results = [detect, plain("a", 1), plain("b", 1), plain("c", 1)];
    const { container } = render(<RunResultTablesView results={results} runId="run_1" />);
    const more = within(container).getByTestId("run-results-more-tables");
    expect(more.tagName).toBe("DETAILS");
    expect(more.querySelector("summary")?.textContent).toBe("Xem thêm 2 bảng");
    expect(within(more).getAllByTestId("run-results-table").map((s) => s.dataset.stepId)).toEqual(["b", "c"]);
  });

  it("25 dòng ⇒ hiện 20 + 'Còn 5 dòng — xem chi tiết' (cắt lúc vẽ)", () => {
    const { container } = render(<RunResultTablesView results={[detect, plain("big", 25)]} runId="run_1" />);
    const big = within(container).getAllByTestId("run-results-table")[1];
    expect(within(big).getAllByTestId("run-results-row")).toHaveLength(CHAT_RESULT_MAX_ROWS);
    expect(within(big).getByTestId("run-results-more-rows").textContent).toBe("Còn 5 dòng — xem chi tiết");
  });

  it("dư dòng tính theo row_count (bảng server đã cắt 20 / 200 dòng)", () => {
    const { container } = render(<RunResultTablesView results={[detect, plain("cut", 20, 230)]} runId="run_1" />);
    expect(within(container).getByTestId("run-results-more-rows").textContent).toBe("Còn 210 dòng — xem chi tiết");
  });

  it("máy Cowork ⇒ 'xem chi tiết' mở trang lượt chạy Portal /runs/<id>", () => {
    (window as unknown as Record<string, unknown>).isTauri = true;
    const { container } = render(<RunResultTablesView results={[detect, plain("big", 25)]} runId="run_9" />);
    const link = within(container).getByTestId("run-results-more-rows");
    expect(link.tagName).toBe("BUTTON");
    fireEvent.click(link);
    expect(portalOpen).toHaveBeenCalledWith("/runs/run_9");
  });

  it("trạng thái không phải succeeded ⇒ đúng câu của trang lượt chạy, không dòng", () => {
    const results = [
      { ...detect, status: "skipped", columns: [], rows: [], column_labels: [] },
      plain("f", 0, 0, { status: "failed", columns: [] }),
      plain("n", 0, 0, { status: "not_run", columns: [] }),
      plain("big", 0, 40, { status: "too_large_for_chat", columns: [] }),
    ];
    const { container } = render(<RunResultTablesView results={results} runId="run_1" />);
    const notes = within(container).getAllByTestId("run-results-note").map((n) => n.textContent);
    expect(notes).toEqual([
      "Bước này được bỏ qua trong lượt chạy này.",
      "Bước này bị lỗi nên không có bảng kết quả.",
      "Bước này chưa chạy trong lượt chạy này.",
      "Bảng này lớn — xem ở trang lượt chạy.",
    ]);
    expect(within(container).queryByTestId("run-results-conclusion")).toBeNull();
    expect(within(container).queryByTestId("run-results-more-rows")).toBeNull();
  });

  it("results rỗng ⇒ không vẽ gì", () => {
    const { container } = render(<RunResultTablesView results={[]} runId="run_1" />);
    expect(container.innerHTML).toBe("");
  });
});

describe("resultHeader / resultCellText", () => {
  it("nhãn giá trị: chuỗi khớp nguyên, số nguyên theo chữ, kiểu khác không đổi nhãn", () => {
    const t: RunResultTable = {
      ...plain("x", 0),
      value_labels: { code: { "1": "Một", paid: "Đã thu", true: "đúng" } },
    };
    expect(resultCellText(t, "code", "paid")).toBe("Đã thu");
    expect(resultCellText(t, "code", 1)).toBe("Một");
    expect(resultCellText(t, "code", 1.5)).toBe("1,5");
    expect(resultCellText(t, "code", true)).toBe("Có");
    expect(resultCellText(t, "code", "other")).toBe("other");
    expect(resultCellText(t, "code", null)).toBe("chưa có");
    expect(resultCellText(t, "amount", "paid")).toBe("paid");
    expect(resultHeader(t, 1)).toBe("amount");
  });
});

// #1826 — a list / object cell is readable text, never raw JSON or "[object Object]".
// Synthetic fixture with the SHAPE of the OMS reconcile step's `methods` column (no real data).
describe("formatCell — structured cells (#1826, same rule as the Portal)", () => {
  it("list of objects ⇒ one line per item, values joined ' · ', nested in '(…)'", () => {
    const methods = [
      { name: "Tiền mặt", amount: [16055000], details: [{ amount: 16055000, createdDate: "2026-11-02T04:31:43Z" }],
        paymentMethodId: 1, paymentRequestCode: "REQ-1" },
      { name: "Thẻ", amount: [500.5], details: [], paymentMethodId: 2, paymentRequestCode: null },
    ];
    expect(formatCell(methods)).toBe(
      "Tiền mặt · 16.055.000 · (16.055.000 · 2026-11-02T04:31:43Z) · 1 · REQ-1\nThẻ · 500,5 · 2");
  });

  it("scalar list ', '; object ' · '; empty ⇒ 'chưa có'; caps", () => {
    expect(formatCell([1500000, "A", true])).toBe("1.500.000, A, Có");
    expect(formatCell({ name: "Ví", amount: 2000, note: "" })).toBe("Ví · 2.000");
    for (const empty of [[], {}, [null, ""], { a: null }]) expect(formatCell(empty)).toBe("chưa có");
    const many = Array.from({ length: RESULT_CELL_MAX_ITEMS + 3 }, (_, i) => i);
    expect(formatCell(many)).toBe(`${many.slice(0, RESULT_CELL_MAX_ITEMS).join(", ")} (+3 mục)`);
    expect(formatCell({ a: { b: { c: { d: { e: 1 } } } } })).toBe("(((…)))");
  });

  it("drawn in the table as text lines (pre-line), no JSON", () => {
    const table: RunResultTable = {
      step_id: "s_oms", title: "Đối soát", status: "succeeded", columns: ["code", "methods"],
      rows: [["P1", [{ name: "Tiền mặt", amount: 29190000 }, { name: "Thẻ", amount: 10 }]]],
      row_count: 1, truncated: false,
    };
    const { container } = render(<RunResultTablesView results={[table]} runId="run_1" />);
    const cell = container.querySelectorAll("td")[1];
    expect(cell.textContent).toBe("Tiền mặt · 29.190.000\nThẻ · 10");
    expect(cell.className).toContain("whitespace-pre-line");
  });
});
