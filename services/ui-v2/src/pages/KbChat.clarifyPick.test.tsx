/**
 * #2966 B02 — sau khi bấm một mục ở thẻ hỏi lại, bong bóng người dùng hiện ĐÚNG mục vừa
 * chọn (trước đây hiện lại câu hỏi trước). Request vẫn gửi câu hỏi gốc + `section_id`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import type { SseEvent } from "@/lib/sse";
import { messageText, type KbConversationDetail, type KbDone, type KbMessage } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
  },
}));

const QUESTION = "chính sách nghỉ phép cho cán bộ quản lí";
const OPTIONS = [
  { section_id: 100, label: "cho nhân viên", document_title: "Quy chế nghỉ phép" },
  { section_id: 200, label: "cho cấp quản lý", document_title: "Quy chế nghỉ phép" },
];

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

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listConversations).mockResolvedValue({ conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([]));
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

describe("Hỏi đáp quy định — bấm mục ở thẻ hỏi lại (#2966 B02)", () => {
  it("bong bóng hiện nhãn mục vừa chọn; request vẫn là câu hỏi gốc + section_id", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames((body) => body.section_id
      ? [{ event: "done", data: done({ reply: "Cấp quản lý được nghỉ phép 14 ngày." }) }]
      : [{ event: "done", data: done({
          reply: "Anh chị hỏi cho trường hợp nào ạ?", verdict: "needs_clarify",
          tier: "T1_clarify", clarify_options: OPTIONS, message_id: null,
        }) }]));
    renderChat();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: QUESTION } });
    fireEvent.keyDown(box, { key: "Enter" });

    fireEvent.click(await screen.findByRole("button", { name: /cho cấp quản lý/ }));

    expect(await screen.findByText("Cấp quản lý được nghỉ phép 14 ngày.")).toBeTruthy();
    expect(userBubbles()).toEqual(["cho cấp quản lý"]);
    expect(vi.mocked(kbApi.chat).mock.calls[1][0]).toMatchObject(
      { message: QUESTION, section_id: 200 });
  });

  it("mở lại hội thoại: tin người dùng mang mục đã chọn ⇒ hiện nhãn, thẻ cũ vẫn hỏi lại câu gốc", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([
      row("kbm_1", "user", QUESTION),
      row("kbm_2", "assistant", "Anh chị hỏi cho trường hợp nào ạ?",
          { verdict: "needs_clarify", tier: "T1_clarify", clarify_options: OPTIONS }),
      row("kbm_3", "user", QUESTION, { clarify_options: [OPTIONS[1]] }),
      row("kbm_4", "assistant", "Cấp quản lý được nghỉ phép 14 ngày.", { verdict: "answered" }),
    ]));
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "Nhân viên được nghỉ phép 12 ngày." }) }]));
    renderChat("/kb-chat/kbc_1");

    await screen.findByText("Cấp quản lý được nghỉ phép 14 ngày.");
    expect(userBubbles()).toEqual([QUESTION, "cho cấp quản lý"]);

    fireEvent.click(screen.getByRole("button", { name: /cho nhân viên/ }));
    await waitFor(() => expect(vi.mocked(kbApi.chat)).toHaveBeenCalled());
    expect(vi.mocked(kbApi.chat).mock.calls[0][0]).toMatchObject(
      { message: QUESTION, section_id: 100 });
  });

  it("messageText: chỉ tin người dùng mang mục mới đổi chữ", () => {
    expect(messageText(row("a", "user", QUESTION))).toBe(QUESTION);
    expect(messageText(row("b", "user", QUESTION, { clarify_options: [OPTIONS[0]] }))).toBe("cho nhân viên");
    expect(messageText(row("c", "assistant", "trả lời", { clarify_options: OPTIONS }))).toBe("trả lời");
  });
});
