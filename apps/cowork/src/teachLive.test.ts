/**
 * R-1 (spec teach-recorded-workflow-e2e): one session, two doors — the pure
 * decisions behind the Cowork side. Each test is red when its rule is removed.
 */
import { describe, expect, it } from "vitest";

import { parseSseEvents } from "./sseEvents";
import {
  EMPTY_TEACH,
  type TeachLiveAction,
  type TeachLiveState,
  type TeachSessionEvent,
  readTeachDetail,
  readTeachEvent,
  readTeachOpen,
  readTeachSessionPage,
  teachLiveReducer,
  visibleLines,
} from "./teachLive";

const DETAIL = {
  ok: true,
  data: {
    session_id: "ts_7f3a",
    name: "Đối chiếu file kỳ",
    phase: "orchestrate",
    status: "draft",
    draft_version: 4,
    last_event_seq: 10,
    chat_history: [
      { role: "user", content: "tải hoá đơn 3 chi nhánh", turn_id: "t1", phase: "recruit", ts: "x" },
      { role: "assistant", content: "em đề xuất 8 bước", turn_id: "t1", phase: "recruit", ts: "x" },
    ],
  },
};

function hydrated(): TeachLiveState {
  const detail = readTeachDetail(DETAIL);
  if (!detail) throw new Error("fixture");
  return teachLiveReducer(EMPTY_TEACH, { type: "hydrate", detail });
}

function chatTurn(seq: number, role: "user" | "assistant", content: string, door: "portal" | "cowork" | "server", turn = `t${seq}`): TeachSessionEvent {
  return { seq, kind: "chat_turn", at: "2026-10-22T00:00:00Z", door, payload: { turn_id: turn, role, content, phase: "orchestrate" } };
}

const run = (state: TeachLiveState, ...actions: TeachLiveAction[]) => actions.reduce(teachLiveReducer, state);

describe("hydrate", () => {
  it("draws the stored conversation and resumes from last_event_seq", () => {
    const state = hydrated();
    expect(state.lastSeq).toBe(10);
    expect(state.draftVersion).toBe(4);
    expect(visibleLines(state).map((l) => [l.who, l.text])).toEqual([
      ["me", "tải hoá đơn 3 chi nhánh"],
      ["tim", "em đề xuất 8 bước"],
    ]);
  });

  it("rejects an envelope without the versions two doors need", () => {
    expect(readTeachDetail({ ok: true, data: { session_id: "ts_1" } })).toBeNull();
    expect(readTeachDetail({ ok: true, data: { session_id: "../x", draft_version: 1, last_event_seq: 0 } })).toBeNull();
  });
});

describe("events from the other door", () => {
  it("shows a turn typed in the Portal", () => {
    const state = run(hydrated(), { type: "event", event: chatTurn(11, "user", "thêm cột mã CN", "portal") });
    expect(visibleLines(state).at(-1)).toMatchObject({ who: "me", text: "thêm cột mã CN" });
    expect(state.lastSeq).toBe(11);
  });

  it("applies a replayed event once (Last-Event-ID may repeat, never skip)", () => {
    const once = run(hydrated(), { type: "event", event: chatTurn(11, "user", "a", "portal") });
    const twice = run(once, { type: "event", event: chatTurn(11, "user", "a", "portal") });
    expect(visibleLines(twice)).toHaveLength(3);
    // An event at or below the hydrated seq is already in the state.
    const old = run(hydrated(), { type: "event", event: chatTurn(9, "user", "cũ", "portal") });
    expect(visibleLines(old)).toHaveLength(2);
  });

  it("asks for a reload on a draft change and keeps the newest version", () => {
    const state = run(hydrated(), {
      type: "event",
      event: { seq: 11, kind: "draft_patch", at: "x", door: "portal", payload: { draft_version: 5, changed: ["team_proposal"] } },
    });
    expect(state.reloadTick).toBe(1);
    expect(state.draftVersion).toBe(5);
  });

  it("tracks the latest test replay of each machine step", () => {
    const state = run(hydrated(), {
      type: "event",
      event: { seq: 11, kind: "test_replay.done", at: "x", door: "server", payload: { test_replay_id: "etr_1a2b3c4d", step_key: "fetch_0", verdict: "fail" } },
    });
    expect(state.testReplays.fetch_0).toEqual({ id: "etr_1a2b3c4d", verdict: "fail" });
  });
});

describe("this door's own turn", () => {
  it("is shown at once and exactly once after the server stores it", () => {
    let state = run(hydrated(), { type: "sent", text: "chạy mùng 3" }, { type: "delta", text: "Dạ " }, { type: "delta", text: "em đặt lịch" });
    expect(visibleLines(state).slice(-2).map((l) => l.text)).toEqual(["chạy mùng 3", "Dạ em đặt lịch"]);
    state = run(state, { type: "event", event: chatTurn(11, "user", "chạy mùng 3", "cowork") });
    expect(visibleLines(state).filter((l) => l.text === "chạy mùng 3")).toHaveLength(1);
    state = run(state, { type: "event", event: chatTurn(12, "assistant", "Dạ em đặt lịch", "server", "t11") }, { type: "stream_end" });
    expect(visibleLines(state).filter((l) => l.text === "Dạ em đặt lịch")).toHaveLength(1);
  });

  it("keeps the streamed answer until its stored turn arrives (no gap)", () => {
    let state = run(hydrated(), { type: "sent", text: "x" }, { type: "delta", text: "đang trả lời" }, { type: "stream_end" });
    expect(visibleLines(state).at(-1)?.text).toBe("đang trả lời");
    state = run(state, { type: "event", event: chatTurn(11, "assistant", "đang trả lời", "server") });
    expect(visibleLines(state).filter((l) => l.text === "đang trả lời")).toHaveLength(1);
  });

  it("matches its own turn by text when the door header did not arrive", () => {
    const state = run(hydrated(), { type: "sent", text: "abc" }, { type: "event", event: chatTurn(11, "user", "abc", "server") });
    expect(state.pendingMine).toEqual([]);
  });

  it("drops a turn that never reached the server", () => {
    const state = run(hydrated(), { type: "sent", text: "lỗi mạng" }, { type: "send_failed" });
    expect(visibleLines(state).some((l) => l.text === "lỗi mạng")).toBe(false);
  });
});

describe("cards on stored turns", () => {
  it("carries a run_result card, and refuses one that ships an unverified narrative", () => {
    const card = { card: "run_result", run_id: "run_1", numbers: { counts: { matched: 3 } }, narrative: null, narrative_status: "held", artifacts: [] };
    let state = run(hydrated(), { type: "event", event: { ...chatTurn(11, "assistant", "Xong", "server"), payload: { turn_id: "t11", role: "assistant", content: "Xong", card } } });
    expect(visibleLines(state).at(-1)?.card?.run_id).toBe("run_1");
    const leaked = { ...card, narrative: "khớp 4" };
    state = run(hydrated(), { type: "event", event: { ...chatTurn(11, "assistant", "Xong", "server"), payload: { turn_id: "t11", role: "assistant", content: "Xong", card: leaked } } });
    expect(visibleLines(state).at(-1)?.card).toBeNull();
  });
});

describe("readers", () => {
  it("reads a teach event frame off the wire", () => {
    const wire = 'id: 12\nevent: chat_turn\ndata: {"seq":12,"kind":"chat_turn","at":"x","door":"portal","payload":{"turn_id":"t","role":"user","content":"hi"}}\n\n';
    const [sse] = parseSseEvents(wire).events;
    expect(sse && readTeachEvent(sse)?.seq).toBe(12);
    expect(readTeachEvent({ id: "1", event: "x", data: '{"seq":1,"kind":"other","payload":{}}' })).toBeNull();
  });

  it("only opens a link whose id is opaque", () => {
    expect(readTeachOpen({ session_id: "ts_7f3a" })).toEqual({ sessionId: "ts_7f3a" });
    expect(readTeachOpen({ session_id: "../etc" })).toBeNull();
    expect(readTeachOpen({ error: "invalid_id" })).toEqual({ refused: "invalid_id" });
  });

  it("lists only usable sessions", () => {
    const rows = readTeachSessionPage({ ok: true, data: [{ session_id: "ts_1", name: "A", phase: "recruit", status: "draft", skill_count: 0 }, { name: "no id" }] });
    expect(rows.map((r) => r.session_id)).toEqual(["ts_1"]);
  });
});

describe("câu hỏi còn chờ trong luồng chat (cowork-teach-ux-3 A)", () => {
  function withDraft(data: Record<string, unknown>): TeachLiveState {
    const detail = readTeachDetail({
      ok: true,
      data: {
        session_id: "ts_1", name: "V", phase: "recruit", status: "draft",
        draft_version: 1, last_event_seq: 0, chat_history: [],
        ...data,
      },
    });
    if (!detail) throw new Error("fixture");
    return teachLiveReducer(EMPTY_TEACH, { type: "hydrate", detail });
  }

  it("KHÔNG còn bóng tóm tắt 'Em hiểu việc' (đã bỏ — chỉ hiện ở chat khi cần hỏi)", () => {
    const lines = visibleLines(withDraft({ analysis: { summary: "Mỗi sáng đối soát sổ phụ MB" } }));
    expect(lines.some((l) => l.text.includes("Em hiểu việc"))).toBe(false);
    // Chỉ summary, không câu hỏi ⇒ không có bóng trợ lý dẫn xuất nào.
    expect(lines.filter((l) => l.kind === "question")).toHaveLength(0);
  });

  it("chỉ rule_question CHẶN là bóng câu hỏi tô màu; clarification là bóng thường (ghi chú)", () => {
    const lines = visibleLines(withDraft({
      analysis: { summary: "X", clarification_needed: ["Ngân hàng nào?"] },
      team_proposal: { rule_questions: [{ question: "Áp lên cột nào?", blocking: true }] },
    }));
    const questions = lines.filter((l) => l.kind === "question");
    expect(questions.map((q) => q.text)).toEqual(["Áp lên cột nào?"]);
    expect(questions.every((q) => q.who === "tim")).toBe(true);
    const note = lines.find((l) => l.text === "Ngân hàng nào?");
    expect(note?.who).toBe("tim");
    expect(note?.kind).toBeUndefined();
    expect(note?.key).toBe("note:Ngân hàng nào?");
    // Câu hỏi chặn nằm SAU ghi chú (gần ô soạn tin nhất).
    expect(lines.indexOf(note!)).toBeLessThan(lines.indexOf(questions[0]));
  });

  it("chỉ có clarification → KHÔNG có bóng cảnh báo nào", () => {
    const lines = visibleLines(withDraft({
      analysis: { summary: "", clarification_needed: ["Định dạng ngày DD/MM/YYYY?"] },
    }));
    expect(lines.filter((l) => l.kind === "question")).toHaveLength(0);
    expect(lines.map((l) => l.text)).toEqual(["Định dạng ngày DD/MM/YYYY?"]);
  });

  it("re-hydrate cùng câu hỏi/ghi chú không nhân đôi (key theo nội dung)", () => {
    const d = {
      analysis: { summary: "", clarification_needed: ["N?"] },
      team_proposal: { rule_questions: [{ question: "Q?", blocking: true }] },
    };
    const once = visibleLines(withDraft(d));
    const twice = visibleLines(withDraft(d));
    expect(once).toHaveLength(2);
    expect(twice.map((l) => l.key)).toEqual(once.map((l) => l.key));
  });

  it("rule_question ghi chú (blocking:false) hoặc câu danh sách (map_step_id) KHÔNG thành bóng chặn", () => {
    const lines = visibleLines(withDraft({
      team_proposal: { rule_questions: [
        { question: "Ghi chú", blocking: false },
        { question: "Danh sách", blocking: true, map_step_id: "s1" },
      ] },
    }));
    expect(lines.filter((l) => l.kind === "question")).toHaveLength(0);
  });
});
