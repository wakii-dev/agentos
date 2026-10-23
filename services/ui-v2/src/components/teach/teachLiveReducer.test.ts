/**
 * Sự kiện sống của phiên dạy → `teachReducer` (spec `teach-recorded-workflow-e2e` R-1 · D-13).
 *
 * Luật chốt ở đây (mỗi test đỏ khi gỡ luật tương ứng trong `teachLiveReducer`):
 *   • lượt chat của cửa kia hiện ra, không nhân đôi (khử trùng `turn_id` + `role`);
 *   • lượt của CHÍNH cửa này đang chạy không bị thêm bản thứ hai;
 *   • sự kiện cũ (seq ≤ seq đã áp) không đụng chat/bản nháp;
 *   • bản nháp mới hơn ⇒ xin nạp lại; 409 ⇒ xin nạp lại;
 *   • bản ghi đổi ⇒ nạp lại + chạy thử quy trình hết hiệu lực;
 *   • `test_replay.*` dựng con trỏ chạy thử, kể cả từ sự kiện cũ — nhưng sự kiện cũ không
 *     làm chạy thử quy trình hết hiệu lực.
 */
import { describe, expect, it } from "vitest";
import { initialTeachState, teachReducer, type TeachState } from "@/components/teach/teachReducer";
import type { TeachSessionEvent } from "@/lib/teachEventsApi";
import type { TeachDraft } from "@/lib/teachApi";

const DRAFT: TeachDraft = {
  session_id: "ts_1", draft_version: 4, last_event_seq: 10,
  chat_history: [{ role: "user", content: "xin chào", turn_id: "t1" }],
};

function hydrated(patch: Partial<TeachState> = {}): TeachState {
  return { ...teachReducer(initialTeachState, { type: "HYDRATE", draft: DRAFT }), ...patch };
}

function event(seq: number, kind: TeachSessionEvent["kind"], payload: Record<string, unknown>): TeachSessionEvent {
  return { seq, kind, at: null, door: "cowork", payload };
}

const live = (state: TeachState, e: TeachSessionEvent) => teachReducer(state, { type: "LIVE_EVENT", event: e });

describe("teachLiveReducer — chat_turn", () => {
  it("HYDRATE dời seq đã áp lên last_event_seq của bản nháp", () => {
    expect(hydrated().sync.lastSeq).toBe(10);
  });

  it("lượt chat mới của cửa kia ⇒ nạp lại hội thoại, KHÔNG vẽ payload đã che (review UI-4)", () => {
    const base = hydrated();
    const once = live(base, event(11, "chat_turn", { turn_id: "t2", role: "user", content: "gõ ở Cowork [EMAIL]" }));
    expect(once.turns.map((t) => t.content)).toEqual(["xin chào"]);
    expect(once.sync.reloadNonce).toBe(base.sync.reloadNonce + 1);
    expect(once.sync.lastSeq).toBe(11);
    // Lượt đã có (sau HYDRATE) ⇒ không nạp lại lần nữa.
    const known = live(base, event(12, "chat_turn", { turn_id: "t1", role: "user", content: "xin chào" }));
    expect(known.sync.reloadNonce).toBe(base.sync.reloadNonce);
  });

  it("sự kiện cũ (seq ≤ seq đã áp) không đụng hội thoại", () => {
    const state = live(hydrated(), event(9, "chat_turn", { turn_id: "old", role: "assistant", content: "cũ" }));
    expect(state.turns).toHaveLength(1);
  });

  it("lượt của chính cửa này đang chạy: câu người dùng được gắn mã, câu trả lời không bị nhân đôi", () => {
    let state = teachReducer(hydrated(), { type: "TURN_SENT", message: "câu của tôi" });
    state = teachReducer(state, { type: "DELTA", text: "đang trả lời" });
    state = live(state, event(11, "chat_turn", { turn_id: "t9", role: "user", content: "câu của tôi" }));
    state = live(state, event(12, "chat_turn", { turn_id: "t9", role: "assistant", content: "đang trả lời xong" }));
    expect(state.turns.map((t) => [t.role, t.turn_id ?? null])).toEqual([
      ["user", "t1"], ["user", "t9"], ["assistant", null],
    ]);
  });

  it("thẻ đi kèm lượt (run_result) mới ⇒ nạp lại để đọc thẻ chưa che", () => {
    const card = { card: "run_result", run_id: "run_1" };
    const base = hydrated();
    const state = live(base, event(11, "chat_turn", { turn_id: "run_result:run_1:verified", role: "assistant", content: "Xong", phase: "run_result", card }));
    expect(state.sync.reloadNonce).toBe(base.sync.reloadNonce + 1);
  });
});

describe("teachLiveReducer — bản nháp và bản ghi", () => {
  it("draft_patch mới hơn bản đang giữ ⇒ xin nạp lại; cũ/bằng ⇒ không", () => {
    const base = hydrated();
    expect(live(base, event(11, "draft_patch", { draft_version: 5 })).sync.reloadNonce).toBe(base.sync.reloadNonce + 1);
    expect(live(base, event(11, "draft_patch", { draft_version: 4 })).sync.reloadNonce).toBe(base.sync.reloadNonce);
  });

  it("409 draft_version_stale ⇒ xin nạp lại", () => {
    const base = hydrated();
    expect(teachReducer(base, { type: "LIVE_DRAFT_STALE" }).sync.reloadNonce).toBe(base.sync.reloadNonce + 1);
  });

  it("recording.saved ⇒ nạp lại bản nháp + bản ghi, chạy thử quy trình hết hiệu lực", () => {
    const base = hydrated({ trial: { overall_status: "pass" }, trialStale: false });
    const next = live(base, event(11, "recording.saved", { recording_id: "rec_2", version: 2, step_key: "s1" }));
    expect(next.sync.recordingsNonce).toBe(base.sync.recordingsNonce + 1);
    expect(next.sync.reloadNonce).toBe(base.sync.reloadNonce + 1);
    expect(next.trialStale).toBe(true);
  });
});

describe("teachLiveReducer — test_replay.*", () => {
  it("sự kiện cũ dựng lại con trỏ chạy thử nhưng KHÔNG làm chạy thử quy trình hết hiệu lực", () => {
    const base = hydrated({ trial: { overall_status: "pass" }, trialStale: false });
    const next = live(base, event(5, "test_replay.done", { test_replay_id: "etr_1", step_key: "s1", verdict: "pass" }));
    expect(next.device.tests.s1).toMatchObject({ testReplayId: "etr_1", verdict: "pass" });
    expect(next.trialStale).toBe(false);
    expect(next.sync.lastSeq).toBe(10);
  });

  it("lần thử vừa ĐẠT (sự kiện mới) ⇒ chạy thử quy trình phải chạy lại", () => {
    const base = hydrated({ trial: { overall_status: "simulated" }, trialStale: false });
    const started = live(base, event(11, "test_replay.started", { test_replay_id: "etr_2", step_key: "s1", verdict: "pending" }));
    expect(started.trialStale).toBe(false);
    const done = live(started, event(12, "test_replay.done", { test_replay_id: "etr_2", step_key: "s1", verdict: "pass" }));
    expect(done.device.tests.s1.verdict).toBe("pass");
    expect(done.trialStale).toBe(true);
  });

  it("sự kiện cũ không đè lần thử mới hơn", () => {
    let state = live(hydrated(), event(12, "test_replay.started", { test_replay_id: "etr_new", step_key: "s1", verdict: "pending" }));
    state = live(state, event(3, "test_replay.done", { test_replay_id: "etr_old", step_key: "s1", verdict: "fail" }));
    expect(state.device.tests.s1.testReplayId).toBe("etr_new");
  });
});

describe("teachLiveReducer — ngắt đồng bộ (review UI-7)", () => {
  it("LIVE_CLOSED ghi lý do vào sync ⇒ trang nói ra thay vì im lặng", () => {
    const state = teachReducer(hydrated(), { type: "LIVE_CLOSED", reason: "http_401" });
    expect(state.sync.closed).toBe("http_401");
  });
});
