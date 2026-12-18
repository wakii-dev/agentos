/**
 * #2968 — lượt rẽ sang quy trình/tool: server nay lưu câu người dùng (không có hàng trợ lý
 * cho thẻ chọn việc / form), nên transcript nạp lại có câu đó trong khi lượt tạm vẫn
 * còn trên màn. Câu hỏi phải hiện ĐÚNG MỘT lần.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import type { SseEvent } from "@/lib/sse";
import {
  type KbConfirmCard, type KbConversationDetail, type KbDone, type KbMessage,
} from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
    confirmFollow: vi.fn(), recheck: vi.fn(),
  },
}));

const QUESTION = "chạy quy trình đối soát sao kê ngân hàng";

function done(partial: Partial<KbDone>): KbDone {
  return {
    reply: "", verdict: "answered", tier: "T2", intent: "policy_question",
    scope: null, scope_options: [], citations: [], contact: "", turn_id: "kbt_1",
    conversation_id: "kbc_1", message_id: "kbm_new",
    standalone_question: null, clarify_options: [], cards: [],
    ...partial,
  };
}

function row(id: string, role: KbMessage["role"], content: string, extra: Partial<KbMessage> = {}) {
  return {
    id, role, content, citations: null, verdict: null, tier: null, intent: null,
    scope_id: null, scope_label: null, standalone_question: null, clarify_options: null,
    feedback: null, feedback_note: null, created_at: null, ...extra,
  } satisfies KbMessage;
}

function conversation(messages: KbMessage[]): KbConversationDetail {
  return {
    id: "kbc_1", title: QUESTION, status: "active", scope: null, created_at: null,
    updated_at: null, messages, older_cursor: null, has_older: false,
  };
}

function streamFrames(pick: (body: KbChatRequest) => SseEvent[]) {
  return async (body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
    for (const frame of pick(body)) onEvent(frame);
  };
}

function renderChat(path = "/kb-chat") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/kb-chat" element={<KbChatPage />} />
          <Route path="/kb-chat/:conversationId" element={<KbChatPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const userBubbles = () =>
  Array.from(document.querySelectorAll('p[data-i18n="user-content"]')).map((p) => p.textContent);

/** Bong bóng mang đúng câu hỏi (tiêu đề thẻ cũng là `user-content`, nên đếm theo chữ). */
const questionBubbles = () => userBubbles().filter((text) => text === QUESTION).length;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listConversations).mockResolvedValue({ conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

describe("Hỏi đáp quy định — lượt rẽ sang quy trình (#2968)", () => {
  it("transcript đã có câu người dùng của lượt tạm ⇒ câu hỏi hiện một lần", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([row("kbm_u1", "user", QUESTION)]));
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({
        reply: "Anh chị muốn làm việc nào ạ?", verdict: "answered", tier: "intent",
        message_id: null, cards: [] }) }]));
    renderChat();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: QUESTION } });
    fireEvent.keyDown(box, { key: "Enter" });

    await screen.findByText("Anh chị muốn làm việc nào ạ?");
    await waitFor(() => expect(vi.mocked(kbApi.getConversation)).toHaveBeenCalled());
    await waitFor(() => expect(userBubbles()).toEqual([QUESTION]));
  });

  it("bấm Đồng ý trên thẻ xác nhận ⇒ câu hỏi vẫn hiện một lần khi đang theo dõi lượt chạy", async () => {
    // #2982 (review #2968, F1): `follow` lấy id câu người dùng vừa lưu làm `sentAfter`,
    // nên câu đó thôi bị ẩn và lượt tạm vẽ lại nó ⇒ hai bong bóng.
    const confirm: KbConfirmCard = {
      card: "confirm", turn_id: "kbt_c1", plan_hash: "sha256:" + "c".repeat(64),
      title: "Đối soát sao kê", effects: "write", delegation_level: "L3",
      rows: [], confirm_label: "Đồng ý", cancel_label: "Thôi",
    };
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([row("kbm_u1", "user", QUESTION)]));
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({
        reply: "Anh chị xem lại rồi bấm Đồng ý.", tier: "intent", message_id: null,
        cards: [confirm] }) }]));
    vi.mocked(kbApi.confirmFollow).mockImplementation(() => new Promise(() => undefined));
    renderChat();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: QUESTION } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(vi.mocked(kbApi.getConversation)).toHaveBeenCalled());
    await waitFor(() => expect(questionBubbles()).toBe(1));

    fireEvent.click(await screen.findByRole("button", { name: /Đồng ý/ }));
    await screen.findByText(/Đang theo dõi lượt chạy/);
    expect(questionBubbles()).toBe(1);
  });
});
