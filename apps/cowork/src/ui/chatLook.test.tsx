/** What the first person to run HR-17 from the chat tripped over (#3300, 2026-12-16). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Transport } from "../api";
import type { ApprovalCard, ChatCard, RunResultCard, RunResultTable, RunStatusCard } from "../cards";
import { SAMPLES } from "../test/samples";
import { ApprovalView } from "./ApprovalView";
import { ChatPanel } from "./ChatPanel";
import { chatShowsResult } from "./RunLivePanel";
import { RunResultView } from "./RunResultView";
import { outcomeTally } from "./RunResultTally";
import { TaskBlock } from "./TaskBlock";
import { groupTasks, taskTitle } from "./TaskBlockGroups";
import { type CoworkChat, type Turn, useCoworkChat } from "./useCoworkChat";

vi.mock("../ipc", () => ({ isDesktopHost: () => true, artifactDownloadUrl: vi.fn(), portalOpen: vi.fn() }));
vi.mock("./ChatAttach", async (original) => ({
  ...(await original<object>()), useChatAttach: () => ({ enabled: false, pending: null, error: "", dragOver: false }),
}));
afterEach(cleanup);

const approval = SAMPLES.approval as ApprovalCard;
const running = (phase: RunStatusCard["phase"]) =>
  ({ late: {}, runs: { [approval.run_id]: { ...(SAMPLES.run_status as RunStatusCard), phase } } }) as unknown as CoworkChat;

describe("an approval in the chat", () => {
  it.each([["awaiting_approval", true], ["running", false], ["succeeded", false], ["failed", false]] as const)(
    "offers the review only while the run waits for it (%s)", (phase, open) => {
      render(<ApprovalView card={approval} chat={running(phase)} onReview={vi.fn()} />);
      expect(screen.queryByRole("button", { name: "Mở phiếu duyệt" }) !== null).toBe(open);
      expect(screen.queryByText("Chờ duyệt") !== null).toBe(open);
    });

  it("closes itself when the host says the ticket is no longer pending, without the code", async () => {
    const review = vi.fn().mockRejectedValue("invalid_request:approval_not_pending:appr_1");
    const chat = { ...running("awaiting_approval"), settleRun: vi.fn() } as unknown as CoworkChat;
    render(<ApprovalView card={approval} chat={chat} onReview={review} />);
    await act(async () => { fireEvent.click(screen.getByRole("button")); });
    expect(screen.getByTestId("card-approval").textContent).toMatch(/^Phiếu duyệt đã được xử lý/);
    // The run may wait for a second ticket: where to find it, and no phase made up here.
    expect(screen.getByTestId("card-approval").textContent).toContain("Hộp việc");
    expect(chat.settleRun).not.toHaveBeenCalled();
  });

  it("says what to do when the window could not be opened, and keeps the button", async () => {
    render(<ApprovalView card={approval} chat={running("awaiting_approval")} onReview={vi.fn().mockRejectedValue("host:window_missing:approval")} />);
    await act(async () => { fireEvent.click(screen.getByRole("button")); });
    expect(screen.getByRole("alert").textContent).toContain("Chưa mở được phiếu duyệt");
    expect(screen.getByRole("alert").textContent).not.toContain("window_missing");
    expect(screen.getByRole("button")).toBeTruthy();
  });

  it("never shows a role code as a person", () => {
    render(<ApprovalView card={{ ...approval, approver_display: null }} chat={running("awaiting_approval")} onReview={vi.fn()} />);
    expect(screen.getByTestId("card-approval").textContent).not.toContain(approval.approver_role);
  });
});

const TABLE = {
  step_id: "s14", title: "Gửi từng file", status: "succeeded", columns: ["name", "group", "note"],
  column_labels: ["Tên file", "Kết quả", "Ghi chú"], value_labels: { group: { done: "Đã xong", to_fix: "Cần sửa" } },
  rows: [["a.pdf", "done", null], ["b.pdf", "to_fix", "Sai mã"], ["c.pdf", "to_fix", "Sai tên"]],
  row_count: 3, truncated: false,
} as unknown as RunResultTable;
const result = (results: RunResultTable[] | undefined) => ({
  card: "run_result", run_id: "run_1", numbers: { counts: { result_rows: 3 }, rules: [] }, narrative: null,
  narrative_status: "none", artifacts: [], ...(results ? { results } : {}),
}) as unknown as RunResultCard;

describe("the result in the chat", () => {
  it("leads with how many rows ended how, and leaves an empty note empty", () => {
    render(<RunResultView card={result([TABLE])} variant="summary" onOpenDetail={vi.fn()} />);
    expect(screen.getByTestId("run-results-tally").textContent).toBe("Kết quảĐã xong: 1Cần sửa: 2");
    expect(screen.queryByText("chưa có")).toBeNull();
    expect(screen.queryByTestId("run-result-counts")).toBeNull();  // "Số dòng kết quả 3" over a table of 3
    expect(screen.queryByTestId("run-result-open")).toBeNull();    // nothing more to see there
  });

  it("keeps the number and the way in when there is no table", () => {
    render(<RunResultView card={result(undefined)} variant="summary" onOpenDetail={vi.fn()} />);
    expect(screen.getByTestId("run-result-counts").textContent).toContain("3");
    expect(screen.getByTestId("run-result-open")).toBeTruthy();
  });

  it("counts nothing it cannot count whole", () => {
    expect(outcomeTally({ ...TABLE, row_count: 300 })).toBeNull();  // the card holds a part
    expect(outcomeTally({ ...TABLE, value_labels: undefined } as RunResultTable)).toBeNull();
    expect(outcomeTally({ ...TABLE, rows: [...TABLE.rows.slice(1), ["d.pdf", "other", null]] } as RunResultTable)).toBeNull();
  });
});

describe("the live panel beside the chat", () => {
  const chat = (cards: unknown[], late = {}) =>
    ({ turns: [{ role: "assistant", cards }], late }) as unknown as CoworkChat;
  const big = { ...TABLE, status: "too_large_for_chat", rows: [] } as unknown as RunResultTable;

  it.each([
    ["the chat drew it", chat([result([TABLE])]), true],
    ["it arrived after the turn", chat([], { run_1: { result: result([TABLE]) } }), true],
    ["only the run is known", chat([SAMPLES.run_status]), false],
    ["a table was too large for the chat", chat([result([TABLE, big])]), false],
    ["there are cell changes", chat([{ ...result([TABLE]), diff: [{}] }]), false],
    ["another run's result", chat([{ ...result([TABLE]), run_id: "run_2" }]), false],
  ])("leaves the result out only when it is in the chat: %s", (_name, open, shown) => {
    expect(chatShowsResult(open, "run_1")).toBe(shown);
  });

  it("the chat keeps the way to a table that was too large for it", () => {
    render(<RunResultView card={result([big])} variant="summary" onOpenDetail={vi.fn()} />);
    expect(screen.getByTestId("run-result-open")).toBeTruthy();
    expect(screen.getByTestId("run-result-counts")).toBeTruthy();
  });
});

it("a task is called by the process the person confirmed", () => {
  const turns = [
    { id: "a1", role: "assistant", text: "", streaming: false, cards: [SAMPLES.confirm as ChatCard] },
    { id: "a2", role: "assistant", text: "", streaming: false, cards: [], ofTurn: (SAMPLES.confirm as { turn_id: string }).turn_id },
  ] as unknown as Turn[];
  const status = SAMPLES.run_status as RunStatusCard;
  const { blocks } = groupTasks(turns, { [status.run_id]: status }, { [status.run_id]: "a2" });
  expect([...blocks.values()].map(taskTitle)).toEqual(["Tạo đơn nghỉ phép"]);
});

it("Enter that ends a word in the input method does not send it", async () => {
  Element.prototype.scrollTo = vi.fn();
  const send = vi.fn().mockResolvedValue(undefined);
  function Harness() {
    const chat = useCoworkChat({ chat: send } as unknown as Transport);
    return <ChatPanel chat={chat} onReview={vi.fn()} />;
  }
  render(<Harness />);
  const input = screen.getByLabelText("Câu hỏi hoặc việc cần làm");
  fireEvent.change(input, { target: { value: "xin chao" } });
  fireEvent.keyDown(input, { key: "Enter", isComposing: true });
  fireEvent.keyDown(input, { key: "Enter", keyCode: 229 });  // WebKit
  expect(send).not.toHaveBeenCalled();
  await act(async () => { fireEvent.keyDown(input, { key: "Enter" }); });
  expect(send).toHaveBeenCalledTimes(1);
});

describe("a task that waits for approval", () => {
  const block = (phase: RunStatusCard["phase"]) => {
    const status = { ...(SAMPLES.run_status as RunStatusCard), run_id: approval.run_id, phase, status_text: "" };
    const turns = [{ id: "a1", role: "assistant", text: "", streaming: false, cards: [approval] }] as unknown as Turn[];
    const chat = { turns, runs: { [approval.run_id]: status }, runOrigin: { [approval.run_id]: "a1" }, late: {},
      settleRun: vi.fn(), decisions: {} } as unknown as CoworkChat;
    const { blocks } = groupTasks(turns, chat.runs, chat.runOrigin);
    expect(blocks.size).toBe(1);
    render(<TaskBlock block={{ ...[...blocks.values()][0]!, streaming: true }} chat={chat} onReview={vi.fn()} onOpenRun={vi.fn()} />);
  };

  it("has the ticket and its button inside the block, and says so once", () => {
    block("awaiting_approval");
    expect(screen.getByTestId("task-block").contains(screen.getByRole("button", { name: "Mở phiếu duyệt" }))).toBe(true);
    expect(screen.queryByTestId("task-block-notice")).toBeNull();
  });

  it("drops the ticket, the steps and the live view once the run is over", () => {
    block("succeeded");
    expect(screen.getAllByText("Xong")).toHaveLength(1);
    expect(screen.queryByTestId("card-approval")).toBeNull();
    expect(screen.queryByText(/Bước \d/)).toBeNull();
    expect(screen.queryByTestId("run-status-open")).toBeNull();
  });
});
