/**
 * spec kb-faq-excel-import R-9 — hộp thoại nhập FAQ từ tệp: xem trước (dryRun=true) rồi mới
 * xác nhận (dryRun=false), dòng lỗi lên đầu, khoá xác nhận khi không có dòng nhập được, câu lỗi
 * theo mã, văn bản đặt sẵn khi mở từ dòng nhóm. Dữ liệu API là fixture theo hợp đồng cố định.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqImportDialog } from "@/components/kb/FaqImportDialog";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import { kbFaqImportApi, type KbFaqImportResult, type KbFaqImportRow } from "@/lib/kbFaqImportApi";
import { saveExportFile } from "@/lib/fileDownload";

vi.mock("@/lib/kbFaqImportApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqImportApi")>();
  return {
    ...actual,
    kbFaqImportApi: { importFaq: vi.fn(), downloadImportTemplate: vi.fn() },
  };
});
vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listDocuments: vi.fn() } };
});
vi.mock("@/lib/fileDownload", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/fileDownload")>();
  return { ...actual, saveExportFile: vi.fn() };
});

function row(over: Partial<KbFaqImportRow> = {}): KbFaqImportRow {
  return {
    line: 2, question: "Nghỉ phép năm được mấy ngày?", action: "new", reason: null, detail: null,
    warnings: [], section_path: "Điều 4 › Khoản 1", faq_id: null, ...over,
  };
}

const ROWS: KbFaqImportRow[] = [
  row(),
  row({ line: 3, question: "Nghỉ phép năm được mấy ngày ", action: "skip", reason: "duplicate_existing" }),
  row({ line: 4, question: "Phụ cấp ăn trưa?", action: "error", reason: "grounding_blocked",
    detail: "số “24” không có trong mục văn bản nguồn", section_path: null }),
  row({ line: 5, question: "", action: "error", reason: "missing_question", section_path: null }),
  row({ line: 6, question: "Thử việc bao lâu?", action: "new" }),
];

function result(over: Partial<KbFaqImportResult> = {}): KbFaqImportResult {
  return {
    document_id: 123, filename: "faq-bhxh.xlsx", dry_run: true,
    summary: { total: 5, new: 2, skip: 1, error: 2, warning: 0 },
    rows: ROWS, applied: null, ...over,
  };
}

const DOCS = {
  documents: [
    { id: 123, display_code: "VB-2026-00012", title: "Quy định nghỉ phép", allowed_actions: ["add_faq"], serving: true },
    { id: 124, display_code: "VB-2026-00013", title: "Quy chế lương", allowed_actions: [] },
  ],
};

function renderDialog(defaultDocumentId?: number) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onClose = vi.fn();
  const onImported = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <FaqImportDialog defaultDocumentId={defaultDocumentId} onClose={onClose} onImported={onImported} />
    </QueryClientProvider>,
  );
  return { onClose, onImported };
}

async function pickDocAndFile() {
  const select = screen.getByLabelText("Văn bản gốc") as HTMLSelectElement;
  await screen.findByRole("option", { name: /VB-2026-00012/ });
  fireEvent.change(select, { target: { value: "123" } });
  fireEvent.change(screen.getByLabelText(/Tệp FAQ/), { target: { files: [new File(["x"], "faq-bhxh.xlsx")] } });
}

const previewBtn = () => screen.getByRole("button", { name: "Xem trước" });

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listDocuments).mockResolvedValue(DOCS as never);
});

describe("R-9 — xem trước rồi mới ghi", () => {
  it("nút Xem trước khoá tới khi có văn bản và tệp", async () => {
    renderDialog();
    expect((previewBtn() as HTMLButtonElement).disabled).toBe(true);
    await pickDocAndFile();
    expect((previewBtn() as HTMLButtonElement).disabled).toBe(false);
  });

  it("xem trước gọi dryRun=true, tóm tắt + dòng lỗi lên đầu, kèm lý do", async () => {
    vi.mocked(kbFaqImportApi.importFaq).mockResolvedValue(result());
    renderDialog();
    await pickDocAndFile();
    fireEvent.click(previewBtn());
    await screen.findByText(/5 dòng: 2 nhập · 1 bỏ qua · 2 lỗi\./);
    expect(kbFaqImportApi.importFaq).toHaveBeenCalledWith({
      documentId: 123, file: expect.any(File), dryRun: true,
    });

    const table = screen.getByRole("table", { name: /Xem trước từng dòng/ });
    const lines = within(table).getAllByRole("row").slice(1).map((r) => r.getAttribute("data-testid"));
    expect(lines).toEqual([
      "faq-import-row-4", "faq-import-row-5", "faq-import-row-3", "faq-import-row-2", "faq-import-row-6",
    ]);
    expect(within(table).getByText(/Đáp án không bám văn bản nguồn · số “24” không có/)).toBeTruthy();
    expect(within(table).getByText("Thiếu câu hỏi")).toBeTruthy();
    expect(within(table).getByText("Câu hỏi đã có trong văn bản này")).toBeTruthy();
    expect(within(table).getAllByText("Lỗi — không nhập")).toHaveLength(2);
    expect(within(table).getByText("Bỏ qua")).toBeTruthy();
    expect(within(table).getAllByText("Nhập (Chờ duyệt)")).toHaveLength(2);
  });

  it("Xác nhận nhập gọi dryRun=false, báo số thật, làm tươi danh sách", async () => {
    const { onImported } = renderDialog();
    vi.mocked(kbFaqImportApi.importFaq).mockResolvedValueOnce(result());
    await pickDocAndFile();
    fireEvent.click(previewBtn());
    const confirm = await screen.findByRole("button", { name: "Xác nhận nhập 2 dòng" });
    expect(onImported).not.toHaveBeenCalled();
    vi.mocked(kbFaqImportApi.importFaq).mockResolvedValueOnce(result({
      dry_run: false,
      rows: [row({ faq_id: 456, warnings: ["near_duplicate"] }), row({ line: 6, faq_id: 457 })],
      applied: { created: 2, faq_ids: [456, 457] },
    }));
    fireEvent.click(confirm);
    await screen.findByText("Đã nhập 2 FAQ vào Chờ duyệt.");
    expect(kbFaqImportApi.importFaq).toHaveBeenLastCalledWith({
      documentId: 123, file: expect.any(File), dryRun: false,
    });
    expect(screen.getByText(/1 FAQ nghi trùng với FAQ đã có/)).toBeTruthy();
    expect(onImported).toHaveBeenCalledTimes(1);
    // Chân hộp thoại chỉ còn nút Đóng (cùng nút X ở đầu hộp thoại).
    expect(screen.queryByRole("button", { name: /Xác nhận nhập|Xem trước/ })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Đóng" })).toHaveLength(2);
  });

  it("không có dòng nhập được ⇒ nút xác nhận khoá", async () => {
    vi.mocked(kbFaqImportApi.importFaq).mockResolvedValue(result({
      rows: [ROWS[1], ROWS[2]], summary: { total: 2, new: 0, skip: 1, error: 1, warning: 0 },
    }));
    renderDialog();
    await pickDocAndFile();
    fireEvent.click(previewBtn());
    await screen.findByText(/Không có dòng nào để nhập/);
    expect((screen.getByRole("button", { name: "Xác nhận nhập 0 dòng" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("đổi tệp sau khi xem trước ⇒ quay về bước Xem trước", async () => {
    vi.mocked(kbFaqImportApi.importFaq).mockResolvedValue(result());
    renderDialog();
    await pickDocAndFile();
    fireEvent.click(previewBtn());
    await screen.findByRole("button", { name: "Xác nhận nhập 2 dòng" });
    fireEvent.change(screen.getByLabelText(/Tệp FAQ/), { target: { files: [new File(["y"], "khac.csv")] } });
    expect(screen.queryByRole("button", { name: /Xác nhận nhập/ })).toBeNull();
    expect(previewBtn()).toBeTruthy();
  });
});

describe("R-9 — văn bản", () => {
  it("mở từ dòng nhóm ⇒ văn bản đặt sẵn", async () => {
    renderDialog(123);
    await screen.findByRole("option", { name: /VB-2026-00012/ });
    expect((screen.getByLabelText("Văn bản gốc") as HTMLSelectElement).value).toBe("123");
  });

  it("chỉ liệt kê văn bản có add_faq (BR-18)", async () => {
    renderDialog();
    await screen.findByRole("option", { name: /VB-2026-00012/ });
    expect(screen.queryByRole("option", { name: /VB-2026-00013/ })).toBeNull();
  });
});

describe("R-9 — lỗi cấp tệp / dòng / quyền", () => {
  const fail = (status: number, detail: object) => new ApiError(status, "x", JSON.stringify({ detail }));

  it.each([
    [422, { error: "FAQ_IMPORT_FILE_INVALID", message_vi: "Tệp thiếu cột Câu hỏi." }, "Tệp thiếu cột Câu hỏi."],
    [422, { error: "FAQ_IMPORT_FILE_INVALID" }, "Tệp không hợp lệ."],
    // Câu theo mã dùng chung với POST /kb/faq (ERROR_CODE_MESSAGES) — cùng phong bì cho cả hai cửa.
    [409, { error: "DOCUMENT_NOT_ELIGIBLE" }, /chưa thêm FAQ được/],
    [403, { error: "ADMIN_READ_ONLY" }, /Quản trị nền tảng chỉ xem/],
    [403, { error: "FORBIDDEN_FAQ_EDIT", message_vi: "Bạn không được sửa FAQ." }, "Bạn không được sửa FAQ."],
  ])("xem trước lỗi %s ⇒ câu lỗi theo mã", async (status, detail, expected) => {
    vi.mocked(kbFaqImportApi.importFaq).mockRejectedValue(fail(status, detail));
    renderDialog();
    await pickDocAndFile();
    fireEvent.click(previewBtn());
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(expected));
  });

  it("FAQ_IMPORT_ROW_REFUSED khi ghi ⇒ nêu số dòng, lý do và cả tệp bị huỷ", async () => {
    vi.mocked(kbFaqImportApi.importFaq).mockResolvedValueOnce(result());
    renderDialog();
    await pickDocAndFile();
    fireEvent.click(previewBtn());
    const confirm = await screen.findByRole("button", { name: "Xác nhận nhập 2 dòng" });
    vi.mocked(kbFaqImportApi.importFaq).mockRejectedValueOnce(fail(422, {
      error: "FAQ_IMPORT_ROW_REFUSED", line: 7, reason: "grounding_blocked", detail: "x",
    }));
    fireEvent.click(confirm);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Dòng 7 bị từ chối: Đáp án không bám văn bản nguồn");
    expect(alert.textContent).toContain("Không FAQ nào được nhập");
  });

  it("FAQ_IMPORT_ROW_REFUSED write_failed ⇒ nhãn riêng, không lặp message_vi của server", async () => {
    vi.mocked(kbFaqImportApi.importFaq).mockResolvedValueOnce(result());
    renderDialog();
    await pickDocAndFile();
    fireEvent.click(previewBtn());
    const confirm = await screen.findByRole("button", { name: "Xác nhận nhập 2 dòng" });
    vi.mocked(kbFaqImportApi.importFaq).mockRejectedValueOnce(fail(422, {
      error: "FAQ_IMPORT_ROW_REFUSED", line: 4, reason: "write_failed", detail: "Lỗi hệ thống X.",
      message_vi: "SERVER-SENTENCE",
    }));
    fireEvent.click(confirm);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Dòng 4 bị từ chối: lỗi hệ thống khi lưu");
    expect(alert.textContent).toContain("Lỗi hệ thống X.");
    expect(alert.textContent).not.toContain("SERVER-SENTENCE");
    expect(alert.textContent).not.toContain("write_failed");
  });

  it("FAQ_IMPORT_NOTHING_TO_APPLY ⇒ message_vi của server", async () => {
    vi.mocked(kbFaqImportApi.importFaq).mockResolvedValueOnce(result());
    renderDialog();
    await pickDocAndFile();
    fireEvent.click(previewBtn());
    const confirm = await screen.findByRole("button", { name: "Xác nhận nhập 2 dòng" });
    vi.mocked(kbFaqImportApi.importFaq).mockRejectedValueOnce(
      fail(422, { error: "FAQ_IMPORT_NOTHING_TO_APPLY", message_vi: "Không có dòng hợp lệ." }));
    fireEvent.click(confirm);
    expect((await screen.findByRole("alert")).textContent).toBe("Không có dòng hợp lệ.");
  });
});

describe("R-9 — tệp mẫu", () => {
  it("Tải tệp mẫu lưu đúng tệp trả về", async () => {
    const file = { blob: new Blob(["x"]), filename: "faq-import-template.xlsx" };
    vi.mocked(kbFaqImportApi.downloadImportTemplate).mockResolvedValue(file);
    renderDialog();
    fireEvent.click(screen.getByRole("button", { name: "Tải tệp mẫu" }));
    await waitFor(() => expect(saveExportFile).toHaveBeenCalledWith(file));
  });

  it("tải mẫu lỗi ⇒ báo lỗi", async () => {
    vi.mocked(kbFaqImportApi.downloadImportTemplate).mockRejectedValue(new Error("boom"));
    renderDialog();
    fireEvent.click(screen.getByRole("button", { name: "Tải tệp mẫu" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Không tải được tệp mẫu");
  });
});
