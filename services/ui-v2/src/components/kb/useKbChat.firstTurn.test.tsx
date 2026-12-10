/**
 * kb-chat-clarify-pick R-4: bấm một nút ngay sau câu trả lời ĐẦU của hội thoại mới (URL chưa
 * kịp đổi, `conversationId` của hook còn undefined) vẫn nằm trong hội thoại của `done` —
 * không mở hội thoại mới và không làm mất câu trả lời vừa có.
 */
import { createElement, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useKbChat } from "@/components/kb/useKbChat";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import type { KbClarifyOption, KbDone } from "@/lib/kbTypes";
import type { SseEvent } from "@/lib/sse";

vi.mock("@/lib/kbApi", () => ({
  kbApi: { chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(), myScopes: vi.fn() },
}));

const OPTION: KbClarifyOption = {
  section_id: 2941, label: "cấp nhân viên", document_title: "Chính sách khám sức khoẻ cấp nhân viên 2026",
};

function done(partial: Partial<KbDone>): KbDone {
  return {
    reply: "", verdict: "answered", tier: "T2", intent: "policy_question",
    scope: null, scope_options: [], citations: [], contact: "", turn_id: "kbt_1",
    conversation_id: "kbc_1", message_id: "kbm_1",
    standalone_question: null, clarify_options: [], cards: [],
    ...partial,
  };
}

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return createElement(QueryClientProvider, { client }, children);
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listConversations).mockResolvedValue({ conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
  vi.mocked(kbApi.chat).mockImplementation(async (body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
    onEvent({
      event: "done",
      data: body.section_id
        ? done({ reply: "Tối đa 700.000 đồng/người.", message_id: "kbm_2" })
        : done({ reply: "Anh chị hỏi trường hợp nào?", verdict: "needs_clarify", tier: "T1_clarify", clarify_options: [OPTION] }),
    });
  });
});

describe("useKbChat — bấm nút ngay sau câu trả lời đầu", () => {
  it("lượt chọn mang conversation_id của done khi URL chưa đổi (không mở hội thoại mới)", async () => {
    const onCreated = vi.fn(); // không đổi URL ⇒ conversationId của hook vẫn undefined
    const { result } = renderHook(() => useKbChat(undefined, onCreated), { wrapper });

    await act(async () => { await result.current.send("chi phí cho từng người"); });
    expect(onCreated).toHaveBeenCalledWith("kbc_1");
    expect(result.current.live?.done?.verdict).toBe("needs_clarify");

    await act(async () => { await result.current.resendWithSection("chi phí cho từng người", OPTION); });

    const [first, second] = vi.mocked(kbApi.chat).mock.calls.map((call) => call[0]);
    expect(first.conversation_id).toBeNull();
    expect(second).toMatchObject({ conversation_id: "kbc_1", section_id: 2941 });
  });

  it("hội thoại mới thật sự (chưa có câu nào) vẫn gửi conversation_id null", async () => {
    const { result } = renderHook(() => useKbChat(undefined, vi.fn()), { wrapper });
    await act(async () => { await result.current.send("Nghỉ phép năm được mấy ngày?"); });
    expect(vi.mocked(kbApi.chat).mock.calls[0][0].conversation_id).toBeNull();
  });
});
