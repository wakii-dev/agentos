import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { IntentCards, confirmIdempotencyKey } from "@/components/kb/IntentCards";
import { kbApi } from "@/lib/kbApi";
import type { KbChatCard, KbConfirmCard } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, confirmPlan: vi.fn() } };
});

const CONFIRM: KbConfirmCard = {
  card: "confirm", turn_id: "turn_a1", plan_hash: "sha256:" + "ab".repeat(32),
  title: "Xác nhận đối soát sao kê", effects: "write", delegation_level: "L2",
  rows: [{ label: "Kỳ", value: "10/2026" }], confirm_label: "Đồng ý", cancel_label: "Thôi",
};

function renderCards(cards: KbChatCard[], onPickIntent = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <IntentCards cards={cards} onPickIntent={onPickIntent} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onPickIntent;
}

describe("Thẻ Cổng ý định trên Tím Portal (R-1)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("Đồng ý gửi đúng turn + plan_hash + khoá chống trùng của thẻ, rồi hiện lượt chạy", async () => {
    vi.mocked(kbApi.confirmPlan).mockResolvedValue({
      cancelled: false, run_id: "run_1", workflow_id: "wf_1", run_path: "/runs/run_1",
      card: {
        card: "run_status", run_id: "run_1", workflow_id: "wf_1", phase: "pending",
        step_index: 0, steps_total: 4, step_id: null,
        status_text: "Đã nhận việc, đang xếp lịch chạy…", degraded_reason: null, artifacts: [],
      },
    });
    renderCards([CONFIRM]);
    expect(screen.getByText("Kỳ")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Đồng ý/ }));
    await waitFor(() => expect(screen.getByText("Đã nhận việc, đang xếp lịch chạy…")).toBeTruthy());
    expect(kbApi.confirmPlan).toHaveBeenCalledWith(
      { turn_id: "turn_a1", plan_hash: CONFIRM.plan_hash, decision: "approve" },
      confirmIdempotencyKey(CONFIRM),
    );
    const link = screen.getByRole("link", { name: /Xem lượt chạy/ });
    expect(link.getAttribute("href")).toBe("/runs/run_1");
  });

  it("việc là công cụ hệ thống: hiện câu trả lời trích kết quả thay câu 'đã gửi việc' (R-7)", async () => {
    vi.mocked(kbApi.confirmPlan).mockResolvedValue({
      cancelled: false, run_id: "run_2", workflow_id: "wf_eph_1", run_path: "/runs/run_2",
      reply: "Dạ, kết quả từ hệ thống (inside.leave_balance):\n• balance_days: 7",
      card: {
        card: "run_status", run_id: "run_2", workflow_id: "wf_eph_1", phase: "succeeded",
        step_index: 1, steps_total: 1, step_id: "tool_read",
        status_text: "Đã xong", degraded_reason: null, artifacts: [],
      },
    });
    renderCards([CONFIRM]);
    fireEvent.click(screen.getByRole("button", { name: /Đồng ý/ }));
    await waitFor(() => expect(screen.getByText(/balance_days: 7/)).toBeTruthy());
    expect(screen.queryByText(/Đã gửi việc/)).toBeNull();
  });

  it("khoá chống trùng cố định theo thẻ — bấm lại cùng thẻ không chạy hai lần", () => {
    expect(confirmIdempotencyKey(CONFIRM)).toBe(confirmIdempotencyKey({ ...CONFIRM }));
    expect(confirmIdempotencyKey(CONFIRM).length).toBeLessThanOrEqual(128);
  });

  it("thẻ Dạy việc là link trong Portal", () => {
    renderCards([{ card: "next_steps", turn_id: null,
      options: [{ id: "/workflows/new/ts_0123456789ab", label: "Mở phiên Dạy việc", kind: "link" }] }]);
    const link = screen.getByRole("link", { name: /Mở phiên Dạy việc/ });
    expect(link.getAttribute("href")).toBe("/workflows/new/ts_0123456789ab");
  });

  it("link không phải đường dẫn Portal thì không vẽ (review pass 1)", () => {
    // RED với `startsWith("/")`: `//evil.example` là link NGOÀI với react-router.
    renderCards([{ card: "next_steps", turn_id: null, options: [
      { id: "//evil.example/x", kind: "link", label: "Ngoài" },
      { id: "/runs?x=1", kind: "link", label: "Có query" },
      { id: "/runs", kind: "link", label: "Danh sách lượt chạy" },
    ] }]);
    expect(screen.queryByText("Ngoài")).toBeNull();
    expect(screen.queryByText("Có query")).toBeNull();
    expect(screen.getByText("Danh sách lượt chạy")).toBeTruthy();
  });

  it("link tới bản quy trình của một đơn vị (`<id>.<tenant>`) được vẽ; `..` thì không (E2E-4)", () => {
    renderCards([{ card: "next_steps", turn_id: null, options: [
      { id: "/workflows/wf_ams_inc_08_1.fptshop", kind: "link", label: "Mở quy trình đơn vị" },
      { id: "/workflows/../admin", kind: "link", label: "Hai chấm" },
      { id: "/workflows/x.", kind: "link", label: "Chấm cuối" },
    ] }]);
    const link = screen.getByRole("link", { name: /Mở quy trình đơn vị/ });
    expect(link.getAttribute("href")).toBe("/workflows/wf_ams_inc_08_1.fptshop");
    expect(screen.queryByText("Hai chấm")).toBeNull();
    expect(screen.queryByText("Chấm cuối")).toBeNull();
  });

  it("thẻ hỏi lại gửi lại NHÃN ý định đã chọn", () => {
    const onPick = renderCards([{ card: "clarify", turn_id: "turn_b", reason: "tier_unavailable",
      question: "Anh chị muốn làm việc nào ạ?", allow_free_text: true,
      options: [{ label: "workflow:wf_1", title: "Đối soát sao kê", p: 0.5 },
        { label: "kb:default", title: "Hỏi đáp quy trình/quy định", p: 0.4 }] }]);
    fireEvent.click(screen.getByRole("button", { name: "Hỏi đáp quy trình/quy định" }));
    expect(onPick).toHaveBeenCalledWith("kb:default");
  });

  it("thẻ lạ bị bỏ qua, không vỡ lượt", () => {
    const { container } = render(
      <MemoryRouter>
        <IntentCards cards={[{ card: "answer_meta" } as unknown as KbChatCard]} />
      </MemoryRouter>,
    );
    expect(container.querySelector("[data-card]")).toBeNull();
  });
});
