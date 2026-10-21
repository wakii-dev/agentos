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
import type { KbDone } from "@/lib/kbTypes";
import type { SseEvent } from "@/lib/sse";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(), confirmPlan: vi.fn(),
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
});
