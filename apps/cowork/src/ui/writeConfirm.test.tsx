/**
 * "Xác nhận gửi biểu mẫu trên máy" on screen (spec mcp-enablement R-13): what the
 * person reads (every field, sensitive ones hidden), what each button sends, and
 * the B-P0-5 split — the desktop main window can only OPEN the host window.
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, type Transport } from "../api";
import { apiRow } from "../test/writeConfirmSample";
import { HIDDEN_VALUE } from "../writeConfirm";
import { DecisionView } from "./DecisionView";
import { InboxPanel } from "./InboxPanel";

const handlers: { review?: (row: unknown) => void; write?: (row: unknown) => void } = {};
const ipc = vi.hoisted(() => ({
  decisionFromHostWindow: vi.fn(),
  writeConfirmDecisionFromHostWindow: vi.fn(),
}));
const close = vi.hoisted(() => vi.fn());

vi.mock("../ipc", () => ({
  ...ipc,
  onReviewPayload: (handler: (row: unknown) => void) => {
    handlers.review = handler;
    return Promise.resolve(() => {});
  },
  onWriteReviewPayload: (handler: (row: unknown) => void) => {
    handlers.write = handler;
    return Promise.resolve(() => {});
  },
}));
vi.mock("@tauri-apps/api/window", () => ({ getCurrentWindow: () => ({ close }) }));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const ID = "dwc_0a1b2c3d";

/** A RAW leaked value: it must never reach the screen. */
const LEAK = "hunter2-secret";

function leakyRow(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  const row = apiRow(overrides);
  const summary = row.summary as { fields: Array<Record<string, unknown>> };
  summary.fields[1] = { ...summary.fields[1], value: LEAK };
  return row;
}

function fakeTransport(mode: Transport["decisionMode"], rows: unknown[]): Transport {
  return {
    decisionMode: mode,
    approvals: () => Promise.resolve([]),
    writeConfirmations: vi.fn().mockResolvedValue({ items: rows }),
    reviewWriteConfirmation: vi.fn().mockResolvedValue(undefined),
    decideWriteConfirmation: vi.fn().mockResolvedValue({}),
    decide: vi.fn(), review: vi.fn(), chat: vi.fn(), runEvents: vi.fn(), openPortal: vi.fn(),
  } as unknown as Transport;
}

const showInbox = async (transport: Transport) => {
  render(<InboxPanel transport={transport} active onDecided={vi.fn()} register={() => {}} />);
  return await screen.findByTestId(`write-confirm-row-${ID}`);
};

describe("Inbox · Xác nhận gửi biểu mẫu trên máy", () => {
  it("shows workflow, step, site and every field, with the sensitive one hidden", async () => {
    const row = await showInbox(fakeTransport("direct", [leakyRow()]));
    expect(row.textContent).toContain("Nộp tờ khai · Gửi tờ khai");
    expect(screen.getByTestId(`write-confirm-origin-${ID}`).textContent).toBe("https://thuedientu.gdt.gov.vn");
    expect(screen.getByTestId(`write-confirm-field-${ID}-1`).textContent).toContain("0101234567");
    expect(screen.getByTestId(`write-confirm-field-${ID}-2`).textContent).toContain(HIDDEN_VALUE);
    expect(screen.getByTestId(`write-confirm-field-${ID}-3`).textContent).toContain("(để trống)");
    expect(row.textContent).toMatch(/Hết giờ chờ lúc \d\d:\d\d/);
    expect(document.body.textContent).not.toContain(LEAK);
  });

  it("confirms with standing only when the box is ticked, cancels without it", async () => {
    const transport = fakeTransport("direct", [apiRow()]);
    await showInbox(transport);
    fireEvent.click(screen.getByTestId(`write-confirm-accept-${ID}`));
    await waitFor(() => expect(transport.decideWriteConfirmation).toHaveBeenCalledWith(ID, "confirm", false));

    fireEvent.click(screen.getByLabelText("Tự duyệt các lần sau cho quy trình này"));
    fireEvent.click(screen.getByTestId(`write-confirm-accept-${ID}`));
    await waitFor(() => expect(transport.decideWriteConfirmation).toHaveBeenLastCalledWith(ID, "confirm", true));

    fireEvent.click(screen.getByTestId(`write-confirm-cancel-${ID}`));
    await waitFor(() => expect(transport.decideWriteConfirmation).toHaveBeenLastCalledWith(ID, "cancel", false));
    // Each answer re-reads the list (mount + three decisions).
    await waitFor(() => expect(transport.writeConfirmations).toHaveBeenCalledTimes(4));
  });

  it("does not offer the standing option when the tenant does not allow it", async () => {
    await showInbox(fakeTransport("direct", [apiRow({ standing_allowed: false })]));
    expect(screen.queryByTestId(`write-confirm-standing-${ID}`)).toBeNull();
    expect(screen.queryByText("Tự duyệt các lần sau cho quy trình này")).toBeNull();
  });

  it("on the desktop offers only the host window, never an answer", async () => {
    const transport = fakeTransport("native_window", [apiRow()]);
    await showInbox(transport);
    expect(screen.queryByTestId(`write-confirm-accept-${ID}`)).toBeNull();
    expect(screen.queryByTestId(`write-confirm-cancel-${ID}`)).toBeNull();
    expect(screen.queryByTestId(`write-confirm-standing-${ID}`)).toBeNull();
    fireEvent.click(screen.getByTestId(`write-confirm-review-${ID}`));
    expect(transport.reviewWriteConfirmation).toHaveBeenCalledWith(ID);
    expect(transport.decideWriteConfirmation).not.toHaveBeenCalled();
  });

  it("explains a stale answer instead of failing silently", async () => {
    const transport = fakeTransport("direct", [apiRow()]);
    (transport.decideWriteConfirmation as ReturnType<typeof vi.fn>).mockRejectedValueOnce(new ApiError(409, "x"));
    await showInbox(transport);
    fireEvent.click(screen.getByTestId(`write-confirm-accept-${ID}`));
    expect((await screen.findByTestId("write-confirms-error")).textContent).toMatch(/không còn chờ/);
  });
});

describe("Decision window · write confirmation", () => {
  it("renders the host-sent row and sends the answer from this window, then closes", async () => {
    ipc.writeConfirmDecisionFromHostWindow.mockResolvedValue({});
    render(<DecisionView />);
    act(() => handlers.write?.(leakyRow()));
    expect(screen.getByTestId("write-decision-row").textContent).toContain("Nộp tờ khai · Gửi tờ khai");
    expect(screen.getByTestId(`write-confirm-field-${ID}-2`).textContent).toContain(HIDDEN_VALUE);
    expect(document.body.textContent).not.toContain(LEAK);

    fireEvent.click(screen.getByLabelText("Tự duyệt các lần sau cho quy trình này"));
    fireEvent.click(screen.getByTestId("write-decision-accept"));
    await waitFor(() => expect(close).toHaveBeenCalled());
    expect(ipc.writeConfirmDecisionFromHostWindow).toHaveBeenCalledWith(ID, "confirm", true);
    expect(ipc.decisionFromHostWindow).not.toHaveBeenCalled();
  });

  it("cancels without standing and hides the option when not allowed", async () => {
    ipc.writeConfirmDecisionFromHostWindow.mockResolvedValue({});
    render(<DecisionView />);
    act(() => handlers.write?.(apiRow({ standing_allowed: false })));
    expect(screen.queryByTestId("write-decision-standing")).toBeNull();
    fireEvent.click(screen.getByTestId("write-decision-cancel"));
    await waitFor(() => expect(ipc.writeConfirmDecisionFromHostWindow).toHaveBeenCalledWith(ID, "cancel", false));
  });

  it("says so when the host sent an unreadable row, and offers no answer", () => {
    render(<DecisionView />);
    act(() => handlers.write?.({ confirmation_id: ID }));
    expect(screen.getByText("Không đọc được biểu mẫu này.")).toBeTruthy();
    expect(screen.getByTestId("write-decision-accept")).toHaveProperty("disabled", true);
  });

  it("still renders an approval exactly as before", () => {
    render(<DecisionView />);
    act(() => handlers.review?.({ approval_id: "appr_a", run_id: "run_a", step_id: "s", approver_role: "finance.approver", status: "pending", payload_json: { summary: "Đơn nghỉ phép" } }));
    expect(screen.getByTestId("decision-row").textContent).toContain("Đơn nghỉ phép");
    expect(screen.getByTestId("decision-accept").textContent).toBe("Duyệt");
    expect(screen.queryByTestId("write-decision-row")).toBeNull();
  });
});
