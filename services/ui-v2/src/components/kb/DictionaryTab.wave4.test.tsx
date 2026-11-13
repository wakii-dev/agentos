/**
 * v2 R-51 — tìm + lọc + công cụ của tab "Từ điển" (thay các test wave-4 R-23/R-24: nhóm
 * đồng nghĩa nay là bộ của server, policy nhập nay là `mode` keep|overwrite).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { kbShorthandApi } from "@/lib/kbShorthandApi";
import type { KbSynonymSuggestResult } from "@/lib/kbShorthandTypes";
import { abbr, mockDictionary, renderDictionary, synSet } from "@/test/dictionaryTestKit";

vi.mock("@/lib/kbShorthandApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbShorthandApi")>();
  return {
    ...actual,
    kbShorthandApi: {
      ...actual.kbShorthandApi,
      listShorthand: vi.fn(), listSynonymSets: vi.fn(), createShorthand: vi.fn(), createSynonymSet: vi.fn(),
      patchShorthand: vi.fn(), putSynonymSet: vi.fn(), transitionSynonymSet: vi.fn(),
      mineShorthand: vi.fn(), suggestSynonymSets: vi.fn(), importDictionary: vi.fn(),
    },
  };
});

const table = () => screen.findByRole("table", { name: /Từ điển cách gọi/ });
const last = <T,>(fn: { mock: { calls: T[][] } }) => fn.mock.calls[fn.mock.calls.length - 1]?.[0];

/** Bộ đang dùng + một đề xuất AI "thêm vào bộ #770". */
const withPending = () => synSet({
  terms: ["nghỉ sinh", "nghỉ đẻ", "sinh con"], pending_terms: ["sinh con"],
  members: [
    { id: 770, term: "nghỉ sinh", status: "active" }, { id: 771, term: "nghỉ đẻ", status: "active" },
    { id: 905, term: "sinh con", status: "proposed" },
  ],
});

beforeEach(() => vi.clearAllMocks());

describe("R-51 — tìm theo từ bất kỳ + lọc", () => {
  it("ô tìm (debounce) đẩy `q` xuống cả viết tắt lẫn bộ", async () => {
    mockDictionary();
    renderDictionary();
    await table();
    fireEvent.change(screen.getByLabelText("Tìm trong từ điển"), { target: { value: "nghỉ đẻ" } });
    await waitFor(() => {
      expect(last(vi.mocked(kbShorthandApi.listShorthand))?.q).toBe("nghỉ đẻ");
      expect(last(vi.mocked(kbShorthandApi.listSynonymSets))?.q).toBe("nghỉ đẻ");
    }, { timeout: 1500 });
  });

  it("không khớp ⇒ nói rõ, kèm từ khoá", async () => {
    mockDictionary({ rows: [], sets: [] });
    renderDictionary();
    fireEvent.change(await screen.findByLabelText("Tìm trong từ điển"), { target: { value: "zzz" } });
    await waitFor(() => expect(screen.getByText(/khớp “zzz”/)).toBeTruthy(), { timeout: 1500 });
    expect(screen.getByText("Không tìm thấy mục nào")).toBeTruthy();
  });

  it("lọc loại: Viết tắt ẩn bộ; Bộ đồng nghĩa ẩn viết tắt", async () => {
    mockDictionary();
    renderDictionary();
    const t = await table();
    expect(within(t).getByText("bhtn")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Lọc theo loại"), { target: { value: "synonym" } });
    await waitFor(() => expect(within(t).queryByText("bhtn")).toBeNull());
    expect(within(t).getByText("nghỉ đẻ")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Lọc theo loại"), { target: { value: "abbreviation" } });
    await waitFor(() => expect(within(t).queryByText("nghỉ đẻ")).toBeNull());
  });

  it("lọc Đề xuất gồm bộ đang dùng có đề xuất thêm; Duyệt thêm / Bỏ từ đề xuất", async () => {
    mockDictionary({ rows: [abbr()], sets: [withPending(), synSet({ group_id: 771, terms: ["nghỉ ốm", "nghỉ bệnh"] })] });
    vi.mocked(kbShorthandApi.transitionSynonymSet).mockResolvedValue(synSet());
    vi.mocked(kbShorthandApi.patchShorthand).mockResolvedValue(abbr());
    renderDictionary();
    await table();
    fireEvent.click(screen.getByRole("tab", { name: "Đề xuất" }));
    await waitFor(() => expect(screen.queryByText("nghỉ ốm")).toBeNull());
    const t = await table();
    expect(within(t).queryByText("bhtn")).toBeNull(); // viết tắt đang dùng bị lọc
    expect(within(t).getByText(/Đề xuất thêm vào bộ #770: sinh con/)).toBeTruthy();
    expect(last(vi.mocked(kbShorthandApi.listSynonymSets))?.status).toBeUndefined();
    fireEvent.click(within(t).getByRole("button", { name: /Duyệt thêm sinh con vào bộ #770/ }));
    fireEvent.click(within(t).getByRole("button", { name: "Bỏ đề xuất thêm sinh con" }));
    await waitFor(() => {
      expect(kbShorthandApi.transitionSynonymSet).toHaveBeenCalledWith(770, "approve", 42);
      expect(kbShorthandApi.patchShorthand).toHaveBeenCalledWith(905, { status: "rejected" });
    });
  });
});

describe("R-51 — công cụ (Cấp 2 / Quản trị)", () => {
  it("Gợi ý từ kho: nói 'thêm vào bộ #X' + lý do bỏ, rồi lọc về hàng Đề xuất bộ", async () => {
    mockDictionary();
    const r: KbSynonymSuggestResult = {
      document_id: null, scanned: { chunks: 12, chars: 9000, documents: [1, 2] },
      proposed: [
        { action: "added_to", terms: ["sinh con"], group_id: 770 },
        { action: "created", terms: ["thôi việc", "nghỉ việc"] },
      ],
      skipped: [{ action: "skipped", terms: ["a", "b"], reason: "touches_multiple_sets", group_ids: [770, 771] }],
      sample: [], shorthand: { scanned: 0, candidates: 0, proposed: [] },
      llm: { available: true, model: "m", reason: null },
    };
    vi.mocked(kbShorthandApi.suggestSynonymSets).mockResolvedValue(r);
    renderDictionary();
    await table();
    fireEvent.click(screen.getByRole("button", { name: /Gợi ý đồng nghĩa từ kho/ }));
    const note = await screen.findByRole("status");
    expect(note.textContent).toContain("đề xuất thêm vào bộ #770: sinh con");
    expect(note.textContent).toContain("bộ mới: thôi việc · nghỉ việc");
    expect(note.textContent).toContain("Nối hai bộ đang có (bộ #770, #771)");
    expect((screen.getByLabelText("Lọc theo loại") as HTMLSelectElement).value).toBe("synonym");
    expect(screen.getByRole("tab", { name: "Đề xuất" }).getAttribute("aria-selected")).toBe("true");
  });

  it("Gợi ý từ kho khi model không gọi được ⇒ nói rõ, không giả là 'không có gợi ý'", async () => {
    mockDictionary();
    vi.mocked(kbShorthandApi.suggestSynonymSets).mockResolvedValue({
      document_id: null, scanned: { chunks: 0, chars: 0, documents: [] }, proposed: [], skipped: [],
      sample: [{ action: "created", terms: ["x", "y"] }], shorthand: { scanned: 0, candidates: 0, proposed: [] },
      llm: { available: false, model: null, reason: "endpoint down" },
    });
    renderDictionary();
    await table();
    fireEvent.click(screen.getByRole("button", { name: /Gợi ý đồng nghĩa từ kho/ }));
    expect((await screen.findByRole("status")).textContent).toContain("Chưa gọi được Tím: endpoint down");
  });

  it("Tìm từ mới ⇒ từ vào Đề xuất, lọc về viết tắt Đề xuất", async () => {
    mockDictionary();
    vi.mocked(kbShorthandApi.mineShorthand).mockResolvedValue({
      scanned: 6, candidates: 2, proposed: [{ id: 1, term: "wfh", hits: 2, example: "wfh được không?" }],
    });
    renderDictionary();
    await table();
    fireEvent.click(screen.getByRole("button", { name: /Tìm từ mới/ }));
    expect((await screen.findByRole("status")).textContent).toContain("thêm 1 từ vào hàng Đề xuất: wfh");
    expect((screen.getByLabelText("Lọc theo loại") as HTMLSelectElement).value).toBe("abbreviation");
  });

  it("chọn Ghi đè rồi mở nhập tệp ⇒ hộp xem trước gửi mode=overwrite", async () => {
    mockDictionary();
    vi.mocked(kbShorthandApi.importDictionary).mockResolvedValue({
      filename: "f.csv", mode: "overwrite", rows: [], applied: null, dry_run: true,
      summary: { new: 0, overwrite: 0, skip: 0, error: 0, total: 0, mode: "overwrite", would_write: 0 },
    });
    renderDictionary();
    await table();
    fireEvent.change(screen.getByLabelText("Khi trùng nghĩa đang dùng"), { target: { value: "overwrite" } });
    expect(screen.getByText(/GỘP thêm từ mới/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Nhập hàng loạt từ tệp/ }));
    fireEvent.change(screen.getByLabelText("Tệp danh sách"), { target: { files: [new File(["x"], "f.csv")] } });
    fireEvent.click(screen.getByRole("button", { name: "Xem trước" }));
    await waitFor(() =>
      expect(kbShorthandApi.importDictionary).toHaveBeenCalledWith(expect.any(File), true, "overwrite"));
  });
});
