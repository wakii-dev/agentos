import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { EmbedKbChatPage } from "@/embed/EmbedKbChatPage";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import type { SseEvent } from "@/lib/sse";
import type { KbConversationDetail, KbConversationPage, KbDone } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
    confirmFollow: vi.fn(), recheck: vi.fn(),
  },
}));
vi.mock("@/lib/kbChatSwitchApi", () => ({
  kbChatSwitchApi: { getNotice: vi.fn(async () => ({ state: "on", message: "", contact: "" })) },
}));

const QUESTION = "Thử việc có được nghỉ phép năm không?";
const CONVERSATION = "kbc_1";

function done(partial: Partial<KbDone>): KbDone {
  return {
    reply: "", verdict: "answered", tier: "T2", intent: "policy_question",
    scope: null, scope_options: [], citations: [], contact: "", turn_id: "kbt_1",
    conversation_id: CONVERSATION, message_id: "kbm_1",
    standalone_question: null, clarify_options: [], cards: [],
    ...partial,
  };
}

function conversation(id: string, contents: string[]): KbConversationDetail {
  return {
    id, title: contents[0] ?? "", status: "active", scope: null,
    created_at: null, updated_at: null,
    messages: contents.map((content, i) => ({
      id: `${id}_m${i}`,
      role: i % 2 === 0 ? ("user" as const) : ("assistant" as const),
      content, citations: null, verdict: null, tier: null, intent: null,
      scope_id: null, scope_label: null, standalone_question: null,
      clarify_options: null, feedback: null, feedback_note: null, created_at: null,
    })),
    older_cursor: null, has_older: false,
  };
}

function conversationPage(titles: string[]): KbConversationPage {
  return {
    conversations: titles.map((title, i) => ({
      id: `kbc_h${i}`, title, scope_id: null, status: "active",
      created_at: null, updated_at: `2026-10-${10 - i}T09:00:00+07:00`,
      scope_label: null, message_count: 2,
    })),
    next_cursor: null,
    has_more: false,
  };
}

function streamFrames(frames: SseEvent[]) {
  return async (_body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
    for (const frame of frames) onEvent(frame);
  };
}

function renderPage(onClose = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <EmbedKbChatPage onClose={onClose} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onClose;
}

function ask(text = QUESTION) {
  const box = screen.getByLabelText("Câu hỏi của anh chị");
  fireEvent.change(box, { target: { value: text } });
  fireEvent.keyDown(box, { key: "Enter" });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listConversations).mockResolvedValue(conversationPage([]));
  vi.mocked(kbApi.getConversation).mockResolvedValue(conversation(CONVERSATION, []));
  vi.mocked(kbApi.myScopes).mockResolvedValue({
    scopes: [{ id: 13, label: "Long Châu · Vaccine", business_unit: "vaccine", is_own: true }],
    departments: [],
    account_scope: null,
  });
});

describe("EmbedKbChatPage", () => {
  it("không có khung portal: có tiêu đề và ba nút điều khiển", () => {
    renderPage();
    expect(screen.getByRole("heading", { name: "Hỏi đáp quy định" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Lịch sử hội thoại" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Câu hỏi mới" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Đóng" })).toBeTruthy();
    // Không phải điều hướng của portal.
    expect(screen.queryByRole("navigation")).toBeNull();
  });

  it("gửi câu hỏi đúng body và hiện câu trả lời đã kiểm định", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames([
      { event: "delta", data: { text: "Theo quy định" } },
      { event: "done", data: done({ reply: "Theo quy định, nhân viên thử việc được nghỉ phép năm." }) },
    ]));
    renderPage();
    ask();

    expect(await screen.findByText("Theo quy định, nhân viên thử việc được nghỉ phép năm.")).toBeTruthy();
    expect(vi.mocked(kbApi.chat).mock.calls[0][0]).toMatchObject({ message: QUESTION, conversation_id: null });
  });

  it("lượt bị từ chối thay chữ đã stream bằng lời từ chối", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames([
      { event: "delta", data: { text: "Được 12 ngày phép." } },
      { event: "done", data: done({ reply: "Mình chưa đủ căn cứ để trả lời.", verdict: "abstained", tier: "T1_gate" }) },
    ]));
    renderPage();
    ask();

    expect(await screen.findByText("Mình chưa đủ căn cứ để trả lời.")).toBeTruthy();
    expect(screen.queryByText(/Được 12 ngày phép/)).toBeNull();
  });

  it("lượt có thẻ xác nhận: hiện thẻ như portal và nút Đồng ý chạy được (không còn dòng 'dùng cổng web')", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames([
      {
        event: "done",
        data: done({
          reply: "Em có thể giúp anh chị tạo đơn nghỉ phép.", tier: "intent",
          cards: [{
            card: "confirm", title: "Tạo đơn nghỉ phép", turn_id: "kbt_1", plan_hash: "sha256:abcdef0123456789abcdef01",
            rows: [{ label: "Số ngày", value: "2" }], confirm_label: "Đồng ý", cancel_label: "Thôi",
          } as never],
        }),
      },
    ]));
    vi.mocked(kbApi.confirmFollow).mockImplementation(async () => undefined);
    renderPage();
    ask("Tạo đơn nghỉ phép");

    const confirm = await screen.findByRole("button", { name: /Đồng ý/ });
    expect(screen.queryByText(/chưa dùng được trên ứng dụng di động/)).toBeNull();
    expect((confirm as HTMLButtonElement).disabled).toBe(false);
    expect(screen.getByText("Số ngày")).toBeTruthy(); // hàng chi tiết của thẻ
    fireEvent.click(confirm);
    await waitFor(() => expect(vi.mocked(kbApi.confirmFollow)).toHaveBeenCalledTimes(1));
  });

  it("thẻ hỏi lại: bấm một lựa chọn hỏi lại đúng câu đó kèm nhãn ý định", async () => {
    vi.mocked(kbApi.chat).mockImplementationOnce(streamFrames([
      {
        event: "done",
        data: done({
          reply: "Anh/chị muốn làm việc nào ạ?", tier: "intent",
          cards: [{
            card: "clarify",
            options: [{ label: "leave.create", title: "Tạo đơn nghỉ phép" }, { label: "leave.status", title: "Xem đơn đã gửi" }],
          } as never],
        }),
      },
    ]));
    vi.mocked(kbApi.chat).mockImplementationOnce(streamFrames([
      { event: "done", data: done({ reply: "Đã chọn." }) },
    ]));
    renderPage();
    ask("Nghỉ phép");

    fireEvent.click(await screen.findByRole("button", { name: "Tạo đơn nghỉ phép" }));
    await waitFor(() => expect(vi.mocked(kbApi.chat)).toHaveBeenCalledTimes(2));
    expect(vi.mocked(kbApi.chat).mock.calls[1][0]).toMatchObject({ message: "Nghỉ phép", intent_label: "leave.create" });
  });

  it("thẻ trạng thái lượt chạy: link 'Mở lượt chạy' là link Portal để app host xử lý", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames([
      {
        event: "done",
        data: done({
          reply: "Đang chạy.", tier: "intent",
          cards: [{
            card: "run_status", run_id: "run_42", phase: "running", status_text: "Đang chạy",
            step_index: 1, steps_total: 3,
          } as never],
        }),
      },
    ]));
    renderPage();
    ask("Chạy");

    await waitFor(() => expect(document.querySelector('a[href="/runs/run_42"]')).not.toBeNull());
  });

  it("nguồn trích dẫn mở được (qua app host): có nút Xem, không còn bị khoá", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames([
      {
        event: "done",
        data: done({
          reply: "Theo quy chế.",
          citations: [{ document_id: 7, title: "Quy chế nghỉ phép", section_path: "Điều 5", snippet: "…" } as never],
        }),
      },
    ]));
    renderPage();
    ask();

    expect(await screen.findByText("Quy chế nghỉ phép")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /Xem|Mở/ }).length).toBeGreaterThan(0);
  });

  it("chọn hội thoại trong lịch sử thì nạp đúng hội thoại và đóng màn lịch sử", async () => {
    vi.mocked(kbApi.listConversations).mockResolvedValue(conversationPage(["Nghỉ phép năm"]));
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation("kbc_h0", ["Nghỉ phép năm", "Được 12 ngày."]));
    renderPage();

    fireEvent.click(screen.getByRole("button", { name: "Lịch sử hội thoại" }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    fireEvent.click(await screen.findByText("Nghỉ phép năm"));

    await waitFor(() => expect(vi.mocked(kbApi.getConversation).mock.calls[0][0]).toBe("kbc_h0"));
    expect(await screen.findByText("Được 12 ngày.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("“Câu hỏi mới” bỏ hội thoại đang mở", async () => {
    vi.mocked(kbApi.listConversations).mockResolvedValue(conversationPage(["Nghỉ phép năm"]));
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation("kbc_h0", ["Nghỉ phép năm", "Được 12 ngày."]));
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: "Lịch sử hội thoại" }));
    fireEvent.click(await screen.findByText("Nghỉ phép năm"));
    expect(await screen.findByText("Được 12 ngày.")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Câu hỏi mới" }));

    await waitFor(() => expect(screen.queryByText("Được 12 ngày.")).toBeNull());
  });

  it("nút Đóng báo cho app host", () => {
    const onClose = renderPage();
    fireEvent.click(screen.getByRole("button", { name: "Đóng" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("bấm mục ở thẻ hỏi lại ⇒ bong bóng hiện nhãn mục, request vẫn là câu gốc + section_id (#2966)", async () => {
    const options = [
      { section_id: 100, label: "cho nhân viên", document_title: "Quy chế nghỉ phép" },
      { section_id: 200, label: "cho cấp quản lý", document_title: "Quy chế nghỉ phép" },
    ];
    vi.mocked(kbApi.chat).mockImplementation(async (body, onEvent) => {
      onEvent({ event: "done", data: body.section_id
        ? done({ reply: "Cấp quản lý được nghỉ phép 14 ngày." })
        : done({ reply: "Anh chị hỏi cho trường hợp nào ạ?", verdict: "needs_clarify",
            tier: "T1_clarify", clarify_options: options, message_id: null }) });
    });
    renderPage();
    ask();
    fireEvent.click(await screen.findByRole("button", { name: /cho cấp quản lý/ }));

    expect(await screen.findByText("Cấp quản lý được nghỉ phép 14 ngày.")).toBeTruthy();
    const bubbles = Array.from(document.querySelectorAll('p[data-i18n="user-content"]'));
    expect(bubbles.map((p) => p.textContent)).toEqual(["cho cấp quản lý"]);
    expect(vi.mocked(kbApi.chat).mock.calls[1][0]).toMatchObject({ message: QUESTION, section_id: 200 });
  });
});
