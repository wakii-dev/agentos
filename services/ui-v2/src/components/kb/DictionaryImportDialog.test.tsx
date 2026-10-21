import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DictionaryImportDialog } from "@/components/kb/DictionaryImportDialog";
import { kbShorthandApi } from "@/lib/kbShorthandApi";
import type { KbShorthandImportResult, KbShorthandImportRow } from "@/lib/kbShorthandTypes";

// Giữ nhãn + parse lỗi thật (cùng cách DictionaryTab.test làm), chỉ chặn phần mạng.
vi.mock("@/lib/kbShorthandApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbShorthandApi")>();
  return {
    ...actual,
    kbShorthandApi: { ...actual.kbShorthandApi, importShorthand: vi.fn() },
  };
});

function row(over: Partial<KbShorthandImportRow> = {}): KbShorthandImportRow {
  return {
    line: 2, term: "ctv", expansion: "cộng tác viên", kind: "abbreviation",
    note: "", action: "new", error: null, ...over,
  };
}

/** Shape thật của `POST /kb/shorthand/import` (handoff stage-2-2H §2.2). */
function plan(over: Partial<KbShorthandImportResult> = {}): KbShorthandImportResult {
  const rows = over.rows ?? [row()];
  return {
    filename: "tu-dien.xlsx",
    columns: { term: "Thuật ngữ", expansion: "Nghĩa đầy đủ", kind: "Loại" },
    summary: { total: rows.length, new: 1, update: 0, duplicate: 0, error: 0 },
    rows, applied: null, dry_run: true, ...over,
  };
}

function renderDialog() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <DictionaryImportDialog onClose={onClose} />
    </QueryClientProvider>,
  );
  return { onClose };
}

function pickFile(name = "tu-dien.xlsx") {
  fireEvent.change(screen.getByLabelText("Tệp danh sách"), {
    target: { files: [new File(["x"], name)] },
  });
}

const preview = () => fireEvent.click(screen.getByRole("button", { name: "Xem trước" }));

beforeEach(() => {
  vi.clearAllMocks();
});

describe("R-18 — nhập hàng loạt từ điển từ tệp", () => {
  it("xem trước gọi dry_run=true và KHÔNG ghi gì", async () => {
    vi.mocked(kbShorthandApi.importShorthand).mockResolvedValue(plan());
    renderDialog();

    // Chưa chọn tệp ⇒ không gọi được.
    expect(screen.getByRole("button", { name: "Xem trước" })).toHaveProperty("disabled", true);
    pickFile();
    preview();

    // R-24: lần xem trước gọi dry_run=true (thuần đọc, KHÔNG ghi) với policy mặc
    // định "keep" — hộp render không có prop `conflict` nên dùng default của R-24.
    await waitFor(() => expect(kbShorthandApi.importShorthand).toHaveBeenCalledWith(
      expect.objectContaining({ name: "tu-dien.xlsx" }), true, "keep",
    ));
    expect(await screen.findByText(/1 thêm mới/)).toBeTruthy();
    // Một lần gọi duy nhất: ghi là một hành vi riêng, phải bấm xác nhận.
    expect(kbShorthandApi.importShorthand).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/Đã nhập/)).toBeNull();
  });

  it("báo lỗi theo DÒNG của tệp: số dòng Excel + lý do nguyên văn của backend", async () => {
    const rows = [
      row(),
      row({ line: 9, term: "yy01", expansion: "", action: "error", error: "thiếu nghĩa đầy đủ" }),
    ];
    vi.mocked(kbShorthandApi.importShorthand).mockResolvedValue(plan({
      rows, summary: { total: 2, new: 1, update: 0, duplicate: 0, error: 1 },
    }));
    renderDialog();
    pickFile();
    preview();

    const table = await screen.findByRole("table", { name: /Xem trước từng dòng/ });
    expect(screen.getByText("thiếu nghĩa đầy đủ")).toBeTruthy();
    // Dòng lỗi đứng TRƯỚC trong bảng (đó là thứ người nhập cần xem), kèm số dòng 9.
    const firstCells = table.querySelectorAll("tbody tr td");
    expect(firstCells[0].textContent).toBe("9");
    expect(screen.getByText("Lỗi — không nhập")).toBeTruthy();
    // Dòng lỗi bị BỎ QUA, không chặn cả tệp ⇒ vẫn nhập được dòng hợp lệ.
    expect(screen.getByRole("button", { name: "Nhập 1 dòng" })).toBeTruthy();
  });

  it("cảnh báo GHI ĐÈ nghĩa đang dùng kèm nghĩa hiện tại", async () => {
    vi.mocked(kbShorthandApi.importShorthand).mockResolvedValue(plan({
      rows: [row({
        line: 7, term: "ksk", expansion: "khám sức khỏe", action: "update",
        current_expansion: "khám sức khoẻ",
      })],
      summary: { total: 1, new: 0, update: 1, duplicate: 0, error: 0 },
    }));
    renderDialog();
    pickFile();
    preview();

    expect(await screen.findByText("Ghi đè nghĩa đang dùng")).toBeTruthy();
    expect(screen.getByText(/1 dòng sẽ GHI ĐÈ nghĩa Tím đang dùng/)).toBeTruthy();
    expect(screen.getByText("Nghĩa đang dùng: khám sức khoẻ")).toBeTruthy();
  });

  it("xác nhận ⇒ gọi lại dry_run=false và hiện SỐ THẬT backend trả", async () => {
    vi.mocked(kbShorthandApi.importShorthand).mockResolvedValueOnce(plan({
      rows: [row(), row({ line: 3, term: "bhyt", expansion: "bảo hiểm y tế" })],
      summary: { total: 2, new: 2, update: 0, duplicate: 0, error: 0 },
    }));
    renderDialog();
    pickFile();
    preview();

    const apply = await screen.findByRole("button", { name: "Nhập 2 dòng" });
    vi.mocked(kbShorthandApi.importShorthand).mockResolvedValueOnce(plan({
      rows: [], summary: { total: 2, new: 2, update: 0, duplicate: 0, error: 0 },
      applied: { written: 2, skipped: 0, errors: 0 }, dry_run: false,
    }));
    fireEvent.click(apply);

    // R-24: xác nhận gọi LẠI cùng endpoint với dry_run=false để GHI, giữ nguyên
    // policy mặc định "keep"; FE hiện SỐ THẬT backend trả (applied), không tự đếm.
    await waitFor(() => expect(kbShorthandApi.importShorthand).toHaveBeenLastCalledWith(
      expect.anything(), false, "keep",
    ));
    // Số của backend, FE không đếm lại từ bảng xem trước.
    expect(await screen.findByText("Đã nhập 2 mục vào từ điển.")).toBeTruthy();
    expect(screen.getByText(/có hiệu lực ngay ở lượt hỏi sau/)).toBeTruthy();
  });

  it("tệp chỉ gồm mục đã có / dòng lỗi ⇒ không có gì để nhập", async () => {
    vi.mocked(kbShorthandApi.importShorthand).mockResolvedValue(plan({
      rows: [row({ action: "duplicate" })],
      summary: { total: 1, new: 0, update: 0, duplicate: 1, error: 0 },
    }));
    renderDialog();
    pickFile();
    preview();

    expect(await screen.findByText(/Không có dòng nào để nhập/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Nhập 0 dòng" })).toHaveProperty("disabled", true);
  });

  it("tệp sai định dạng (422 SHORTHAND_IMPORT_FILE_INVALID) hiện nguyên văn câu backend", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbShorthandApi.importShorthand).mockRejectedValue(
      new ApiError(422, "Unprocessable Entity", JSON.stringify({
        detail: {
          error: "SHORTHAND_IMPORT_FILE_INVALID",
          detail: "thiếu cột thuật ngữ — cần một cột tên Thuật ngữ / Từ viết tắt",
        },
      })),
    );
    renderDialog();
    pickFile("sai.pdf");
    preview();

    expect(await screen.findByText(/thiếu cột thuật ngữ/)).toBeTruthy();
    expect(screen.queryByRole("table", { name: /Xem trước từng dòng/ })).toBeNull();
  });
});
