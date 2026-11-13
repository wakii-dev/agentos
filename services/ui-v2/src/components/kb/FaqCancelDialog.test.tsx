/**
 * Huỷ FAQ (spec kb-doc-faq-lifecycle R-7): mã lý do từ cấu hình, LOI_OCR chỉ với nguồn
 * OCR, KHAC bắt buộc ghi chú, gửi kèm `row_version`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqCancelDialog } from "@/components/kb/FaqCancelDialog";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbCancelReason } from "@/lib/kbLifecycleTypes";
import type { KbFaq } from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, cancelFaq: vi.fn() } };
});
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return { ...actual, kbLifecycleApi: { ...actual.kbLifecycleApi, listCancelReasons: vi.fn() } };
});

const reason = (code: string, over: Partial<KbCancelReason> = {}): KbCancelReason => ({
  id: code.length, shared: true, code, label: code, counts_for_ai: true, ocr_only: false,
  requires_note: false, ord: 1, status: "active", ...over,
});

const ROW = {
  id: 40, question: "Q?", answer: "A.", revision: 2, row_version: 6, source_kind: "TEXT",
  allowed_actions: ["cancel"],
} as unknown as KbFaq;

function renderDialog(row: KbFaq = ROW) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FaqCancelDialog row={row} code="VB-2026-00012-F004" state="open" onClose={vi.fn()} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbLifecycleApi.listCancelReasons).mockResolvedValue({
    reasons: [
      reason("SAI_SO_LIEU"), reason("LOI_OCR", { ocr_only: true }),
      reason("KHAC", { requires_note: true }), reason("CU", { status: "archived" }),
    ],
    total: 4, statuses: ["active", "archived"], seeded_codes: [], always_active: "KHAC",
  });
  vi.mocked(kbFaqApi.cancelFaq).mockResolvedValue({ ...ROW, status: "rejected" });
});

describe("R-7 — Huỷ có mã lý do", () => {
  it("chỉ mã đang dùng; LOI_OCR KHÔNG có khi nguồn là TEXT", async () => {
    renderDialog();
    await screen.findByRole("option", { name: /SAI_SO_LIEU/ });
    expect(screen.queryByRole("option", { name: /LOI_OCR/ })).toBeNull();
    expect(screen.queryByRole("option", { name: /^CU/ })).toBeNull();
  });

  it("nguồn OCR ⇒ có LOI_OCR", async () => {
    renderDialog({ ...ROW, source_kind: "OCR" });
    expect(await screen.findByRole("option", { name: /LOI_OCR/ })).toBeTruthy();
  });

  it("chưa chọn mã ⇒ nút Huỷ khoá; KHAC bắt buộc ghi chú", async () => {
    renderDialog();
    const submit = screen.getByRole("button", { name: "Huỷ FAQ" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);

    await screen.findByRole("option", { name: /KHAC/ });
    fireEvent.change(screen.getByLabelText(/Mã lý do huỷ/), { target: { value: "KHAC" } });
    expect(submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Ghi chú/), { target: { value: "Trùng ý với F002" } });
    expect(submit.disabled).toBe(false);

    fireEvent.click(submit);
    await waitFor(() => expect(kbFaqApi.cancelFaq).toHaveBeenCalledWith(40, {
      reason_code: "KHAC", note: "Trùng ý với F002", row_version: 6,
    }));
  });
});
