/**
 * Reducer phiên dạy việc — luật hợp nhất (spec v3-teach-byot O-1 · O-2, INV-1 §3.4).
 *
 * Mỗi test dưới đây đỏ khi gỡ đúng một luật trong `teachReducer`:
 *   • gộp mảnh chữ vào MỘT lượt đang stream (gỡ `appendDelta` ⇒ nhiều bong bóng rời);
 *   • `HYDRATE` không xoá lượt đang stream (gỡ nhánh `streaming` ⇒ mất câu đang chảy);
 *   • bản nháp đổi ⇒ phán quyết chạy thử cũ bị đánh dấu hết hiệu lực (gỡ ⇒ xanh cũ
 *     vẫn mở được kích hoạt — đúng loại silent-wrong §0 cấm);
 *   • lượt lỗi thì bỏ câu nửa vời (gỡ ⇒ câu một nửa nằm lại như thể là trả lời);
 *   • nạp lại cùng một slot thì THAY THẾ thẻ xem trước (gỡ ⇒ nhân đôi).
 */
import { describe, expect, it } from "vitest";
import {
  initialTeachState, teachReducer, type TeachState,
} from "@/components/teach/teachReducer";
import type { TeachDraft, TeachSamplePreview } from "@/lib/teachApi";

function draftOf(partial: Partial<TeachDraft> = {}): TeachDraft {
  return { session_id: "sess_1", name: "Đối soát sổ phụ", ...partial };
}

function sample(slot: string, filename: string): TeachSamplePreview {
  return { slot, filename, columns: ["Ngày", "Số tiền"], rows: [{ "Ngày": "01/10", "Số tiền": 1000 }] };
}

function reduce(state: TeachState, ...actions: Parameters<typeof teachReducer>[1][]): TeachState {
  return actions.reduce((acc, action) => teachReducer(acc, action), state);
}

describe("teachReducer — một lượt hội thoại", () => {
  it("gộp các mảnh chữ vào MỘT lượt đang stream rồi chốt bằng câu cuối", () => {
    const after = reduce(
      initialTeachState,
      { type: "TURN_SENT", message: "đối soát sổ phụ MB với Bravo" },
      { type: "DELTA", text: "Mình hiểu " },
      { type: "DELTA", text: "là đối soát." },
    );
    expect(after.turns).toHaveLength(2);
    expect(after.turns[0]).toMatchObject({ role: "user", content: "đối soát sổ phụ MB với Bravo" });
    expect(after.turns[1]).toMatchObject({ role: "assistant", content: "Mình hiểu là đối soát.", streaming: true });
    expect(after.sending).toBe(true);

    const done = teachReducer(after, {
      type: "TURN_DONE", reply: "Mình hiểu là đối soát.", suggestions: ["Ngưỡng lệch?"], turnId: "trn_1",
    });
    expect(done.sending).toBe(false);
    expect(done.turns).toHaveLength(2);
    expect(done.turns[1]).toMatchObject({ streaming: false, turn_id: "trn_1" });
    expect(done.suggestions).toEqual(["Ngưỡng lệch?"]);
  });

  it("lượt lỗi thì BỎ câu đang chảy, không để lại câu một nửa", () => {
    const after = reduce(
      initialTeachState,
      { type: "TURN_SENT", message: "xin chào" },
      { type: "DELTA", text: "Mình đang" },
      { type: "TURN_FAILED", message: "Cuộc trò chuyện bị gián đoạn — vui lòng thử lại." },
    );
    expect(after.sending).toBe(false);
    expect(after.turns).toHaveLength(1);
    expect(after.turns[0].role).toBe("user");
    expect(after.error).toContain("gián đoạn");
  });

  it("câu hỏi lại kết thúc lượt và giữ các lựa chọn trả lời nhanh", () => {
    const after = reduce(
      initialTeachState,
      { type: "TURN_SENT", message: "đối soát" },
      { type: "ASK_USER", question: "Khoá so khớp là cột nào?", options: ["Mã giao dịch", "Số tiền"], turnId: "trn_2" },
    );
    expect(after.sending).toBe(false);
    expect(after.pendingQuestion).toEqual({
      question: "Khoá so khớp là cột nào?",
      options: ["Mã giao dịch", "Số tiền"],
      turnId: "trn_2",
    });
  });
});

describe("teachReducer — bản nháp durable từ server", () => {
  it("HYDRATE lấy bản ghi hội thoại của server làm nguồn sự thật", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({
        chat_history: [
          { role: "user", content: "đối soát", turn_id: "trn_1" },
          { role: "assistant", content: "Đã hiểu.", turn_id: "trn_1" },
        ],
      }),
    });
    expect(after.sessionId).toBe("sess_1");
    expect(after.turns.map((turn) => turn.content)).toEqual(["đối soát", "Đã hiểu."]);
    expect(after.turns.every((turn) => turn.streaming === false)).toBe(true);
  });

  it("HYDRATE giữa lúc đang stream KHÔNG xoá câu đang chảy", () => {
    const streaming = reduce(
      initialTeachState,
      { type: "TURN_SENT", message: "đối soát" },
      { type: "DELTA", text: "Đang xem…" },
    );
    const after = teachReducer(streaming, {
      type: "HYDRATE",
      draft: draftOf({ chat_history: [{ role: "user", content: "đối soát", turn_id: "trn_1" }] }),
    });
    expect(after.turns.some((turn) => turn.streaming)).toBe(true);
    expect(after.turns[after.turns.length - 1].content).toBe("Đang xem…");
  });
});

describe("teachReducer — chạy thử không giữ 'xanh cũ'", () => {
  const withTrial = teachReducer(
    teachReducer(initialTeachState, { type: "HYDRATE", draft: draftOf() }),
    { type: "TRIAL_DONE", verdict: { overall_status: "pass", real_pass: true, results: [] } },
  );

  it("chạy thử xong thì không còn hết hiệu lực", () => {
    expect(withTrial.trial?.overall_status).toBe("pass");
    expect(withTrial.trialStale).toBe(false);
    expect(withTrial.trialRunning).toBe(false);
  });

  it("một lượt làm đổi bản nháp ⇒ phán quyết cũ hết hiệu lực", () => {
    const after = teachReducer(withTrial, { type: "DRAFT_CHANGED", turnId: "trn_9" });
    expect(after.trialStale).toBe(true);
    expect(after.undoTurnId).toBe("trn_9");
  });

  it("hoàn tác cũng làm phán quyết cũ hết hiệu lực", () => {
    const after = teachReducer(
      teachReducer(withTrial, { type: "DRAFT_CHANGED", turnId: "trn_9" }),
      { type: "UNDONE" },
    );
    expect(after.undoTurnId).toBeNull();
    expect(after.trialStale).toBe(true);
  });

  it("nạp thêm file mẫu cũng làm phán quyết cũ hết hiệu lực", () => {
    const after = teachReducer(withTrial, { type: "SAMPLE_ADDED", preview: sample("upload_1", "mb.xlsx") });
    expect(after.trialStale).toBe(true);
  });

  it("chạy thử lỗi thì báo lỗi và không đổi phán quyết cũ", () => {
    const after = reduce(
      withTrial,
      { type: "TRIAL_STARTED" },
      { type: "TRIAL_FAILED", message: "Không chạy thử được." },
    );
    expect(after.trialRunning).toBe(false);
    expect(after.trialError).toBe("Không chạy thử được.");
    expect(after.trial?.overall_status).toBe("pass");
  });
});

describe("teachReducer — file mẫu", () => {
  it("nạp lại cùng một slot thì THAY THẾ, không nhân đôi thẻ xem trước", () => {
    const after = reduce(
      initialTeachState,
      { type: "SAMPLE_ADDED", preview: sample("upload_1", "mb-cu.xlsx") },
      { type: "SAMPLE_ADDED", preview: sample("upload_1", "mb-moi.xlsx") },
      { type: "SAMPLE_ADDED", preview: sample("upload_2", "bravo.xlsx") },
    );
    expect(after.samples.map((item) => item.slot)).toEqual(["upload_1", "upload_2"]);
    expect(after.samples.find((item) => item.slot === "upload_1")?.filename).toBe("mb-moi.xlsx");
    expect(after.samples).toHaveLength(2);
  });

  it("cờ đang nạp bật/tắt theo hành động, không cần state riêng ngoài reducer", () => {
    const started = teachReducer(initialTeachState, { type: "UPLOAD_STARTED" });
    expect(started.uploading).toBe(true);
    expect(teachReducer(started, { type: "UPLOAD_ENDED" }).uploading).toBe(false);
  });
});
