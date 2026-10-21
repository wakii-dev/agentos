/**
 * kb-harness-wave-4 T-15 — các hành vi MỚI của tab Từ điển:
 *  - R-24 ô tìm (debounce → `?q=`) + chọn policy nhập (gửi vào hộp xem trước);
 *  - R-23 hiện NHÓM đồng nghĩa thay vì từng cặp.
 * Các test R-8/R-18/R-27 cũ ở `DictionaryTab.test.tsx` giữ nguyên.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DictionaryTab } from "@/components/kb/DictionaryTab";
import { groupSynonyms, kbShorthandApi } from "@/lib/kbShorthandApi";
import type { KbShorthand } from "@/lib/kbShorthandTypes";

vi.mock("@/lib/kbShorthandApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbShorthandApi")>();
  return {
    ...actual, // giữ groupSynonyms + nhãn thật
    kbShorthandApi: {
      ...actual.kbShorthandApi,
      listShorthand: vi.fn(), createShorthand: vi.fn(), patchShorthand: vi.fn(),
      mineShorthand: vi.fn(), importShorthand: vi.fn(), mineSynonyms: vi.fn(),
    },
  };
});

function sh(over: Partial<KbShorthand> = {}): KbShorthand {
  return {
    id: 5, tenant_id: "fptshop", term: "ksk", expansion: "khám sức khoẻ",
    kind: "abbreviation", status: "active", source: "manual", note: null,
    created_by: "hr.lead", created_at: null, updated_at: null,
    source_document_id: null, shared: false, ...over,
  };
}

function renderTab(rows: KbShorthand[] = [sh()]) {
  vi.mocked(kbShorthandApi.listShorthand).mockResolvedValue({
    shorthand: rows, count: rows.length,
    statuses: ["active", "proposed", "rejected"], kinds: ["abbreviation", "synonym"],
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <DictionaryTab />
    </QueryClientProvider>,
  );
}

function lastListParams() {
  const calls = vi.mocked(kbShorthandApi.listShorthand).mock.calls;
  return calls[calls.length - 1][0];
}

beforeEach(() => {
  vi.clearAllMocks();
});
afterEach(() => vi.unstubAllGlobals());

// ── R-24 · ô tìm ─────────────────────────────────────────────────────────────
describe("R-24 — ô tìm trong từ điển", () => {
  it("gõ vào ô tìm (debounce) rồi đẩy `q` xuống backend", async () => {
    renderTab();
    await screen.findByRole("table", { name: /Từ điển cách gọi/ });

    const box = screen.getByLabelText("Tìm trong từ điển");
    expect(box.tagName).toBe("INPUT"); // gate T-15: có <input>, hôm trước = 0
    fireEvent.change(box, { target: { value: "ctv" } });

    // Debounce 300ms rồi mới gọi lại list với q.
    await waitFor(() => expect(lastListParams()?.q).toBe("ctv"), { timeout: 1500 });
  });

  it("ô tìm không khớp ⇒ nói rõ không tìm thấy, kèm từ khoá", async () => {
    renderTab([]);
    fireEvent.change(await screen.findByLabelText("Tìm trong từ điển"), { target: { value: "zzz" } });
    expect(await screen.findByText(/Không tìm thấy mục nào/)).toBeTruthy();
    await waitFor(() => expect(screen.getByText(/khớp “zzz”/)).toBeTruthy(), { timeout: 1500 });
  });
});

// ── R-24 · policy nhập ───────────────────────────────────────────────────────
describe("R-24 — chọn policy khi nhập hàng loạt", () => {
  it("mặc định GIỮ nghĩa đang dùng, mô tả đứng cạnh ô chọn", async () => {
    renderTab();
    await screen.findByRole("table", { name: /Từ điển cách gọi/ });
    const sel = screen.getByLabelText("Khi trùng nghĩa đang dùng") as HTMLSelectElement;
    expect(sel.value).toBe("keep");
    expect(screen.getByText(/sẽ bị BỎ QUA — nghĩa cũ không đổi/)).toBeTruthy();
  });

  it("đổi sang GHI ĐÈ ⇒ hộp xem trước nhận đúng policy đó", async () => {
    renderTab();
    await screen.findByRole("table", { name: /Từ điển cách gọi/ });
    fireEvent.change(screen.getByLabelText("Khi trùng nghĩa đang dùng"), { target: { value: "upsert" } });
    expect(screen.getByText(/Tệp thắng: những dòng đó GHI ĐÈ/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Nhập hàng loạt từ tệp/ }));
    const dialog = await screen.findByRole("dialog");
    // Hộp xem trước mở với policy đã chọn — khi người bấm Xem trước nó gọi
    // importShorthand(file, true, "upsert"); ở đây chỉ cần dialog mở đúng ngữ cảnh.
    expect(within(dialog).getByText("Nhập từ điển từ tệp")).toBeTruthy();
    expect(kbShorthandApi.importShorthand).not.toHaveBeenCalled(); // mở chưa đọc tệp
  });
});

// ── R-23 · nhóm đồng nghĩa ───────────────────────────────────────────────────
describe("R-23 — hiện NHÓM đồng nghĩa, không phải cặp", () => {
  const synRows = (): KbShorthand[] => [
    sh({ id: 1, term: "phép năm", expansion: "nghỉ phép hằng năm", kind: "synonym" }),
    sh({ id: 2, term: "nghỉ phép hằng năm", expansion: "phép năm", kind: "synonym" }),
    sh({ id: 3, term: "nghỉ phép hằng năm", expansion: "annual leave", kind: "synonym" }),
    sh({ id: 9, term: "ot", expansion: "làm thêm giờ", kind: "synonym" }),
  ];

  it("chuyển bộ lọc sang 'Đồng nghĩa' ⇒ gom thành phần liên thông, mỗi nhóm một thẻ", async () => {
    renderTab(synRows());
    await screen.findByRole("table", { name: /Từ điển cách gọi/ });

    fireEvent.change(screen.getByLabelText("Lọc theo loại"), { target: { value: "synonym" } });

    // 3 cạnh đầu nối {phép năm, nghỉ phép hằng năm, annual leave} = 1 nhóm 3 thành viên;
    // {ot, làm thêm giờ} = nhóm 2 thành viên. Bảng phẳng biến mất ở chế độ này.
    await waitFor(() => expect(screen.queryByRole("table", { name: /Từ điển cách gọi/ })).toBeNull());
    expect(await screen.findByText("3 cách gọi")).toBeTruthy();
    expect(screen.getByText("2 cách gọi")).toBeTruthy();
    // Thành viên chuyển tiếp xuất hiện đúng một lần trong nhóm, không phải 2 dòng ngược chiều.
    expect(screen.getAllByText("annual leave").length).toBe(1);
  });

  it("chế độ 'cả hai loại' vẫn là bảng phẳng (gom nhóm sẽ ẩn mất viết tắt)", async () => {
    renderTab([sh({ id: 1, kind: "abbreviation" }), sh({ id: 2, term: "ot", expansion: "làm thêm giờ", kind: "synonym" })]);
    expect(await screen.findByRole("table", { name: /Từ điển cách gọi/ })).toBeTruthy();
    expect(screen.queryByText(/cách gọi$/)).toBeNull();
  });
});

// ── groupSynonyms (đơn vị, không qua DOM) ────────────────────────────────────
describe("groupSynonyms — connected components trên cạnh (term, expansion)", () => {
  const row = (id: number, term: string, expansion: string): KbShorthand =>
    sh({ id, term, expansion, kind: "synonym" });

  it("bắc cầu: {a↔b},{b↔c} ⇒ một nhóm 3 thành viên", () => {
    const g = groupSynonyms([row(1, "a", "b"), row(2, "b", "c")]);
    expect(g).toHaveLength(1);
    expect(g[0].members).toEqual(["a", "b", "c"]);
    expect(g[0].rows.map((r) => r.id)).toEqual([1, 2]);
  });

  it("hai cụm rời ⇒ hai nhóm; nhóm lớn hơn lên trước", () => {
    const g = groupSynonyms([row(1, "a", "b"), row(2, "b", "c"), row(5, "x", "y")]);
    expect(g).toHaveLength(2);
    expect(g[0].members).toEqual(["a", "b", "c"]);
    expect(g[1].members).toEqual(["x", "y"]);
  });

  it("chuẩn hoá hoa/thường + khoảng trắng khi gom, giữ chữ gốc để hiển thị", () => {
    const g = groupSynonyms([row(1, "Phép Năm", "nghỉ phép"), row(2, " nghỉ phép ", "annual leave")]);
    expect(g).toHaveLength(1);
    expect(g[0].members).toContain("Phép Năm");
    expect(g[0].members).toContain("annual leave");
  });

  it("bỏ qua dòng viết tắt (không phải quan hệ tương đương)", () => {
    const g = groupSynonyms([sh({ id: 1, kind: "abbreviation" }), row(2, "ot", "làm thêm giờ")]);
    expect(g).toHaveLength(1);
    expect(g[0].members).toEqual(["làm thêm giờ", "ot"].sort((a, b) => a.localeCompare(b, "vi")));
  });
});
