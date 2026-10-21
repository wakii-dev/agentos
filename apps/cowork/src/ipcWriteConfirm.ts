/**
 * The device-write-confirmation half of the host door (`ipc.ts` re-exports it),
 * spec mcp-enablement R-13: "Xác nhận gửi biểu mẫu trên máy".
 *
 * Same split as approvals (B-P0-5): the chat window may LIST pending rows and ask
 * the host to OPEN its decision window ([`writeConfirmReview`]); only that
 * host-owned window may send the answer ([`writeConfirmDecisionFromHostWindow`]).
 * The command names are listed in `IPC_COMMANDS` (`ipc.ts`).
 */
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

/** Host → decision window: a pending device write confirmation, for display. */
export const WRITE_REVIEW_EVENT = "cowork://review-write";

/**
 * Pending "Xác nhận gửi biểu mẫu trên máy" rows of the signed-in person
 * (`GET /devices/write-confirmations`, raw `{items}` body). Read-only.
 */
export async function writeConfirmsList(status?: string): Promise<unknown> {
  return await invoke<unknown>("write_confirms_list", { status: status ?? null });
}

/**
 * Asks the host to open its decision window for one write confirmation.
 *
 * Only the id travels: the host fetches the pending row itself and emits it on
 * [`WRITE_REVIEW_EVENT`], so the chat window cannot choose what the person
 * consents to.
 */
export async function writeConfirmReview(confirmationId: string): Promise<void> {
  await invoke<null>("write_confirm_review", { confirmationId });
}

/**
 * Sends the person's answer to a write confirmation. Callable **only** from the
 * host-owned decision window, like [`decisionFromHostWindow`]; the chat window
 * holds no capability for it and the host rejects the call there.
 *
 * `standing` asks for "Tự duyệt các lần sau" and is meaningful only with
 * `confirm`; the caller sends `false` otherwise.
 */
export async function writeConfirmDecisionFromHostWindow(
  confirmationId: string,
  decision: "confirm" | "cancel",
  standing: boolean,
  reason?: string,
): Promise<unknown> {
  return await invoke<unknown>("write_confirm_decide_native", {
    confirmationId,
    decision,
    standing,
    reason: reason ?? null,
  });
}

/** Decision window: the host-fetched write confirmation to display. */
export async function onWriteReviewPayload(
  handler: (row: unknown) => void,
): Promise<UnlistenFn> {
  return await listen<unknown>(WRITE_REVIEW_EVENT, (event) => handler(event.payload));
}
