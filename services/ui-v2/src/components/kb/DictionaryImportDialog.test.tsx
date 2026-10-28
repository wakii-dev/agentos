/**
 * v2 R-44 / R-51 — nhập hàng loạt từ điển: `importDictionary` (form `mode` keep|overwrite),
 * xem trước 4 kết quả new / overwrite / skip / error kèm lý do, "Xác nhận nhập" mới ghi.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DictionaryImportDialog } from "@/components/kb/DictionaryImportDialog";
import { kbShorthandApi } from "@/lib/kbShorthandApi";
import { ApiError } from "@/lib/http";
import type {
  KbDictionaryImportMode, KbDictionaryImportPlan, KbDictionaryImportRow,
} from "@/lib/kbShorthandTypes";

vi.mock("@/lib/kbShorthandApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbShorthandApi")>();
  return { ...actual, kbShorthandApi: { ...actual.kbShorthandApi, importDictionary: vi.fn() } };
});

function row(over: Partial<KbDictionaryImportRow> = {}): KbDictionaryImportRow {
  return {
    line: 1, text: "ctv | cộng tác viên", kind: "abbreviation", terms: ["ctv"],
    expansion: "cộng tác viên", action: "new", reason: null, ...over,
  };
}

const ROWS: KbDictionaryImportRow[] = [
  row(),
  row({ line: 2, text: "ksk | khám sức khoẻ tổng quát", terms: ["ksk"], action: "skip", reason: "shared_entry" }),
  row({
    line: 3, text: "bhtn | bảo hiểm thất nghiệp mới", terms: ["bhtn"], action: "overwrite",
    reason: null, current_expansion: "bảo hiểm thất nghiệp",
  }),
  row({ line: 4, text: "bhyt |", terms: ["bhyt"], expansion: "", action: "error", reason: "thiếu nghĩa" }),
  row({
    line: 5, text: "nghỉ sinh ; nghỉ hộ sản", kind: "synonym", terms: ["nghỉ sinh", "nghỉ hộ sản"],
    expansion: "", action: "overwrite", group_id: 770, merge_terms: ["nghỉ hộ sản"],
  }),
];

function plan(over: Partial<KbDictionaryImportPlan> = {}): KbDictionaryImportPlan {
  const mode = over.mode ?? "keep";
  return {
    filename: "tu-dien.csv", mode,
    summary: { new: 1, overwrite: 2, skip: 1, error: 1, total: 5, mode, would_write: 3 },
    rows: ROWS, applied: null, dry_run: true, ...over,
  };
}

function renderDialog(mode: KbDictionaryImportMode = "keep") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onClose = vi.fn();
  const onApplied = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <DictionaryImportDialog mode={mode} onClose={onClose} onApplied={onApplied} />
    </QueryClientProvider>,
  );
  fireEvent.change(screen.getByLabelText("Tệp danh sách"), { target: { files: [new File(["x"], "tu-dien.csv")] } });
  return { onClose, onApplied };
}

const preview = () => fireEvent.click(screen.getByRole("button", { name: "Xem trước" }));

beforeEach(() => vi.clearAllMocks());

describe("R-44 — xem trước rồi mới ghi", () => {
  it("xem trước = dry_run với đúng mode, hiện 4 kết quả + lý do", async () => {
    vi.mocked(kbShorthandApi.importDictionary).mockResolvedValue(plan({ mode: "overwrite" }));
    renderDialog("overwrite");
    expect(screen.getByText("Ghi đè bằng nghĩa mới")).toBeTruthy(); // mode đang dùng nói rõ trong hộp
    preview();
    await screen.findByText(/1 thêm mới · 2 ghi đè\/gộp · 1 bỏ qua · 1 lỗi\./);
    expect(kbShorthandApi.importDictionary).toHaveBeenCalledWith(expect.any(File), true, "overwrite");

    const table = screen.getByRole("table", { name: /Xem trước từng dòng/ });
    expect(within(table).getByText("Thêm mới (Đề xuất)")).toBeTruthy();
    expect(within(table).getAllByText("Ghi đè mục đang có")).toHaveLength(2);
    expect(within(table).getByText("Bỏ qua")).toBeTruthy();
    expect(within(table).getByText("Lỗi — không nhập")).toBeTruthy();
    expect(within(table).getByText("Mục dùng chung — chỉ đọc")).toBeTruthy();
    expect(within(table).getByText(/nghĩa đang dùng: “bảo hiểm thất nghiệp”/)).toBeTruthy();
    expect(within(table).getByText(/gộp nghỉ hộ sản vào bộ #770/)).toBeTruthy();
    expect(within(table).getByText("thiếu nghĩa")).toBeTruthy();
    // dòng lỗi lên đầu
    expect(within(table).getAllByRole("row")[1].textContent).toContain("bhyt");
  });

  it("Xác nhận nhập gọi dry_run=false và báo số thật backend trả", async () => {
    const { onApplied } = renderDialog();
    vi.mocked(kbShorthandApi.importDictionary).mockResolvedValueOnce(plan());
    preview();
    const confirm = await screen.findByRole("button", { name: "Xác nhận nhập 3 dòng" });
    vi.mocked(kbShorthandApi.importDictionary).mockResolvedValueOnce(plan({
      dry_run: false, applied: { written: 3, mode: "keep", skipped: 1, errors: 1 },
    }));
    fireEvent.click(confirm);
    await screen.findByText("Đã nhập tệp: ghi 3 dòng.");
    expect(kbShorthandApi.importDictionary).toHaveBeenLastCalledWith(expect.any(File), false, "keep");
    expect(onApplied).toHaveBeenCalled();
  });

  it("không có dòng ghi được ⇒ nút xác nhận khoá", async () => {
    vi.mocked(kbShorthandApi.importDictionary).mockResolvedValue(plan({
      rows: [ROWS[1]], summary: { new: 0, overwrite: 0, skip: 1, error: 0, total: 1, mode: "keep", would_write: 0 },
    }));
    renderDialog();
    preview();
    await screen.findByText(/Không có dòng nào để nhập/);
    expect((screen.getByRole("button", { name: "Xác nhận nhập 0 dòng" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("tệp hỏng ⇒ câu lỗi của backend", async () => {
    vi.mocked(kbShorthandApi.importDictionary).mockRejectedValue(new ApiError(422, "x", JSON.stringify({
      detail: { error: "SHORTHAND_IMPORT_FILE_INVALID", message_vi: "Tệp không đọc được." },
    })));
    renderDialog();
    preview();
    await waitFor(() => expect(screen.getByText("Tệp không đọc được.")).toBeTruthy());
  });
});
