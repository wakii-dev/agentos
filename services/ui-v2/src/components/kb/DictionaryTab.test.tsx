import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DictionaryTab } from "@/components/kb/DictionaryTab";
import { kbShorthandApi } from "@/lib/kbShorthandApi";
import type { KbShorthand, KbShorthandRow, KbSynonymMineResult } from "@/lib/kbShorthandTypes";

vi.mock("@/lib/kbShorthandApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbShorthandApi")>();
  return {
    ...actual,
    kbShorthandApi: {
      ...actual.kbShorthandApi,
      listShorthand: vi.fn(), createShorthand: vi.fn(), patchShorthand: vi.fn(), mineShorthand: vi.fn(),
      // kb-quality-wave-2: R-18 nhập hàng loạt · R-27 đề xuất đồng nghĩa từ kho.
      importShorthand: vi.fn(), mineSynonyms: vi.fn(),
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

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("R-8 (#2) — từ điển viết tắt + đồng nghĩa", () => {
  it("hiện nhãn tiếng Việt của kind và trạng thái", async () => {
    renderTab([
      sh({ id: 1, term: "ksk", kind: "abbreviation", status: "active" }),
      sh({ id: 2, term: "phép năm", kind: "synonym", status: "proposed", expansion: "" }),
      sh({ id: 3, term: "xyz", status: "rejected" }),
    ]);
    const table = await screen.findByRole("table", { name: /Từ điển cách gọi/ });
    // Nhãn trên dòng là Badge (<span>) — chữ "Viết tắt"/"Đồng nghĩa" cũng là option
    // của ô chọn, nên lọc theo thẻ để khẳng định đúng cái nhãn.
    const badges = (text: string) =>
      within(table).getAllByText(text).filter((el) => el.tagName === "SPAN");

    expect(badges("Viết tắt").length).toBeGreaterThan(0);
    expect(badges("Đồng nghĩa").length).toBeGreaterThan(0);
    expect(badges("Đang dùng").length).toBe(1);
    expect(badges("Đề xuất").length).toBe(1);
    expect(badges("Đã bỏ").length).toBe(1);
    // Hàng đề xuất chưa có nghĩa ⇒ nói rõ chứ không để ô trống.
    expect(within(table).getByText("(chưa có nghĩa)")).toBeTruthy();
  });

  it("lọc theo kind đi vào query của backend", async () => {
    renderTab();
    await screen.findByRole("table", { name: /Từ điển cách gọi/ });

    fireEvent.change(screen.getByLabelText("Lọc theo loại"), { target: { value: "synonym" } });

    await waitFor(() => expect(lastListParams()?.kind).toBe("synonym"));
  });

  it("mô tả HÀNH VI của kind đứng cạnh ô chọn (thay vs thêm)", async () => {
    renderTab();

    // Mặc định "Viết tắt" ⇒ nói là THAY từ.
    expect(await screen.findByText(/THAY từ viết tắt trong câu hỏi/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Loại"), { target: { value: "synonym" } });
    expect(screen.getByText(/THÊM cách gọi khác vào lúc tìm/)).toBeTruthy();
  });

  it("hàng DÙNG CHUNG chỉ đọc + hướng dẫn tạo bản riêng (409 SHORTHAND_SHARED_READONLY)", async () => {
    renderTab([sh({ id: 7, tenant_id: null, shared: true, term: "bhxh", expansion: "bảo hiểm xã hội" })]);
    const table = await screen.findByRole("table", { name: /Từ điển cách gọi/ });

    expect(within(table).getByText("Dùng chung — chỉ đọc.")).toBeTruthy();
    expect(within(table).getByText(/tạo bản riêng của đơn vị/)).toBeTruthy();
    // Không có nút ghi nào trên dòng đó ⇒ người dùng không bao giờ bấm rồi nhận 409.
    expect(within(table).queryByRole("button", { name: /^Duyệt mục từ điển/ })).toBeNull();
    expect(within(table).queryByRole("button", { name: /^Bỏ mục từ điển/ })).toBeNull();
  });

  it("duyệt một đề xuất gửi kèm nghĩa vừa điền (HITL)", async () => {
    vi.mocked(kbShorthandApi.patchShorthand).mockResolvedValue(sh({ status: "active" }));
    renderTab([sh({ id: 9, term: "ksk", expansion: "", status: "proposed", source: "mined" })]);

    fireEvent.change(await screen.findByLabelText("Nghĩa đầy đủ cho ksk"), {
      target: { value: "khám sức khoẻ" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Duyệt mục từ điển ksk" }));

    await waitFor(() => expect(kbShorthandApi.patchShorthand).toHaveBeenCalledWith(9, {
      status: "active", expansion: "khám sức khoẻ",
    }));
  });

  it("phân loại lại một mục sang kind còn lại", async () => {
    vi.mocked(kbShorthandApi.patchShorthand).mockResolvedValue(sh({ kind: "synonym" }));
    renderTab([sh({ id: 5, kind: "abbreviation" })]);

    fireEvent.click(await screen.findByRole("button", { name: "Chuyển ksk sang Đồng nghĩa" }));

    await waitFor(() => expect(kbShorthandApi.patchShorthand).toHaveBeenCalledWith(5, { kind: "synonym" }));
  });

  it("“Tìm từ mới” báo kết quả quét, kể cả khi không có từ nào", async () => {
    vi.mocked(kbShorthandApi.mineShorthand).mockResolvedValue({
      scanned: 42, candidates: 2, proposed: [{ id: 11, term: "ksk", hits: 3, example: "ksk ở đâu" }],
    });
    renderTab();

    fireEvent.click(await screen.findByRole("button", { name: /Tìm từ mới/ }));
    expect(await screen.findByText(/thêm 1 từ vào hàng Đề xuất: ksk/)).toBeTruthy();

    vi.mocked(kbShorthandApi.mineShorthand).mockResolvedValue({ scanned: 42, candidates: 0, proposed: [] });
    fireEvent.click(screen.getByRole("button", { name: /Tìm từ mới/ }));
    expect(await screen.findByText(/không có từ mới nào/)).toBeTruthy();
  });

  it("thêm mục mới: chặn khi thiếu nghĩa (mục đang dùng phải có nghĩa)", async () => {
    renderTab();

    fireEvent.change(await screen.findByLabelText("Từ nhân viên gõ"), { target: { value: "ksk" } });
    fireEvent.click(screen.getByRole("button", { name: /Thêm vào từ điển/ }));

    expect(await screen.findByText(/Nhập nghĩa đầy đủ/)).toBeTruthy();
    expect(kbShorthandApi.createShorthand).not.toHaveBeenCalled();
  });
});

// R-27 (#21): AI chỉ ĐỀ XUẤT cặp đồng nghĩa từ kho văn bản; HR duyệt mới vào từ
// điển (HITL). Ba kết quả khác nhau phải nói khác nhau — gộp thành "không có đề
// xuất" là nói sai (handoff stage-2-2H §2.3).
describe("R-27 — gợi ý đồng nghĩa từ kho văn bản", () => {
  function mineResult(over: Partial<KbSynonymMineResult> = {}): KbSynonymMineResult {
    return {
      document_id: null,
      scanned: { chunks: 12, chars: 5840, documents: [41, 42] },
      proposed: [], skipped: [], sample: [],
      llm: { available: true, model: "gemma4:26b-a4b", reason: null },
      ...over,
    };
  }

  /** Dòng của endpoint ghi theo lô: cùng projection nhưng KHÔNG có `shared`. */
  function minedRow(over: Partial<KbShorthandRow> = {}): KbShorthandRow {
    const base: KbShorthandRow = sh({ status: "proposed", kind: "synonym", source: "mined" });
    return { ...base, ...over };
  }

  const clickMine = () =>
    fireEvent.click(screen.getByRole("button", { name: /Gợi ý đồng nghĩa từ kho/ }));

  it("báo số đoạn đã đọc + cặp mới + cặp đã quyết trước đó, rồi mở đúng hàng chờ duyệt", async () => {
    vi.mocked(kbShorthandApi.mineSynonyms).mockResolvedValue(mineResult({
      proposed: [
        minedRow({ id: 77, term: "người lao động", expansion: "nhân viên", source_document_id: 41 }),
        minedRow({ id: 78, term: "nhân viên", expansion: "người lao động", source_document_id: 41 }),
      ],
      skipped: [{ term: "tăng lương", expansion: "lên lương", reason: "already_in_dictionary" }],
    }));
    renderTab();
    await screen.findByRole("table", { name: /Từ điển cách gọi/ });

    clickMine();

    expect(await screen.findByText(/Đã đọc 12 đoạn trong 2 văn bản — thêm 2 cặp vào hàng Đề xuất/)).toBeTruthy();
    expect(screen.getByText(/Bỏ qua 1 cặp anh chị đã quyết trước đó \(tăng lương ↔ lên lương\)/)).toBeTruthy();
    expect(screen.getByText(/Đề xuất chỉ vào từ điển khi anh chị bấm Duyệt/)).toBeTruthy();
    // Danh sách bên dưới CHÍNH LÀ màn duyệt (không dựng bề mặt thứ hai).
    await waitFor(() => expect(lastListParams()).toEqual({ kind: "synonym", status: "proposed" }));
  });

  it("model chết ⇒ nói “chưa gọi được Tím” + vẫn còn cặp mẫu, KHÔNG báo “không có đề xuất”", async () => {
    vi.mocked(kbShorthandApi.mineSynonyms).mockResolvedValue(mineResult({
      sample: [minedRow({ id: 90, term: "lên lương", expansion: "tăng lương", source: "seed" })],
      llm: { available: false, model: null, reason: "endpoint model không phản hồi" },
    }));
    renderTab();
    await screen.findByRole("table", { name: /Từ điển cách gọi/ });

    clickMine();

    expect(await screen.findByText(/Chưa gọi được Tím: endpoint model không phản hồi/)).toBeTruthy();
    expect(screen.getByText(/vẫn có 1 cặp mẫu/)).toBeTruthy();
    expect(screen.queryByText(/không có cặp mới nào/)).toBeNull();
  });

  it("đề xuất hiện nguồn (văn bản nào) và chỉ vào từ điển qua PATCH khi người duyệt", async () => {
    vi.mocked(kbShorthandApi.patchShorthand).mockResolvedValue(sh({ id: 77, status: "active" }));
    renderTab([sh({
      id: 77, term: "người lao động", expansion: "nhân viên", kind: "synonym",
      status: "proposed", source: "mined", source_document_id: 41,
    })]);
    const table = await screen.findByRole("table", { name: /Từ điển cách gọi/ });

    expect(within(table).getByText(/từ văn bản #41/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Duyệt mục từ điển người lao động" }));

    await waitFor(() => expect(kbShorthandApi.patchShorthand).toHaveBeenCalledWith(77, {
      status: "active", expansion: "nhân viên",
    }));
  });
});

describe("R-18 — mở hộp nhập hàng loạt từ tệp", () => {
  it("bấm “Nhập hàng loạt từ tệp” mở hộp xem trước, chưa gọi API nào", async () => {
    renderTab();
    await screen.findByRole("table", { name: /Từ điển cách gọi/ });

    fireEvent.click(screen.getByRole("button", { name: /Nhập hàng loạt từ tệp/ }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Nhập từ điển từ tệp")).toBeTruthy();
    expect(within(dialog).getByLabelText("Tệp danh sách")).toBeTruthy();
    // Xem trước là một hành vi riêng — mở hộp chưa đọc tệp nào.
    expect(kbShorthandApi.importShorthand).not.toHaveBeenCalled();
  });
});
