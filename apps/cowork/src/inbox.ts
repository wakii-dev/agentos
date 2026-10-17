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
import { ApiError, type Transport } from "./api";
import type { DecisionStatus, ManagerSource } from "./cards";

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

export interface InboxOptions {
  readonly mount: HTMLElement;
  readonly transport: Transport;
  /** Called after a decision lands, so the caller can re-attach to the run. */
  onDecided?(row: ApprovalRow, status: DecisionStatus): void;
}

export interface Inbox {
  /** Re-reads the pending list and redraws. */
  refresh(): Promise<void>;
}

function button(label: string, testid: string, onClick: () => void): HTMLButtonElement {
  const element = document.createElement("button");
  element.type = "button";
  element.dataset.testid = testid;
  element.textContent = label;
  element.addEventListener("click", onClick);
  return element;
}

export function createInbox(options: InboxOptions): Inbox {
  const { mount, transport } = options;
  mount.dataset.testid = "inbox";

  const problemNode = (message: string): HTMLElement => {
    const node = document.createElement("p");
    node.className = "error";
    node.dataset.testid = "inbox-error";
    node.textContent = message;
    return node;
  };
  const problem = (message: string): void => {
    mount.append(problemNode(message));
  };

  // Refreshes overlap in practice (one on sign-in, one from the "Làm mới" button,
  // one after a decision). Each read is numbered and only the LATEST one may
  // redraw, in a single replaceChildren — so two reads in flight can neither
  // render every row twice nor let an older list overwrite a newer one.
  let generation = 0;

  const inbox: Inbox = {
    async refresh() {
      const mine = ++generation;
      let next: HTMLElement[];
      try {
        const rows = toApprovalRows(await transport.approvals("pending"));
        if (rows.length === 0) {
          const empty = document.createElement("p");
          empty.dataset.testid = "inbox-empty";
          empty.textContent = "Không có phiếu nào chờ duyệt.";
          next = [empty];
        } else {
          next = rows.map(rowNode);
        }
      } catch (error) {
        next = [
          problemNode(
            error instanceof ApiError
              ? `Không đọc được danh sách duyệt (${error.status}).`
              : `Không đọc được danh sách duyệt: ${String(error)}`,
          ),
        ];
      }
      if (mine !== generation) return; // a newer read owns the list
      mount.replaceChildren(...next);
    },
  };

  function decide(row: ApprovalRow, status: DecisionStatus): void {
    void transport
      .decide(row.approval_id, status)
      .then(() => {
        options.onDecided?.(row, status);
        return inbox.refresh();
      })
      .catch((error: unknown) => {
        problem(
          error instanceof ApiError
            ? error.message
            : `Không ghi được quyết định: ${String(error)}`,
        );
      });
  }

  function rowNode(row: ApprovalRow): HTMLElement {
    const node = document.createElement("article");
    node.className = "card approval-row";
    node.dataset.testid = `inbox-row-${row.approval_id}`;
    node.dataset.approvalId = row.approval_id;
    node.dataset.runId = row.run_id;

    const title = document.createElement("h4");
    title.textContent = row.approval_id;
    const detail = document.createElement("p");
    detail.textContent = describeRow(row);
    node.append(title, detail);

    const actions = document.createElement("div");
    actions.className = "actions";
    if (transport.decisionMode === "native_window") {
      // The desktop path: the host owns the decision surface.
      actions.append(
        button("Mở phiếu duyệt", `inbox-review-${row.approval_id}`, () => {
          void transport.review(row.approval_id).catch((error: unknown) => {
            problem(`Không mở được cửa sổ duyệt: ${String(error)}`);
          });
        }),
      );
    } else {
      actions.append(
        button("Duyệt", `inbox-accept-${row.approval_id}`, () => decide(row, "approved")),
        button("Từ chối", `inbox-reject-${row.approval_id}`, () => decide(row, "rejected")),
      );
    }
    node.append(actions);
    return node;
  }

  return inbox;
}
