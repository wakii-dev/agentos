import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { GateLogTab } from "@/components/kb/GateLogTab";
import { kbFaqApi } from "@/lib/kbFaqApi";
import type { KbGateLogEntry } from "@/lib/kbFaqTypes";
import { gateLogRowLabel } from "@/lib/kbFaqLabels";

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

  it("#1733 — dòng document_expired: nhãn + lý do, không JSON thô; đối tượng không lặp 'Văn bản / văn bản #n'", async () => {
    renderTab([
      entry({
        id: 1, subject_kind: "document", subject_id: null, document_id: 377, decision: "retracted",
        reason_code: "document_expired", actor: "SYSTEM",
        detail: '{"from":"effective","to":"expired","row_version":5,"reason":"job ngày 2026-10-30","faq_removed":12}',
      }),
    ]);

    const table = await screen.findByRole("table", { name: /Nhật ký cổng/ });
    expect(within(table).getByText("Văn bản hết hiệu lực")).toBeTruthy();
    expect(within(table).getByText("job ngày 2026-10-30")).toBeTruthy();
    expect(within(table).getByText("Văn bản #377")).toBeTruthy();
    expect(within(table).queryByText(/văn bản #377/)).toBeNull(); // chỉ MỘT dòng đối tượng
    expect(within(table).queryByText(/document_expired/)).toBeNull();
    // JSON thô chỉ nằm trong "Chi tiết kỹ thuật" (đóng), không phải chữ chính của ô.
    const details = table.querySelector("details")!;
    expect(details.hasAttribute("open")).toBe(false);
    expect(within(table).getByText("Chi tiết kỹ thuật")).toBeTruthy();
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

describe("v2 R-52 — tab con Nhật ký cổng (decision + origin của GET /kb/gate-log)", () => {
  const cases: [string, string | undefined, string | undefined][] = [
    ["Tất cả", undefined, undefined],
    ["Duyệt cấp 1", "stage_approved", undefined],
    ["Duyệt cấp 2", "published", "human"],
    ["Huỷ", "rejected", "human"],
    ["Gỡ", "retracted", undefined],
    ["Cổng chặn", "rejected", "system"],
    ["Vượt cổng", "overridden", undefined],
  ];

  it("đủ 7 tab con theo thứ tự mockup", async () => {
    renderTab([]);
    const tabs = within(screen.getByRole("tablist", { name: "Lọc theo quyết định" })).getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(cases.map(([l]) => l));
  });

  it.each(cases)("tab '%s' ⇒ decision=%s, origin=%s", async (label, decision, origin) => {
    renderTab([]);
    fireEvent.click(screen.getByRole("tab", { name: label }));
    await waitFor(() => expect(kbFaqApi.listGateLog).toHaveBeenLastCalledWith({ decision, origin }));
    expect(screen.getByRole("tab", { name: label }).getAttribute("aria-selected")).toBe("true");
  });

  it("nhãn từng dòng theo tab con chứa nó + cột Phòng ban", async () => {
    renderTab([
      entry({ id: 1, decision: "rejected", origin: "human", department_slug: "human-resources" }),
      entry({ id: 2, decision: "rejected", origin: "system", department_slug: null }),
      entry({ id: 3, decision: "published", origin: "system" }),
    ]);
    const table = await screen.findByRole("table", { name: /Nhật ký cổng/ });
    expect(within(table).getByRole("columnheader", { name: "Phòng ban" })).toBeTruthy();
    expect(within(table).getByText("Huỷ")).toBeTruthy();
    expect(within(table).getByText("Cổng chặn")).toBeTruthy();
    // Cổng tự đăng (danh mục không có chuỗi) KHÔNG gọi là "Duyệt cấp 2".
    expect(within(table).getByText("Xuất bản")).toBeTruthy();
    expect(within(table).getByText("human-resources")).toBeTruthy();
    expect(within(table).getAllByText("Chưa phân loại").length).toBe(2);
  });

  it("gateLogRowLabel: published + human ⇒ Duyệt cấp 2; quyết định lạ ⇒ null", () => {
    expect(gateLogRowLabel("published", "human")).toBe("Duyệt cấp 2");
    expect(gateLogRowLabel("stage_approved", "human")).toBe("Duyệt cấp 1");
    expect(gateLogRowLabel("created", "system")).toBeNull();
  });
});
