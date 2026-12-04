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
import type { ChatCard as ContractChatCard } from "../../../contracts/generated/ts/schemas";

import { type FormSpec, isFormField } from "./form";

/**
 * `runs.status`, verbatim (plan §2.3) — the eight values the server's
 * `chk_runs_status` CHECK admits (`migrations/_status_vocab.py`), mirrored by
 * `ai/chat_card_schema.py::RUN_PHASES` and published in
 * `contracts/schemas/chat-card.schema.json`. `runStatus.test.ts` reads that
 * contract and fails if this list drifts from it, because a phase missing here
 * is not a cosmetic gap: [`isChatCard`] rejects a `run_status` card whose phase
 * it does not know, so the card is SKIPPED and the person never learns the shift
 * stopped (the `awaiting_login` case, v3-teach-byot O-5).
 */
export const RUN_PHASES = [
  "pending",
  "running",
  "awaiting_approval",
  "awaiting_login",
  "degraded",
  "succeeded",
  "partially_failed",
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
  /** "Sửa" form (contract field; Portal renders it, Cowork ignores it for now). */
  readonly edit_form?: FormCard;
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

/**
 * `run_result` — the end-of-shift summary (spec teach-recorded-workflow-e2e
 * R-14), the generated contract type itself (`chat-card.schema.json`): numbers
 * computed by code, a narrative only when the server verified it.
 */
export type RunResultCard = Extract<ContractChatCard, { card: "run_result" }>;

/**
 * One `run_result.diff[]` row (H7): `old → new` of one cell, `new: null` = left unchanged;
 * `new` is a number, or the text written for a `kind: "text"` field (H11 §7).
 */
export type RunResultDiffRow = NonNullable<RunResultCard["diff"]>[number];

/** One `run_result.results[]` table (spec chat-run-result-tables §3) — the generated type. */
export type { RunResultTable } from "../../../contracts/generated/ts/schemas";

/**
 * The cowork-sheet-row-enrich cards (H10 + stage-2a), the generated contract
 * types themselves (`chat-card.schema.json`) — no hand copy to drift:
 * `work_plan` (TaskPlan), `sheet_preview` (ExcelPreview), `permission_request`
 * (PermissionRequest), `error_recovery` (ErrorRecovery).
 */
export type WorkPlanCard = Extract<ContractChatCard, { card: "work_plan" }>;
export type WorkPlanStep = WorkPlanCard["steps"][number];
export type SheetPreviewCard = Extract<ContractChatCard, { card: "sheet_preview" }>;
export type PermissionRequestCard = Extract<ContractChatCard, { card: "permission_request" }>;
export type ErrorRecoveryCard = Extract<ContractChatCard, { card: "error_recovery" }>;
export type RecoveryAction = ErrorRecoveryCard["actions"][number];

export type ChatCard =
  | ThinkingCard
  | CitationCard
  | ClarifyCard
  | NextStepsCard
  | FormCard
  | ConfirmCard
  | RunStatusCard
  | ApprovalCard
  | HeldCard
  | RunResultCard
  | WorkPlanCard
  | SheetPreviewCard
  | PermissionRequestCard
  | ErrorRecoveryCard;

/**
 * The nine card kinds of plan §2.3, then `run_result` (teach-recorded-workflow-e2e
 * R-14), then the four of cowork-sheet-row-enrich (H10 + stage-2a).
 */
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
  "run_result",
  "work_plan",
  "sheet_preview",
  "permission_request",
  "error_recovery",
] as const;

export type ChatCardKind = (typeof CHAT_CARD_KINDS)[number];

/**
 * A `next_steps` option of kind `link` names a Portal PAGE by path
 * (`/workflows/new/<ts_…>` for a `teach` turn, `/runs`, `/workflows/<id>`).
 * Only `/seg/seg…` with opaque segments passes — no scheme, no `//host`, no
 * query — the same rule the host applies before it opens anything
 * (`ipc_links.rs::portal_url`). Anything else is not drawn as a link.
 */
export function isPortalPath(path: string): boolean {
  return path.length <= 512 && /^(\/[A-Za-z0-9_-]{1,128}){1,8}$/.test(path);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStringOrNull(value: unknown): boolean {
  return typeof value === "string" || value === null;
}

function isCount(value: unknown): boolean {
  return Number.isInteger(value) && (value as number) >= 0;
}

const PLAN_BADGES = ["self", "teach", "permission"];
const SHEET_COLUMN_KINDS = ["url", "number", "date", "text", "empty"];
const RECOVERY_KINDS = ["retry_failed", "open_login", "reteach", "dismiss"];

function isDiffRow(row: unknown): boolean {
  return (
    isRecord(row) &&
    typeof row.row_key === "string" &&
    typeof row.label === "string" &&
    typeof row.field === "string" &&
    (row.old === null || typeof row.old === "number" || typeof row.old === "string") &&
    (row.new === null || typeof row.new === "number" || typeof row.new === "string") &&
    typeof row.approx === "boolean" &&
    typeof row.note === "string"
  );
}

function isStringArray(value: unknown): boolean {
  return Array.isArray(value) && value.every((v) => typeof v === "string");
}

/**
 * One `run_result.results[]` table (`RunResultTable`, spec chat-run-result-tables
 * §3) — only what `RunResultTablesView` dereferences; the row cap is the server's
 * and the view's (F-10), not re-checked here.
 */
function isResultTable(t: unknown): boolean {
  return (
    isRecord(t) &&
    typeof t.step_id === "string" && typeof t.title === "string" && typeof t.status === "string" &&
    isStringArray(t.columns) &&
    Array.isArray(t.rows) && t.rows.every(Array.isArray) &&
    isCount(t.row_count) && typeof t.truncated === "boolean" &&
    (t.column_labels === undefined || (Array.isArray(t.column_labels) && t.column_labels.every(isStringOrNull))) &&
    // spec cowork-untrusted-page-content R-5: server-set, aligned with `columns`; absent on older servers.
    (t.column_sources === undefined || (Array.isArray(t.column_sources) && t.column_sources.every(isStringOrNull))) &&
    (t.value_labels === undefined || (isRecord(t.value_labels) && Object.values(t.value_labels)
      .every((m) => isRecord(m) && Object.values(m).every((l) => typeof l === "string")))) &&
    (t.headline_column === undefined || typeof t.headline_column === "string") &&
    (t.key_columns === undefined || isStringArray(t.key_columns))
  );
}

/** `run_result.diff` / `.summary` / `.results` are optional — present ⇒ well-formed, or the card is skipped. */
function isRunResultExtras(value: Record<string, unknown>): boolean {
  const diffOk = value.diff === undefined || (Array.isArray(value.diff) && value.diff.every(isDiffRow));
  const s = value.summary;
  const summaryOk = s === undefined ||
    (isRecord(s) && isCount(s.ok) && isCount(s.partial) && isCount(s.failed) && isCount(s.total));
  const resultsOk = value.results === undefined ||
    (Array.isArray(value.results) && value.results.every(isResultTable));
  return diffOk && summaryOk && resultsOk;
}

function isWorkPlan(value: Record<string, unknown>): boolean {
  const file = value.file;
  const readiness = value.readiness;
  return (
    typeof value.plan_id === "string" &&
    isRecord(file) && typeof file.filename === "string" && isCount(file.rows) && Array.isArray(file.hosts) &&
    Array.isArray(value.steps) && value.steps.length > 0 &&
    value.steps.every((step) => isRecord(step) && typeof step.step_key === "string" &&
      typeof step.text === "string" && PLAN_BADGES.includes(String(step.badge))) &&
    isRecord(readiness) && typeof readiness.ok === "boolean" && Array.isArray(readiness.missing) &&
    readiness.missing.every((m) => isRecord(m) && typeof m.step_key === "string" && typeof m.text === "string")
  );
}

function isSheetPreview(value: Record<string, unknown>): boolean {
  return (
    typeof value.filename === "string" &&
    isCount(value.row_count) &&
    Array.isArray(value.sheets) && value.sheets.every((s) => typeof s === "string") &&
    Array.isArray(value.columns) &&
    value.columns.every((c) => isRecord(c) && typeof c.name === "string" &&
      SHEET_COLUMN_KINDS.includes(String(c.kind)) && isCount(c.filled)) &&
    isStringOrNull(value.link_column ?? null) &&
    Array.isArray(value.sample_rows) &&
    value.sample_rows.every((row) => Array.isArray(row) && row.every((cell) => typeof cell === "string"))
  );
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
    case "run_result":
      return (
        typeof value.run_id === "string" &&
        isRecord(value.numbers) &&
        isRecord(value.numbers.counts) &&
        Object.values(value.numbers.counts).every((n) => typeof n === "number") &&
        ["verified", "held", "none"].includes(String(value.narrative_status)) &&
        // The server ships a narrative ONLY when verified (AD-S1I-2); the
        // published schema cannot say so, so the client refuses anything else.
        (value.narrative_status === "verified" ? typeof value.narrative === "string" : value.narrative == null) &&
        Array.isArray(value.artifacts) &&
        isRunResultExtras(value)
      );
    case "work_plan":
      return isWorkPlan(value);
    case "sheet_preview":
      return isSheetPreview(value);
    case "permission_request":
      return (
        typeof value.request_id === "string" &&
        typeof value.origin === "string" &&
        /^https?:\/\/[^/\s]+$/.test(value.origin) &&
        ["Q1", "Q2"].includes(String(value.level)) &&
        ["read", "write"].includes(String(value.scope)) &&
        typeof value.reason === "string"
      );
    case "error_recovery":
      return (
        typeof value.title === "string" &&
        typeof value.reason_text === "string" &&
        Array.isArray(value.actions) && value.actions.length > 0 &&
        value.actions.every((a) => isRecord(a) && typeof a.id === "string" &&
          typeof a.label === "string" && RECOVERY_KINDS.includes(String(a.kind)))
      );
    default:
      // A card kind this client does not know: not rendered — and not an error.
      return false;
  }
}
