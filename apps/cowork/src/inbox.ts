/**
 * The manager's inbox: rows awaiting a decision, and the way to take it.
 *
 * Reads `GET /approvals?status=pending` **as the API returns it** (plan §2.7 —
 * no new endpoint, no new column). Note the deliberate asymmetry between the two
 * boundaries, which this module is the only place to bridge:
 *
 * * the REST row says `status` (`approvals.status` column, verified in
 *   `services/runtime/migrations/base_schema.py`),
 * * the `approval` **card** says `state` (plan §2.3).
 *
 * Routing is by role (`approver_role`), and the person is carried in
 * `payload_json.manager` so the UI can show who and — via `source` — on what
 * authority (plan AD-7).
 *
 * How the decision is taken depends on the transport, and that is a security
 * boundary rather than a detail: on the desktop the chat window may only ask the
 * host to OPEN its own decision window (`decisionMode: "native_window"`,
 * B-P0-5); in the browser bundle there is no such window and the decision is a
 * normal authenticated request.
 */
import type { ManagerSource } from "./cards";

/** One row of `GET /approvals`, narrowed to what the inbox uses. */
export interface ApprovalRow {
  readonly approval_id: string;
  readonly run_id: string;
  readonly step_id: string;
  readonly approver_role: string | null;
  /** `approvals.status` — `pending` | `approved` | `rejected`. */
  readonly status: string;
  readonly created_at: string | null;
  readonly payload: Record<string, unknown>;
}

/** `payload_json.manager` (plan §2.7). */
export interface ManagerRef {
  readonly username: string;
  readonly email: string | null;
  readonly display_name: string | null;
  readonly source: ManagerSource | string;
  readonly resolved_at: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

/** Narrows one API row, or `null` when it is not usable. */
export function toApprovalRow(value: unknown): ApprovalRow | null {
  if (!isRecord(value)) return null;
  const approvalId = text(value.approval_id);
  const runId = text(value.run_id);
  const status = text(value.status);
  if (!approvalId || !runId || !status) return null;
  return {
    approval_id: approvalId,
    run_id: runId,
    step_id: text(value.step_id) ?? "",
    approver_role: text(value.approver_role),
    status,
    created_at: text(value.created_at),
    payload: isRecord(value.payload_json) ? value.payload_json : {},
  };
}

/** Rows out of a `GET /approvals` response; unusable entries are dropped. */
export function toApprovalRows(value: unknown): ApprovalRow[] {
  if (!Array.isArray(value)) return [];
  return value
    .map(toApprovalRow)
    .filter((row): row is ApprovalRow => row !== null);
}

/** The manager carried on the row, when the server resolved one. */
export function managerOf(row: ApprovalRow): ManagerRef | null {
  const manager = row.payload.manager;
  if (!isRecord(manager)) return null;
  const username = text(manager.username);
  if (!username) return null;
  return {
    username,
    email: text(manager.email),
    display_name: text(manager.display_name),
    source: text(manager.source) ?? "unknown",
    resolved_at: text(manager.resolved_at),
  };
}

/** One line of description for a row: who decides, and on what authority. */
export function describeRow(row: ApprovalRow): string {
  const manager = managerOf(row);
  const who = manager?.display_name ?? manager?.username ?? row.approver_role ?? "người duyệt";
  const authority = manager ? ` (nguồn: ${manager.source})` : "";
  return `${who}${authority} · ca làm ${row.run_id} · bước ${row.step_id}`;
}
