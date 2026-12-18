/**
 * Khối việc (spec cowork-chat-sessions R-2/R-3/R-4): one block per task, placed
 * where its turn stands; waiting notices once, in place; a result only summarised
 * in the chat; no technical id outside "Chi tiết"; a late run still flips its
 * block to done. Driven through the real chat hook with a fake transport speaking
 * the wire frames, and the host mocked at its one door.
 */
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CARD_FRAME_TYPE, type Transport } from "../api";
import type { RunResultCard, RunStatusCard, WorkPlanCard } from "../cards";
import type { StreamChunk, StreamEnd } from "../ipc";
import { SAMPLES } from "../test/samples";
import { ChatPanel } from "./ChatPanel";
import { RunLivePanel } from "./RunLivePanel";
import { RunResultView } from "./RunResultView";
import { TaskBlock } from "./TaskBlock";
import { groupTasks } from "./TaskBlockGroups";
import { type CoworkChat, type Turn, useCoworkChat } from "./useCoworkChat";
import { planConfirm } from "./WorkPlanView";

const bus: { chunk: ((c: StreamChunk) => void)[]; end: ((e: StreamEnd) => void)[] } = { chunk: [], end: [] };
const host = vi.hoisted(() => ({
  desktop: false,
  runsSubscribe: vi.fn(),
  runSummaryGet: vi.fn(),
  runActivityGet: vi.fn((_run: string): Promise<unknown> => Promise.resolve({ text: "" })),
  deviceJobRetry: vi.fn(),
  artifactDownloadUrl: vi.fn(),
  profileDelete: vi.fn(),
}));

vi.mock("../ipc", () => ({
  ...host,
  isDesktopHost: () => host.desktop,
  onFilesDropped: () => Promise.resolve(() => {}),
  onStreamChunk: (handler: (c: StreamChunk) => void) => {
    bus.chunk.push(handler);
    return Promise.resolve(() => void (bus.chunk = bus.chunk.filter((h) => h !== handler)));
  },
  onStreamEnd: (handler: (e: StreamEnd) => void) => {
    bus.end.push(handler);
    return Promise.resolve(() => void (bus.end = bus.end.filter((h) => h !== handler)));
  },
}));
vi.mock("../ipcSiteGrant", () => ({
  onSiteGrantDecided: () => Promise.resolve(() => {}),
  siteGrantReview: vi.fn(),
}));

const RUN = "run_d97b1c2e";
const plan = SAMPLES.work_plan as WorkPlanCard;
const status = (phase: RunStatusCard["phase"]): RunStatusCard => ({
  ...(SAMPLES.run_status as RunStatusCard), run_id: RUN, phase, step_id: "read_pages",
});
const result: RunResultCard = {
  card: "run_result", run_id: RUN, numbers: { counts: { result_rows: 3 } }, narrative: null,
  narrative_status: "none", artifacts: [{ artifact_id: 9, name: "ban-sao.xlsx" }],
  summary: { ok: 3, partial: 0, failed: 0, total: 3 },
  diff: [{ row_key: "r3", label: "Lượt thích", field: "likes", old: 10, new: 19, approx: false, note: "✅" }],
};

type Frame = Record<string, unknown>;
/** A transport whose n-th chat turn streams `turns[n]` (text + cards). */
function fakeTransport(turns: readonly { text: string; cards: readonly unknown[] }[]): Transport {
  let n = 0;
  return {
    decisionMode: "native_window",
    chat: async (_body: unknown, _key: unknown, onFrame: (f: Frame) => void) => {
      const turn = turns[n++] ?? { text: "", cards: [] };
      onFrame({ type: "text-delta", id: "t", delta: turn.text });
      for (const data of turn.cards) onFrame({ type: CARD_FRAME_TYPE, data });
    },
    runEvents: vi.fn(), approvals: vi.fn(), review: vi.fn(), decide: vi.fn(), openPortal: vi.fn(),
  } as unknown as Transport;
}

/** Attach a file (plan turn), then press "Chạy" (confirm turn) — the TC-FB flow. */
async function planThenRun(confirmCards: readonly unknown[]) {
  const transport = fakeTransport([
    { text: "Em đã đọc file.", cards: [SAMPLES.sheet_preview, plan] },
    { text: "Em bắt đầu chạy.", cards: confirmCards },
  ]);
  const hook = renderHook(() => useCoworkChat(transport));
  await act(async () => hook.result.current.attach({ attachmentId: "att_1", filename: "List.xlsx" }));
  const confirm = planConfirm(plan);
  if (!confirm) throw new Error("sample plan has no plan_hash");
  await act(async () => hook.result.current.confirm(confirm, "approve"));
  return hook;
}

/** Visible text with every "Chi tiết" disclosure removed (R-4: ids may only live there). */
function mainText(root: HTMLElement): string {
  const copy = root.cloneNode(true) as HTMLElement;
  for (const d of Array.from(copy.querySelectorAll("details"))) {
    if (d.querySelector(":scope > summary")?.textContent?.trim() === "Chi tiết") d.remove();
  }
  return copy.textContent ?? "";
}
const ID = /run_|ej_|conv_|result_rows/;

beforeEach(() => {
  Element.prototype.scrollTo = vi.fn();
  host.desktop = false;
});
afterEach(() => {
  cleanup();
  bus.chunk = [];
  bus.end = [];
  vi.clearAllMocks();
});

describe("grouping (R-2)", () => {
  it("one task = one block, in card order, standing where its plan turn is", async () => {
    const hook = await planThenRun([status("running"), status("succeeded"), result]);
    render(<ChatPanel chat={hook.result.current} onReview={vi.fn()} />);
    const blocks = screen.getAllByTestId("task-block");
    expect(blocks).toHaveLength(1);
    const block = blocks[0]!;
    // Every card of the task is inside the block, in the fixed order.
    const order = ["card-sheet_preview", "card-work_plan", "card-run_result"]
      .map((id) => within(block).getByTestId(id));
    for (let i = 1; i < order.length; i++) {
      expect(order[i - 1]!.compareDocumentPosition(order[i]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    // Not pinned to the bottom: the block comes BEFORE the "Xác nhận." turn that ran it.
    const users = screen.getAllByTestId("chat-user");
    expect(block.compareDocumentPosition(users[1]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryAllByTestId("card-run_status").filter((c) => !block.contains(c))).toHaveLength(0);
    // Done: the result is the main content; earlier parts fold to one line each.
    expect(block.getAttribute("data-stage")).toBe("done");
    expect(within(block).getByTestId("task-block-status").textContent).toBe("Xong");
    expect(within(block).getByTestId("task-step-sheet").hasAttribute("open")).toBe(false);
    expect(within(block).getByTestId("task-step-plan").hasAttribute("open")).toBe(false);
    expect(within(block).getByTestId("task-block-title").textContent).toContain("List - Social post.xlsx");
  });

  it("several runs in one status turn ⇒ one block each; a run no turn started ⇒ after the last turn", () => {
    const turns: Turn[] = [
      { id: "u1", role: "user", text: "tình hình" },
      { id: "a1", role: "assistant", text: "", streaming: false, cards: [] },
      { id: "u2", role: "user", text: "cảm ơn" },
      { id: "a2", role: "assistant", text: "Dạ", streaming: false, cards: [] },
    ];
    const runs = { run_a: { ...status("succeeded"), run_id: "run_a" }, run_b: { ...status("running"), run_id: "run_b" },
      run_c: { ...status("awaiting_approval"), run_id: "run_c" } };
    const feed = groupTasks(turns, runs, { run_a: "a1", run_b: "a1" });
    expect(feed.anchoredAt.get("a1")).toEqual(["run:run_a", "run:run_b"]);
    expect(feed.anchoredAt.get("a2")).toBeUndefined();
    expect(feed.trailing).toEqual(["run:run_c"]);
  });

  it("a retry (chip turn) that starts a second run gets its own block", () => {
    const turns: Turn[] = [
      { id: "a1", role: "assistant", text: "", streaming: false, cards: [plan], ofTurn: undefined },
      { id: "a2", role: "assistant", text: "", streaming: false, cards: [result], ofTurn: plan.plan_id },
      { id: "a3", role: "assistant", text: "", streaming: false, cards: [{ ...result, run_id: "run_retry" }] },
    ];
    const feed = groupTasks(turns, {}, {});
    expect(feed.anchoredAt.get("a1")).toEqual(["turn:a1"]);
    expect(feed.blocks.get("turn:a1")?.result?.run_id).toBe(RUN);
    expect(feed.anchoredAt.get("a3")).toEqual(["run:run_retry"]);
  });
});

describe("waiting notices (R-2)", () => {
  it("a parked run says what it waits for ONCE, in its block — not one notice per frame", async () => {
    const hook = await planThenRun([status("running"), status("awaiting_login"), status("awaiting_login"), status("awaiting_login")]);
    expect(hook.result.current.turns.filter((t) => t.role === "notice")).toHaveLength(0);
    render(<ChatPanel chat={hook.result.current} onReview={vi.fn()} />);
    expect(screen.getAllByTestId("task-block-notice")).toHaveLength(1);
    expect(screen.getByTestId("task-block-status").textContent).toBe("Chờ anh chị đăng nhập");
  });
});

describe("one place for results + no ids (R-3/R-4)", () => {
  it("the chat shows the summary + download + 'Xem chi tiết', never the cell table, and no id outside Chi tiết", async () => {
    const hook = await planThenRun([status("running"), result]);
    const open = vi.fn();
    render(<ChatPanel chat={hook.result.current} onReview={vi.fn()} onOpenRun={open} />);
    const feed = screen.getByTestId("feed");
    expect(within(feed).getByTestId("run-result-summary").textContent).toBe("3/3 dòng đã cập nhật");
    expect(within(feed).queryByTestId("run-result-diff")).toBeNull();
    fireEvent.click(within(feed).getByTestId("run-result-open"));
    expect(open).toHaveBeenCalledWith(RUN);
    expect(mainText(feed)).not.toMatch(ID);
    // …the id is still reachable, under the block's "Chi tiết".
    expect(screen.getByTestId("task-block-details").textContent).toContain(RUN);
  });

  it("the run status card shows no run id either", () => {
    const chat = { turns: [], runs: { [RUN]: status("running") }, runOrigin: {}, late: {}, decisions: {}, settleRun: vi.fn(),
      busy: false, conversationId: () => "conv_test", ask: vi.fn(), attach: vi.fn(), pickChip: vi.fn(),
      submitForm: vi.fn(), confirm: vi.fn(), resumeRun: vi.fn(), openLink: vi.fn(), reset: vi.fn(),
    activeConversation: "conv_000000000000", hasOlder: false, oldestSeq: null, restore: vi.fn(), prependOlder: vi.fn() } as CoworkChat;
    render(<ChatPanel chat={chat} onReview={vi.fn()} />);
    expect(mainText(screen.getByTestId("feed"))).not.toMatch(ID);
  });

  it("the full table (Lượt chạy) says the Excel row and the column's label (TD-1934)", () => {
    render(<RunResultView card={result} />);
    const row = within(screen.getByTestId("run-result-diff")).getAllByRole("row")[1]!;
    const cells = within(row).getAllByRole("cell").map((c) => c.textContent);
    expect(cells[0]).toBe("3");
    expect(cells[1]).toBe("Lượt thích");
    expect(row.textContent).not.toContain("likes");
    expect(mainText(screen.getByTestId("card-run_result"))).not.toMatch(ID);
  });

  it("Lượt chạy: no run or step id on the heading / step labels", async () => {
    host.runsSubscribe.mockResolvedValue({ stream_id: "s1" });
    render(<RunLivePanel runId={RUN} onClose={() => {}} />);
    await waitFor(() => expect(host.runsSubscribe).toHaveBeenCalled());
    const sse = `id: 1\nevent: map_item\ndata: ${JSON.stringify({ event: "map_item", ts: "x",
      data: { step_id: "fetch_0", index: 0, total: 2, status: "ok", row_label: "Bài 1" } })}\n\n`;
    act(() => bus.chunk.forEach((h) => h({ stream_id: "s1", text: sse })));
    await screen.findByTestId("run-map-fetch_0");
    const panel = screen.getByTestId("run-live");
    expect(mainText(panel)).not.toMatch(/run_|fetch_0/);
    expect(screen.getByTestId("run-live-details").textContent).toContain(RUN);
  });
});

describe("a run that outlives the chat turn (R-3)", () => {
  it("replaces the relay's last line by what the run is doing now (#3326)", async () => {
    host.desktop = true;
    host.runsSubscribe.mockResolvedValue({ stream_id: "late2" });
    host.runActivityGet.mockResolvedValueOnce({ text: "Đang làm trên máy LAPTOP-01: Gửi từng file." });
    const old = { ...status("running"), status_text: "Đang chờ chọn thư mục trên máy LAPTOP-01 từ 14:28." };
    const hook = await planThenRun([old]);
    const feed = groupTasks(hook.result.current.turns, hook.result.current.runs,
      hook.result.current.runOrigin, hook.result.current.late);
    render(<>{[...feed.blocks.values()].map((b) => (
      <TaskBlock key={b.key} block={b} chat={hook.result.current} onReview={vi.fn()} />
    ))}</>);
    await screen.findByText("Đang làm trên máy LAPTOP-01: Gửi từng file.");
    expect(host.runActivityGet).toHaveBeenCalledWith(RUN);
    expect(screen.queryByText(/Đang chờ chọn thư mục/)).toBeNull();
  });

  it("a run that fails after the turn says where and why in the chat (#3345)", async () => {
    host.desktop = true;
    host.runsSubscribe.mockResolvedValue({ stream_id: "late3" });
    const old = { ...status("running"), status_text: "Đang làm: Đọc hồ sơ." };
    const hook = await planThenRun([old]);
    const Harness = () => {
      const feed = groupTasks(hook.result.current.turns, hook.result.current.runs,
        hook.result.current.runOrigin, hook.result.current.late);
      return <>{[...feed.blocks.values()].map((b) => (
        <TaskBlock key={b.key} block={b} chat={hook.result.current} onReview={vi.fn()} />
      ))}</>;
    };
    const view = render(<Harness />);
    await waitFor(() => expect(host.runsSubscribe).toHaveBeenCalled());
    host.runActivityGet.mockResolvedValueOnce({ status: "failed", text: "Dừng ở bước «Đọc hồ sơ». Lý do: Không có quyền." });
    const sse = `id: 1\nevent: run.failed\ndata: ${JSON.stringify({ event: "run.failed", data: {}, ts: "x" })}\n\n`;
    act(() => bus.chunk.forEach((h) => h({ stream_id: "late3", text: sse })));
    view.rerender(<Harness />); // over, its reason not here yet: still followed
    await waitFor(() => expect(hook.result.current.late[RUN]?.failure).toBeTruthy());
    view.rerender(<Harness />);
    expect(screen.getByTestId("card-run_status").textContent)
      .toBe("Việc chạy không thành công. Dừng ở bước «Đọc hồ sơ». Lý do: Không có quyền.");
  });

  it.each(["run.succeeded", "run.partially_failed"])("follows the run itself and flips the block to done with its summary (%s)", async (ended) => {
    host.desktop = true;
    host.runsSubscribe.mockResolvedValue({ stream_id: "late1" });
    host.runSummaryGet.mockResolvedValue({ ...result, created_at: "x" });
    const hook = await planThenRun([status("running")]);
    const Harness = () => {
      const feed = groupTasks(hook.result.current.turns, hook.result.current.runs,
        hook.result.current.runOrigin, hook.result.current.late);
      return <>{[...feed.blocks.values()].map((b) => (
        <TaskBlock key={b.key} block={b} chat={hook.result.current} onReview={vi.fn()} />
      ))}</>;
    };
    const view = render(<Harness />);
    expect(screen.getByTestId("task-block").getAttribute("data-stage")).toBe("running");
    await waitFor(() => expect(host.runsSubscribe).toHaveBeenCalledWith(RUN, "0"));
    const ev = (id: number, event: string, data: unknown) =>
      `id: ${id}\nevent: ${event}\ndata: ${JSON.stringify({ event, data, ts: "x" })}\n\n`;
    act(() => bus.chunk.forEach((h) => h({ stream_id: "late1", text: ev(1, ended, {}) })));
    view.rerender(<Harness />);  // the run is over and its result is not here yet: still followed
    act(() => bus.chunk.forEach((h) => h({ stream_id: "late1", text:
      ev(2, "run_result", { run_id: RUN, narrative_status: "none" }) })));
    await waitFor(() => expect(hook.result.current.late[RUN]?.result).toBeTruthy());
    view.rerender(<Harness />);
    const block = screen.getByTestId("task-block");
    expect(block.getAttribute("data-stage")).toBe("done");
    expect(within(block).getByTestId("run-result-summary").textContent).toBe("3/3 dòng đã cập nhật");
    expect(host.runSummaryGet).toHaveBeenCalledWith(RUN);
  });
});
