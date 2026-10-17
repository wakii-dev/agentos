import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  CHAT_CARD_KINDS,
  type CardHandlers,
  type ChatCard,
  isChatCard,
  renderCard,
} from "./cards";

function handlers() {
  // `satisfies` keeps each mock's concrete signature (so `toHaveBeenCalledWith`
  // is checked) while proving the object is a valid `CardHandlers`.
  return {
    onChip: vi.fn<CardHandlers["onChip"]>(),
    onFormSubmit: vi.fn<CardHandlers["onFormSubmit"]>(),
    onConfirm: vi.fn<CardHandlers["onConfirm"]>(),
    onReview: vi.fn<CardHandlers["onReview"]>(),
  } satisfies CardHandlers;
}

/** One valid instance of each of the nine kinds (plan §2.3). */
const SAMPLES: Record<(typeof CHAT_CARD_KINDS)[number], ChatCard> = {
  thinking: { card: "thinking", text: "Đang tra quy định…" },
  citation: {
    card: "citation",
    doc_id: "kb_7f1",
    title: "Quy chế nghỉ phép 2026",
    section: "Điều 4",
    url: null,
  },
  clarify: {
    card: "clarify",
    turn_id: "turn_a91c3f",
    reason: "low_confidence",
    question: "Anh chị muốn làm việc nào ạ?",
    allow_free_text: true,
    options: [
      { label: "workflow:wf_leave_request", title: "Xin nghỉ phép", p: 0.52 },
      { label: "kb:default", title: "Hỏi đáp quy trình/quy định", p: 0.48 },
    ],
  },
  next_steps: {
    card: "next_steps",
    options: [{ id: "leave_request", label: "Xin nghỉ phép", kind: "chip" }],
  },
  form: {
    card: "form",
    form_id: "leave_request",
    turn_id: "turn_a91c3f",
    plan_hash: "sha256:7b9c",
    title: "Xin nghỉ phép",
    submit_label: "Tiếp tục",
    fields: [
      {
        name: "start_date",
        type: "date",
        label: "Ngày bắt đầu",
        required: true,
        value: "2026-10-20",
        source: "derived",
      },
      { name: "days", type: "integer", label: "Số ngày", required: true, value: 1, min: 1, max: 30 },
    ],
    advanced: [
      {
        name: "leave_type",
        type: "enum",
        label: "Loại phép",
        required: true,
        values: ["annual", "sick", "unpaid"],
        value: "annual",
      },
    ],
  },
  confirm: {
    card: "confirm",
    turn_id: "turn_a91c3f",
    plan_hash: "sha256:7b9c",
    title: "Xác nhận tạo đơn nghỉ phép",
    effects: "write",
    delegation_level: "L3",
    rows: [
      { label: "Ngày bắt đầu", value: "20/10/2026" },
      { label: "Số ngày", value: "1" },
    ],
    confirm_label: "Tạo đơn",
    cancel_label: "Thôi",
  },
  run_status: {
    card: "run_status",
    run_id: "run_1",
    workflow_id: "wf_leave_request",
    phase: "running",
    step_index: 2,
    steps_total: 4,
    step_id: "check_balance",
    status_text: "Đang kiểm số dư phép…",
    degraded_reason: null,
    artifacts: [],
  },
  approval: {
    card: "approval",
    approval_id: "appr_1",
    run_id: "run_1",
    state: "pending",
    approver_role: "finance.approver",
    approver_display: "Nguyễn Văn A",
    manager_source: "user_override",
    requested_at: "2026-10-16T10:30:00Z",
    decided_by: null,
    decided_at: null,
    comment: null,
  },
  held: {
    card: "held",
    reason: "verify_failed",
    text: "Em giữ lại câu trả lời vì chưa chứng minh được bằng tài liệu.",
  },
};

beforeEach(() => {
  document.body.replaceChildren();
});

describe("isChatCard", () => {
  it("accepts every one of the nine documented kinds", () => {
    for (const kind of CHAT_CARD_KINDS) {
      expect(isChatCard(SAMPLES[kind]), kind).toBe(true);
    }
  });

  it("rejects anything that is not a card", () => {
    for (const value of [null, undefined, 42, "thinking", [], {}, { card: 7 }]) {
      expect(isChatCard(value)).toBe(false);
    }
  });

  it("rejects a known kind whose required member is missing", () => {
    expect(isChatCard({ card: "citation", title: "no doc id" })).toBe(false);
    expect(isChatCard({ card: "run_status", run_id: "r", phase: "not_a_phase" })).toBe(false);
    expect(isChatCard({ card: "form", form_id: "f", plan_hash: "h", fields: [{}] })).toBe(false);
  });
});

describe("renderCard", () => {
  it("renders each kind with its own test hook", () => {
    for (const kind of CHAT_CARD_KINDS) {
      const node = renderCard(SAMPLES[kind], handlers());
      expect(node, kind).not.toBeNull();
      expect(node?.dataset.card, kind).toBe(kind);
      expect(node?.dataset.testid, kind).toBe(`card-${kind}`);
    }
  });

  it("skips a card kind it does not know, instead of throwing", () => {
    // The invariant of plan §2.2: an older client must keep rendering a turn
    // that contains a card type added later.
    expect(renderCard({ card: "answer_meta", score: 0.9 }, handlers())).toBeNull();
    expect(renderCard({ card: "thinking" }, handlers())).toBeNull();
    expect(renderCard(undefined, handlers())).toBeNull();
  });

  it("never turns server text into markup", () => {
    const hostile = '<img src=x onerror="globalThis.__pwned = true"><script>alert(1)</script>';
    const node = renderCard({ card: "thinking", text: hostile }, handlers());
    expect(node).not.toBeNull();
    document.body.append(node as HTMLElement);

    // The text is shown verbatim and no element was created from it.
    expect(node?.textContent).toContain(hostile);
    expect(node?.querySelector("img")).toBeNull();
    expect(node?.querySelector("script")).toBeNull();
    expect((globalThis as Record<string, unknown>).__pwned).toBeUndefined();
  });

  it("sends a next_steps chip back by its id", () => {
    const spy = handlers();
    const node = renderCard(SAMPLES.next_steps, spy) as HTMLElement;
    node.querySelector<HTMLButtonElement>('[data-testid="chip-leave_request"]')?.click();
    expect(spy.onChip).toHaveBeenCalledWith("leave_request", "Xin nghỉ phép");
  });

  it("sends a clarify option back by its intent label", () => {
    // The gateway pins `chosen_label`, so the label — not the title — is what
    // has to travel (plan §2.1).
    const spy = handlers();
    const node = renderCard(SAMPLES.clarify, spy) as HTMLElement;
    node
      .querySelector<HTMLButtonElement>('[data-testid="chip-workflow:wf_leave_request"]')
      ?.click();
    expect(spy.onChip).toHaveBeenCalledWith("workflow:wf_leave_request", "Xin nghỉ phép");
  });

  it("carries the plan hash out of a confirm card, both ways", () => {
    const spy = handlers();
    const node = renderCard(SAMPLES.confirm, spy) as HTMLElement;
    expect(node.dataset.planHash).toBe("sha256:7b9c");

    node.querySelector<HTMLButtonElement>('[data-testid="confirm-submit"]')?.click();
    expect(spy.onConfirm).toHaveBeenCalledWith(SAMPLES.confirm, "approve");

    node.querySelector<HTMLButtonElement>('[data-testid="confirm-cancel"]')?.click();
    expect(spy.onConfirm).toHaveBeenCalledWith(SAMPLES.confirm, "cancel");
  });

  it("shows the raw run phase for the e2e lane and the reason only when degraded", () => {
    const running = renderCard(SAMPLES.run_status, handlers()) as HTMLElement;
    expect(running.dataset.phase).toBe("running");
    expect(running.querySelector(".degraded")).toBeNull();

    const degraded = renderCard(
      {
        ...SAMPLES.run_status,
        phase: "degraded",
        degraded_reason: "balance_days=0",
        status_text: "Số dư phép không đủ.",
      },
      handlers(),
    ) as HTMLElement;
    expect(degraded.dataset.phase).toBe("degraded");
    expect(degraded.querySelector(".degraded")?.textContent).toContain("balance_days=0");
  });

  it("offers the decision surface only while the approval is pending", () => {
    const spy = handlers();
    const pending = renderCard(SAMPLES.approval, spy) as HTMLElement;
    const open = pending.querySelector<HTMLButtonElement>('[data-testid="review-appr_1"]');
    expect(open).not.toBeNull();
    open?.click();
    expect(spy.onReview).toHaveBeenCalledWith(SAMPLES.approval);

    const decided = renderCard(
      { ...SAMPLES.approval, state: "approved", decided_by: "finance.approver" },
      spy,
    ) as HTMLElement;
    expect(decided.querySelector('[data-testid="review-appr_1"]')).toBeNull();
    expect(decided.dataset.state).toBe("approved");
  });

  it("shows where the manager came from, so a decision is attributable", () => {
    const node = renderCard(SAMPLES.approval, handlers()) as HTMLElement;
    expect(node.querySelector(".who")?.textContent).toContain("user_override");
    expect(node.querySelector(".who")?.textContent).toContain("Nguyễn Văn A");
  });

  it("renders the form through the form module, advanced fields disclosed", () => {
    const node = renderCard(SAMPLES.form, handlers()) as HTMLElement;
    expect(node.querySelector('[data-testid="form-leave_request"]')).not.toBeNull();
    expect(node.querySelector<HTMLInputElement>('[data-testid="field-start_date"]')?.value)
      .toBe("2026-10-20");
    // The technical field must not be the main surface (rules §3.5).
    const advanced = node.querySelector('[data-testid="form-advanced"]');
    expect(advanced?.querySelector('[data-testid="field-leave_type"]')).not.toBeNull();
  });
});
