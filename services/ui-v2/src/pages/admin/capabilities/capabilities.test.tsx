/**
 * Màn "Năng lực & thẻ mô tả" (capability-registry T-4b, T-19b, R-3).
 *
 * Khoá: thẻ hiện vi / en cạnh nhau kèm phiên bản + mã băm + trạng thái bản EN; lọc trạng thái
 * gửi `?status=` lên server, lọc loại trên trang đã tải; duyệt gọi đúng thẻ, 409 (phiên bản đã
 * đổi) ⇒ "Sinh lại thẻ" cho đúng quy trình; từ chối cần lý do; sửa gửi bản vi + en (EN chỉ khi
 * có tên), tên vi trống thì không lưu được; hàng chờ câu ví dụ thêm / từ chối đúng lượt; danh
 * mục lọc theo loại; màn nằm trong khu Quản trị hệ thống với quyền `capabilities.admin`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { ApiError } from "@/lib/http";
import { ADMIN_SECTIONS } from "@/components/admin/AdminPage";
import { capabilitiesApi, type CapabilityCard, type Suggestion } from "@/lib/capabilitiesApi";
import { CardReviewPanel } from "./CardReviewPanel";
import { CurationQueuePanel } from "./CurationQueuePanel";
import { RegistryPanel } from "./RegistryPanel";

vi.mock("@/lib/capabilitiesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/capabilitiesApi")>();
  return {
    ...actual,
    capabilitiesApi: {
      listCards: vi.fn(), generate: vi.fn(), approve: vi.fn(), retire: vi.fn(), revise: vi.fn(),
      coverage: vi.fn(), curation: vi.fn(), approveSuggestion: vi.fn(), rejectSuggestion: vi.fn(),
      registry: vi.fn(),
    },
  };
});

const api = vi.mocked(capabilitiesApi);
const empty = { keys: [], examples: [], not_this: [] };

const CARD: CapabilityCard = {
  id: "cc_abc_v1", tenant_id: "fptshop", label: "workflow:wf_bal", kind: "workflow", card_version: 1,
  card_hash: "sha256:0123456789abcdef", version_ref: "wf_bal@v2", version_hash: "sha256:fedcba9876543210",
  status: "draft", generated_by: "publish", approved_by: null, approved_at: null, retired_reason: null,
  created_at: "2026-10-24T00:00:00+00:00", updated_at: "2026-10-24T00:00:00+00:00",
  body: {
    kind: "workflow", family: "task", label: "workflow:wf_bal",
    vi: { name: "Báo cáo số dư", purpose: "Tổng hợp số dư cuối kỳ.", keys: ["finance"],
          examples: ["làm báo cáo số dư"], not_this: [{ hint: "hỏi quy định", see: "kb:default" }] },
    en: { name: "", purpose: "", ...empty, translated_by: null, reviewed_by: null },
    slots: [{ name: "period", type: "date", required: true }],
    source: { ref: "wf_bal@v2", version_hash: "sha256:fedcba9876543210" },
  },
};
const SYSTEM_CARD: CapabilityCard = {
  ...CARD, id: "cc_kb_v1", label: "kb:default", kind: "kb",
  body: { ...CARD.body, kind: "kb", label: "kb:default", vi: { ...CARD.body.vi, name: "Hỏi đáp quy định" } },
};
const SUGGESTION: Suggestion = {
  event_id: 41, turn_id: "t1", text: "hỏi quy định nghỉ phép", label: "kb:default",
  routed_target: "workflow:wf_bal", verdict: "corrected", created_at: "2026-10-24T00:00:00+00:00",
};

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  api.listCards.mockResolvedValue({ items: [CARD, SYSTEM_CARD], has_more: false, next_cursor: null });
  api.coverage.mockResolvedValue({ tenant_id: "fptshop", missing_examples: [], uncovered_cards: ["wf_bal"] });
});

function cardOf(name: string): HTMLElement {
  return screen.getByRole("heading", { name }).closest("article") as HTMLElement;
}

describe("Thẻ năng lực", () => {
  it("hiện vi / en cạnh nhau, phiên bản, mã băm, trạng thái bản EN và độ phủ", async () => {
    wrap(<CardReviewPanel />);
    await screen.findByRole("heading", { name: "Báo cáo số dư" });
    const card = cardOf("Báo cáo số dư");
    expect(within(card).getByRole("region", { name: "Tiếng Việt" }).textContent).toContain("Tổng hợp số dư cuối kỳ.");
    expect(within(card).getByRole("region", { name: "English" }).textContent).toContain("chưa có");
    expect(within(card).getByText("Bản EN chưa duyệt")).toBeTruthy();
    expect(card.textContent).toContain("v1 · 0123456789ab");
    expect(card.textContent).toContain("wf_bal@v2 · fedcba987654");
    expect(card.textContent).toContain("period (date, bắt buộc)");
    expect(card.textContent).toContain("hỏi quy định → kb:default");
    const banner = (await screen.findByText(/chưa có thẻ đã duyệt/)).closest("[role=status]")!;
    expect(banner.textContent).toContain("wf_bal");
    expect(api.listCards).toHaveBeenCalledWith({ status: "draft", cursor: null });
  });

  it("57 quy trình thiếu thẻ: câu chỉ nêu số, hiện 3 mã đầu, 'Xem thêm' mở cả danh sách trong vùng cuộn (#1691)", async () => {
    const ids = Array.from({ length: 57 }, (_, i) => `wf_${String(i).padStart(2, "0")}.long_chau`);
    api.coverage.mockResolvedValue({ tenant_id: "fptshop", missing_examples: ids.slice(0, 8), uncovered_cards: ids });
    wrap(<CardReviewPanel />);
    const sentence = await screen.findByText(/57 quy trình chưa có thẻ đã duyệt/);
    // Câu không dán id vào.
    expect(sentence.textContent).not.toMatch(/wf_|long_chau/);
    expect(sentence.textContent!.length).toBeLessThan(90);
    const section = sentence.closest("section")!;
    // Thu gọn: đúng 3 mã đầu, nút nêu số còn lại.
    expect(within(section).getAllByRole("listitem").map((li) => li.textContent)).toEqual(ids.slice(0, 3));
    const more = within(section).getByRole("button", { name: "Xem thêm 54 mã" });
    expect(more.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(more);
    expect(within(section).getAllByRole("listitem")).toHaveLength(57);
    const collapse = within(section).getByRole("button", { name: "Thu gọn" });
    expect(collapse.getAttribute("aria-expanded")).toBe("true");
    expect(within(section).getByRole("list", { name: "Mã các quy trình" }).className).toContain("overflow-y-auto");
    fireEvent.click(collapse);
    expect(within(section).getAllByRole("listitem")).toHaveLength(3);
    // Đoạn thứ hai (8 quy trình) có đúng danh sách của nó, không nút "Xem thêm" nhầm sang đoạn 1.
    const second = screen.getByText(/8 quy trình chưa có câu ví dụ/).closest("section")!;
    expect(within(second).getAllByRole("listitem")).toHaveLength(3);
    expect(within(second).getByRole("button", { name: "Xem thêm 5 mã" })).toBeTruthy();
  });

  it("ít mã (≤3): hiện đủ, không có nút Xem thêm; không mã nào ⇒ chỉ báo đủ phủ", async () => {
    api.coverage.mockResolvedValue({ tenant_id: "fptshop", missing_examples: [], uncovered_cards: ["wf_a", "wf_b"] });
    const { unmount } = wrap(<CardReviewPanel />);
    const s = (await screen.findByText(/2 quy trình chưa có thẻ đã duyệt/)).closest("section")!;
    expect(within(s).getAllByRole("listitem")).toHaveLength(2);
    expect(within(s).queryByRole("button")).toBeNull();
    unmount();
    api.coverage.mockResolvedValue({ tenant_id: "fptshop", missing_examples: [], uncovered_cards: [] });
    wrap(<CardReviewPanel />);
    expect(await screen.findByText(/Mọi quy trình đã phát hành đều có câu ví dụ/)).toBeTruthy();
  });

  it("lọc trạng thái gửi lên server, lọc loại ẩn thẻ khác loại", async () => {
    wrap(<CardReviewPanel />);
    await screen.findByRole("heading", { name: "Hỏi đáp quy định" });
    fireEvent.change(screen.getByLabelText("Loại"), { target: { value: "kb" } });
    expect(screen.queryByRole("heading", { name: "Báo cáo số dư" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Hỏi đáp quy định" })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Đã duyệt" }));
    await waitFor(() => expect(api.listCards).toHaveBeenCalledWith({ status: "approved", cursor: null }));
  });

  it("duyệt đúng thẻ; 409 ⇒ sinh lại thẻ cho đúng quy trình", async () => {
    api.approve.mockRejectedValueOnce(new ApiError(409, "Conflict", JSON.stringify({ detail: "running version changed" })));
    api.generate.mockResolvedValue({});
    wrap(<CardReviewPanel />);
    await screen.findByRole("heading", { name: "Báo cáo số dư" });
    fireEvent.click(screen.getByRole("button", { name: "Duyệt thẻ Báo cáo số dư" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("cc_abc_v1"));
    fireEvent.click(await screen.findByRole("button", { name: "Sinh lại thẻ theo phiên bản đang chạy" }));
    await waitFor(() => expect(api.generate).toHaveBeenCalledWith({ workflow_ids: ["wf_bal"] }));
  });

  it("từ chối cần lý do và gửi đúng lý do", async () => {
    api.retire.mockResolvedValue({ card_id: "cc_abc_v1", status: "retired" });
    wrap(<CardReviewPanel />);
    await screen.findByRole("heading", { name: "Báo cáo số dư" });
    fireEvent.click(screen.getByRole("button", { name: "Từ chối thẻ Báo cáo số dư" }));
    const confirm = screen.getByRole("button", { name: "Xác nhận từ chối" }) as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText(/Lý do từ chối/), { target: { value: "x" } });
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Lý do từ chối/), { target: { value: "mô tả sai" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(api.retire).toHaveBeenCalledWith("cc_abc_v1", "mô tả sai"));
  });

  it("sửa gửi bản vi + en thành bản nháp mới; tên vi trống thì không lưu", async () => {
    api.revise.mockResolvedValue({ card_id: "cc_abc_v2", created: true, status: "draft", from_card: "cc_abc_v1" });
    wrap(<CardReviewPanel />);
    await screen.findByRole("heading", { name: "Báo cáo số dư" });
    fireEvent.click(screen.getByRole("button", { name: "Sửa thẻ Báo cáo số dư" }));
    const save = screen.getByRole("button", { name: "Lưu thành bản nháp" }) as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText("Tên", { selector: "#edit-cc_abc_v1-vi-name" }), { target: { value: " " } });
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Tên", { selector: "#edit-cc_abc_v1-vi-name" }), { target: { value: "Báo cáo số dư" } });
    fireEvent.change(screen.getByLabelText("Tên", { selector: "#edit-cc_abc_v1-en-name" }), { target: { value: "Balance report" } });
    fireEvent.change(screen.getByLabelText(/Câu ví dụ/, { selector: "#edit-cc_abc_v1-en-examples" }),
      { target: { value: "run the balance report\n\n" } });
    fireEvent.click(save);
    await waitFor(() => expect(api.revise).toHaveBeenCalledTimes(1));
    const [id, body] = api.revise.mock.calls[0];
    expect(id).toBe("cc_abc_v1");
    expect(body.vi).toEqual({ name: "Báo cáo số dư", purpose: "Tổng hợp số dư cuối kỳ.", keys: ["finance"],
      examples: ["làm báo cáo số dư"], not_this: [{ hint: "hỏi quy định", see: "kb:default" }] });
    expect(body.en).toEqual({ name: "Balance report", purpose: "", keys: [], examples: ["run the balance report"], not_this: [] });
    expect(await screen.findByText(/bản nháp mới/)).toBeTruthy();
  });
});

describe("Câu ví dụ đề xuất", () => {
  beforeEach(() => {
    api.curation.mockResolvedValue({ items: [SUGGESTION], has_more: false, next_cursor: null });
  });

  it("thêm làm ví dụ chung đúng lượt và hiện tín hiệu chọn lại", async () => {
    api.approveSuggestion.mockResolvedValue({ event_id: 41, status: "curated", example_id: 7, label: "kb:default" });
    wrap(<CurationQueuePanel />);
    await screen.findByText("hỏi quy định nghỉ phép");
    expect(screen.getByText(/router đoán workflow:wf_bal/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Thêm làm ví dụ chung: hỏi quy định nghỉ phép" }));
    await waitFor(() => expect(api.approveSuggestion).toHaveBeenCalledWith(41));
    expect(await screen.findByText(/ví dụ chung của kb:default/)).toBeTruthy();
  });

  it("từ chối gửi lý do", async () => {
    api.rejectSuggestion.mockResolvedValue({ event_id: 41, status: "rejected" });
    wrap(<CurationQueuePanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Từ chối đề xuất hỏi quy định nghỉ phép" }));
    fireEvent.change(screen.getByLabelText(/Lý do từ chối/), { target: { value: "không phải câu chung" } });
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
    await waitFor(() => expect(api.rejectSuggestion).toHaveBeenCalledWith(41, "không phải câu chung"));
  });
});

describe("Danh mục năng lực + vị trí IA", () => {
  it("lọc theo loại là tham số server", async () => {
    api.registry.mockResolvedValue({ items: [], has_more: false, next_cursor: null });
    wrap(<RegistryPanel />);
    await waitFor(() => expect(api.registry).toHaveBeenCalledWith({ kind: undefined, cursor: null }));
    fireEvent.click(screen.getByRole("tab", { name: "Kỹ năng" }));
    await waitFor(() => expect(api.registry).toHaveBeenCalledWith({ kind: "skill", cursor: null }));
  });

  it("màn nằm trong khu Quản trị hệ thống với quyền capabilities.admin", () => {
    expect(ADMIN_SECTIONS).toContainEqual(
      // AdminSection có thêm `message` (descriptor i18n) — so các field cũ, `label` vẫn là chuỗi đã dịch.
      expect.objectContaining({ to: "/admin/capabilities", label: "Năng lực & thẻ mô tả", capability: "capabilities.admin" }));
  });
});
