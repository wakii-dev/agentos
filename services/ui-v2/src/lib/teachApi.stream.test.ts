/**
 * Dạy việc — hợp đồng SSE của MỘT lượt hội thoại (`teachApi.streamChat`).
 *
 * Vì sao cần ở tầng unit: đây là biên FE↔BE **duy nhất** của lát này không có
 * test nào ngoài lane E2E trên cụm (cần model thật, vài phút mỗi lượt). Tên
 * frame và tên field được chốt theo `services/api/routes_teams_chat.py` — đã đọc
 * cả hai phía (rules §8.5):
 *
 *   `delta`         → `{text}`                     (`chat_worker.py` yield)
 *   `tool_call`     → `{name, summary_vi}`
 *   `draft_updated` → `{fields, version}`
 *   `ask_user`      → `{question, options?, turn_id}`   — KẾT THÚC lượt
 *   `done`          → `_DONE_CONTRACT_FIELDS` = `{reply, analysis_changed,
 *                      suggested_replies, clarifying_questions, mock, turn_id}`
 *   `error`         → `{error, message_vi}`             — KẾT THÚC lượt
 *
 * Đổi tên một field ở BE mà không sửa client ⇒ test này đỏ, thay vì lượt chat
 * hiện ra chữ `undefined` trên cụm.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { teachApi } from "@/lib/teachApi";
import { streamSse } from "@/lib/sse";
import { api } from "@/lib/api";

vi.mock("@/lib/sse", () => ({ streamSse: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: { fromRequirement: vi.fn(), getDraft: vi.fn(), uploadSample: vi.fn(), sampleColumns: vi.fn(), trial: vi.fn() },
}));

type Frame = { event: string; data: unknown };

/** Phát một dãy frame đúng như server, trả về `path` + `body` client đã gửi. */
function withFrames(frames: Frame[]) {
  const seen: { path?: string; body?: unknown; aborted?: boolean } = {};
  vi.mocked(streamSse).mockImplementation(async (path, opts) => {
    seen.path = path;
    seen.body = opts.body;
    for (const frame of frames) {
      if (opts.signal?.aborted) break;
      opts.onEvent({ event: frame.event, data: frame.data } as Parameters<typeof opts.onEvent>[0]);
    }
    seen.aborted = Boolean(opts.signal?.aborted);
  });
  return seen;
}

describe("teachApi.streamChat — frame của một lượt", () => {
  beforeEach(() => vi.clearAllMocks());

  it("gửi POST tới /teach/{sid}/chat với body {message}", async () => {
    const seen = withFrames([]);
    teachApi.streamChat("tsess_1", "đối soát sổ phụ MB", {});
    await vi.waitFor(() => expect(streamSse).toHaveBeenCalled());
    // ĐỎ nếu ai đó mang `/teams/*` trở lại: O-7/T-12 đổi thẳng sang `/teach/*`
    // (không alias), nên một literal sót lại chỉ 404 lúc chạy thật.
    expect(seen.path).toBe("/teach/tsess_1/chat");
    expect(seen.body).toEqual({ message: "đối soát sổ phụ MB" });
  });

  it("delta/tool_call/draft_updated/done đọc đúng tên field của BE", async () => {
    withFrames([
      { event: "delta", data: { text: "Tôi hiểu " } },
      { event: "delta", data: { text: "việc này." } },
      { event: "tool_call", data: { name: "read_sample", summary_vi: "Đang đọc file mẫu…" } },
      { event: "draft_updated", data: { fields: ["analysis"], version: 3 } },
      {
        event: "done",
        data: {
          reply: "Đã dựng 3 bước.", analysis_changed: true, mock: false,
          suggested_replies: ["Chạy thử"], clarifying_questions: ["Ngưỡng lệch?"],
          turn_id: "turn-7",
        },
      },
    ]);
    const deltas: string[] = [];
    const tools: [string, string][] = [];
    const drafts: [string[], number][] = [];
    const done = vi.fn();
    teachApi.streamChat("tsess_1", "x", {
      onDelta: (text) => deltas.push(text),
      onToolCall: (name, summary) => tools.push([name, summary]),
      onDraftUpdated: (fields, version) => drafts.push([fields, version]),
      onDone: done,
    });
    await vi.waitFor(() => expect(done).toHaveBeenCalled());
    expect(deltas.join("")).toBe("Tôi hiểu việc này.");
    expect(tools).toEqual([["read_sample", "Đang đọc file mẫu…"]]);
    expect(drafts).toEqual([[["analysis"], 3]]);
    expect(done).toHaveBeenCalledWith({
      reply: "Đã dựng 3 bước.", analysis_changed: true,
      suggested_replies: ["Chạy thử"], clarifying_questions: ["Ngưỡng lệch?"],
      turn_id: "turn-7",
    });
  });

  it("ask_user kết thúc lượt và mang theo các lựa chọn", async () => {
    withFrames([
      { event: "ask_user", data: { question: "Khoá so khớp là cột nào?", options: ["ref", "ngay"], turn_id: "turn-2" } },
      { event: "done", data: { reply: "KHÔNG ĐƯỢC PHÁT" } },
    ]);
    const ask = vi.fn();
    const done = vi.fn();
    teachApi.streamChat("tsess_1", "x", { onAskUser: ask, onDone: done });
    await vi.waitFor(() => expect(ask).toHaveBeenCalled());
    expect(ask).toHaveBeenCalledWith({
      question: "Khoá so khớp là cột nào?", options: ["ref", "ngay"], turn_id: "turn-2",
    });
    // Lượt đã kết thúc ⇒ client abort, frame sau KHÔNG được xử lý nữa.
    expect(done).not.toHaveBeenCalled();
  });

  it("error dùng message_vi của BE, và không báo lỗi lần hai sau khi lượt đã chốt", async () => {
    withFrames([{ event: "error", data: { error: "STREAM_FAILED", message_vi: "Cuộc trò chuyện bị gián đoạn." } }]);
    const onError = vi.fn();
    teachApi.streamChat("tsess_1", "x", { onError });
    await vi.waitFor(() => expect(onError).toHaveBeenCalledWith("Cuộc trò chuyện bị gián đoạn."));
    expect(onError).toHaveBeenCalledTimes(1);
  });

  it("stream chết mà CHƯA có frame kết thúc ⇒ báo lỗi một lần bằng chữ tiếng Việt", async () => {
    vi.mocked(streamSse).mockRejectedValue(new Error("socket hangup"));
    const onError = vi.fn();
    teachApi.streamChat("tsess_1", "x", { onError });
    await vi.waitFor(() => expect(onError).toHaveBeenCalledTimes(1));
    expect(onError.mock.calls[0][0]).toContain("Cuộc trò chuyện bị gián đoạn");
  });

  it("frame lạ bị bỏ qua, không làm chết lượt", async () => {
    withFrames([
      { event: "heartbeat", data: {} },
      { event: "done", data: { reply: "ok", turn_id: "t1" } },
    ]);
    const done = vi.fn();
    teachApi.streamChat("tsess_1", "x", { onDone: done });
    await vi.waitFor(() => expect(done).toHaveBeenCalled());
  });
});

describe("teachApi — fail-loud ở biên phản hồi", () => {
  beforeEach(() => vi.clearAllMocks());

  it("tạo phiên: nhận cả session_id và id, thiếu cả hai ⇒ ném", async () => {
    vi.mocked(api.fromRequirement).mockResolvedValue({ data: { session_id: "tsess_9" } });
    await expect(teachApi.createSession({ name: "A", description: "B" })).resolves.toBe("tsess_9");

    vi.mocked(api.fromRequirement).mockResolvedValue({ id: "tsess_10" });
    await expect(teachApi.createSession({ name: "A", description: "B" })).resolves.toBe("tsess_10");

    vi.mocked(api.fromRequirement).mockResolvedValue({ data: {} });
    await expect(teachApi.createSession({ name: "A", description: "B" })).rejects.toThrow(/session_id/);
  });

  it("bản nháp luôn mang session_id (kể cả khi BE không trả)", async () => {
    vi.mocked(api.getDraft).mockResolvedValue({ data: { name: "WF" } });
    await expect(teachApi.getDraft("tsess_3")).resolves.toMatchObject({
      session_id: "tsess_3", name: "WF",
    });
  });
});
