/**
 * Thêm lẻ FAQ (spec kb-doc-faq-lifecycle R-9, R-10b): cổng bám văn bản chặn ⇒ người giữ
 * bước cuối của chuỗi (dữ liệu `/kb/approval/chain`) vượt cổng kèm lý do; người khác thì không.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqAddDialog } from "@/components/kb/FaqAddDialog";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import type { KbApprovalStage } from "@/lib/kbFaqTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, createFaq: vi.fn(), approvalChain: vi.fn() } };
});
vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, listDocuments: vi.fn() } };
});

const GATE = new ApiError(422, "x", JSON.stringify({ detail: {
  error: "GATE_BLOCKED", code: "GATE_BLOCKED", reason: "claim_not_in_source", mismatch: "99",
  message_vi: "Số 99 không có trong văn bản gốc.",
} }));
const finalStage = (canAct: boolean) => ({
  id: 2, stage_key: "lvl2", label: "Cấp 2", role: "kb.lead", granularity: "per_question", ord: 2,
  can_edit: true, shared: true, can_act: canAct, can_edit_here: canAct, is_final: true,
}) as KbApprovalStage;

async function fillAndSave() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><FaqAddDialog defaultDocumentId={12} onClose={vi.fn()} /></QueryClientProvider>);
  await screen.findByRole("option", { name: /VB-2026-00012/ });
  fireEvent.change(screen.getByLabelText("Câu hỏi"), { target: { value: "Phép?" } });
  fireEvent.change(screen.getByLabelText("Câu trả lời"), { target: { value: "99 ngày." } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listDocuments).mockResolvedValue({
    documents: [{ id: 12, title: "Quy định", status: "ready", lifecycle_status: "pending_effective",
      display_code: "VB-2026-00012", category_slug: "human-resources", allowed_actions: ["add_faq"] },
    { id: 13, title: "Không được thêm", status: "ready", lifecycle_status: "effective",
      display_code: "VB-2026-00013", allowed_actions: ["dates"] }] as never,
    count: 2, total: 2, limit: 50, offset: 0,
  });
});

describe("R-10b — thêm lẻ bị cổng chặn", () => {
  it("giữ bước cuối ⇒ vượt cổng kèm lý do", async () => {
    vi.mocked(kbFaqApi.approvalChain).mockResolvedValue({
      stages: [finalStage(true)], final_stage_key: "lvl2", granularities: ["per_question"],
    });
    vi.mocked(kbFaqApi.createFaq).mockRejectedValueOnce(GATE)
      .mockResolvedValueOnce({ id: 5, status: "published", warnings: [] } as never);
    await fillAndSave();

    fireEvent.change(await screen.findByLabelText(/Lý do vượt cổng/), { target: { value: "Bản giấy ghi 99" } });
    fireEvent.click(screen.getByRole("button", { name: "Vượt cổng & lưu" }));
    await waitFor(() => expect(kbFaqApi.createFaq).toHaveBeenLastCalledWith(expect.objectContaining({
      source_document_id: 12, override_gate: true, override_reason: "Bản giấy ghi 99",
    })));
  });

  it("#2749 — vượt cổng mà server vẫn chặn ⇒ có câu lỗi", async () => {
    vi.mocked(kbFaqApi.approvalChain).mockResolvedValue({
      stages: [finalStage(true)], final_stage_key: "lvl2", granularities: ["per_question"],
    });
    vi.mocked(kbFaqApi.createFaq).mockRejectedValue(GATE);
    await fillAndSave();

    fireEvent.change(await screen.findByLabelText(/Lý do vượt cổng/), { target: { value: "Bản giấy ghi 99" } });
    expect(screen.queryByText(/vẫn chặn sau khi vượt cổng/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Vượt cổng & lưu" }));
    expect(await screen.findByText(/vẫn chặn sau khi vượt cổng/)).toBeTruthy();
  });

  it("không giữ bước cuối ⇒ chỉ thấy chỗ lệch, không vượt cổng", async () => {
    vi.mocked(kbFaqApi.approvalChain).mockResolvedValue({
      stages: [finalStage(false)], final_stage_key: "lvl2", granularities: ["per_question"],
    });
    vi.mocked(kbFaqApi.createFaq).mockRejectedValue(GATE);
    await fillAndSave();

    expect(await screen.findByText(/Chỉ Trưởng bộ phận/)).toBeTruthy();
    expect(screen.queryByLabelText(/Lý do vượt cổng/)).toBeNull();
  });
});
