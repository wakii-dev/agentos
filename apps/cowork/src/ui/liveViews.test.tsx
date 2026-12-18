/**
 * Spec teach-recorded-workflow-e2e T-10 in the window: a teach session opened BY
 * ID and kept live (R-1), a machine step's read-only list + "Chạy thử" (R-6),
 * and a shift watched live with a per-row sign-in box (R-8, R-16). The host is
 * mocked at its one door; stream text is pushed exactly as the host relays it.
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { StreamChunk, StreamEnd } from "../ipc";
import { RunLivePanel } from "./RunLivePanel";
import { TeachDeviceStep } from "./TeachDeviceStep";
import { TeachPanel } from "./TeachPanel";
import type { CoworkChat } from "./useCoworkChat";

const bus: { chunk: ((c: StreamChunk) => void)[]; end: ((e: StreamEnd) => void)[] } = { chunk: [], end: [] };

const ipc = vi.hoisted(() => ({
  teachPickFiles: vi.fn(),
  teachStart: vi.fn(),
  teachAttach: vi.fn(),
  teachSend: vi.fn(),
  teachWorkers: vi.fn(),
  teachActivate: vi.fn(),
  teachSessionsMine: vi.fn(),
  teachSessionGet: vi.fn(),
  teachEventsSubscribe: vi.fn(),
  teachStepRecordings: vi.fn(),
  recordingStepsGet: vi.fn(),
  testReplayStart: vi.fn(),
  testReplayGet: vi.fn(),
  runsSubscribe: vi.fn(),
  runSummaryGet: vi.fn(),
  runActivityGet: vi.fn((_run: string): Promise<unknown> => Promise.resolve({ text: "" })),
  deviceJobRetry: vi.fn(),
  profileDelete: vi.fn(),
}));

vi.mock("../ipc", () => ({
  ...ipc,
  // The result card offers the host download only on the desktop host.
  isDesktopHost: () => false,
  onFilesDropped: () => Promise.resolve(() => {}),
  onStreamChunk: (handler: (c: StreamChunk) => void) => {
    bus.chunk.push(handler);
    return Promise.resolve(() => {
      bus.chunk = bus.chunk.filter((h) => h !== handler);
    });
  },
  onStreamEnd: (handler: (e: StreamEnd) => void) => {
    bus.end.push(handler);
    return Promise.resolve(() => {
      bus.end = bus.end.filter((h) => h !== handler);
    });
  },
}));

const push = (stream_id: string, text: string) => act(() => bus.chunk.forEach((h) => h({ stream_id, text })));
const sse = (id: number, event: string, data: unknown) => `id: ${id}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
const envelope = (id: number, event: string, data: unknown) => sse(id, event, { event, data, ts: "x" });

beforeEach(() => {
  ipc.teachSessionsMine.mockResolvedValue({ ok: true, data: [], page: 1, page_size: 20, total: 0 });
  ipc.teachSessionGet.mockResolvedValue({
    ok: true,
    data: {
      session_id: "ts_7f3a", name: "Đối chiếu file kỳ", phase: "orchestrate", status: "draft",
      draft_version: 4, last_event_seq: 5,
      chat_history: [{ role: "user", content: "tải hoá đơn 3 chi nhánh", turn_id: "t1", phase: "recruit", ts: "x" }],
    },
  });
  ipc.teachEventsSubscribe.mockResolvedValue({ stream_id: "ev_1" });
  ipc.teachStepRecordings.mockResolvedValue({ steps: [] });
});

afterEach(() => {
  cleanup();
  bus.chunk = [];
  bus.end = [];
  vi.clearAllMocks();
});

describe("Dạy việc opened by id (R-1)", () => {
  it("hydrates the session and follows its events from last_event_seq", async () => {
    render(<TeachPanel openRequest={{ sessionId: "ts_7f3a", nonce: 1 }} />);
    await waitFor(() => expect(screen.getByTestId("teach-session-name").textContent).toBe("Đối chiếu file kỳ"));
    expect(ipc.teachSessionGet).toHaveBeenCalledWith("ts_7f3a");
    // RED when the resume point is dropped: the stream would replay from 0 and
    // the panel would draw every stored turn twice.
    await waitFor(() => expect(ipc.teachEventsSubscribe).toHaveBeenCalledWith("ts_7f3a", "5"));

    push("ev_1", sse(6, "chat_turn", { seq: 6, kind: "chat_turn", at: "x", door: "portal", payload: { turn_id: "t6", role: "user", content: "gõ từ Portal", phase: "orchestrate" } }));
    await waitFor(() =>
      expect(screen.getAllByTestId("teach-line-me").map((n) => n.textContent)).toEqual(["tải hoá đơn 3 chi nhánh", "gõ từ Portal"]),
    );
  });

  it("keeps Tím's whole answer when the reply streams back before the send handle (review CW-1)", async () => {
    // The host spawns the relay BEFORE it returns the handle: chunks (split
    // mid-frame) and the end frame can reach the webview first.
    ipc.teachSend.mockImplementation(async () => {
      const deliver = (text: string) => bus.chunk.forEach((h) => h({ stream_id: "turn_1", text }));
      deliver('event: delta\ndata: {"text":"Em đã "}\n\nevent: del');
      deliver('ta\ndata: {"text":"thêm cột."}\n\n');
      bus.end.forEach((h) => h({ stream_id: "turn_1", error: null }));
      return { stream_id: "turn_1" };
    });
    render(<TeachPanel openRequest={{ sessionId: "ts_7f3a", nonce: 1 }} />);
    await waitFor(() => expect(ipc.teachEventsSubscribe).toHaveBeenCalled());
    fireEvent.change(screen.getByTestId("teach-message"), { target: { value: "thêm cột mã CN" } });
    fireEvent.click(screen.getByTestId("teach-send"));
    await waitFor(() => expect(screen.getAllByTestId("teach-line-tim").map((n) => n.textContent)).toContain("Em đã thêm cột."));
    // The end frame was not lost: Send is usable again.
    fireEvent.change(screen.getByTestId("teach-message"), { target: { value: "tiếp" } });
    await waitFor(() => expect(screen.getByTestId("teach-send")).toHaveProperty("disabled", false));
  });

  it("lists my sessions and opens one by id", async () => {
    ipc.teachSessionsMine.mockResolvedValue({
      ok: true, page: 1, page_size: 20, total: 1,
      data: [{ session_id: "ts_7f3a", name: "Đối chiếu file kỳ", phase: "orchestrate", status: "draft", skill_count: 8 }],
    });
    render(<TeachPanel />);
    fireEvent.click(await screen.findByTestId("teach-open-ts_7f3a"));
    await waitFor(() => expect(ipc.teachSessionGet).toHaveBeenCalledWith("ts_7f3a"));
    expect(screen.getByTestId("teach-panel").getAttribute("data-session-id")).toBe("ts_7f3a");
  });

  it("reloads the machine steps when the other door changes a recording", async () => {
    render(<TeachPanel openRequest={{ sessionId: "ts_7f3a", nonce: 1 }} />);
    await waitFor(() => expect(ipc.teachStepRecordings).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(ipc.teachEventsSubscribe).toHaveBeenCalled());
    push("ev_1", sse(6, "recording.saved", { seq: 6, kind: "recording.saved", at: "x", door: "portal", payload: { recording_id: "rec_B", version: 4, step_key: "fetch_0" } }));
    await waitFor(() => expect(ipc.teachStepRecordings).toHaveBeenCalledTimes(2));
  });
});

describe("a machine step (R-6)", () => {
  const STEP = { stepKey: "fetch_0", recordingId: "rec_A", name: "Tải file từ cổng", stepCount: 2, effect: "read" as const };

  it("shows the recorded steps read-only — no field to edit them here", async () => {
    ipc.recordingStepsGet.mockResolvedValue({
      recording_id: "rec_A", version: 3, effect: "read", skill_id: null, status: "draft", session_phase_end: null, submit_seq: null, suggestions: [],
      steps: [{ seq: 0, action: "navigate", description_auto: "mở trang" }, { seq: 1, action: "click", description_auto: "bấm Tải xuống" }],
    });
    render(<ul><TeachDeviceStep sessionId="ts_7f3a" step={STEP} latest={undefined} /></ul>);
    fireEvent.click(screen.getByTestId("device-step-steps-fetch_0"));
    const list = await screen.findByTestId("device-step-list-fetch_0");
    expect(list.querySelectorAll("li")).toHaveLength(2);
    // INV-2 / ADR recording-step-list-not-opchain-surface: the editor is the Portal's.
    expect(list.querySelectorAll("input, textarea, select")).toHaveLength(0);
  });

  it("runs a test on this machine and shows where it failed", async () => {
    ipc.testReplayStart.mockResolvedValue({ test_replay_id: "etr_1a2b3c4d", verdict: "pending", stale: false });
    ipc.testReplayGet.mockResolvedValue({
      test_replay_id: "etr_1a2b3c4d", verdict: "fail", stale: false, failed_step_seq: 6, fail_reason: "step_failed",
      diff: { ok: false, required_columns: { missing: ["Số HĐ"], ok: false } },
    });
    const { rerender } = render(<ul><TeachDeviceStep sessionId="ts_7f3a" step={STEP} latest={undefined} /></ul>);
    fireEvent.click(screen.getByTestId("device-step-test-fetch_0"));
    await waitFor(() =>
      expect(ipc.testReplayStart).toHaveBeenCalledWith({ teach_session_id: "ts_7f3a", step_key: "fetch_0", recording_id: "rec_A" }),
    );
    expect((await screen.findByTestId("test-replay-result")).getAttribute("data-verdict")).toBe("pending");
    // The verdict arrives on the session stream; the card then reads the result.
    rerender(<ul><TeachDeviceStep sessionId="ts_7f3a" step={STEP} latest={{ id: "etr_1a2b3c4d", verdict: "fail" }} /></ul>);
    await waitFor(() => expect(screen.getByTestId("test-replay-result").textContent).toContain("Không đạt ở bước 7"));
    expect(screen.getByTestId("test-replay-diff").textContent).toContain("Thiếu cột: Số HĐ");
  });
});

describe("a shift watched live (R-16, R-8)", () => {
  const WAIT = { step_id: "fetch_0", origin: "https://portal.example", profile_mode: "isolated", profile_key: "a".repeat(64), row_label: "Đà Nẵng", job_id: "ej_7" };

  beforeEach(() => {
    ipc.runsSubscribe.mockResolvedValue({ stream_id: "run_s1" });
  });

  it("says what the run is doing now, and on which machine (#3326)", async () => {
    ipc.runsSubscribe.mockResolvedValue({ stream_id: "s1" });
    ipc.runActivityGet.mockResolvedValueOnce({ text: "Đang làm trên máy LAPTOP-01: Đọc tên file." });
    render(<RunLivePanel runId="run_1" onClose={vi.fn()} />);
    expect((await screen.findByTestId("run-live-step")).textContent).toContain("LAPTOP-01: Đọc tên file");
  });

  it.each(["status_403:FORBIDDEN", "status_404:Not Found"])("a run this account may not see is asked for once, and is not called broken (#3345): %s", async (answer) => {
    ipc.runsSubscribe.mockRejectedValue(answer);
    render(<RunLivePanel runId="run_1" onClose={vi.fn()} />);
    await screen.findByText(/không xem được diễn biến .* không phải lỗi của lượt chạy/);
    await new Promise((r) => setTimeout(r, 700)); // the first retry would come within 500 ms
    expect(ipc.runsSubscribe).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("run-live").textContent).not.toMatch(/status_|đang nối lại|Đang kết nối/);
  });

  it("a failed run says at which step and why (#3345)", async () => {
    const said = "Dừng ở bước «Đọc hồ sơ trên Inside». Lý do: Không tìm thấy nhân viên.";
    render(<RunLivePanel runId="run_1" onClose={vi.fn()} />);
    await waitFor(() => expect(ipc.runsSubscribe).toHaveBeenCalled());
    ipc.runActivityGet.mockRejectedValueOnce("transport:dropped").mockResolvedValueOnce({ status: "failed", text: said });
    push("run_s1", envelope(1, "run.failed", {}));
    expect((await screen.findByTestId("run-live-failure", {}, { timeout: 3000 })).textContent).toBe(said);
  });

  it("shows map items i/N and a per-row sign-in box resumed through the Portal's route", async () => {
    ipc.deviceJobRetry.mockResolvedValue({ ok: true });
    render(<RunLivePanel runId="run_1" onClose={() => {}} />);
    await waitFor(() => expect(ipc.runsSubscribe).toHaveBeenCalledWith("run_1", "0")); // UI-2: from the start
    push("run_s1", envelope(1, "map_item", { step_id: "fetch_0", index: 0, total: 3, status: "ok", row_label: "Hà Nội" }));
    push("run_s1", envelope(2, "awaiting_login", WAIT));

    const box = await screen.findByTestId("run-login");
    expect(box.textContent).toContain("Đăng nhập cho: Đà Nẵng");
    expect(box.querySelector("input")).toBeNull(); // never a password field here (R-8)
    expect(screen.getByTestId("run-map-fetch_0").textContent).toContain("[1/3] Hà Nội — Xong");
    // TaskProgress (cowork-sheet-row-enrich): the plain x/N line above the rows.
    expect(screen.getByTestId("run-map-progress").textContent).toContain("Đang xử lý dòng 2/3");

    fireEvent.click(screen.getByTestId("run-login-resume"));
    await waitFor(() => expect(ipc.deviceJobRetry).toHaveBeenCalledWith("ej_7"));
    await waitFor(() => expect(screen.getByTestId("run-login").textContent).toContain("Đã báo"));

    // The server's word closes it — the same event the Portal's click produces.
    push("run_s1", envelope(3, "run.login_resolved", {}));
    await waitFor(() => expect(screen.queryByTestId("run-login")).toBeNull());
  });

  it("offers to delete the row's isolated profile, and says why the host refused", async () => {
    ipc.profileDelete.mockRejectedValueOnce("invalid_request:profile_in_use").mockResolvedValueOnce(undefined);
    render(<RunLivePanel runId="run_1" onClose={() => {}} />);
    await waitFor(() => expect(ipc.runsSubscribe).toHaveBeenCalled());
    push("run_s1", envelope(1, "awaiting_login", WAIT));
    fireEvent.click(await screen.findByTestId("run-login-profile-delete"));
    await waitFor(() => expect(screen.getByTestId("run-login").textContent).toContain("Hãy đóng cửa sổ Chrome"));
    expect(ipc.profileDelete).toHaveBeenCalledWith("a".repeat(64));
    fireEvent.click(screen.getByTestId("run-login-profile-delete"));
    await screen.findByTestId("run-login-profile-deleted");
  });

  it("never offers to delete the person's own Chrome", async () => {
    render(<RunLivePanel runId="run_1" onClose={() => {}} />);
    await waitFor(() => expect(ipc.runsSubscribe).toHaveBeenCalled());
    push("run_s1", envelope(1, "awaiting_login", { ...WAIT, profile_mode: "default", profile_key: null }));
    await screen.findByTestId("run-login");
    expect(screen.queryByTestId("run-login-profile-delete")).toBeNull();
  });

  it("closes the box when the Portal resumed it, without a click here", async () => {
    render(<RunLivePanel runId="run_1" onClose={() => {}} />);
    await waitFor(() => expect(ipc.runsSubscribe).toHaveBeenCalled());
    push("run_s1", envelope(1, "awaiting_login", WAIT));
    await screen.findByTestId("run-login");
    push("run_s1", envelope(2, "map_item", { step_id: "fetch_0", index: 1, total: 3, status: "running", row_label: "Đà Nẵng" }));
    await waitFor(() => expect(screen.queryByTestId("run-login")).toBeNull());
    expect(ipc.deviceJobRetry).not.toHaveBeenCalled();
  });

  it("draws the result card from the summary when the shift ends", async () => {
    ipc.runSummaryGet.mockResolvedValue({
      run_id: "run_1", created_at: "x", narrative: null, narrative_status: "held",
      numbers: { counts: { matched: 1204, mismatched: 7 } }, artifacts: [{ artifact_id: 7, name: "ket-qua.xlsx" }],
    });
    render(<RunLivePanel runId="run_1" onClose={() => {}} />);
    await waitFor(() => expect(ipc.runsSubscribe).toHaveBeenCalled());
    push("run_s1", envelope(9, "run_result", { run_id: "run_1", narrative_status: "held" }));
    const card = await screen.findByTestId("card-run_result");
    expect(ipc.runSummaryGet).toHaveBeenCalledWith("run_1");
    expect(card.textContent).toContain("1.204");
    expect(screen.getByTestId("run-result-held")).toBeTruthy();
    expect(screen.queryByTestId("run-result-narrative")).toBeNull();
  });

  it("shows a long row-by-row run's diff and row summary from the summary (after the chat relay)", async () => {
    ipc.runSummaryGet.mockResolvedValue({
      run_id: "run_1", created_at: "x", narrative: null, narrative_status: "none",
      numbers: { counts: { result_rows: 3 } }, artifacts: [{ artifact_id: 9, name: "ban-sao.xlsx" }],
      summary: { ok: 2, partial: 0, failed: 1, total: 3 },
      diff: [{ row_key: "r2", label: "Dòng 2", field: "Lượt thích", old: 10, new: 19, approx: false, note: "✅ Đã cập nhật" },
        { row_key: "r4", label: "Dòng 4", field: "Lượt thích", old: 5, new: null, approx: false, note: "❌ Trang cần đăng nhập" }],
    });
    render(<RunLivePanel runId="run_1" onClose={() => {}} />);
    await waitFor(() => expect(ipc.runsSubscribe).toHaveBeenCalled());
    push("run_s1", envelope(9, "run_result", { run_id: "run_1", narrative_status: "none" }));
    await screen.findByTestId("card-run_result");
    expect(screen.getByTestId("run-result-summary").textContent).toBe(
      "2/3 dòng đã cập nhật · 1 dòng không đọc được (xem lý do bên dưới)");
    const diff = screen.getByTestId("run-result-diff");
    expect(diff.querySelector('[data-row-key="r2"]')?.textContent).toContain("10 → 19");
    expect(diff.querySelector('[data-row-key="r4"]')?.textContent).toContain("(giữ nguyên)");
  });

  const PARTIAL = {
    run_id: "run_1", created_at: "x", narrative: null, narrative_status: "none",
    numbers: { counts: { result_rows: 3 } }, artifacts: [{ artifact_id: 9, name: "ban-sao.xlsx" }],
    summary: { ok: 2, partial: 0, failed: 1, total: 3 },
  };
  const RECOVERY = {
    card: "error_recovery", run_id: "run_1", title: "Một số dòng chưa đọc được",
    reason_text: "1/3 dòng chưa có số mới.", failed_rows: 1,
    actions: [{ id: "sheet_read:retry:run_1", label: "Thử lại các dòng lỗi", kind: "retry_failed" },
      { id: "dismiss", label: "Để sau", kind: "dismiss" }],
  };
  const fakeChat = (): CoworkChat => ({
    turns: [], runs: {}, runOrigin: {}, late: {}, decisions: {}, settleRun: vi.fn(), busy: false, conversationId: () => "conv_test",
    ask: vi.fn(), attach: vi.fn(), pickChip: vi.fn(), submitForm: vi.fn(), confirm: vi.fn(),
    resumeRun: vi.fn(), openLink: vi.fn(), reset: vi.fn(),
    activeConversation: "conv_000000000000", hasOlder: false, oldestSeq: null, restore: vi.fn(), prependOlder: vi.fn(),
  });
  const endShift = async (summary: unknown, chat: CoworkChat) => {
    ipc.runSummaryGet.mockResolvedValue(summary);
    render(<RunLivePanel runId="run_1" onClose={() => {}} chat={chat} />);
    await waitFor(() => expect(ipc.runsSubscribe).toHaveBeenCalled());
    push("run_s1", envelope(9, "run_result", { run_id: "run_1", narrative_status: "none" }));
    await screen.findByTestId("card-run_result");
  };

  it("offers 'Thử lại các dòng lỗi' from the summary of a long run, through the chat chip (R-9)", async () => {
    const chat = fakeChat();
    await endShift({ ...PARTIAL, recovery: RECOVERY }, chat);
    const card = screen.getByTestId("card-error_recovery");
    expect(card.textContent).toContain("Một số dòng chưa đọc được");
    fireEvent.click(screen.getByTestId("recovery-retry_failed"));
    expect(chat.pickChip).toHaveBeenCalledWith("sheet_read:retry:run_1", "Thử lại các dòng lỗi");
  });

  it("draws no recovery card when the summary has none", async () => {
    await endShift(PARTIAL, fakeChat());
    expect(screen.queryByTestId("card-error_recovery")).toBeNull();
  });

  it("draws no recovery card the contract does not admit", async () => {
    await endShift({ ...PARTIAL, recovery: { ...RECOVERY, actions: [] } }, fakeChat());
    expect(screen.queryByTestId("card-error_recovery")).toBeNull();
  });
});
