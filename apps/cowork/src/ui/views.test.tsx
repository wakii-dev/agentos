/**
 * The React views on the ui-v2 components: what a person sees and can click.
 * Replaces the old DOM-renderer tests one for one (unknown card kinds skipped,
 * derived date shown, validation, confirm bound to plan_hash, inbox once-only).
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Transport } from "../api";
import type { ChatCard, FormCard, RunStatusCard } from "../cards";
import { SAMPLES } from "../test/samples";
import { CardView, RunStatusView } from "./CardView";
import { InboxPanel } from "./InboxPanel";
import type { CoworkChat } from "./useCoworkChat";

vi.mock("../ipc", () => ({
  runPickUpload: vi.fn(),
}));
import { runPickUpload } from "../ipc";

afterEach(cleanup);

function fakeChat(): CoworkChat {
  return {
    turns: [], runs: {}, runOrigin: {}, late: {}, decisions: {}, settleRun: vi.fn(), busy: false, conversationId: () => "conv_test",
    ask: vi.fn(), attach: vi.fn(), pickChip: vi.fn(), submitForm: vi.fn(), confirm: vi.fn(),
    resumeRun: vi.fn(), openLink: vi.fn(), reset: vi.fn(),
    activeConversation: "conv_000000000000", hasOlder: false, oldestSeq: null, restore: vi.fn(), prependOlder: vi.fn(),
  };
}

const show = (card: ChatCard, chat = fakeChat()) => {
  render(<CardView card={card} chat={chat} onReview={vi.fn()} />);
  return chat;
};

describe("CardView", () => {
  it("renders nothing for kinds the answer bubble owns", () => {
    const { container } = render(<CardView card={SAMPLES.citation} chat={fakeChat()} onReview={vi.fn()} />);
    expect(container.textContent).toBe("");
  });

  it("shows the code-derived date and blocks an invalid submit", () => {
    const chat = show(SAMPLES.form);
    const form = SAMPLES.form as FormCard;
    expect(screen.getByTestId("field-start_date")).toHaveProperty("value", "2026-10-20");
    fireEvent.change(screen.getByTestId("field-days"), { target: { value: "0" } });
    fireEvent.click(screen.getByTestId("form-submit"));
    expect(screen.getByTestId("form-errors").textContent).toMatch(/từ 1/);
    expect(chat.submitForm).not.toHaveBeenCalled();
    fireEvent.change(screen.getByTestId("field-days"), { target: { value: "1" } });
    fireEvent.click(screen.getByTestId("form-submit"));
    expect(chat.submitForm).toHaveBeenCalledWith(form, expect.objectContaining({ days: 1, start_date: "2026-10-20" }));
  });

  it("uploads a run-form file through the host and submits its object key", async () => {
    // spec cowork-run-form-file-upload T-4: a `file` field renders a picker (not a
    // text box); picking uploads via the host and the form value becomes the key.
    vi.mocked(runPickUpload).mockResolvedValue({
      key: "tenants/fptshop/uploads/up_1/ca04.xlsx",
      filename: "ca04.xlsx",
      bytes: 10,
    });
    const fileForm: FormCard = {
      card: "form", form_id: "workflow:wf_ca", turn_id: "t", plan_hash: "sha256:1",
      title: "Sắp ca", submit_label: "Chạy",
      fields: [{ name: "lich_upload", type: "file", label: "Tệp lịch", required: true, value: "" }],
      advanced: [],
    };
    const chat = show(fileForm);
    // No plain text box for the upload — a pick button instead.
    expect(screen.getByTestId("field-lich_upload")).toHaveProperty("type", "hidden");
    fireEvent.click(screen.getByTestId("field-lich_upload-pick"));
    await waitFor(() =>
      expect(screen.getByTestId("field-lich_upload-name").textContent).toContain("ca04.xlsx"),
    );
    fireEvent.click(screen.getByTestId("form-submit"));
    expect(chat.submitForm).toHaveBeenCalledWith(
      fileForm,
      expect.objectContaining({ lich_upload: "tenants/fptshop/uploads/up_1/ca04.xlsx" }),
    );
  });

  it("binds the confirm button to the card's plan_hash", () => {
    const chat = show(SAMPLES.confirm);
    expect(screen.getByTestId("card-confirm").getAttribute("data-plan-hash")).toMatch(/^sha256:/);
    fireEvent.click(screen.getByTestId("confirm-submit"));
    expect(chat.confirm).toHaveBeenCalledWith(SAMPLES.confirm, "approve");
  });

  it("posts the intent LABEL for a clarify option", () => {
    const chat = show(SAMPLES.clarify);
    fireEvent.click(screen.getAllByRole("button")[0]!);
    expect(chat.pickChip).toHaveBeenCalledWith("workflow:wf_leave_request", "Xin nghỉ phép");
  });

  it("shows a shift parked on a missing login, with the raw phase for the e2e lane", () => {
    // The user-visible half of v3-teach-byot O-5: the server parks the shift and
    // says so. Before `awaiting_login` reached this side the card never got this
    // far — `isChatCard` dropped it and the person saw nothing at all.
    render(<RunStatusView card={{ ...(SAMPLES.run_status as RunStatusCard), phase: "awaiting_login" }} />);
    const node = screen.getByTestId("card-run_status");
    expect(node.getAttribute("data-phase")).toBe("awaiting_login");
    expect(node.textContent).toContain("Chờ anh chị đăng nhập");
  });
});

describe("InboxPanel", () => {
  it("renders each row once when two refreshes overlap, newest list wins", async () => {
    const pending: Array<(v: unknown) => void> = [];
    const transport = {
      decisionMode: "direct",
      approvals: () => new Promise((resolve) => pending.push(resolve)),
      decide: vi.fn(), review: vi.fn(), chat: vi.fn(), runEvents: vi.fn(),
      writeConfirmations: () => Promise.resolve({ items: [] }),
    } as unknown as Transport;
    let refresh = () => {};
    render(<InboxPanel transport={transport} active onDecided={vi.fn()} register={(h) => { refresh = h.refresh; }} />);
    act(() => refresh());
    const row = { approval_id: "appr_a", run_id: "run_a", step_id: "s", approver_role: "finance.approver", status: "pending", payload_json: {} };
    await act(async () => { pending[pending.length - 1]!([row]); });
    await act(async () => { pending[0]!([row, { ...row, approval_id: "appr_stale" }]); });
    expect(screen.getAllByTestId(/^inbox-row-/).map((n) => n.dataset.approvalId)).toEqual(["appr_a"]);
  });
});
