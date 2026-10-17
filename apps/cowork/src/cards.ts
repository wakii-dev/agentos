/**
 * The `chat_card` union (plan §2.3) and how each card is drawn.
 *
 * Three invariants live here:
 *
 * 1. **A card the client does not understand is skipped, and the turn still
 *    renders** (plan §2.2 invariant 3). [`renderCard`] returns `null` for an
 *    unknown or malformed card instead of throwing, so a server that adds a
 *    tenth card type cannot blank the conversation of an older client.
 * 2. **Nothing is ever written as HTML.** Every string from the server — answer
 *    text, citation titles, approval comments — reaches the DOM through
 *    `textContent`. That is what makes B-P0-5 hold on this side: knowledge-base
 *    text cannot become markup, so there is no injected script to reach the IPC
 *    surface in the first place.
 * 3. **Chips are data.** A `next_steps` option is rendered from the server's
 *    `options[]` (which the server builds from `definition_json.next_steps`), so
 *    this module never invents a follow-up action.
 */
import { type FormField, type FormSpec, type FormValues, isFormField, renderForm } from "./form";

/** `runs.status`, verbatim (plan §2.3). */
export const RUN_PHASES = [
  "pending",
  "running",
  "awaiting_approval",
  "degraded",
  "succeeded",
  "failed",
  "cancelled",
] as const;

export type RunPhase = (typeof RUN_PHASES)[number];

/** Why the gateway is asking instead of answering. */
export type ClarifyReason =
  | "ambiguous"
  | "low_confidence"
  | "missing_params"
  | "tier_unavailable";

/** Where the manager's identity came from — shown so "sếp" is attributable. */
export type ManagerSource = "keycloak" | "hrm" | "user_override";

/**
 * The two values `POST /approvals/{id}/decide` accepts.
 *
 * Lives here, with the approval card, because this is the module that owns the
 * approval shape — and `ipc.ts` imports it as a type so that the IPC door stays
 * free of decision literals (the B-P0-5 grep gate reads that file).
 */
export type DecisionStatus = "approved" | "rejected";

export interface ThinkingCard {
  readonly card: "thinking";
  readonly text: string;
}

export interface CitationCard {
  readonly card: "citation";
  readonly doc_id: string;
  readonly title: string;
  readonly section: string | null;
  readonly url: string | null;
}

export interface ClarifyOption {
  readonly label: string;
  readonly title: string;
  readonly p: number;
}

export interface ClarifyCard {
  readonly card: "clarify";
  readonly turn_id: string;
  readonly reason: ClarifyReason;
  readonly question: string;
  readonly allow_free_text: boolean;
  readonly options: readonly ClarifyOption[];
}

export interface NextStepOption {
  readonly id: string;
  readonly label: string;
  readonly kind: "chip" | "link";
}

export interface NextStepsCard {
  readonly card: "next_steps";
  /** The turn these chips answer. Optional in the schema, but without it a chip
   * offered after a plain answer has no `of_turn` to post back — which is why
   * the server sends it whenever it knows the turn. */
  readonly turn_id?: string | null;
  readonly options: readonly NextStepOption[];
}

export interface FormCard extends FormSpec {
  readonly card: "form";
  readonly turn_id: string;
  readonly plan_hash: string;
}

export interface ConfirmRow {
  readonly label: string;
  readonly value: string;
}

export interface ConfirmCard {
  readonly card: "confirm";
  readonly turn_id: string;
  readonly plan_hash: string;
  readonly title: string;
  readonly effects: string;
  readonly delegation_level: string;
  readonly rows: readonly ConfirmRow[];
  readonly confirm_label: string;
  readonly cancel_label: string;
}

export interface RunStatusCard {
  readonly card: "run_status";
  readonly run_id: string;
  readonly workflow_id: string;
  readonly phase: RunPhase;
  readonly step_index: number;
  readonly steps_total: number;
  readonly step_id: string | null;
  readonly status_text: string;
  readonly degraded_reason: string | null;
  readonly artifacts: readonly unknown[];
}

export interface ApprovalCard {
  readonly card: "approval";
  readonly approval_id: string;
  readonly run_id: string;
  readonly state: "pending" | "approved" | "rejected";
  readonly approver_role: string;
  readonly approver_display: string | null;
  readonly manager_source: ManagerSource;
  readonly requested_at: string;
  readonly decided_by: string | null;
  readonly decided_at: string | null;
  readonly comment: string | null;
}

export interface HeldCard {
  readonly card: "held";
  readonly reason: string;
  readonly text: string;
}

export type ChatCard =
  | ThinkingCard
  | CitationCard
  | ClarifyCard
  | NextStepsCard
  | FormCard
  | ConfirmCard
  | RunStatusCard
  | ApprovalCard
  | HeldCard;

/** The nine card kinds, in the order plan §2.3 lists them. */
export const CHAT_CARD_KINDS = [
  "thinking",
  "citation",
  "clarify",
  "next_steps",
  "form",
  "confirm",
  "run_status",
  "approval",
  "held",
] as const;

export type ChatCardKind = (typeof CHAT_CARD_KINDS)[number];

/** What a card can ask the chat screen to do. */
export interface CardHandlers {
  /**
   * A chip or a clarify option was picked. `chipId` is what goes into
   * `message.chip_id`: a `next_steps` option's `id`, or a clarify option's
   * `label` (the intent label the gateway pins as `chosen_label`).
   */
  onChip(chipId: string, title: string): void;
  onFormSubmit(card: FormCard, values: FormValues): void;
  onConfirm(card: ConfirmCard, decision: "approve" | "cancel"): void;
  /** Open the decision surface for an approval the user may decide. */
  onReview(card: ApprovalCard): void;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStringOrNull(value: unknown): boolean {
  return typeof value === "string" || value === null;
}

/**
 * Narrows an unknown payload to a card.
 *
 * Checks only what the renderer dereferences. The server owns the full schema
 * (`ai/chat_card_schema.py`); duplicating it here would be a second copy to
 * drift, and over-strict client validation would drop cards the server legally
 * extended with a new optional member.
 */
export function isChatCard(value: unknown): value is ChatCard {
  if (!isRecord(value)) return false;
  const kind = value.card;
  if (typeof kind !== "string") return false;
  switch (kind) {
    case "thinking":
    case "held":
      return typeof value.text === "string";
    case "citation":
      return typeof value.doc_id === "string" && typeof value.title === "string";
    case "clarify":
      return typeof value.question === "string" && Array.isArray(value.options);
    case "next_steps":
      return Array.isArray(value.options);
    case "form":
      return (
        typeof value.form_id === "string" &&
        typeof value.plan_hash === "string" &&
        Array.isArray(value.fields) &&
        value.fields.every(isFormField) &&
        (value.advanced === undefined
          || (Array.isArray(value.advanced) && value.advanced.every(isFormField)))
      );
    case "confirm":
      return typeof value.plan_hash === "string" && Array.isArray(value.rows);
    case "run_status":
      return (
        typeof value.run_id === "string" &&
        typeof value.phase === "string" &&
        (RUN_PHASES as readonly string[]).includes(value.phase)
      );
    case "approval":
      return (
        typeof value.approval_id === "string" &&
        typeof value.state === "string" &&
        isStringOrNull(value.approver_display ?? null)
      );
    default:
      // A tenth card kind: unknown, so not rendered — and not an error.
      return false;
  }
}

function element(tag: string, className: string, text?: string): HTMLElement {
  const node = document.createElement(tag);
  node.className = className;
  // textContent, never innerHTML: server text must not be able to become markup.
  if (text !== undefined) node.textContent = text;
  return node;
}

function shell(kind: ChatCardKind, className = ""): HTMLElement {
  const node = element("section", `card ${kind} ${className}`.trim());
  node.dataset.testid = `card-${kind}`;
  node.dataset.card = kind;
  return node;
}

function chipButton(id: string, title: string, onChip: CardHandlers["onChip"]): HTMLButtonElement {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "chip";
  button.dataset.testid = `chip-${id}`;
  button.dataset.chipId = id;
  button.textContent = title;
  button.addEventListener("click", () => onChip(id, title));
  return button;
}

function renderCitation(card: CitationCard): HTMLElement {
  const node = shell("citation");
  const section = card.section ? ` · ${card.section}` : "";
  node.append(element("span", "citation-title", `${card.title}${section}`));
  node.dataset.docId = card.doc_id;
  return node;
}

function renderClarify(card: ClarifyCard, handlers: CardHandlers): HTMLElement {
  const node = shell("clarify");
  node.dataset.reason = card.reason;
  node.append(element("p", "question", card.question));
  const options = element("div", "chips");
  for (const option of card.options) {
    // The chip id for a clarify option is the intent label: it is what the
    // gateway pins as `chosen_label` on the next turn.
    options.append(chipButton(option.label, option.title, handlers.onChip));
  }
  node.append(options);
  return node;
}

function renderNextSteps(card: NextStepsCard, handlers: CardHandlers): HTMLElement {
  const node = shell("next_steps");
  const options = element("div", "chips");
  for (const option of card.options) {
    if (option.kind !== "chip") continue;
    options.append(chipButton(option.id, option.label, handlers.onChip));
  }
  node.append(options);
  return node;
}

function renderConfirm(card: ConfirmCard, handlers: CardHandlers): HTMLElement {
  const node = shell("confirm");
  node.dataset.planHash = card.plan_hash;
  node.append(element("h3", "title", card.title));
  const list = element("dl", "rows");
  for (const row of card.rows) {
    list.append(element("dt", "", row.label), element("dd", "", row.value));
  }
  node.append(list);
  node.append(
    element("p", "effects", `Hiệu ứng: ${card.effects} · mức uỷ quyền ${card.delegation_level}`),
  );

  const actions = element("div", "actions");
  const accept = document.createElement("button");
  accept.type = "button";
  accept.dataset.testid = "confirm-submit";
  accept.textContent = card.confirm_label;
  accept.addEventListener("click", () => handlers.onConfirm(card, "approve"));

  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.className = "secondary";
  cancel.dataset.testid = "confirm-cancel";
  cancel.textContent = card.cancel_label;
  cancel.addEventListener("click", () => handlers.onConfirm(card, "cancel"));

  actions.append(accept, cancel);
  node.append(actions);
  return node;
}

function renderRunStatus(card: RunStatusCard): HTMLElement {
  const node = shell("run_status");
  node.dataset.phase = card.phase;
  node.dataset.runId = card.run_id;
  node.append(element("p", "status-text", card.status_text));
  if (card.steps_total > 0) {
    node.append(
      element("p", "progress", `Bước ${card.step_index}/${card.steps_total}`),
    );
  }
  // Only meaningful for `degraded`, and the plan says it is null otherwise —
  // render whatever the server sent rather than inferring a reason.
  if (card.degraded_reason) {
    node.append(element("p", "degraded", `Lý do: ${card.degraded_reason}`));
  }
  return node;
}

function renderApproval(card: ApprovalCard, handlers: CardHandlers): HTMLElement {
  const node = shell("approval");
  node.dataset.state = card.state;
  node.dataset.approvalId = card.approval_id;
  const who = card.approver_display ?? card.approver_role;
  node.append(element("p", "who", `Chờ ${who} duyệt (nguồn: ${card.manager_source})`));
  if (card.decided_by) {
    node.append(element("p", "decided", `${card.decided_by} đã quyết định: ${card.state}`));
  }
  if (card.comment) {
    node.append(element("p", "comment", card.comment));
  }
  if (card.state === "pending") {
    const open = document.createElement("button");
    open.type = "button";
    open.dataset.testid = `review-${card.approval_id}`;
    open.textContent = "Mở phiếu duyệt";
    open.addEventListener("click", () => handlers.onReview(card));
    node.append(open);
  }
  return node;
}

/**
 * Draws one card, or returns `null` when it is not a card this client knows.
 *
 * `null` is the contract: the caller skips it and keeps rendering the rest of
 * the turn.
 */
export function renderCard(value: unknown, handlers: CardHandlers): HTMLElement | null {
  if (!isChatCard(value)) return null;
  switch (value.card) {
    case "thinking": {
      const node = shell("thinking");
      node.append(element("p", "text", value.text));
      return node;
    }
    case "held": {
      const node = shell("held");
      node.dataset.reason = value.reason;
      node.append(element("p", "text", value.text));
      return node;
    }
    case "citation":
      return renderCitation(value);
    case "clarify":
      return renderClarify(value, handlers);
    case "next_steps":
      return renderNextSteps(value, handlers);
    case "form": {
      const node = shell("form");
      node.dataset.planHash = value.plan_hash;
      const spec: FormSpec = {
        form_id: value.form_id,
        title: value.title,
        submit_label: value.submit_label,
        fields: value.fields as readonly FormField[],
        advanced: (value.advanced ?? []) as readonly FormField[],
      };
      node.append(renderForm(spec, (values) => handlers.onFormSubmit(value, values)));
      return node;
    }
    case "confirm":
      return renderConfirm(value, handlers);
    case "run_status":
      return renderRunStatus(value);
    case "approval":
      return renderApproval(value, handlers);
  }
}
