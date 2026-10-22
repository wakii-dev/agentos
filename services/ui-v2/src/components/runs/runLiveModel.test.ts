import { describe, expect, it } from "vitest";
import { EMPTY_LIVE, applyRunFrame, mapRows, startRunEpoch, type RunLiveState } from "@/components/runs/runLiveModel";
import type { SseEvent } from "@/lib/sse";

/** Frame như `sse_drain` phát: `data` = envelope ADR-0005 `{event, data, ts}`, `id` = seq. */
const frame = (id: number, event: string, data: Record<string, unknown>): SseEvent =>
  ({ id: String(id), event, data: { event, data, ts: "2026-10-22T00:00:00Z" } });

function apply(frames: SseEvent[]): RunLiveState {
  return frames.reduce(applyRunFrame, EMPTY_LIVE);
}

describe("applyRunFrame", () => {
  it("map_item: lượt i/N theo (bước, index), nhãn dòng + trạng thái mới nhất", () => {
    const s = apply([
      frame(1, "map_item", { step_id: "map_0", index: 0, total: 3, status: "pending", row_label: "Hà Nội" }),
      frame(2, "map_item", { step_id: "map_0", index: 0, total: 3, status: "running", row_label: "Hà Nội" }),
      frame(3, "map_item", { step_id: "map_0", index: 1, total: 3, status: "account_mismatch", row_label: "Đà Nẵng" }),
    ]);
    const rows = mapRows(s.maps.map_0, "map_0");
    expect(rows.map((r) => [r.index, r.status, r.row_label ?? null])).toEqual([
      [0, "running", "Hà Nội"], [1, "account_mismatch", "Đà Nẵng"], [2, "pending", null],
    ]);
  });

  it("thứ tự theo seq: frame phát lại (seq ≤ seq cuối) sau khi nối lại bị bỏ", () => {
    const s1 = apply([
      frame(5, "map_item", { step_id: "m", index: 0, total: 1, status: "ok" }),
      frame(4, "map_item", { step_id: "m", index: 0, total: 1, status: "running" }),
      frame(5, "map_item", { step_id: "m", index: 0, total: 1, status: "running" }),
    ]);
    expect(s1.maps.m.items[0].status).toBe("ok");
    expect(s1.lastSeq).toBe(5);
  });

  it("awaiting_login mở ô chờ theo (bước, hồ sơ); đóng khi bước chạy tiếp hoặc run.login_resolved", () => {
    const wait = { step_id: "fetch_0__device_1", origin: "https://p.example", profile_mode: "isolated", profile_key: "ab", job_id: "j1", row_label: "Đà Nẵng" };
    let s = apply([frame(1, "awaiting_login", wait), frame(2, "awaiting_login", wait)]);
    expect(s.waits).toHaveLength(1);
    s = applyRunFrame(s, frame(3, "map_item", { step_id: "map_0", index: 1, total: 3, status: "awaiting_login", child_step_id: "fetch_0__device_1" }));
    expect(s.waits).toHaveLength(1);
    s = applyRunFrame(s, frame(4, "map_item", { step_id: "map_0", index: 1, total: 3, status: "running", child_step_id: "fetch_0__device_1" }));
    expect(s.waits).toHaveLength(0);
    s = applyRunFrame(s, frame(5, "awaiting_login", { ...wait, step_id: "bi" }));
    s = applyRunFrame(s, frame(6, "run.login_resolved", { task_id: "t" }));
    expect(s.waits).toHaveLength(0);
  });

  it("run_result ⇒ có tóm tắt; frame lạ / hỏng không ném", () => {
    const s = apply([
      frame(1, "run_result", { run_id: "r1", narrative_status: "held" }),
      { id: "2", event: "message", data: "not-json" },
      frame(3, "something.else", {}),
    ]);
    expect(s.result).toEqual({ run_id: "r1", narrative_status: "held" });
    expect(s.lastSeq).toBe(3);
  });

  it("UI-1: kết nối mới (pod khác / API khởi động lại) phát id NHỎ hơn ⇒ frame vẫn được áp", () => {
    let s = apply([frame(57, "map_item", { step_id: "m", index: 0, total: 2, status: "running" })]);
    s = startRunEpoch(s);
    s = applyRunFrame(s, frame(3, "awaiting_login", { step_id: "c", origin: "https://p.example", profile_mode: "default", job_id: "j" }));
    s = applyRunFrame(s, frame(4, "map_item", { step_id: "m", index: 1, total: 2, status: "ok" }));
    expect(s.waits.map((w) => w.step_id)).toEqual(["c"]);
    expect(s.maps.m.items[1].status).toBe("ok");
    expect(s.maps.m.items[0].status).toBe("running"); // trạng thái đã dựng được giữ qua kỳ
    // Trong cùng kỳ vẫn bỏ frame phát lại.
    s = applyRunFrame(s, frame(4, "map_item", { step_id: "m", index: 1, total: 2, status: "failed" }));
    expect(s.maps.m.items[1].status).toBe("ok");
  });

  it("UI-8: run.login_resolved có step_id ⇒ chỉ đóng ô của bước đó", () => {
    const w = (step_id: string) => frame(1, "awaiting_login", { step_id, origin: "https://p.example", profile_mode: "isolated" });
    let s = applyRunFrame(apply([w("a")]), { ...w("b"), id: "2" });
    s = applyRunFrame(s, frame(3, "run.login_resolved", { task_id: "t", step_id: "a" }));
    expect(s.waits.map((x) => x.step_id)).toEqual(["b"]);
  });
});
