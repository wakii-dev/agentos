/**
 * "Xác nhận gửi biểu mẫu trên máy" (spec mcp-enablement R-13): the machine has
 * filled a form and is STOPPED before the submit button; its owner reads the
 * whole summary and confirms or cancels.
 *
 * Reads `GET /devices/write-confirmations` (`DeviceWriteConfirmationList`) as the
 * API returns it and narrows each row by hand, like `inbox.ts` does — the
 * Cowork bundle does not import the generated contract client at runtime.
 *
 * Narrowing fails CLOSED. The person is consenting to exactly what is listed,
 * so a row whose summary or any field cannot be read is dropped rather than
 * shown partially; a field whose `sensitive` flag is not a clear `false` is
 * treated as sensitive, and a sensitive value is discarded here so no view can
 * print it even if a producer sent one.
 *
 * Like approvals, the decision is a security boundary: on the desktop only the
 * host-owned decision window may send it (B-P0-5); the web bundle decides in
 * place with an authenticated request.
 */

/** One filled field of the form (`DeviceWriteFormSummary.fields[]`). */
export interface WriteFormField {
  readonly seq: number;
  readonly label: string;
  /** Always `null` when `sensitive` — dropped at the boundary. */
  readonly value: string | null;
  readonly sensitive: boolean;
}

/** `DeviceWriteFormSummary`, narrowed. */
export interface WriteFormSummary {
  readonly workflow_id: string | null;
  readonly workflow_name: string;
  readonly step_name: string;
  readonly origin: string;
  readonly page_url: string | null;
  readonly fields: readonly WriteFormField[];
}

/** One `DeviceWriteConfirmation`, narrowed to what the views use. */
export interface WriteConfirmationRow {
  readonly confirmation_id: string;
  readonly job_id: string;
  readonly run_id: string;
  readonly step_id: string;
  readonly device_id: string;
  readonly device_name: string | null;
  /** `pending` | `confirmed` | `cancelled` | `expired` | `auto_approved` | `refused`. */
  readonly status: string;
  readonly summary: WriteFormSummary;
  readonly expires_at: string;
  /** The tenant lets this confirmation create a standing approval. */
  readonly standing_allowed: boolean;
}

/** The decision a person can take (`DeviceWriteConfirmationDecision.decision`). */
export type WriteDecision = "confirm" | "cancel";

/** Shown instead of any value that must not be read on screen. */
export const HIDDEN_VALUE = "•••• (ẩn)";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function toField(value: unknown): WriteFormField | null {
  if (!isRecord(value)) return null;
  const label = text(value.label);
  if (typeof value.seq !== "number" || !Number.isFinite(value.seq) || label === null) return null;
  // Anything but an explicit `false` is sensitive: guessing "not secret" is the
  // wrong way to be wrong.
  const sensitive = value.sensitive !== false;
  return { seq: value.seq, label, sensitive, value: sensitive ? null : text(value.value) };
}

function toSummary(value: unknown): WriteFormSummary | null {
  if (!isRecord(value) || !Array.isArray(value.fields)) return null;
  const workflowName = text(value.workflow_name);
  const stepName = text(value.step_name);
  const origin = text(value.origin);
  if (workflowName === null || stepName === null || origin === null) return null;
  const fields = value.fields.map(toField);
  // One unreadable field ⇒ the summary is not the whole truth ⇒ not shown.
  if (fields.some((field) => field === null)) return null;
  return {
    workflow_id: text(value.workflow_id),
    workflow_name: workflowName,
    step_name: stepName,
    origin,
    page_url: text(value.page_url),
    fields: fields as WriteFormField[],
  };
}

/** Narrows one API row (also the decision window's payload), or `null`. */
export function toWriteConfirmationRow(value: unknown): WriteConfirmationRow | null {
  if (!isRecord(value)) return null;
  const confirmationId = text(value.confirmation_id);
  const status = text(value.status);
  const expiresAt = text(value.expires_at);
  const summary = toSummary(value.summary);
  if (!confirmationId || !status || !expiresAt || !summary) return null;
  return {
    confirmation_id: confirmationId,
    job_id: text(value.job_id) ?? "",
    run_id: text(value.run_id) ?? "",
    step_id: text(value.step_id) ?? "",
    device_id: text(value.device_id) ?? "",
    device_name: text(value.device_name),
    status,
    summary,
    expires_at: expiresAt,
    standing_allowed: value.standing_allowed === true,
  };
}

/** Rows out of a `{items: [...]}` response; unusable entries are dropped. */
export function toWriteConfirmationRows(value: unknown): WriteConfirmationRow[] {
  if (!isRecord(value) || !Array.isArray(value.items)) return [];
  return value.items
    .map(toWriteConfirmationRow)
    .filter((row): row is WriteConfirmationRow => row !== null);
}

/** What to print for a field: a sensitive or missing value is never shown. */
export function fieldDisplayValue(field: WriteFormField): string {
  if (field.sensitive || field.value === null) return HIDDEN_VALUE;
  return field.value === "" ? "(để trống)" : field.value;
}

/** "Hết giờ chờ lúc HH:mm" in local time; says so when the time is unreadable. */
export function expiryLabel(expiresAt: string): string {
  const at = new Date(expiresAt);
  if (Number.isNaN(at.getTime())) return "Không rõ giờ hết hạn";
  const hh = String(at.getHours()).padStart(2, "0");
  const mm = String(at.getMinutes()).padStart(2, "0");
  return `Hết giờ chờ lúc ${hh}:${mm}`;
}

/** The `standing` flag to send: only with `confirm`, only when offered and ticked. */
export function standingFor(
  row: WriteConfirmationRow,
  decision: WriteDecision,
  ticked: boolean,
): boolean {
  return decision === "confirm" && row.standing_allowed && ticked;
}

/**
 * Human copy for a failed answer. The host reports `status_<code>:…` and the web
 * transport throws an `ApiError` (mapped to the same `status_<code>` by callers),
 * so this branches on the code only — never on prose.
 */
export function describeWriteDecisionError(error: unknown): string {
  const raw = String(error);
  if (raw.includes("status_403")) {
    return "Tài khoản đang đăng nhập không xác nhận được biểu mẫu này — chỉ chủ máy mới xác nhận được.";
  }
  if (raw.includes("status_404") || raw.includes("status_409")) {
    return "Yêu cầu này không còn chờ — có thể đã hết giờ hoặc đã được xử lý. Anh chị tải lại danh sách giúp em.";
  }
  if (raw.includes("not_authenticated") || raw.includes("status_401")) {
    return "Phiên đăng nhập đã hết. Anh chị đăng nhập lại rồi xác nhận giúp em.";
  }
  return `Chưa ghi được xác nhận (${raw}). Anh chị thử lại giúp em.`;
}
