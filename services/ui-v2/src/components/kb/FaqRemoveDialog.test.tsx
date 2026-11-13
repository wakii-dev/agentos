/** Gỡ FAQ Đã duyệt (spec kb-doc-faq-lifecycle R-8): lý do bắt buộc, gửi `row_version`. */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqRemoveDialog } from "@/components/kb/FaqRemoveDialog";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { ApiError } from "@/lib/http";
import type { KbFaq } from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, removeFaq: vi.fn() } };
});

const ROW = { id: 50, question: "Q?", row_version: 3 } as unknown as KbFaq;

function renderDialog() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FaqRemoveDialog row={ROW} code="VB-2026-00012-F005" onClose={vi.fn()} />
    </QueryClientProvider>,
  );
}

describe("R-8 — Gỡ có lý do", () => {
  it("không có lý do ⇒ nút khoá; có ⇒ gửi reason + row_version", async () => {
    vi.mocked(kbFaqApi.removeFaq).mockResolvedValue({ ...ROW, status: "retracted" });
    renderDialog();
    const submit = screen.getByRole("button", { name: "Gỡ FAQ" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText(/Lý do gỡ/), { target: { value: "Thông báo mới" } });
    fireEvent.click(submit);
    await waitFor(() => expect(kbFaqApi.removeFaq).toHaveBeenCalledWith(50, {
      reason: "Thông báo mới", row_version: 3,
    }));
  });

  it("409 STALE_VERSION ⇒ báo ai đã xử lý, hộp thoại còn mở", async () => {
    vi.mocked(kbFaqApi.removeFaq).mockRejectedValue(new ApiError(409, "x", JSON.stringify({
      detail: { error: "STALE_VERSION", code: "STALE_VERSION", edited_by: "hr.lead2",
        updated_at: "2026-10-27T02:00:00Z", current_row_version: 4, message_vi: "x" },
    })));
    renderDialog();
    fireEvent.change(screen.getByLabelText(/Lý do gỡ/), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Gỡ FAQ" }));

    expect(await screen.findByText(/Đã được hr\.lead2 xử lý lúc/)).toBeTruthy();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });
});
