/**
 * T-4 (tax-reconciliation-onboarding) in the window: a teach step's recording
 * request (R-4), the `teach` link and `status` cards in chat (R-1), and the
 * "đăng nhập để chạy tiếp" prompt (R-6). The host is mocked at its one door.
 */
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CARD_FRAME_TYPE, type Transport } from "../api";
import type { NextStepsCard } from "../cards";
import type { DeviceNotice, DeviceStatus } from "../ipc";
import { SAMPLES } from "../test/samples";
import { CardView } from "./CardView";
import { ChatPanel } from "./ChatPanel";
import { LoginPrompt } from "./LoginPrompt";
import { MachinePanel } from "./MachinePanel";
import { type CoworkChat, useCoworkChat } from "./useCoworkChat";

const handlers: { notice?: (notice: DeviceNotice) => void } = {};

const ipc = vi.hoisted(() => ({
  deviceStatus: vi.fn(),
  deviceJobsWaiting: vi.fn(),
  deviceQueue: vi.fn(() => Promise.resolve({ items: [] })),
  deviceJobContinue: vi.fn(),
  recordStart: vi.fn(),
  recordStop: vi.fn(),
  recordSave: vi.fn(),
}));

vi.mock("../ipc", async () => {
  const unlisten = () => Promise.resolve(() => {});
  return {
    ...ipc,
    // H8 attach is desktop-only; these tests render the plain chat column.
    isDesktopHost: () => false,
    onDeviceEvent: () => unlisten(), onAuthEvent: () => unlisten(),
    onDeviceNotice: (handler: (notice: DeviceNotice) => void) => {
      handlers.notice = handler;
      return unlisten();
    },
    onRecordProgress: () => unlisten(),
    onStreamChunk: () => unlisten(),
    onStreamEnd: () => unlisten(),
  };
});

afterEach(cleanup);

const LINKED: DeviceStatus = {
  linked: true, device_id: "dev_1", status: "active", policy_version: 1, online: true,
  extension: true, jobs_in_flight: 0, local_runtime: true, last_error: null,
};

const REQUEST = {
  teach_session_id: "ts_7f3a",
  step_key: "tai_mst_1",
  start_url: "https://thuedientu.gdt.gov.vn/",
  label: "Tải tờ khai",
};

describe("a teach step's recording request (R-4)", () => {
  it("prefills the card, waits for the click, and saves under the teach step", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    ipc.recordStart.mockResolvedValue({ status: "started", recording: "ext-rec-9" });
    ipc.recordStop.mockResolvedValue({ status: "success", steps: [{ seq: 0, action: "navigate" }] });
    ipc.recordSave.mockResolvedValue({ recording_id: "rec_t1", version: 1 });
    const done = vi.fn();
    render(<MachinePanel request={REQUEST} onRequestDone={done} />);

    await waitFor(() => expect(screen.getByTestId("record-for-step").textContent).toContain("Ghi cho bước: Tải tờ khai"));
    expect(screen.getByTestId("record-start-url")).toHaveProperty("value", "https://thuedientu.gdt.gov.vn/");
    // Never auto-start: the link only fills the card in.
    expect(ipc.recordStart).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("record-start"));
    await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
    expect(ipc.recordStart).toHaveBeenCalledWith("https://thuedientu.gdt.gov.vn/");
    fireEvent.click(screen.getByTestId("record-stop"));

    await waitFor(() => expect(ipc.recordSave).toHaveBeenCalled());
    const sent = ipc.recordSave.mock.calls.at(-1)?.[0];
    expect(sent.teachStep).toEqual({ teachSessionId: "ts_7f3a", stepKey: "tai_mst_1" });
    expect(sent.teamSessionId).toBeUndefined();
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(screen.getByTestId("machine-note").textContent).toContain("rec_t1");
  });
});

function fakeChat(): CoworkChat {
  return {
    turns: [], runs: {}, runOrigin: {}, late: {}, decisions: {}, settleRun: vi.fn(), busy: false, conversationId: () => "conv_test",
    ask: vi.fn(), attach: vi.fn(), pickChip: vi.fn(), submitForm: vi.fn(), confirm: vi.fn(),
    resumeRun: vi.fn(), openLink: vi.fn(), reset: vi.fn(),
    activeConversation: "conv_000000000000", hasOlder: false, oldestSeq: null, restore: vi.fn(), prependOlder: vi.fn(),
  };
}

describe("chat kinds (R-1)", () => {
  it("draws a teach link as a link that opens the Portal, not as a chip", () => {
    const chat = fakeChat();
    const card: NextStepsCard = {
      card: "next_steps", turn_id: null,
      options: [
        { id: "/workflows/new/ts_7f3a", kind: "link", label: "Mở phiên Dạy việc" },
        { id: "javascript:alert(1)", kind: "link", label: "evil" },
      ],
    };
    render(<CardView card={card} chat={chat} onReview={vi.fn()} />);
    const link = screen.getByTestId("link-/workflows/new/ts_7f3a");
    expect(link.getAttribute("data-kind")).toBe("link");
    fireEvent.click(link);
    expect(chat.openLink).toHaveBeenCalledWith("/workflows/new/ts_7f3a");
    expect(chat.pickChip).not.toHaveBeenCalled();
    expect(screen.queryByText("evil")).toBeNull();
  });

  it("still sends a chip option back as a chip turn", () => {
    const chat = fakeChat();
    render(<CardView card={SAMPLES.next_steps} chat={chat} onReview={vi.fn()} />);
    fireEvent.click(screen.getByTestId("chip-leave_request"));
    expect(chat.pickChip).toHaveBeenCalledWith("leave_request", "Xin nghỉ phép");
  });

  it("renders the latest runs a status turn answers with", async () => {
    const run = SAMPLES.run_status as unknown as Record<string, unknown>;
    // jsdom has no element scrolling; the feed scrolls to the newest card.
    Element.prototype.scrollTo = vi.fn();
    const transport = {
      decisionMode: "native_window",
      chat: async (_body: unknown, _key: unknown, onFrame: (f: Record<string, unknown>) => void) => {
        onFrame({ type: "text-delta", id: "t", delta: "Đây là các ca làm gần nhất:" });
        onFrame({ type: CARD_FRAME_TYPE, data: { ...run, run_id: "run_a", phase: "succeeded" } });
        onFrame({ type: CARD_FRAME_TYPE, data: { ...run, run_id: "run_b", phase: "awaiting_login" } });
      },
      runEvents: vi.fn(), approvals: vi.fn(), review: vi.fn(), decide: vi.fn(), openPortal: vi.fn(),
    } as unknown as Transport;
    const { result } = renderHook(() => useCoworkChat(transport));
    await act(async () => result.current.ask("tình hình chạy thế nào"));
    await waitFor(() => expect(Object.keys(result.current.runs)).toEqual(["run_a", "run_b"]));
    render(<ChatPanel chat={result.current} onReview={vi.fn()} />);
    const cards = screen.getAllByTestId("card-run_status");
    expect(cards.map((c) => c.getAttribute("data-phase"))).toEqual(["succeeded", "awaiting_login"]);
  });

  it("opens a link through the transport, never as a chat turn", async () => {
    const transport = {
      decisionMode: "native_window", chat: vi.fn(), runEvents: vi.fn(), approvals: vi.fn(),
      review: vi.fn(), decide: vi.fn(), openPortal: vi.fn().mockResolvedValue(undefined),
    } as unknown as Transport;
    const { result } = renderHook(() => useCoworkChat(transport));
    act(() => result.current.openLink("/workflows/new/ts_7f3a"));
    expect(transport.openPortal).toHaveBeenCalledWith("/workflows/new/ts_7f3a");
    expect(transport.chat).not.toHaveBeenCalled();
  });
});

describe("the awaiting_login prompt (R-6)", () => {
  it("says which portal and step wait, and takes the person to Máy này", async () => {
    const open = vi.fn();
    render(<LoginPrompt onOpen={open} />);
    expect(screen.queryByTestId("login-prompt")).toBeNull();
    const text = "Đăng nhập thuedientu.gdt.gov.vn để chạy tiếp bước thue_1 (mst 0101234567)";
    act(() => handlers.notice?.({ text, job_id: "ej_1", reason: "login_required" }));
    const prompt = await screen.findByTestId("login-prompt");
    expect(prompt.textContent).toContain(text);
    fireEvent.click(screen.getByTestId("login-prompt-open"));
    expect(open).toHaveBeenCalled();
    expect(screen.queryByTestId("login-prompt")).toBeNull();
  });

  it("stays quiet for a notice that is not a login", () => {
    render(<LoginPrompt onOpen={vi.fn()} />);
    act(() => handlers.notice?.({ text: "Chưa kết nối được tiện ích trình duyệt.", job_id: "ej_2", reason: "extension_missing" }));
    expect(screen.queryByTestId("login-prompt")).toBeNull();
  });
});
