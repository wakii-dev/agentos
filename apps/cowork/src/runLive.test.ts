/**
 * R-16 (spec teach-recorded-workflow-e2e): a shift watched live from Cowork —
 * the same state the Portal shows, and a sign-in box that closes on the
 * server's word whichever door pressed "Tôi đã đăng nhập".
 */
import { describe, expect, it } from "vitest";

import {
  type RunLiveEvent,
  type RunLiveState,
  applyRunEvent,
  emptyRun,
  mapProgress,
  markResumeSent,
  readRunEvent,
  remainingLabel,
  summaryCard,
  summaryRecovery,
} from "./runLive";
import { parseSseEvents, type SseEvent } from "./sseEvents";

/** One frame exactly as `drain_subscription` writes it: the ADR-0005 envelope. */
function frame(id: number, event: string, data: Record<string, unknown>): SseEvent {
  return { id: String(id), event, data: JSON.stringify({ event, data, ts: "2026-10-22T00:00:00Z" }) };
}

function fold(...frames: SseEvent[]): RunLiveState {
  return frames
    .map(readRunEvent)
    .filter((e): e is RunLiveEvent => e !== null)
    .reduce(applyRunEvent, emptyRun("run_1"));
}

const DN_WAIT = { step_id: "fetch_0", origin: "https://portal.example", profile_mode: "isolated", profile_key: "a".repeat(64), row_label: "Đà Nẵng", job_id: "ej_7" };

describe("readRunEvent", () => {
  it("reads the three contract kinds and the store's run events off the wire", () => {
    const wire = `id: 3\nevent: map_item\ndata: ${JSON.stringify({ event: "map_item", data: { step_id: "fetch_0", index: 1, total: 3, status: "running", row_label: "Đà Nẵng" } })}\n\n: ping\n\n`;
    const [sse] = parseSseEvents(wire).events;
    expect(sse && readRunEvent(sse)).toMatchObject({ kind: "map_item", data: { index: 1, total: 3 } });
    expect(readRunEvent(frame(4, "run.awaiting_login", {}))).toEqual({ kind: "phase", phase: "awaiting_login" });
    expect(readRunEvent(frame(5, "run.login_resolved", { task_id: "t" }))).toEqual({ kind: "login_resolved", stepId: null });
    expect(readRunEvent(frame(6, "step.succeeded", { step_id: "fetch_0" }))).toEqual({ kind: "step", stepId: "fetch_0" });
  });

  it("drops malformed contract frames instead of drawing half a row", () => {
    expect(readRunEvent(frame(1, "map_item", { step_id: "m", index: 0, total: 2, status: "exploded" }))).toBeNull();
    expect(readRunEvent(frame(1, "awaiting_login", { step_id: "m", profile_mode: "default" }))).toBeNull();
    expect(readRunEvent(frame(1, "run.teleported", {}))).toBeNull();
    expect(readRunEvent({ id: "1", event: "map_item", data: "not json" })).toBeNull();
  });
});

describe("map items i/N", () => {
  it("shows each row's label and status", () => {
    const state = fold(
      frame(1, "map_item", { step_id: "fetch_0", index: 0, total: 3, status: "pending", row_label: "Hà Nội" }),
      frame(2, "map_item", { step_id: "fetch_0", index: 0, total: 3, status: "ok" }),
      frame(3, "map_item", { step_id: "fetch_0", index: 1, total: 3, status: "account_mismatch", row_label: "Đà Nẵng" }),
    );
    expect(state.maps.fetch_0?.total).toBe(3);
    // The label given once is kept when a later frame omits it.
    expect(state.maps.fetch_0?.items[0]).toEqual({ status: "ok", rowLabel: "Hà Nội" });
    expect(state.maps.fetch_0?.items[1]?.status).toBe("account_mismatch");
  });
});

describe("the per-row sign-in box", () => {
  it("opens on awaiting_login with the row label and profile", () => {
    const state = fold(frame(1, "awaiting_login", DN_WAIT));
    expect(state.phase).toBe("awaiting_login");
    expect(state.logins).toHaveLength(1);
    expect(state.logins[0]).toMatchObject({ row_label: "Đà Nẵng", profile_mode: "isolated", resumeSent: false });
  });

  it("closes when the Portal resumed it (run.login_resolved arrives here too)", () => {
    const state = fold(frame(1, "awaiting_login", DN_WAIT), frame(2, "run.login_resolved", {}));
    expect(state.logins).toEqual([]);
  });

  it("run.login_resolved naming a step closes only that step's box (review UI-8)", () => {
    const state = fold(
      frame(1, "awaiting_login", DN_WAIT),
      frame(2, "awaiting_login", { ...DN_WAIT, step_id: "bi_1", row_label: null }),
      frame(3, "run.login_resolved", { step_id: "bi_1" }),
    );
    expect(state.logins.map((w) => w.step_id)).toEqual([DN_WAIT.step_id]);
  });

  it("closes when its row moves on, and only that row", () => {
    const state = fold(
      frame(1, "awaiting_login", DN_WAIT),
      frame(2, "awaiting_login", { ...DN_WAIT, row_label: "HCM", job_id: "ej_8" }),
      frame(3, "map_item", { step_id: "fetch_0", index: 1, total: 3, status: "running", row_label: "Đà Nẵng" }),
    );
    expect(state.logins.map((w) => w.row_label)).toEqual(["HCM"]);
  });

  it("does not duplicate a box when the wait is announced again", () => {
    expect(fold(frame(1, "awaiting_login", DN_WAIT), frame(2, "awaiting_login", DN_WAIT)).logins).toHaveLength(1);
  });

  it("says this door's resume was sent until the server closes the box", () => {
    const state = markResumeSent(fold(frame(1, "awaiting_login", DN_WAIT)), DN_WAIT as never);
    expect(state.logins[0]?.resumeSent).toBe(true);
  });

  it("closes every box when the shift ends", () => {
    expect(fold(frame(1, "awaiting_login", DN_WAIT), frame(2, "run.failed", {})).logins).toEqual([]);
  });
});

describe("run_result", () => {
  it("records that the summary is ready", () => {
    expect(fold(frame(9, "run_result", { run_id: "run_1", narrative_status: "verified" })).result).toEqual({
      run_id: "run_1",
      narrative_status: "verified",
    });
  });

  it("builds the card from the summary and never carries an unverified narrative", () => {
    const summary = { run_id: "run_1", created_at: "x", numbers: { counts: { matched: 1204, mismatched: 7 } }, narrative: "khớp 1204", narrative_status: "held", artifacts: [] };
    expect(summaryCard(summary)).toMatchObject({ card: "run_result", narrative: null, narrative_status: "held" });
    expect(summaryCard({ ...summary, narrative_status: "verified" })?.narrative).toBe("khớp 1204");
    expect(summaryCard({ run_id: "run_1" })).toBeNull();
  });

  it("carries a row-by-row run's diff and summary, and drops a card whose extras are malformed", () => {
    const base = { run_id: "run_1", created_at: "x", numbers: { counts: { result_rows: 2 } }, narrative: null, narrative_status: "none", artifacts: [] };
    const diff = [{ row_key: "r2", label: "Dòng 2", field: "Lượt thích", old: 10, new: 19, approx: false, note: "✅" }];
    const summary = { ok: 1, partial: 0, failed: 1, total: 2 };
    expect(summaryCard({ ...base, diff, summary })).toMatchObject({ card: "run_result", diff, summary });
    expect(summaryCard(base)).not.toHaveProperty("diff");
    expect(summaryCard({ ...base, diff: [{ row_key: "r2" }] })).toBeNull();
    expect(summaryCard({ ...base, summary: { ok: -1, partial: 0, failed: 0, total: 1 } })).toBeNull();
  });
});

describe("map progress x/N + remaining time (cowork-sheet-row-enrich TaskProgress)", () => {
  const at = (id: number, iso: string, data: Record<string, unknown>): SseEvent => ({
    id: String(id), event: "map_item", data: JSON.stringify({ event: "map_item", data, ts: iso }),
  });
  const item = (index: number, status: string) => ({ step_id: "read_0", index, total: 10, status });

  it("keeps the server clock of the map's frames and estimates from finished rows", () => {
    const state = fold(
      at(1, "2026-10-25T08:00:00Z", item(0, "running")),
      at(2, "2026-10-25T08:00:30Z", item(0, "ok")),
      at(3, "2026-10-25T08:01:00Z", item(1, "failed")),
      at(4, "2026-10-25T08:01:00Z", item(2, "running")),
    );
    const map = state.maps.read_0!;
    expect(map.firstAt).toBe(Date.parse("2026-10-25T08:00:00Z"));
    expect(map.lastAt).toBe(Date.parse("2026-10-25T08:01:00Z"));
    expect(mapProgress(map)).toEqual({ total: 10, done: 2, ok: 1, failed: 1, current: 3, remainingSeconds: 240 });
  });

  it("says nothing about time before two rows finished, or without a clock", () => {
    const one = fold(at(1, "2026-10-25T08:00:00Z", item(0, "ok")), at(2, "2026-10-25T08:00:30Z", item(1, "running")));
    expect(mapProgress(one.maps.read_0!).remainingSeconds).toBeNull();
    const noTs = fold(frame(1, "map_item", item(0, "ok")), frame(2, "map_item", item(1, "ok")));
    expect(mapProgress(noTs.maps.read_0!).remainingSeconds).toBeNull();
    expect(mapProgress(noTs.maps.read_0!).current).toBe(3);
  });

  it("all rows finished ⇒ no current row, no estimate", () => {
    const done = { total: 1, items: { 0: { status: "ok" as const, rowLabel: null } } };
    expect(mapProgress(done)).toMatchObject({ done: 1, current: null, remainingSeconds: null });
  });

  it("remainingLabel speaks minutes and hours, never seconds", () => {
    expect(remainingLabel(20)).toBe("còn chưa tới 1 phút");
    expect(remainingLabel(61)).toBe("còn khoảng 2 phút");
    expect(remainingLabel(1680)).toBe("còn khoảng 28 phút");
    expect(remainingLabel(3600)).toBe("còn khoảng 1 giờ");
    expect(remainingLabel(4500)).toBe("còn khoảng 1 giờ 15 phút");
  });
});

describe("summary recovery", () => {
  it("reads the summary's error_recovery card through the card guard (R-9 after the relay)", () => {
    const recovery = {
      card: "error_recovery", run_id: "run_1", title: "Một số dòng chưa đọc được", reason_text: "1/2 dòng.",
      failed_rows: 1, actions: [{ id: "sheet_read:retry:run_1", label: "Thử lại các dòng lỗi", kind: "retry_failed" }],
    };
    const base = { run_id: "run_1", created_at: "x", numbers: { counts: {} }, narrative: null, narrative_status: "none", artifacts: [] };
    expect(summaryRecovery({ ...base, recovery })).toEqual(recovery);
    expect(summaryRecovery(base)).toBeNull();
    expect(summaryRecovery(null)).toBeNull();
    expect(summaryRecovery({ ...base, recovery: { ...recovery, actions: [{ id: "x", label: "x", kind: "nope" }] } })).toBeNull();
    expect(summaryRecovery({ ...base, recovery: { ...recovery, card: "run_result" } })).toBeNull();
  });
});
