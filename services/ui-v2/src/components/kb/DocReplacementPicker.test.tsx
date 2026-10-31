import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocReplacementPicker } from "@/components/kb/DocReplacementPicker";
import { kbApi } from "@/lib/kbApi";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";

vi.mock("@/lib/kbApi", () => ({ kbApi: { listDocuments: vi.fn() } }));

function doc(id: number, lifecycle_status: KbLifecycleDocument["lifecycle_status"]): KbLifecycleDocument {
  return {
    id, doc_code: `QĐ-${id}`, title: `Văn bản ${id}`, status: "ready", effective_from: null,
    effective_to: null, object_key: null, mime_type: null, error_code: null, owner_contact: null,
    supersedes_id: null, version: 1, created_at: null, updated_at: null, collection_name: "policy",
    audience: [], scopes: [], chunk_count: 1, lifecycle_status,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listDocuments).mockResolvedValue({
    documents: [doc(1, "effective"), doc(2, "superseded")], count: 2, total: 2, limit: 20, offset: 0,
  });
});

describe("UC8 — chọn văn bản cũ khi tải lên", () => {
  it("chỉ Chờ hiệu lực / Hiệu lực chọn được; văn bản đã kết thúc bị khoá kèm trạng thái", async () => {
    const onChange = vi.fn();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <DocReplacementPicker value="" onChange={onChange} />
      </QueryClientProvider>,
    );
    fireEvent.change(screen.getByLabelText("Thay cho văn bản"), { target: { value: "quy dinh" } });

    const blocked = await screen.findByText(/Bị thay thế — không chọn được/, {}, { timeout: 2000 });
    expect((blocked.closest("button") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByText("QĐ-1 · Văn bản 1"));
    expect(onChange).toHaveBeenCalledWith("1", "QĐ-1 · Văn bản 1");
  });

  it("giá trị đặt từ ngoài (cảnh báo trùng) hiện nhãn đi kèm, bỏ chọn được", () => {
    const onChange = vi.fn();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <DocReplacementPicker value="7" label="VB-2026-00007 · Quy định cũ" onChange={onChange} />
      </QueryClientProvider>,
    );
    expect(screen.getByText("VB-2026-00007 · Quy định cũ")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Bỏ chọn văn bản/ }));
    expect(onChange).toHaveBeenCalledWith("");
  });
});
