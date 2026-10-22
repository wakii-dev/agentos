import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentPicker } from "@/components/kb/DocumentPicker";
import { kbApi } from "@/lib/kbApi";
import type { KbDocument } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listDocuments: vi.fn() } };
});

function doc(over: Partial<KbDocument> = {}): KbDocument {
  return {
    id: 41, doc_code: "QĐ-2026-015", title: "Quyết định nghỉ phép", status: "ready",
    effective_from: "2026-01-01", effective_to: null, object_key: null, mime_type: null,
    error_code: null, owner_contact: null, supersedes_id: null, version: 1,
    created_at: null, updated_at: null, collection_name: "policy",
    audience: [{ kind: "all" }], scopes: [], chunk_count: 3, ...over,
  };
}

function renderPicker() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onChange = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <DocumentPicker label="Văn bản thay thế" value="" onChange={onChange} />
    </QueryClientProvider>,
  );
  return { onChange };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listDocuments).mockResolvedValue({
    documents: [doc()], count: 1, total: 1, limit: 20, offset: 0,
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("R-7 (#13) — chọn văn bản bằng cách TÌM, không nhập ID", () => {
  it("gõ mã hiệu/tên ⇒ gọi GET /kb/documents?q= và hiện kết quả", async () => {
    renderPicker();

    fireEvent.change(screen.getByLabelText("Văn bản thay thế"), { target: { value: "quyet dinh" } });

    await waitFor(
      () => expect(kbApi.listDocuments).toHaveBeenCalledWith({ q: "quyet dinh", limit: 20 }),
      { timeout: 2000 },
    );
    expect(await screen.findByRole("option", { name: /QĐ-2026-015 · Quyết định nghỉ phép/ })).toBeTruthy();
  });

  it("một chữ thì CHƯA gọi API (kết quả vô nghĩa, mỗi phím một request là tự DDoS)", async () => {
    renderPicker();

    fireEvent.change(screen.getByLabelText("Văn bản thay thế"), { target: { value: "q" } });

    await new Promise((r) => setTimeout(r, 400));
    expect(kbApi.listDocuments).not.toHaveBeenCalled();
  });

  it("chọn một kết quả ⇒ báo ra ngoài bằng ID dạng chuỗi (đúng field Form của backend)", async () => {
    const { onChange } = renderPicker();

    fireEvent.change(screen.getByLabelText("Văn bản thay thế"), { target: { value: "quyet dinh" } });
    const option = await screen.findByRole("option", { name: /QĐ-2026-015/ });
    fireEvent.click(option.querySelector("button") as HTMLButtonElement);

    expect(onChange).toHaveBeenCalledWith("41");
    // Đã chọn ⇒ hiện văn bản đã chọn + nút bỏ chọn có nhãn đọc được.
    expect(screen.getByRole("button", { name: /^Bỏ chọn văn bản/ })).toBeTruthy();
  });

  it("bỏ chọn ⇒ trả về rỗng (không giữ ID cũ ngầm)", async () => {
    const { onChange } = renderPicker();

    fireEvent.change(screen.getByLabelText("Văn bản thay thế"), { target: { value: "quyet dinh" } });
    const option = await screen.findByRole("option", { name: /QĐ-2026-015/ });
    fireEvent.click(option.querySelector("button") as HTMLButtonElement);
    fireEvent.click(screen.getByRole("button", { name: /^Bỏ chọn văn bản/ }));

    expect(onChange).toHaveBeenLastCalledWith("");
  });

  it("không có kết quả ⇒ nói rõ, không để danh sách trống im lặng", async () => {
    vi.mocked(kbApi.listDocuments).mockResolvedValue({
      documents: [], count: 0, total: 0, limit: 20, offset: 0,
    });
    renderPicker();

    fireEvent.change(screen.getByLabelText("Văn bản thay thế"), { target: { value: "khong co" } });

    expect(await screen.findByText("Không có văn bản nào khớp.")).toBeTruthy();
  });
});
