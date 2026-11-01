/**
 * v2 R-51 (+ R-42…R-47) — tab "Từ điển": cấp theo `my_level`, thêm viết tắt / bộ 2–10 từ,
 * mục dùng chung chỉ đọc, thao tác theo trạng thái, lỗi 409/422/403 hiện đúng lý do.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { kbShorthandApi } from "@/lib/kbShorthandApi";
import {
  abbr, apiError, member, mockDictionary, renderDictionary, synSet,
} from "@/test/dictionaryTestKit";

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

beforeEach(() => vi.clearAllMocks());

describe("R-47 — cấp từ điển quyết định nút", () => {
  it("Cấp 1: 'Gửi đề xuất', không công cụ, không thao tác", async () => {
    mockDictionary({ level: "author", rows: [abbr({ status: "proposed" })] });
    renderDictionary();
    const t = await table();
    expect(screen.getByRole("button", { name: /Gửi đề xuất/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Thêm vào từ điển/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Nhập hàng loạt từ tệp/ })).toBeNull();
    expect(screen.queryByLabelText("Khi trùng nghĩa đang dùng")).toBeNull();
    expect(within(t).queryByRole("button", { name: /^Duyệt/ })).toBeNull();
  });

  it("Cấp 2 / Quản trị: '+ Thêm vào từ điển' + công cụ", async () => {
    mockDictionary({ level: "lead" });
    renderDictionary();
    await table();
    expect(screen.getByRole("button", { name: /Thêm vào từ điển/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Nhập hàng loạt từ tệp/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Gợi ý đồng nghĩa từ kho/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Tìm từ mới từ câu chưa trả lời được/ })).toBeTruthy();
  });

  it("không có cấp ⇒ 403 DICTIONARY_FORBIDDEN hiện đúng lý do, không form", async () => {
    const err = apiError(403, { error: "DICTIONARY_FORBIDDEN", level: null });
    vi.mocked(kbShorthandApi.listShorthand).mockRejectedValue(err);
    vi.mocked(kbShorthandApi.listSynonymSets).mockRejectedValue(err);
    renderDictionary();
    expect(await screen.findByText(/chưa có cấp trong phòng ban nào/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Gửi đề xuất|Thêm vào từ điển/ })).toBeNull();
  });
});

describe("R-51 — danh sách một bảng cho hai loại", () => {
  it("viết tắt → nghĩa; bộ = các từ ngang nhau; nguồn; dùng chung chỉ đọc", async () => {
    mockDictionary({
      rows: [
        abbr(), abbr({ id: 2, term: "ksk", expansion: "khám sức khoẻ", shared: true, source: "seed" }),
        member(770),
      ],
      sets: [synSet()],
    });
    renderDictionary();
    const t = await table();
    expect(within(t).getByText("bảo hiểm thất nghiệp")).toBeTruthy();
    expect(within(t).getByText("nghỉ thai sản")).toBeTruthy();
    expect(within(t).getByText("3 từ ngang nhau")).toBeTruthy();
    expect(within(t).getByText("Trần Thị B")).toBeTruthy(); // nguồn của bộ từ dòng thành viên
    expect(within(t).getByText("Dùng chung")).toBeTruthy();
    expect(within(t).getByText("Dùng chung — chỉ đọc")).toBeTruthy();
    expect(within(t).queryByRole("button", { name: "Bỏ mục từ điển ksk" })).toBeNull();
  });

  it("viết tắt chưa có nghĩa: 'Điền nghĩa'; duyệt khi rỗng ⇒ 422 EXPANSION_REQUIRED", async () => {
    mockDictionary({ rows: [abbr({ id: 9, term: "wfh", expansion: "", status: "proposed" })], sets: [] });
    vi.mocked(kbShorthandApi.patchShorthand).mockRejectedValue(
      apiError(422, { error: "EXPANSION_REQUIRED", term: "wfh" }));
    renderDictionary();
    const t = await table();
    expect(within(t).getByText(/chưa có nghĩa — điền trước khi duyệt/)).toBeTruthy();
    expect(within(t).getByRole("button", { name: "Sửa nghĩa wfh" }).textContent).toBe("Điền nghĩa");
    fireEvent.click(within(t).getByRole("button", { name: "Duyệt mục từ điển wfh" }));
    expect(await within(t).findByText(/Cần nhập nghĩa đầy đủ/)).toBeTruthy();
    expect(kbShorthandApi.patchShorthand).toHaveBeenCalledWith(9, { status: "active" });
  });

  it("Điền nghĩa ⇒ PATCH expansion qua hộp sửa", async () => {
    mockDictionary({ rows: [abbr({ id: 9, term: "wfh", expansion: "", status: "proposed" })], sets: [] });
    vi.mocked(kbShorthandApi.patchShorthand).mockResolvedValue(abbr());
    renderDictionary();
    fireEvent.click(within(await table()).getByRole("button", { name: "Sửa nghĩa wfh" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Nghĩa đầy đủ"), { target: { value: "làm việc tại nhà" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu" }));
    await waitFor(() => expect(kbShorthandApi.patchShorthand).toHaveBeenCalledWith(9, { expansion: "làm việc tại nhà" }));
  });

  it("bộ: Đề xuất ⇒ Duyệt (approve + row_version); Đã bỏ ⇒ Dùng lại", async () => {
    mockDictionary({
      rows: [], sets: [synSet({ status: "proposed" }), synSet({ group_id: 801, status: "rejected", terms: ["a", "b"] })],
    });
    vi.mocked(kbShorthandApi.transitionSynonymSet).mockResolvedValue(synSet());
    renderDictionary();
    const t = await table();
    fireEvent.click(within(t).getByRole("button", { name: "Duyệt mục từ điển bộ #770" }));
    fireEvent.click(within(t).getByRole("button", { name: "Dùng lại mục từ điển bộ #801" }));
    await waitFor(() => {
      expect(kbShorthandApi.transitionSynonymSet).toHaveBeenCalledWith(770, "approve", 42);
      expect(kbShorthandApi.transitionSynonymSet).toHaveBeenCalledWith(801, "reuse", 42);
    });
  });

  it("sửa bộ: PUT đúng danh sách + row_version", async () => {
    mockDictionary({ rows: [], sets: [synSet()] });
    vi.mocked(kbShorthandApi.putSynonymSet).mockResolvedValue(synSet());
    renderDictionary();
    fireEvent.click(within(await table()).getByRole("button", { name: "Sửa bộ #770" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Thêm từ" }));
    fireEvent.change(within(dialog).getByLabelText("Từ 4 trong bộ"), { target: { value: "nghỉ hộ sản" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu" }));
    await waitFor(() => expect(kbShorthandApi.putSynonymSet).toHaveBeenCalledWith(770, {
      terms: ["nghỉ sinh", "nghỉ đẻ", "nghỉ thai sản", "nghỉ hộ sản"], row_version: 42,
    }));
  });
});

describe("R-51 — form thêm", () => {
  it("viết tắt: POST không kèm status; nghĩa thứ hai ⇒ 409 TERM_EXISTS", async () => {
    mockDictionary({ level: "author" });
    vi.mocked(kbShorthandApi.createShorthand).mockRejectedValue(apiError(409, {
      error: "TERM_EXISTS", message_vi: "“bhtn” đã có nghĩa trong từ điển — sửa dòng đang có.", term: "bhtn", id: 737,
    }));
    renderDictionary();
    await table();
    fireEvent.change(screen.getByLabelText("Từ viết tắt"), { target: { value: "bhtn" } });
    fireEvent.change(screen.getByLabelText("Nghĩa đầy đủ"), { target: { value: "bảo hiểm" } });
    fireEvent.click(screen.getByRole("button", { name: /Gửi đề xuất/ }));
    expect(await screen.findByText(/đã có nghĩa trong từ điển/)).toBeTruthy();
    expect(kbShorthandApi.createShorthand).toHaveBeenCalledWith({
      term: "bhtn", expansion: "bảo hiểm", kind: "abbreviation",
    });
  });

  it("bộ: 2–10 dòng, thêm / xoá dòng, dưới 2 từ bị chặn", async () => {
    mockDictionary();
    renderDictionary();
    await table();
    fireEvent.click(screen.getByLabelText("Bộ đồng nghĩa (nhiều từ ngang nhau)"));
    expect(screen.getByText("Còn 7 chỗ")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Xoá từ 3" }));
    expect((screen.getByRole("button", { name: "Xoá từ 2" }) as HTMLButtonElement).disabled).toBe(true);
    for (let i = 0; i < 8; i += 1) fireEvent.click(screen.getByRole("button", { name: "Thêm từ" }));
    expect((screen.getByRole("button", { name: "Thêm từ" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Từ 1 trong bộ"), { target: { value: "tăng ca" } });
    fireEvent.click(screen.getByRole("button", { name: /Thêm vào từ điển/ }));
    expect(await screen.findByText(/cần từ 2 đến 10 từ\. \(đang có 1 từ/)).toBeTruthy();
    expect(kbShorthandApi.createSynonymSet).not.toHaveBeenCalled();
  });

  it("#1696: từ đồng nghĩa (dữ liệu người dùng nhập) mang data-i18n=user-content xuống DOM", async () => {
    mockDictionary({ rows: [], sets: [synSet({ terms: ["nghỉ đẻ", "nghỉ sinh"] })] });
    renderDictionary();
    await table();
    const badge = screen.getByText("nghỉ sinh");
    expect(badge.getAttribute("data-i18n")).toBe("user-content");
  });

  it("bộ trùng từ ⇒ 409 SYNONYM_TERM_TAKEN kèm nút mở bộ đang giữ", async () => {
    mockDictionary({ rows: [], sets: [synSet(), synSet({ group_id: 771, terms: ["nghỉ ốm", "nghỉ bệnh"] })] });
    vi.mocked(kbShorthandApi.createSynonymSet).mockRejectedValue(apiError(409, {
      error: "SYNONYM_TERM_TAKEN", message_vi: "“nghỉ đẻ” đã thuộc một bộ đồng nghĩa — sửa bộ đang có.",
      term: "nghỉ đẻ", group_id: 770,
    }));
    renderDictionary();
    await table();
    fireEvent.click(screen.getByLabelText("Bộ đồng nghĩa (nhiều từ ngang nhau)"));
    fireEvent.change(screen.getByLabelText("Từ 1 trong bộ"), { target: { value: "nghỉ đẻ" } });
    fireEvent.change(screen.getByLabelText("Từ 2 trong bộ"), { target: { value: "Nghỉ Đẻ " } });
    fireEvent.change(screen.getByLabelText("Từ 3 trong bộ"), { target: { value: "sinh con" } });
    fireEvent.click(screen.getByRole("button", { name: /Thêm vào từ điển/ }));
    const link = await screen.findByRole("button", { name: "Xem bộ #770 đang giữ từ này" });
    expect(kbShorthandApi.createSynonymSet).toHaveBeenCalledWith({ terms: ["nghỉ đẻ", "sinh con"] });
    fireEvent.click(link);
    expect((screen.getByLabelText("Lọc theo loại") as HTMLSelectElement).value).toBe("synonym");
    expect((screen.getByLabelText("Tìm trong từ điển") as HTMLInputElement).value).toBe("nghỉ đẻ");
    await waitFor(() => expect(document.querySelector("tr[data-focused]")?.textContent).toContain("#770"));
  });

  it("mục dùng chung ⇒ 409 SHARED_ENTRY_READONLY hiện đúng lý do", async () => {
    mockDictionary();
    vi.mocked(kbShorthandApi.createShorthand).mockRejectedValue(apiError(409, { error: "SHARED_ENTRY_READONLY", term: "ksk" }));
    renderDictionary();
    await table();
    fireEvent.change(screen.getByLabelText("Từ viết tắt"), { target: { value: "ksk" } });
    fireEvent.change(screen.getByLabelText("Nghĩa đầy đủ"), { target: { value: "khám" } });
    fireEvent.click(screen.getByRole("button", { name: /Thêm vào từ điển/ }));
    expect(await screen.findByText(/Mục dùng chung chỉ đọc/)).toBeTruthy();
  });
});
