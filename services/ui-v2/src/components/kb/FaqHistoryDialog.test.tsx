/**
 * Lịch sử FAQ (spec kb-doc-faq-lifecycle R-18, R-20, R-24): thuộc tính truy vết, các
 * phiên bản, và FAQ Huỷ có so sánh bản gốc ↔ bản bị huỷ.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqHistoryDialog } from "@/components/kb/FaqHistoryDialog";
import { wordDiff } from "@/components/kb/FaqCompareView";
import { kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbFaqDetail, KbFaqRevision } from "@/lib/kbFaqTypes";
import type { KbFaqHistory } from "@/lib/kbLifecycleTypes";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, getFaq: vi.fn() } };
});
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return { ...actual, kbLifecycleApi: { ...actual.kbLifecycleApi, faqHistory: vi.fn() } };
});

const rev = (revision: number, answer: string, edited_by: string): KbFaqRevision => ({
  id: revision, revision, question: "Phụ cấp lưu trú?", answer, origin: "generated",
  status: "candidate", edited_by, note: revision === 1 ? "AI sinh" : "Sửa", created_at: "2026-10-01T00:00:00Z",
});

function detail(over: Partial<KbFaqDetail> = {}): KbFaqDetail {
  return {
    id: 60, question: "Phụ cấp lưu trú?", answer: "250.000 đồng/ngày.", answer_spans: [],
    paraphrases: [], section_path: "", source_document_id: 12, section_id: 1, origin: "manual",
    status: "rejected", needs_review: false, needs_review_reason: null, effective_from: null,
    effective_to: null, published_by: null, published_at: null, reject_reason: null,
    retract_reason: null, revision: 2, edited_by: "nv.hr01", edited_at: "2026-10-02T00:00:00Z",
    created_at: "2026-10-01T00:00:00Z", updated_at: "2026-10-02T00:00:00Z", has_embedding: false,
    doc_code: "QĐ-12", document_title: "Quy định", document_status: "ready", scope_ids: null,
    unhelpful_total: 0, revisions: [rev(1, "200.000 đồng/ngày.", "system"), rev(2, "250.000 đồng/ngày.", "nv.hr01")],
    source_section_path: "", source_section_text: "", unhelpful_in_window: 0,
    retract_threshold: 3, retract_window_days: 30, origin_kind: "AI", ai_model_version: "gemma4",
    prompt_version: "faq-v3", source_kind: "TEXT", cancel_reason_code: "SAI_SO_LIEU",
    cancel_by_level: 2, cancel_stage: 2, cancel_revision: 2, cancel_edited_before: true,
    ...over,
  };
}

function history(over: Partial<KbFaqHistory> = {}): KbFaqHistory {
  return {
    faq_id: 60,
    revisions: [rev(1, "200.000 đồng/ngày.", "system"), rev(2, "250.000 đồng/ngày.", "nv.hr01")],
    journal: [
      { id: 2, decision: "rejected", reason_code: "SAI_SO_LIEU", detail: "Sai mức", actor: "tp.hr",
        actor_role: "kb.lead", approval_stage_id: 5, stage_key: "lead", stage_label: "Trưởng bộ phận",
        document_id: 12, at: "2026-10-03T00:00:00Z" },
      { id: 1, decision: "approved", reason_code: "", detail: "", actor: "nv.hr01",
        actor_role: "kb.author", approval_stage_id: 4, stage_key: "author", stage_label: "Nhân viên soạn",
        document_id: 12, at: "2026-10-02T00:00:00Z" },
    ],
    journal_truncated: false,
    ...over,
  };
}

function renderDialog() {
  vi.mocked(kbLifecycleApi.faqHistory).mockResolvedValue(history());
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FaqHistoryDialog faqId={60} code="VB-2026-00012-F006" onClose={vi.fn()} />
    </QueryClientProvider>,
  );
}

describe("R-18 / R-24 — chi tiết + phiên bản", () => {
  it("hiện nguồn sinh, model/prompt, thông tin huỷ và mọi phiên bản (mới trước)", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue(detail());
    renderDialog();

    expect(await screen.findByText("AI sinh")).toBeTruthy();
    expect(screen.getByText("gemma4 · faq-v3")).toBeTruthy();
    expect(screen.getByText(/Bởi Trưởng bộ phận \(Cấp 2\).*mã SAI_SO_LIEU.*đã sửa trước khi huỷ: Có/)).toBeTruthy();
    const versions = screen.getByRole("region", { name: "Các phiên bản" });
    const items = within(versions).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("Bản 2");
  });
});

describe("R-24 — nhật ký duyệt từ GET /kb/faq/{id}/history", () => {
  it("hiện từng quyết định (ai, vai, bước, lý do) mới nhất trước; phiên bản lấy từ lịch sử", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue(detail({ revisions: [] }));
    renderDialog();
    const journal = await screen.findByRole("region", { name: "Nhật ký duyệt" });
    const lines = within(journal).getAllByRole("listitem");
    expect(lines).toHaveLength(2);
    expect(lines[0].textContent).toContain("tp.hr (kb.lead)");
    expect(lines[0].textContent).toContain("bước Trưởng bộ phận");
    expect(lines[0].textContent).toContain("Sai mức");
    expect(kbLifecycleApi.faqHistory).toHaveBeenCalledWith(60);
    // Detail trả revisions rỗng, nhưng phiên bản đến từ lịch sử ⇒ vẫn đủ 2.
    const versions = screen.getByRole("region", { name: "Các phiên bản" });
    expect(within(versions).getAllByRole("listitem")).toHaveLength(2);
  });
});

describe("R-20 — so sánh bản gốc ↔ bản bị huỷ", () => {
  it("FAQ Huỷ ⇒ hai cột, tô chỗ đổi", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue(detail());
    renderDialog();

    const cmp = await screen.findByRole("region", { name: "So sánh bản gốc và bản bị huỷ" });
    expect(within(cmp).getByText("200.000").tagName).toBe("DEL");
    expect(within(cmp).getByText("250.000").tagName).toBe("INS");
    expect(within(cmp).getByText(/đã được người sửa/)).toBeTruthy();
  });

  it("FAQ không Huỷ ⇒ không có so sánh", async () => {
    vi.mocked(kbFaqApi.getFaq).mockResolvedValue(detail({ status: "published", cancel_reason_code: null }));
    renderDialog();
    await screen.findByRole("region", { name: "Các phiên bản" });
    expect(screen.queryByRole("region", { name: "So sánh bản gốc và bản bị huỷ" })).toBeNull();
  });

  it("wordDiff: phần giống giữ nguyên, phần khác tách bớt / thêm", () => {
    const [l, r] = wordDiff("a b c", "a x c");
    expect(l.filter((p) => p.kind === "del").map((p) => p.text)).toEqual(["b"]);
    expect(r.filter((p) => p.kind === "ins").map((p) => p.text)).toEqual(["x"]);
  });
});
