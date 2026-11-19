/**
 * #2300 — 👍 on the turn that just ended must survive that turn becoming its transcript row.
 * Split from `KbChat.test.tsx` (that file is at the 800-line test budget).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import type { SseEvent } from "@/lib/sse";
import type { KbConversationDetail, KbDone, KbMessage } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
  },
}));

const CONVERSATION = "kbc_1";
const QUESTION = "Thử việc có được nghỉ phép năm không?";
const REPLY = "Bạn được 12 ngày phép.";

function message(over: Partial<KbMessage>): KbMessage {
  return {
    id: "kbm_x", role: "assistant", content: "", citations: null, verdict: null, tier: null, intent: null,
    scope_id: null, scope_label: null, standalone_question: null, clarify_options: null,
    feedback: null, feedback_note: null, created_at: null, ...over,
  };
}
function conversation(messages: KbMessage[]): KbConversationDetail {
  return {
    id: CONVERSATION, title: "Hỏi phép", status: "active", scope: null,
    created_at: null, updated_at: null, messages, older_cursor: null, has_older: false,
  };
}
/** The thread after the turn: the question + the answer row carrying `feedback`. */
function answered(feedback: number | null): KbConversationDetail {
  return conversation([
    message({ id: "kbm_user", role: "user", content: QUESTION }),
    message({ id: "kbm_42", content: REPLY, citations: [], verdict: "answered", tier: "T2",
              intent: "policy_question", feedback }),
  ]);
}
const doneFrame: KbDone = {
  reply: REPLY, verdict: "answered", tier: "T2", intent: "policy_question", scope: null,
  scope_options: [], citations: [], contact: "", turn_id: "kbt_1", conversation_id: CONVERSATION,
  message_id: "kbm_42", standalone_question: null, clarify_options: [], cards: [],
};

function renderChat(initial: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}>
        <Routes>
          <Route path="/kb-chat" element={<KbChatPage />} />
          <Route path="/kb-chat/:conversationId" element={<KbChatPage />} />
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
  vi.mocked(kbApi.listConversations).mockResolvedValue({ conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

describe("Hỏi đáp quy định — 👍 không bị mất khi lượt tạm thành dòng transcript (#2300)", () => {
  it("bấm 👍 trên lượt tạm, transcript nạp xong với bản đọc TRƯỚC lúc bấm ⇒ nút vẫn ở trạng thái đã bấm", async () => {
    // 1st read: empty thread; 2nd (after `done`): the row WITHOUT the vote, held until the test
    // releases it; every later read: the row with the vote the server stored.
    let releaseStale: (v: KbConversationDetail) => void = () => undefined;
    let reads = 0;
    vi.mocked(kbApi.getConversation).mockImplementation(() => {
      reads += 1;
      if (reads === 1) return Promise.resolve(conversation([]));
      if (reads === 2) return new Promise<KbConversationDetail>((r) => { releaseStale = r; });
      return Promise.resolve(answered(1));
    });
    let releaseVote: () => void = () => undefined;
    vi.mocked(kbApi.sendFeedback).mockImplementation(() => new Promise((r) => {
      releaseVote = () => r({ ok: true, message_id: "kbm_42", value: 1, reason: null, faq_retracted: false });
    }));
    vi.mocked(kbApi.chat).mockImplementation(async (_body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      onEvent({ event: "done", data: doneFrame });
    });
    renderChat(`/kb-chat/${CONVERSATION}`);
    await waitFor(() => expect(reads).toBe(1));
    ask();

    await screen.findByText(REPLY);
    fireEvent.click(screen.getByRole("button", { name: "Hữu ích" }));           // on the LIVE bubble
    await waitFor(() => expect(reads).toBe(2));
    await act(async () => { releaseStale(answered(null)); });  // live → transcript row read before the vote
    await act(async () => { releaseVote(); });                 // the POST answers

    await waitFor(() => expect(reads).toBeGreaterThanOrEqual(3));   // the vote re-reads the transcript
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Hữu ích" }).getAttribute("aria-pressed")).toBe("true"));
    expect(screen.getAllByText(REPLY)).toHaveLength(1);
  });
});
