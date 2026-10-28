/**
 * Duyệt FAQ qua `FaqRowActions` (spec kb-doc-faq-lifecycle R-3, R-10b, R-17, D-14):
 * 409 STALE_VERSION ⇒ câu "Đã được X xử lý lúc T" + tải lại; 422 GATE_BLOCKED ⇒ hộp
 * thoại cổng, vượt cổng CHỈ khi server trao `override_gate`, lý do bắt buộc.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqRowActions } from "@/components/kb/FaqRowActions";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { ApiError } from "@/lib/http";
import type { KbFaq } from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, approveFaq: vi.fn(), restoreFaq: vi.fn() } };
});

function lifecycleFaq(over: Partial<KbFaq> = {}): KbFaq {
  return {
    id: 31, question: "Phụ cấp lưu trú?", answer: "88.000 đồng/ngày.", answer_spans: [],
    paraphrases: [], section_path: "Điều 2", source_document_id: 12, section_id: 1,
    origin: "generated", status: "candidate", needs_review: false, needs_review_reason: null,
    effective_from: null, effective_to: null, published_by: null, published_at: null,
    reject_reason: null, retract_reason: null, revision: 1, edited_by: null, edited_at: null,
    created_at: "2026-10-01T00:00:00Z", updated_at: "2026-10-01T00:00:00Z", has_embedding: true,
    doc_code: "QĐ-12", document_title: "Quy định", document_status: "ready", scope_ids: null,
    unhelpful_total: 0, approval_stage_id: 1, row_version: 9, source_kind: "TEXT",
    allowed_actions: ["approve", "edit", "cancel"], ...over,
  };
}

const err = (status: number, detail: Record<string, unknown>) =>
  new ApiError(status, "err", JSON.stringify({ detail }));
const GATE = err(422, {
  error: "GATE_BLOCKED", code: "GATE_BLOCKED", reason: "claim_not_in_source",
  mismatch: "88.000", message_vi: "Số không có trong văn bản gốc.",
});

function renderRow(row: KbFaq, state: "open" | "pending" = "open") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FaqRowActions row={{ review_state: state, ...row }} code="VB-2026-00012-F001" onEdit={vi.fn()} />
    </QueryClientProvider>,
  );
}

beforeEach(() => vi.clearAllMocks());

describe("R-3 — nhãn duyệt theo dữ liệu server", () => {
  it("Cấp 1 (không `override_gate`) ⇒ “Duyệt”; Cấp 2 ở Mở ⇒ “Duyệt thẳng”", () => {
    renderRow(lifecycleFaq());
    expect(screen.getByRole("button", { name: "Duyệt FAQ #31" })).toBeTruthy();
  });

  it("có `override_gate` ở Mở ⇒ “Duyệt thẳng”", () => {
    renderRow(lifecycleFaq({ allowed_actions: ["approve", "override_gate", "cancel"] }));
    expect(screen.getByRole("button", { name: "Duyệt thẳng FAQ #31" })).toBeTruthy();
    // override_gate không phải một nút.
    expect(screen.queryByTestId("faq-action-override_gate-31")).toBeNull();
  });
});

describe("R-17 — 409 STALE_VERSION", () => {
  it("không ghi đè: nói ai đã xử lý, lúc nào", async () => {
    vi.mocked(kbFaqApi.approveFaq).mockRejectedValue(err(409, {
      error: "STALE_VERSION", code: "STALE_VERSION", edited_by: "hr.lead",
      updated_at: "2026-10-27T02:00:00Z", current_row_version: 10, message_vi: "x",
    }));
    renderRow(lifecycleFaq());
    fireEvent.click(screen.getByRole("button", { name: "Duyệt FAQ #31" }));

    expect(await screen.findByText(/Đã được hr\.lead xử lý lúc/)).toBeTruthy();
    expect(kbFaqApi.approveFaq).toHaveBeenCalledWith(31, "", 9, {});
  });
});

describe("R-10b / D-14 — cổng bám văn bản khi duyệt", () => {
  it("Cấp 2 (`override_gate`) ⇒ hiện chỗ lệch, bắt lý do, gửi lại kèm vượt cổng + row_version", async () => {
    vi.mocked(kbFaqApi.approveFaq).mockRejectedValueOnce(GATE)
      .mockResolvedValueOnce(lifecycleFaq({ status: "published" }));
    renderRow(lifecycleFaq({ allowed_actions: ["approve", "override_gate", "cancel"] }));
    fireEvent.click(screen.getByRole("button", { name: "Duyệt thẳng FAQ #31" }));

    expect(await screen.findByText("88.000")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Vượt cổng & duyệt" }));
    expect(await screen.findByText("Nhập lý do vượt cổng.")).toBeTruthy();
    expect(kbFaqApi.approveFaq).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByLabelText(/Lý do vượt cổng/), { target: { value: "OCR đọc sai" } });
    fireEvent.click(screen.getByRole("button", { name: "Vượt cổng & duyệt" }));
    await waitFor(() => expect(kbFaqApi.approveFaq).toHaveBeenLastCalledWith(31, "", 9, {
      override_gate: true, override_reason: "OCR đọc sai",
    }));
  });

  it("Cấp 1 KHÔNG bao giờ thấy lối vượt cổng", async () => {
    vi.mocked(kbFaqApi.approveFaq).mockRejectedValue(GATE);
    renderRow(lifecycleFaq());
    fireEvent.click(screen.getByRole("button", { name: "Duyệt FAQ #31" }));

    expect(await screen.findByText(/Chỉ Trưởng bộ phận/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Vượt cổng & duyệt" })).toBeNull();
    expect(screen.queryByLabelText(/Lý do vượt cổng/)).toBeNull();
  });
});
