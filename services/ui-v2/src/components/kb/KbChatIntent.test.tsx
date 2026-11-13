/**
 * Trang Tím với lượt do Cổng ý định trả lời (spec tax-reconciliation-onboarding R-1):
 * thẻ ở lại trên màn (lượt không ghi vào transcript KB ⇒ `message_id: null`), và
 * lựa chọn trên thẻ hỏi lại gửi lại ĐÚNG câu hỏi kèm `intent_label`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import type { KbChatCard, KbDone } from "@/lib/kbTypes";
import type { SseEvent } from "@/lib/sse";
import formFixture from "@/lib/__fixtures__/kb-form-card.json";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(), confirmFollow: vi.fn(),
    recheck: vi.fn(),
  },
}));

const QUESTION = "chạy quy trình đối soát sao kê";

function done(partial: Partial<KbDone>): KbDone {
  return {
    reply: "", verdict: "answered", tier: "intent", intent: "workflow:wf_1", scope: null,
    scope_options: [], citations: [], contact: "", turn_id: "kbt_1", conversation_id: null,
    message_id: null, standalone_question: null, clarify_options: [], cards: [], ...partial,
  };
}

function renderChat() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/kb-chat"]}>
        <Routes>
          <Route path="/kb-chat" element={<KbChatPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function ask(text = QUESTION) {
  const box = screen.getByLabelText("Câu hỏi của anh chị");
  fireEvent.change(box, { target: { value: text } });
  fireEvent.keyDown(box, { key: "Enter" });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listConversations).mockResolvedValue(
    { conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

describe("Tím Portal — lượt của Cổng ý định", () => {
  it("thẻ xác nhận chạy hiện dưới câu dẫn và ở lại trên màn", async () => {
    vi.mocked(kbApi.chat).mockImplementation(async (_b: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      onEvent({ event: "done", data: done({
        reply: "Xác nhận đối soát sao kê? Anh chị xem lại rồi bấm Đồng ý để em chạy.",
        cards: [{ card: "confirm", turn_id: "turn_1", plan_hash: "sha256:" + "a".repeat(64),
          title: "Xác nhận đối soát sao kê", effects: "write", delegation_level: "L2",
          rows: [], confirm_label: "Đồng ý", cancel_label: "Thôi" }],
      }) });
    });
    renderChat();
    ask();
    expect(await screen.findByRole("button", { name: /Đồng ý/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Thôi" })).toBeTruthy();
  });

  it("chọn trên thẻ hỏi lại ⇒ hỏi lại đúng câu đó kèm intent_label", async () => {
    vi.mocked(kbApi.chat).mockImplementation(async (body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      if (body.intent_label) {
        onEvent({ event: "done", data: done({ reply: "ok", intent: body.intent_label }) });
        return;
      }
      onEvent({ event: "done", data: done({
        reply: "Anh chị muốn làm việc nào ạ?",
        cards: [{ card: "clarify", turn_id: "turn_2", reason: "tier_unavailable",
          question: "Anh chị muốn làm việc nào ạ?", allow_free_text: true,
          options: [{ label: "workflow:wf_1", title: "Đối soát sao kê", p: 0.6 },
            { label: "kb:default", title: "Hỏi đáp quy trình/quy định", p: 0 }] }],
      }) });
    });
    renderChat();
    ask();
    fireEvent.click(await screen.findByRole("button", { name: "Đối soát sao kê" }));
    await screen.findByText("ok");
    const second = vi.mocked(kbApi.chat).mock.calls[1][0];
    expect(second.message).toBe(QUESTION);
    expect(second.intent_label).toBe("workflow:wf_1");
  });

  it("thẻ form trong chat: gửi ⇒ lượt kế mang `form` + nhãn = tiêu đề thẻ, rồi ra thẻ xác nhận (R-1)", async () => {
    vi.mocked(kbApi.chat).mockImplementation(async (body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      if (body.form) {
        onEvent({ event: "done", data: done({
          reply: "Anh chị xem lại rồi bấm Đồng ý.",
          cards: [{ card: "confirm", turn_id: "kbt_2", plan_hash: "sha256:" + "b".repeat(64),
            title: "Phân quyền Jira/Confluence", effects: "write", delegation_level: "L3",
            rows: [{ label: "Tên đăng nhập", value: "DatNM11" }],
            confirm_label: "Đồng ý", cancel_label: "Thôi" }],
        }) });
        return;
      }
      onEvent({ event: "done", data: done({
        reply: "Anh chị điền Tên đăng nhập rồi bấm «Tiếp tục» giúp em nhé.",
        cards: [formFixture as KbChatCard,
          { card: "next_steps", turn_id: null,
            options: [{ id: "/workflows/wf_ams_sr_10_1", label: "Mở biểu mẫu đầy đủ", kind: "link" }] }],
      }) });
    });
    renderChat();
    ask("em cần quyền xem https://reqs.frt.vn/browse/TADS-65703");
    fireEvent.change(await screen.findByLabelText(/^Tên đăng nhập/), { target: { value: "DatNM11" } });
    fireEvent.click(screen.getByRole("button", { name: /Tiếp tục/ }));
    expect(await screen.findByText("DatNM11")).toBeTruthy();
    const second = vi.mocked(kbApi.chat).mock.calls[1][0];
    expect(second.message).toBe("Phân quyền Jira/Confluence");
    expect(second.form).toEqual({
      of_turn: "kbt_0123456789ab", form_id: "workflow:wf_ams_sr_10_1", values: { username: "DatNM11" },
    });
    expect(screen.getByRole("button", { name: /Đồng ý/ })).toBeTruthy();
  });
});
