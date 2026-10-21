import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { KbChatPage } from "@/pages/KbChat";
import { ApiError } from "@/lib/http";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import type { SseEvent } from "@/lib/sse";
import type { KbConversationDetail, KbConversationPage, KbDone } from "@/lib/kbTypes";
import { SCOPE_BANNER, TIM } from "@/lib/kbLabels";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
  },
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

/** Transcript rỗng — lượt vừa xong vẫn hiện (hook chỉ dọn khi thấy message_id). */
function emptyConversation(scope: KbDone["scope"] = null): KbConversationDetail {
  return {
    id: CONVERSATION, title: QUESTION, status: "active", scope,
    created_at: null, updated_at: null, messages: [],
    // Một trang, không còn tin cũ hơn ⇒ không có nút "Xem tin cũ hơn".
    older_cursor: null, has_older: false,
  };
}

/**
 * MỘT TRANG transcript. `olderCursor != null` ⇔ còn tin cũ hơn, nên nút "Xem tin
 * cũ hơn" hiện ra và trang sau được xin bằng đúng con trỏ đó (api-contract §3).
 */
function transcriptPage(
  contents: string[], olderCursor: string | null = null,
): KbConversationDetail {
  return {
    ...emptyConversation(),
    messages: contents.map((content, i) => ({
      id: `kbm_${content}`,
      role: i % 2 === 0 ? ("user" as const) : ("assistant" as const),
      content, citations: null, verdict: null, tier: null, intent: null,
      scope_id: null, scope_label: null, standalone_question: null,
      clarify_options: null, feedback: null, feedback_note: null, created_at: null,
    })),
    older_cursor: olderCursor,
    has_older: olderCursor !== null,
  };
}

/**
 * jsdom không có layout: `scrollHeight` luôn 0 và `scrollTop` không giữ giá trị,
 * nên phép tính "giữ khoảng cách tới đáy" không thể quan sát được. Stub hai thuộc
 * tính này để kiểm ĐÚNG phép tính đó (chiều cao do test điều khiển), rồi hoàn
 * nguyên ở `afterEach`.
 */
function installScrollStub(initialHeight: number) {
  const proto = HTMLElement.prototype as unknown as Record<string, unknown>;
  const original = {
    scrollHeight: Object.getOwnPropertyDescriptor(proto, "scrollHeight"),
    scrollTop: Object.getOwnPropertyDescriptor(proto, "scrollTop"),
  };
  const state = { height: initialHeight, top: 0 };
  Object.defineProperty(proto, "scrollHeight", {
    configurable: true, get: () => state.height,
  });
  Object.defineProperty(proto, "scrollTop", {
    configurable: true,
    get: () => state.top,
    set: (value: number) => { state.top = value; },
  });
  scrollRestore = () => {
    for (const [key, descriptor] of Object.entries(original)) {
      if (descriptor) Object.defineProperty(proto, key, descriptor);
      else delete proto[key];
    }
  };
  return state;
}

let scrollRestore: (() => void) | null = null;

/** Giả lập POST /kb/chat: đẩy lần lượt các frame vào onEvent. */
function streamFrames(pick: (body: KbChatRequest) => SseEvent[]) {
  return async (body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
    for (const frame of pick(body)) onEvent(frame);
  };
}

function renderChat(initial = "/kb-chat") {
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
  // Enter gửi (Shift+Enter xuống dòng) — yêu cầu a11y bàn phím.
  fireEvent.keyDown(box, { key: "Enter" });
}

/** Một TRANG lịch sử hội thoại (envelope `GET /kb/conversations`). */
function conversationPage(
  titles: string[], nextCursor: string | null = null,
): KbConversationPage {
  return {
    conversations: titles.map((title, i) => ({
      id: `kbc_p${i}_${title}`, title, scope_id: null, status: "active",
      created_at: null, updated_at: `2026-10-${10 - i}T09:00:00+07:00`,
      scope_label: null, message_count: 2,
    })),
    next_cursor: nextCursor,
    has_more: nextCursor !== null,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listConversations).mockResolvedValue(conversationPage([]));
  vi.mocked(kbApi.getConversation).mockResolvedValue(emptyConversation());
  vi.mocked(kbApi.myScopes).mockResolvedValue({
    scopes: [
      { id: 12, label: "Long Châu · Nhà thuốc", business_unit: "pharmacy", is_own: false },
      { id: 13, label: "Long Châu · Vaccine", business_unit: "vaccine", is_own: true },
    ],
    departments: ["LC-VAC"],
    // Nhiều/không ánh xạ ⇒ server trả null; test nào cần chip tài khoản thì ghi đè.
    account_scope: null,
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  scrollRestore?.();
  scrollRestore = null;
});

describe("Hỏi đáp quy định — lượt bị từ chối", () => {
  it("thay chữ đã stream bằng lời từ chối + nhãn lý do + đầu mối liên hệ", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "delta", data: { text: "Nhân viên thử việc được 12 ngày phép." } },
      {
        event: "done",
        data: done({
          reply: "Mình chưa đủ căn cứ trong văn bản để trả lời câu này.",
          verdict: "abstained", tier: "T1_gate", contact: "phongnhansu@example.com",
        }),
      },
    ]));
    renderChat();
    ask();

    expect(await screen.findByText("Mình chưa đủ căn cứ trong văn bản để trả lời câu này.")).toBeTruthy();
    // Chữ đã stream KHÔNG được đọng lại (ADR-0050 §3/§4).
    expect(screen.queryByText(/Nhân viên thử việc được 12 ngày phép/)).toBeNull();
    expect(screen.getByText("Không đủ căn cứ")).toBeTruthy();
    expect(screen.getByText("phongnhansu@example.com")).toBeTruthy();
  });

  it("verify_failed hiện nhãn “Không xác minh được”", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "delta", data: { text: "Bạn được 450.000 đồng/ngày." } },
      { event: "done", data: done({ reply: "Mình không xác minh được câu trả lời.", verdict: "verify_failed" }) },
    ]));
    renderChat();
    ask();

    expect(await screen.findByText("Mình không xác minh được câu trả lời.")).toBeTruthy();
    expect(screen.queryByText(/450\.000/)).toBeNull();
    expect(screen.getByText("Không xác minh được")).toBeTruthy();
  });

  it("Shift+Enter không gửi (chỉ xuống dòng)", async () => {
    renderChat();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: QUESTION } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(kbApi.chat).not.toHaveBeenCalled();
  });
});

describe("Hỏi đáp quy định — cần chọn phạm vi", () => {
  it("hiện lựa chọn đóng và hỏi lại ĐÚNG câu hỏi kèm scope_id", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames((body) =>
      body.scope_id
        ? [{
            event: "done",
            data: done({
              reply: "Theo quy định, bạn được 12 ngày.", verdict: "answered",
              scope: { id: 13, label: "Long Châu · Vaccine" },
            }),
          }]
        : [{
            event: "done",
            data: done({
              reply: "Câu hỏi này áp dụng khác nhau theo đơn vị.", verdict: "needs_scope",
              scope_options: [
                { id: 12, label: "Long Châu · Nhà thuốc" },
                { id: 13, label: "Long Châu · Vaccine" },
              ],
            }),
          }],
    ));
    renderChat();
    ask();

    expect(await screen.findByText("Cần chọn phạm vi")).toBeTruthy();
    expect(screen.getByText("Câu hỏi của anh chị áp dụng cho phạm vi nào?")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Long Châu · Vaccine" }));

    expect(await screen.findByText("Theo quy định, bạn được 12 ngày.")).toBeTruthy();
    const calls = vi.mocked(kbApi.chat).mock.calls;
    expect(calls).toHaveLength(2);
    // Lượt 2 đã biết hội thoại từ `done.conversation_id` — không phải tra theo tiêu đề.
    expect(calls[1][0]).toEqual({
      conversation_id: CONVERSATION, message: QUESTION, scope_id: 13,
      section_id: null, clear_scope: false,
    });
    // Phạm vi được ghim và luôn hiển thị (R-17).
    expect(screen.getByText("Áp dụng cho: Long Châu · Vaccine")).toBeTruthy();
  });

  it("lượt đầu không gửi scope_id (không bao giờ tự đoán phạm vi)", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "ok", verdict: "answered" }) },
    ]));
    renderChat();
    ask();

    await screen.findByText("ok");
    expect(vi.mocked(kbApi.chat).mock.calls[0][0]).toEqual({
      conversation_id: null, message: QUESTION, scope_id: null,
      section_id: null, clear_scope: false,
    });
  });

  it("bỏ chọn ở ô soạn gỡ được phạm vi đã lưu của hội thoại", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(
      emptyConversation({ id: 13, label: "Long Châu · Vaccine" }));
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "ok", verdict: "answered" }) },
    ]));
    renderChat(`/kb-chat/${CONVERSATION}`);

    // Phạm vi đã ghi trên hội thoại hiện sẵn ở ô soạn.
    expect(await screen.findByText(/Đang hỏi trong phạm vi/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Phạm vi áp dụng"), { target: { value: "" } });
    ask();

    await screen.findByText("ok");
    // `scope_id: null` chỉ nghĩa "câu này không nêu phạm vi" — phải có cờ riêng,
    // nếu không server vẫn dùng phạm vi đang giữ (R-30).
    expect(vi.mocked(kbApi.chat).mock.calls[0][0]).toEqual({
      conversation_id: CONVERSATION, message: QUESTION, scope_id: null,
      section_id: null, clear_scope: true,
    });
  });

  it("chip hiện phạm vi từ tài khoản khi bộ phận ánh xạ đúng 1 ngành (R-26)", async () => {
    vi.mocked(kbApi.myScopes).mockResolvedValue({
      scopes: [{ id: 13, label: "Long Châu · Vaccine", business_unit: "vaccine", is_own: true }],
      departments: ["LC-VX"],
      account_scope: { id: 13, label: "Long Châu · Vaccine" },
    });
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "ok", verdict: "answered" }) },
    ]));
    renderChat();

    expect(await screen.findByText(/Đang hỏi trong phạm vi/)).toBeTruthy();
    expect(screen.getByText("Long Châu · Vaccine", { selector: "span" })).toBeTruthy();
    ask();
    await screen.findByText("ok");
    // KHÔNG gửi scope_id: quy tắc "đúng 1 bộ phận" là của server (ADR-0054 §2b).
    expect(vi.mocked(kbApi.chat).mock.calls[0][0]).toMatchObject({ scope_id: null });
  });
});

describe("Hỏi đáp quy định — trích dẫn", () => {
  it("hiện mã văn bản · tiêu đề · mục gọn · hiệu lực và XEM được bản gốc (R-4/R-5)", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "tool_call", data: { name: "knowledge.search", summary_vi: "Tìm trong kho văn bản" } },
      { event: "delta", data: { text: "Bạn được 12 ngày phép năm." } },
      {
        event: "done",
        data: done({
          reply: "Bạn được 12 ngày phép năm.", verdict: "answered",
          scope: { id: 13, label: "Long Châu · Vaccine" },
          citations: [{
            // R-4: dòng "mục" hiện LÁ (`section_label`), không hiện cả thang mục.
            chunk_id: 812, document_id: 41, doc_code: "QĐ-2026-015",
            title: "Quy định nghỉ phép năm", section_path: "Điều 5 › Khoản 2",
            section_label: "Khoản 2", page_from: 3, effective_from: "2026-01-01",
            snippet: "Nhân viên được 12 ngày…",
          }],
        }),
      },
    ]));
    const tab = { opener: {} as unknown, location: { replace: vi.fn() } };
    vi.stubGlobal("open", vi.fn(() => tab));
    // R-5: người dùng thường + văn bản không bật allow_download ⇒ `download_url: null`.
    vi.mocked(kbApi.documentSource).mockResolvedValue({
      document_id: 41, url: "https://minio.example/kb/qd.pdf?sig=view",
      view_url: "https://minio.example/kb/qd.pdf?sig=view", download_url: null, expires_in: 300,
      mime_type: "application/pdf", title: "Quy định nghỉ phép năm",
      doc_code: "QĐ-2026-015", external_url: null,
    });

    renderChat();
    ask();

    expect(await screen.findByText("QĐ-2026-015 · Quy định nghỉ phép năm")).toBeTruthy();
    expect(screen.getByText("Khoản 2")).toBeTruthy();
    expect(screen.getByText("trang 3 · hiệu lực từ 2026-01-01")).toBeTruthy();
    expect(screen.getByText("Căn cứ (1)")).toBeTruthy();
    expect(screen.queryByText("Không đủ căn cứ")).toBeNull();   // đạt kiểm định ⇒ không gắn nhãn từ chối

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /^Xem văn bản gốc/ }));
    });
    expect(kbApi.documentSource).toHaveBeenCalledWith(41);
    expect(tab.location.replace).toHaveBeenCalledWith("https://minio.example/kb/qd.pdf?sig=view");
    expect(tab.opener).toBeNull();
    expect(screen.queryByRole("button", { name: /^Tải về văn bản/ })).toBeNull();
  });
});

describe("Hỏi đáp quy định — nhãn \"Áp dụng cho\" khi mở lại hội thoại", () => {
  it("lấy phạm vi của CHÍNH câu trả lời, không lấy phạm vi hiện tại của hội thoại", async () => {
    // Hội thoại đang ghim Vaccine, nhưng câu trả lời cũ được trả cho Nhà thuốc.
    vi.mocked(kbApi.getConversation).mockResolvedValue({
      id: "kbc_9", title: QUESTION, status: "active",
      scope: { id: 13, label: "Long Châu · Vaccine" },
      created_at: null, updated_at: null, older_cursor: null, has_older: false,
      messages: [
        {
          id: "kbm_1", role: "user", content: QUESTION, citations: null,
          verdict: null, tier: null, intent: null, scope_id: null, scope_label: null,
          standalone_question: null, clarify_options: null,
          feedback: null, feedback_note: null, created_at: null,
        },
        {
          id: "kbm_2", role: "assistant", content: "Bạn được 12 ngày phép năm.",
          citations: [], verdict: "answered", tier: "T2", intent: "policy_question",
          scope_id: 12, scope_label: "Long Châu · Nhà thuốc",
          standalone_question: null, clarify_options: null,
          feedback: null, feedback_note: null, created_at: null,
        },
      ],
    });

    renderChat("/kb-chat/kbc_9");

    expect(await screen.findByText("Áp dụng cho: Long Châu · Nhà thuốc")).toBeTruthy();
    expect(screen.queryByText("Áp dụng cho: Long Châu · Vaccine")).toBeNull();
  });
});

describe("Hỏi đáp quy định — câu hỏi nối tiếp (R-29)", () => {
  it("hiện câu hỏi đầy đủ server đã hiểu", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "rewrite", data: { standalone_question: "Nhân viên thử việc có được nghỉ phép năm không?" } },
      { event: "delta", data: { text: "Có, " } },
      {
        event: "done",
        data: done({
          reply: "Có, nhân viên thử việc được nghỉ phép năm.",
          standalone_question: "Nhân viên thử việc có được nghỉ phép năm không?",
        }),
      },
    ]));
    renderChat();
    ask("vậy thử việc thì sao?");

    expect(await screen.findByText("Có, nhân viên thử việc được nghỉ phép năm.")).toBeTruthy();
    expect(screen.getByText(new RegExp(TIM.understoodAs))).toBeTruthy();
    expect(screen.getByText("Nhân viên thử việc có được nghỉ phép năm không?")).toBeTruthy();
  });

  it("câu không cần viết lại thì KHÔNG hiện dòng diễn giải", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "ok" }) },
    ]));
    renderChat();
    ask();

    await screen.findByText("ok");
    expect(screen.queryByText(new RegExp(TIM.understoodAs))).toBeNull();
  });
});

describe("Hỏi đáp quy định — nhiều trường hợp trong một phạm vi (R-31)", () => {
  const OPTIONS = [
    { section_id: 100, label: "Điều 4. Phụ cấp cho nhân sự chính thức", document_title: "Nội quy trực" },
    { section_id: 200, label: "Điều 8. Phụ cấp cho cộng tác viên", document_title: "Nội quy trực" },
  ];

  it("hiện lựa chọn đóng theo mục và hỏi lại kèm section_id", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames((body) =>
      body.section_id
        ? [{ event: "done", data: done({ reply: "Cộng tác viên được 150.000 đồng/ngày." }) }]
        : [{
            event: "done",
            data: done({
              reply: "Trong phạm vi này có nhiều mục cho các trường hợp khác nhau.",
              verdict: "needs_clarify", tier: "T1_clarify", clarify_options: OPTIONS,
            }),
          }],
    ));
    renderChat();
    ask("trực cuối tuần được phụ cấp bao nhiêu?");

    expect(await screen.findByText("Cần làm rõ")).toBeTruthy();
    expect(screen.getByText(TIM.clarifyTitle)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /cộng tác viên/i }));

    expect(await screen.findByText("Cộng tác viên được 150.000 đồng/ngày.")).toBeTruthy();
    const calls = vi.mocked(kbApi.chat).mock.calls;
    expect(calls[1][0]).toMatchObject({ section_id: 200, message: "trực cuối tuần được phụ cấp bao nhiêu?" });
  });

  it("hết lượt hỏi lại ⇒ chỉ còn đầu mối liên hệ, không có nút chọn", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      {
        event: "done",
        data: done({
          reply: "Mình đã hỏi lại nhiều lần mà vẫn chưa xác định đủ căn cứ.",
          verdict: "abstained", tier: "S_ask_limit", contact: "nhansu@example.com",
        }),
      },
    ]));
    renderChat();
    ask();

    expect(await screen.findByText(/đã hỏi lại nhiều lần/)).toBeTruthy();
    expect(screen.getByText("nhansu@example.com")).toBeTruthy();
    expect(screen.queryByText(TIM.clarifyTitle)).toBeNull();
  });
});

describe("Hỏi đáp quy định — id từ done (T-23)", () => {
  it("đánh giá được NGAY lượt vừa trả lời (không nạp lại transcript)", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "Bạn được 12 ngày phép.", message_id: "kbm_42" }) },
    ]));
    renderChat();
    ask();

    await screen.findByText("Bạn được 12 ngày phép.");
    // Không còn tra hội thoại theo tiêu đề: id đến từ chính frame `done`.
    const useful = screen.getByRole("button", { name: "Hữu ích" });
    fireEvent.click(useful);
    // Chờ microtask của useMutation. 👍 gửi NGAY, không lý do (R-9: chỉ 👎 bắt buộc).
    await waitFor(() =>
      expect(kbApi.sendFeedback).toHaveBeenCalledWith("kbm_42", 1, { reason: null, note: "" }));
  });

  it("lượt tạm được dọn khi transcript đã có đúng dòng đó (không hiện hai lần)", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue({
      ...emptyConversation(),
      messages: [
        {
          id: "kbm_user", role: "user", content: QUESTION, citations: null,
          verdict: null, tier: null, intent: null, scope_id: null, scope_label: null,
          standalone_question: null, clarify_options: null,
          feedback: null, feedback_note: null, created_at: null,
        },
        {
          id: "kbm_42", role: "assistant", content: "Bạn được 12 ngày phép.",
          citations: [], verdict: "answered", tier: "T2", intent: "policy_question",
          scope_id: null, scope_label: null,
          standalone_question: null, clarify_options: null,
          feedback: null, feedback_note: null, created_at: null,
        },
      ],
    });
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "Bạn được 12 ngày phép.", message_id: "kbm_42" }) },
    ]));
    renderChat(`/kb-chat/${CONVERSATION}`);
    await screen.findByText("Bạn được 12 ngày phép.");
    ask();

    await waitFor(() => {
      expect(screen.getAllByText("Bạn được 12 ngày phép.")).toHaveLength(1);
    });
  });
});

describe("Hỏi đáp quy định — persona Tím (R-32)", () => {
  it("màn rỗng giới thiệu Tím kèm 3 gợi ý bấm được", async () => {
    renderChat();

    expect(await screen.findByText(TIM.greetingTitle)).toBeTruthy();
    expect(screen.getByText(TIM.suggestionsTitle)).toBeTruthy();
    for (const question of TIM.suggestions) {
      expect(screen.getByRole("button", { name: question })).toBeTruthy();
    }
    // Ảnh đại diện có tên đọc được (không phải ảnh trang trí vô danh).
    expect(screen.getAllByRole("img", { name: TIM.name }).length).toBeGreaterThan(0);
  });

  it("bấm một gợi ý = gửi đúng câu đó như người dùng tự gõ", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "Bạn được 12 ngày phép." }) },
    ]));
    renderChat();

    const chip = await screen.findByRole("button", { name: TIM.suggestions[0] });
    fireEvent.click(chip);

    await screen.findByText("Bạn được 12 ngày phép.");
    expect(vi.mocked(kbApi.chat).mock.calls[0][0]).toMatchObject({
      message: TIM.suggestions[0],
    });
  });

  it("bóng chat của nhân viên số mang tên + ảnh đại diện Tím", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "Bạn được 12 ngày phép." }) },
    ]));
    renderChat();
    ask();

    await screen.findByText("Bạn được 12 ngày phép.");
    expect(screen.getByText(TIM.name)).toBeTruthy();
    expect(screen.getByText(`· ${TIM.role}`)).toBeTruthy();
  });

  it("lời chào biến mất khi hội thoại đã có nội dung", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "Bạn được 12 ngày phép." }) },
    ]));
    renderChat();
    ask();

    await screen.findByText("Bạn được 12 ngày phép.");
    expect(screen.queryByText(TIM.suggestionsTitle)).toBeNull();
  });
});

describe("Hỏi đáp quy định — tiến trình + stream từng câu đã kiểm (T-14)", () => {
  it("hiện dòng trạng thái tiến trình (frame progress) với số đoạn tìm được", async () => {
    // Chỉ có frame progress (chưa có chữ, chưa done) ⇒ dòng trạng thái hiện ra.
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "progress", data: { stage: "found", count: 3 } },
    ]));
    renderChat();
    ask();
    // Nhãn tiếng Việt trung tính (kbLabels), KHÔNG phải giọng Tím.
    expect(await screen.findByText("Đã tìm thấy 3 đoạn liên quan…")).toBeTruthy();
  });

  it("các frame delta nối tiếp DỒN vào một câu trả lời đang chạy (không thay thế)", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "progress", data: { stage: "composing" } },
      { event: "delta", data: { text: "Nhân viên được nghỉ " } },
      { event: "delta", data: { text: "12 ngày phép mỗi năm." } },
    ]));
    renderChat();
    ask();
    // Hai delta cộng dồn (prev.text + text) — chữ chạy dần, từng câu đã kiểm.
    expect(await screen.findByText("Nhân viên được nghỉ 12 ngày phép mỗi năm.")).toBeTruthy();
  });

  it("done thay chữ đã stream bằng reply đã kiểm và ẩn dòng trạng thái", async () => {
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "progress", data: { stage: "found", count: 2 } },
      { event: "delta", data: { text: "Nhân viên được nghỉ 12 ngày phép mỗi năm." } },
      {
        event: "done",
        data: done({ reply: "Nhân viên được nghỉ 12 ngày phép mỗi năm.", verdict: "answered" }),
      },
    ]));
    renderChat();
    ask();
    expect(await screen.findByText("Nhân viên được nghỉ 12 ngày phép mỗi năm.")).toBeTruthy();
    // Xong lượt ⇒ dòng trạng thái tiến trình biến mất.
    expect(screen.queryByText("Đã tìm thấy 2 đoạn liên quan…")).toBeNull();
  });
});

describe("Hỏi đáp quy định — nhãn phạm vi bền vững (R-5 phương án B)", () => {
  it("hiện 'Đang xem phạm vi: <nhãn>' khi hội thoại đang ghim phạm vi", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(
      emptyConversation({ id: 13, label: "Long Châu · Vaccine" }));
    renderChat(`/kb-chat/${CONVERSATION}`);

    expect(await screen.findByText(new RegExp(SCOPE_BANNER.viewingPrefix))).toBeTruthy();
    // Nhãn phạm vi nằm trong <strong> (banner), KHÔNG đụng <span> của ô soạn.
    expect(screen.getByText("Long Châu · Vaccine", { selector: "strong" })).toBeTruthy();
    // Nút bỏ chọn có tên đọc được (a11y) — chứa nhãn hiển thị (WCAG 2.5.3).
    expect(screen.getByRole("button", { name: SCOPE_BANNER.clearAria })).toBeTruthy();
  });

  it("bấm 'Bỏ chọn phạm vi' gỡ nhãn và lượt kế gửi clear_scope", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(
      emptyConversation({ id: 13, label: "Long Châu · Vaccine" }));
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "ok", verdict: "answered" }) },
    ]));
    renderChat(`/kb-chat/${CONVERSATION}`);

    fireEvent.click(await screen.findByRole("button", { name: SCOPE_BANNER.clearAria }));
    // Nhãn biến mất ngay (chip phạm vi về rỗng).
    await waitFor(() =>
      expect(screen.queryByText(new RegExp(SCOPE_BANNER.viewingPrefix))).toBeNull());

    ask();
    await screen.findByText("ok");
    // `scope_id: null` chỉ nghĩa "câu này không nêu phạm vi" — phải có cờ riêng,
    // nếu không server vẫn dùng phạm vi đang giữ (R-30 / ADR-0054 §2).
    expect(vi.mocked(kbApi.chat).mock.calls[0][0]).toEqual({
      conversation_id: CONVERSATION, message: QUESTION, scope_id: null,
      section_id: null, clear_scope: true,
    });
  });

  it("không hiện nhãn khi hội thoại chưa ghim phạm vi nào", async () => {
    renderChat();
    // Màn rỗng (không conversation, account_scope = null) ⇒ không có nhãn phạm vi.
    expect(await screen.findByText(TIM.greetingTitle)).toBeTruthy();
    expect(screen.queryByText(new RegExp(SCOPE_BANNER.viewingPrefix))).toBeNull();
  });
});

describe("Hỏi đáp quy định — lịch sử hội thoại phân trang", () => {
  /** Trang 1 có `next_cursor` ⇒ còn trang sau; trang 2 là trang cuối. */
  function pagedHistory() {
    vi.mocked(kbApi.listConversations).mockImplementation(async (params = {}) =>
      params.cursor
        ? conversationPage(["Hội thoại cũ hơn"])
        : conversationPage(["Hội thoại mới nhất"], "cursor-trang-2"));
  }

  it("bấm 'Xem thêm hội thoại' nối thêm trang 2 rồi ẩn nút khi hết", async () => {
    pagedHistory();
    renderChat();

    expect(await screen.findByRole("button", { name: /Hội thoại mới nhất/ })).toBeTruthy();
    const more = screen.getByRole("button", { name: "Xem thêm hội thoại" });

    fireEvent.click(more);

    // Trang 2 được NỐI (trang 1 vẫn còn) — không phải thay thế.
    expect(await screen.findByRole("button", { name: /Hội thoại cũ hơn/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Hội thoại mới nhất/ })).toBeTruthy();
    // Trang cuối (`has_more: false`) ⇒ không còn nút.
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Xem thêm hội thoại" })).toBeNull());
    // Trang 2 kèm con trỏ trang 1 (keyset). `q: null` = ô tìm rỗng (R-28); `qs()` bỏ null nên URL không có `?q=`.
    expect(vi.mocked(kbApi.listConversations).mock.calls[1][0]).toEqual({ cursor: "cursor-trang-2", q: null });
  });

  it("không hiện nút khi chỉ có một trang", async () => {
    vi.mocked(kbApi.listConversations).mockResolvedValue(
      conversationPage(["Hội thoại duy nhất"]));
    renderChat();

    expect(await screen.findByRole("button", { name: /Hội thoại duy nhất/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Xem thêm hội thoại" })).toBeNull();
  });

  it("trang kế lỗi ⇒ giữ trang đã tải + hiện lời nhắc và 'Thử lại'", async () => {
    vi.mocked(kbApi.listConversations).mockImplementation(async (params = {}) => {
      if (!params.cursor) return conversationPage(["Hội thoại mới nhất"], "cursor-trang-2");
      throw new ApiError(500, "Server Error", "");
    });
    renderChat();

    fireEvent.click(await screen.findByRole("button", { name: "Xem thêm hội thoại" }));

    expect(await screen.findByText("Không tải được thêm hội thoại.")).toBeTruthy();
    // Các trang đã tải KHÔNG bị xoá khi trang kế lỗi.
    expect(screen.getByRole("button", { name: /Hội thoại mới nhất/ })).toBeTruthy();

    // Thử lại thành công ⇒ nối trang 2 và lời nhắc biến mất.
    vi.mocked(kbApi.listConversations).mockImplementation(async (params = {}) =>
      params.cursor ? conversationPage(["Hội thoại cũ hơn"]) : conversationPage([]));
    fireEvent.click(screen.getByRole("button", { name: "Thử tải lại hội thoại" }));

    expect(await screen.findByRole("button", { name: /Hội thoại cũ hơn/ })).toBeTruthy();
    expect(screen.queryByText("Không tải được thêm hội thoại.")).toBeNull();
  });

  it("lượt mới xong ⇒ nạp lại từ trang đầu (hội thoại mới lên đầu)", async () => {
    vi.mocked(kbApi.listConversations).mockResolvedValue(conversationPage([]));
    vi.mocked(kbApi.chat).mockImplementation(streamFrames(() => [
      { event: "done", data: done({ reply: "ok", verdict: "answered" }) },
    ]));
    renderChat(`/kb-chat/${CONVERSATION}`);
    await screen.findByLabelText("Câu hỏi của anh chị");

    vi.mocked(kbApi.listConversations).mockResolvedValue(
      conversationPage(["Hội thoại vừa hỏi"]));
    ask();
    await screen.findByText("ok");

    // invalidateQueries trên cùng queryKey ⇒ trang đầu được nạp lại (cursor rỗng).
    expect(await screen.findByRole("button", { name: /Hội thoại vừa hỏi/ })).toBeTruthy();
    const refetch = vi.mocked(kbApi.listConversations).mock.calls.at(-1)?.[0];
    expect(refetch).toEqual({ cursor: null, q: null });
  });
});

describe("Hỏi đáp quy định — transcript mở ở tin MỚI NHẤT (TD-0343)", () => {
  it("mở hội thoại dài ⇒ xin trang mới nhất và cuộn xuống đáy", async () => {
    const scroll = installScrollStub(1000);
    vi.mocked(kbApi.getConversation).mockResolvedValue(
      transcriptPage(["tin-070", "tin-119"], "cur_older"));
    renderChat(`/kb-chat/${CONVERSATION}`);

    expect(await screen.findByText("tin-119")).toBeTruthy();
    // Trang đầu KHÔNG mang con trỏ ⇒ server trả cửa sổ mới nhất (không phải 50
    // tin cũ nhất như trước).
    expect(kbApi.getConversation).toHaveBeenCalledWith(CONVERSATION, { before: null });
    // Khung mở ra ở ĐÁY: chỗ người dùng đang dở, không phải đầu hội thoại.
    await waitFor(() => expect(scroll.top).toBe(1000));
  });

  it("bấm 'Xem tin cũ hơn' chèn trang cũ LÊN ĐẦU, giữ nguyên chỗ đang đọc", async () => {
    const scroll = installScrollStub(1000);
    vi.mocked(kbApi.getConversation).mockImplementation(async (_id, params = {}) =>
      params.before
        ? transcriptPage(["tin-cu-1", "tin-cu-2"])
        : transcriptPage(["tin-moi-1", "tin-moi-2"], "cur_older"));
    renderChat(`/kb-chat/${CONVERSATION}`);
    await screen.findByText("tin-moi-2");

    // Người dùng cuộn lên đọc giữa khung ⇒ còn cách đáy 600px.
    scroll.top = 400;
    fireEvent.click(screen.getByRole("button", { name: "Xem tin cũ hơn" }));
    scroll.height = 1500; // trang cũ làm nội dung dài ra 500px

    expect(await screen.findByText("tin-cu-1")).toBeTruthy();
    expect(kbApi.getConversation).toHaveBeenLastCalledWith(
      CONVERSATION, { before: "cur_older" });
    // Tin cũ nằm TRƯỚC tin mới (thứ tự thời gian), không nối vào cuối.
    expect(screen.getAllByText(/^tin-/).map((n) => n.textContent)).toEqual(
      ["tin-cu-1", "tin-cu-2", "tin-moi-1", "tin-moi-2"]);
    // Và khung KHÔNG nhảy: vẫn cách đáy đúng 600px (1500 − 900).
    await waitFor(() => expect(scroll.top).toBe(900));
    // Hết tin cũ ⇒ nút biến mất.
    expect(screen.queryByRole("button", { name: "Xem tin cũ hơn" })).toBeNull();
  });

  it("hội thoại chỉ có một trang ⇒ không hiện nút", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(transcriptPage(["tin-duy-nhat"]));
    renderChat(`/kb-chat/${CONVERSATION}`);

    await screen.findByText("tin-duy-nhat");
    expect(screen.queryByRole("button", { name: "Xem tin cũ hơn" })).toBeNull();
  });

  it("trang cũ lỗi ⇒ giữ phần đã đọc + hiện lời nhắc và 'Thử lại'", async () => {
    vi.mocked(kbApi.getConversation).mockImplementation(async (_id, params = {}) => {
      if (!params.before) return transcriptPage(["tin-moi"], "cur_older");
      throw new ApiError(500, "Server Error", "");
    });
    renderChat(`/kb-chat/${CONVERSATION}`);
    await screen.findByText("tin-moi");

    fireEvent.click(screen.getByRole("button", { name: "Xem tin cũ hơn" }));

    expect(await screen.findByText("Không tải được tin cũ hơn.")).toBeTruthy();
    // Phần transcript đã đọc KHÔNG bị xoá, và không hiện lỗi toàn khung.
    expect(screen.getByText("tin-moi")).toBeTruthy();
    expect(screen.queryByText("Không tải được hội thoại — vui lòng thử lại.")).toBeNull();

    vi.mocked(kbApi.getConversation).mockImplementation(async (_id, params = {}) =>
      params.before ? transcriptPage(["tin-cu"]) : transcriptPage(["tin-moi"], "cur_older"));
    fireEvent.click(screen.getByRole("button", { name: "Thử tải lại tin cũ hơn" }));

    expect(await screen.findByText("tin-cu")).toBeTruthy();
    expect(screen.queryByText("Không tải được tin cũ hơn.")).toBeNull();
  });
});
