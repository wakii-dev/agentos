/**
 * Stored conversations in Cowork (spec cowork-chat-sessions R-5 – R-7): resuming
 * a stored conversation rebuilds the same task blocks the live stream drew, in
 * the same place; the left sidebar groups, renames, hides and opens by width;
 * "Việc của tôi" filters on the server and opens the existing surfaces.
 */
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, type Transport } from "../api";
import type { RunStatusCard, WorkPlanCard } from "../cards";
import type { CoworkConversationBrief, CoworkMyWorkItem, CoworkTurn } from "../conversationsTransport";
import { SAMPLES } from "../test/samples";
import { ChatPanel } from "./ChatPanel";
import { ConversationSidebar } from "./ConversationSidebar";
import { SIDEBAR_OPEN_KEY, groupConversations, normalizeTitle, readSidebarOpen } from "./conversationGroups";
import { MyWorkPanel } from "./MyWorkPanel";
import { restoreTurns } from "./restoreTurns";
import { useConversationList } from "./useConversationList";
import { NOT_FOUND_COPY, useConversationResume } from "./useConversationResume";
import { useCoworkChat } from "./useCoworkChat";

const host = vi.hoisted(() => ({ desktop: false, runsSubscribe: vi.fn(), runSummaryGet: vi.fn(),
  runActivityGet: vi.fn((_run: string): Promise<unknown> => Promise.resolve({ text: "" })) }));
vi.mock("../ipc", () => ({
  ...host,
  isDesktopHost: () => host.desktop,
  onFilesDropped: () => Promise.resolve(() => {}),
  onChatFilesDropped: () => Promise.resolve(() => {}),
  onChatDrag: () => Promise.resolve(() => {}),
  deviceJobRetry: vi.fn(),
  onStreamChunk: () => Promise.resolve(() => {}),
  onStreamEnd: () => Promise.resolve(() => {}),
}));
vi.mock("../ipcSiteGrant", () => ({ onSiteGrantDecided: () => Promise.resolve(() => {}), siteGrantReview: vi.fn() }));

const RUN = "run_d97b1c2e";
const CONV = "conv_0123456789ab";
const plan = SAMPLES.work_plan as WorkPlanCard;
const status = (phase: RunStatusCard["phase"]): RunStatusCard => ({ ...(SAMPLES.run_status as RunStatusCard), run_id: RUN, phase });

let seq = 0;
const row = (
  role: CoworkTurn["role"], text: string, cards: readonly unknown[] = [], answers: string | null = null,
): CoworkTurn => ({
  turn_id: `ctu_${String(++seq).padStart(16, "0")}`, seq, role, text, cards: cards as CoworkTurn["cards"],
  answers_turn_id: answers, created_at: "2026-10-25T03:04:00+00:00",
});

/** The TC-FB flow as the server stores it: file → plan, "Đồng ý" (answers the plan) → run, then another question. */
function storedFlow(runPhase: RunStatusCard["phase"] = "running"): CoworkTurn[] {
  seq = 0;
  return [
    row("user", "Gửi tệp đính kèm"),
    row("assistant", "Em đã đọc file.", [SAMPLES.sheet_preview, plan, { card: "thinking", text: "…" }]),
    row("user", "Đồng ý", [], plan.plan_id),
    row("assistant", "Em bắt đầu chạy.", [status("pending"), status(runPhase)]),
    row("user", "Câu hỏi khác"),
    row("assistant", "Dạ, đây là câu trả lời."),
  ];
}

function fakeTransport(extra: Partial<Record<string, unknown>> = {}): Transport {
  return {
    decisionMode: "native_window", chat: vi.fn(), runEvents: vi.fn(), approvals: vi.fn(), review: vi.fn(),
    decide: vi.fn(), openPortal: vi.fn(), ...extra,
  } as unknown as Transport;
}

beforeEach(() => {
  Element.prototype.scrollTo = vi.fn();
  host.desktop = false;
  localStorage.clear();
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("restoreTurns (R-5)", () => {
  it("rebuilds runs + runOrigin, the answer link and the time; drops thinking", () => {
    const stored = storedFlow();
    const out = restoreTurns(stored);
    expect(out.runs[RUN]?.phase).toBe("running");
    expect(out.runOrigin[RUN]).toBe(stored[3]!.turn_id);
    const answer = out.turns[3];
    expect(answer?.role === "assistant" && answer.ofTurn).toBe(plan.plan_id);
    expect(answer?.role === "assistant" && answer.at).toBe(Date.parse("2026-10-25T03:04:00+00:00"));
    const first = out.turns[1];
    expect(first?.role === "assistant" && first.cards.map((c) => c.card)).toEqual(["sheet_preview", "work_plan"]);
    // The run's status is the run's one live status, never a turn card.
    expect(out.turns.some((t) => t.role === "assistant" && t.cards.some((c) => c.card === "run_status"))).toBe(false);
  });

  it("links an answer only from the stored answers_turn_id, never from the turn's words", () => {
    const stored = storedFlow().map((t) => (t.answers_turn_id ? { ...t, answers_turn_id: null } : t));
    const typed = restoreTurns(stored).turns[3];
    // A person who TYPED "Đồng ý" answered nothing: no link, even with a plan just above.
    expect(typed?.role === "assistant" && typed.ofTurn).toBeFalsy();
    const linked = restoreTurns([...storedFlow().slice(0, 2), { ...storedFlow()[2]!, text: "Gửi biểu mẫu" }, ...storedFlow().slice(3)]).turns[3];
    expect(linked?.role === "assistant" && linked.ofTurn).toBe(plan.plan_id);
  });
});

describe("resuming a stored conversation (R-5)", () => {
  it("draws ONE task block where the plan turn stands, not after the last turn", async () => {
    const hook = renderHook(() => useCoworkChat(fakeTransport()));
    act(() => hook.result.current.restore(CONV, storedFlow(), false));
    render(<ChatPanel chat={hook.result.current} onReview={vi.fn()} />);
    const blocks = screen.getAllByTestId("task-block");
    expect(blocks).toHaveLength(1);
    expect(blocks[0]!.dataset.stage).toBe("running");
    expect(within(blocks[0]!).getByTestId("card-sheet_preview")).toBeTruthy();
    const later = screen.getAllByTestId("chat-user").find((u) => u.textContent?.includes("Câu hỏi khác"))!;
    // DOCUMENT_POSITION_FOLLOWING: the later question comes after the block.
    expect(blocks[0]!.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(hook.result.current.activeConversation).toBe(CONV);
  });

  it("an older page goes above and keeps the blocks; the next message continues the same id", async () => {
    const chat = vi.fn(async () => {});
    const hook = renderHook(() => useCoworkChat(fakeTransport({ chat })));
    const all = storedFlow();
    act(() => hook.result.current.restore(CONV, all.slice(2), true));
    expect(hook.result.current.oldestSeq).toBe(3);
    act(() => hook.result.current.prependOlder(all.slice(0, 2), false));
    expect(hook.result.current.turns.map((t) => t.id)).toEqual(all.map((t) => t.turn_id));
    expect(hook.result.current.hasOlder).toBe(false);
    render(<ChatPanel chat={hook.result.current} onReview={vi.fn()} />);
    expect(screen.getAllByTestId("task-block")).toHaveLength(1);
    await act(async () => hook.result.current.ask("tiếp nhé"));
    expect(chat).toHaveBeenCalledWith(expect.objectContaining({ conversation_id: CONV }), undefined, expect.any(Function));
  });

  it.each(["running", "succeeded"] as const)("a stored %s run re-syncs through the late-result path", async (phase) => {
    host.desktop = true;
    host.runsSubscribe.mockResolvedValue({ stream_id: "s" });
    host.runSummaryGet.mockResolvedValue(null);
    const hook = renderHook(() => useCoworkChat(fakeTransport()));
    act(() => hook.result.current.restore(CONV, storedFlow(phase), false));
    render(<ChatPanel chat={hook.result.current} onReview={vi.fn()} />);
    await waitFor(() => expect(host.runsSubscribe).toHaveBeenCalledWith(RUN, "0"));
  });

  it("a foreign or hidden id (404) says so and starts a new conversation", async () => {
    const conversation = vi.fn().mockRejectedValue(new ApiError(404, "Không mở được hội thoại (404)."));
    const transport = fakeTransport({ conversation });
    const hook = renderHook(() => {
      const chat = useCoworkChat(transport);
      return { chat, resume: useConversationResume(chat, transport) };
    });
    const before = hook.result.current.chat.activeConversation;
    act(() => hook.result.current.resume.open(CONV));
    await waitFor(() => expect(hook.result.current.resume.error).toBe(NOT_FOUND_COPY));
    expect(hook.result.current.chat.activeConversation).not.toBe(CONV);
    expect(hook.result.current.chat.activeConversation).not.toBe(before);
    expect(hook.result.current.chat.turns).toHaveLength(0);
  });
});

const brief = (id: string, title: string, at: string): CoworkConversationBrief =>
  ({ conversation_id: id, title, last_turn_at: at, updated_at: at });

describe("conversation sidebar (R-6)", () => {
  it("opens by default at ≥1280 px, collapsed below, and the person's choice wins", () => {
    expect(readSidebarOpen(1280)).toBe(true);
    expect(readSidebarOpen(1279)).toBe(false);
    localStorage.setItem(SIDEBAR_OPEN_KEY, "1");
    expect(readSidebarOpen(1140)).toBe(true);
    expect(readSidebarOpen(1139)).toBe(false);  // it does not fit there, whatever was chosen (#3306)
    localStorage.setItem(SIDEBAR_OPEN_KEY, "0");
    expect(readSidebarOpen(1920)).toBe(false);
  });

  it.each([[1280, "true"], [1100, "false"]] as const)("width %i ⇒ data-open=%s", (width, open) => {
    vi.stubGlobal("innerWidth", width);
    const transport = fakeTransport({ conversations: vi.fn().mockResolvedValue({ conversations: [], next_cursor: null, has_more: false }) });
    render(<ConversationSidebar transport={transport} activeId="" refreshKey={0} onOpen={vi.fn()} onNew={vi.fn()} onHidden={vi.fn()} />);
    expect(screen.getByTestId("conversation-sidebar").dataset.open).toBe(open);
    fireEvent.click(screen.getByTestId("sidebar-toggle"));
    expect(screen.getByTestId("conversation-sidebar").dataset.open).toBe(open === "true" ? "false" : "true");
    // Opened for a look in a window too narrow for it: not remembered.
    expect(localStorage.getItem(SIDEBAR_OPEN_KEY)).toBe(open === "true" ? "0" : null);
    vi.unstubAllGlobals();
  });

  it("never sends a search longer than the server's 100-character bound", async () => {
    const conversations = vi.fn().mockResolvedValue({ conversations: [], next_cursor: null, has_more: false });
    const hook = renderHook(() => useConversationList(fakeTransport({ conversations }), true, 0));
    act(() => hook.result.current.search(`  ${"x".repeat(150)} `));
    await waitFor(() => expect(conversations).toHaveBeenLastCalledWith(expect.objectContaining({ q: "x".repeat(100) })));
  });

  it("groups by Hôm nay / 7 ngày qua / Cũ hơn", () => {
    const now = new Date(2026, 9, 25, 15, 0);
    const groups = groupConversations([
      brief("conv_000000000001", "a", new Date(2026, 9, 25, 9).toISOString()),
      brief("conv_000000000002", "b", new Date(2026, 9, 21, 9).toISOString()),
      brief("conv_000000000003", "c", new Date(2026, 8, 1, 9).toISOString()),
    ], now);
    expect(groups.map((g) => [g.label, g.items.length])).toEqual([["Hôm nay", 1], ["7 ngày qua", 1], ["Cũ hơn", 1]]);
    expect(normalizeTitle("  Việc   TikTok ")).toBe("Việc TikTok");
    expect(normalizeTitle("   ")).toBeNull();
    expect(normalizeTitle("x".repeat(121))).toBeNull();
  });

  function sidebarWith(items: CoworkConversationBrief[]) {
    vi.stubGlobal("innerWidth", 1440);
    const hideConversation = vi.fn().mockResolvedValue({ conversation_id: items[0]!.conversation_id, status: "hidden", changed: true });
    const renameConversation = vi.fn(async (id: string, title: string) =>
      ({ conversation: { ...items[0]!, conversation_id: id, title, title_source: "user" } }));
    const transport = fakeTransport({
      conversations: vi.fn().mockResolvedValue({ conversations: items, next_cursor: null, has_more: false }),
      hideConversation, renameConversation,
    });
    const onHidden = vi.fn();
    const onOpen = vi.fn();
    render(<ConversationSidebar transport={transport} activeId={items[0]!.conversation_id} refreshKey={0}
      onOpen={onOpen} onNew={vi.fn()} onHidden={onHidden} />);
    return { hideConversation, renameConversation, onHidden, onOpen };
  }

  it("hide asks first, then removes the row from the list", async () => {
    const now = new Date().toISOString();
    const spy = sidebarWith([brief("conv_00000000000a", "Việc TikTok", now), brief("conv_00000000000b", "Nghỉ phép", now)]);
    await waitFor(() => expect(screen.getAllByTestId("conversation-item")).toHaveLength(2));
    fireEvent.click(screen.getAllByTestId("conversation-menu")[0]!);
    fireEvent.click(screen.getByTestId("conversation-hide"));
    expect(screen.getByTestId("conversation-hide-confirm")).toBeTruthy();
    expect(spy.hideConversation).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("conversation-hide-yes"));
    await waitFor(() => expect(screen.getAllByTestId("conversation-item")).toHaveLength(1));
    expect(spy.hideConversation).toHaveBeenCalledWith("conv_00000000000a");
    expect(spy.onHidden).toHaveBeenCalledWith("conv_00000000000a");
    expect(screen.queryByText("Việc TikTok")).toBeNull();
    vi.unstubAllGlobals();
  });

  it("renames inline and opens a row; the active row is marked", async () => {
    const spy = sidebarWith([brief("conv_00000000000a", "Việc TikTok", new Date().toISOString())]);
    await waitFor(() => expect(screen.getByTestId("conversation-open").getAttribute("aria-current")).toBe("true"));
    fireEvent.click(screen.getByTestId("conversation-menu"));
    fireEvent.click(screen.getByTestId("conversation-rename"));
    fireEvent.change(screen.getByTestId("conversation-rename-input"), { target: { value: "  Báo cáo   tuần " } });
    fireEvent.click(screen.getByTestId("conversation-rename-save"));
    await waitFor(() => expect(screen.getByTestId("conversation-title").textContent).toBe("Báo cáo tuần"));
    expect(spy.renameConversation).toHaveBeenCalledWith("conv_00000000000a", "Báo cáo tuần");
    fireEvent.click(screen.getByTestId("conversation-open"));
    expect(spy.onOpen).toHaveBeenCalledWith("conv_00000000000a");
    vi.unstubAllGlobals();
  });
});

describe("Việc của tôi (R-7)", () => {
  const items: CoworkMyWorkItem[] = [
    { kind: "run", id: "run_a1b2c3d4", title: "Cập nhật chỉ số – links", status: "running",
      started_at: new Date().toISOString(), finished_at: null, conversation_id: CONV },
    { kind: "teach", id: "ts_1", title: "Dạy việc đối soát", status: "needs_me",
      started_at: new Date().toISOString(), finished_at: null, conversation_id: null },
  ];

  it("filters on the server, opens a run / a teach session / its conversation, shows no ids", async () => {
    const myWork = vi.fn().mockResolvedValue({ items, next_cursor: null, has_more: false });
    const onOpenRun = vi.fn();
    const onOpenTeach = vi.fn();
    const onOpenConversation = vi.fn();
    render(<MyWorkPanel transport={fakeTransport({ myWork })} onOpenRun={onOpenRun} onOpenTeach={onOpenTeach}
      onOpenConversation={onOpenConversation} />);
    await waitFor(() => expect(screen.getAllByTestId("my-work-item")).toHaveLength(2));
    expect(myWork).toHaveBeenLastCalledWith({ limit: 30 });
    expect(screen.getByTestId("my-work").textContent).not.toMatch(/run_|ts_1|conv_/);
    const [run, teach] = screen.getAllByTestId("my-work-item");
    fireEvent.click(within(run!).getByTestId("my-work-open"));
    expect(onOpenRun).toHaveBeenCalledWith("run_a1b2c3d4");
    fireEvent.click(within(run!).getByTestId("my-work-conversation"));
    expect(onOpenConversation).toHaveBeenCalledWith(CONV);
    expect(within(teach!).queryByTestId("my-work-conversation")).toBeNull();
    fireEvent.click(within(teach!).getByTestId("my-work-open"));
    expect(onOpenTeach).toHaveBeenCalledWith("ts_1");

    fireEvent.click(screen.getByTestId("my-work-filter-failed"));
    await waitFor(() => expect(myWork).toHaveBeenLastCalledWith({ limit: 30, filter: "failed" }));
    expect(screen.getByTestId("my-work-filter-failed").getAttribute("aria-pressed")).toBe("true");
  });
});
