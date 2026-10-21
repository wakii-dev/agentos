import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { GateLogTab } from "@/components/kb/GateLogTab";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbGateLogEntry } from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return {
    ...actual,
    kbFaqApi: { ...actual.kbFaqApi, listGateLog: vi.fn(), listConflicts: vi.fn() },
  };
});

function entry(over: Record<string, unknown> = {}): KbGateLogEntry {
  return {
    id: 1, subject_kind: "faq", subject_id: 7, document_id: null, section_path: "",
    decision: "published", reason_code: "ok", detail: "", gate_version: "v3",
    actor: "", created_at: "2026-10-20T08:00:00Z", ...over,
  } as KbGateLogEntry;
}

function renderTab(rows: KbGateLogEntry[]) {
  vi.mocked(kbFaqApi.listGateLog).mockResolvedValue(rows);
  vi.mocked(kbFaqApi.listConflicts).mockResolvedValue([]);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <GateLogTab />
    </QueryClientProvider>,
  );
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.restoreAllMocks());

describe("GateLogTab — nhãn vòng đời văn bản (R-22, bảng tra thay ternary)", () => {
  it("subject_kind='document' hiện 'Văn bản', KHÔNG dán nhãn 'FAQ'", async () => {
    renderTab([
      entry({ id: 1, subject_kind: "document", subject_id: 55, decision: "created", reason_code: "document_created", document_id: 55 }),
    ]);

    const table = await screen.findByRole("table", { name: /Nhật ký cổng/ });
    expect(within(table).getByText(/Văn bản #55/)).toBeTruthy();
    // Không có ternary nhị phân dán "FAQ" cho dòng văn bản.
    expect(within(table).queryByText(/^FAQ/)).toBeNull();
  });

  it("verdict + reason_code vòng đời văn bản dịch sang tiếng Việt", async () => {
    renderTab([
      entry({ id: 1, subject_kind: "document", decision: "created", reason_code: "document_created" }),
      entry({ id: 2, subject_kind: "document", decision: "reingested", reason_code: "document_reingested" }),
      entry({ id: 3, subject_kind: "document", decision: "recategorized", reason_code: "document_recategorized" }),
    ]);

    const table = await screen.findByRole("table", { name: /Nhật ký cổng/ });
    expect(within(table).getByText("Tạo mới")).toBeTruthy();
    expect(within(table).getByText("Nạp lại")).toBeTruthy();
    expect(within(table).getByText("Đổi danh mục")).toBeTruthy();
    expect(within(table).getByText("Văn bản được tạo")).toBeTruthy();
    expect(within(table).getByText("Nạp lại nội dung văn bản")).toBeTruthy();
    expect(within(table).getByText("Đổi danh mục văn bản")).toBeTruthy();
  });

  it("fact và faq vẫn nhãn đúng (không hồi quy)", async () => {
    renderTab([
      entry({ id: 1, subject_kind: "fact", subject_id: 9 }),
      entry({ id: 2, subject_kind: "faq", subject_id: 10 }),
    ]);

    const table = await screen.findByRole("table", { name: /Nhật ký cổng/ });
    expect(within(table).getByText(/Dữ kiện #9/)).toBeTruthy();
    expect(within(table).getByText(/FAQ #10/)).toBeTruthy();
  });
});
