/**
 * The write-confirmation half of the [`Transport`] (spec mcp-enablement R-13),
 * kept beside `api.ts` so that file stays one reviewable size. Same security
 * split as approvals (B-P0-5):
 *
 * * desktop — the main window LISTS rows and asks the host to OPEN its decision
 *   window; `decideWriteConfirmation` rejects (403), because the answer may only
 *   be sent from that host-owned window (`writeConfirmDecisionFromHostWindow`);
 * * web — there is no host window, so the inbox answers in place with an
 *   authenticated request and `reviewWriteConfirmation` is a no-op.
 */
import type { Transport } from "./api";
import { ApiError } from "./apiError";
import { writeConfirmReview, writeConfirmsList } from "./ipcWriteConfirm";

/** The three methods this module provides. */
export type WriteConfirmTransport = Pick<
  Transport,
  "writeConfirmations" | "reviewWriteConfirmation" | "decideWriteConfirmation"
>;

/** Desktop: every call goes through the host; no decision from this window. */
export function desktopWriteConfirm(): WriteConfirmTransport {
  return {
    async writeConfirmations(status) {
      return await writeConfirmsList(status);
    },
    async reviewWriteConfirmation(confirmationId) {
      await writeConfirmReview(confirmationId);
    },
    decideWriteConfirmation() {
      return Promise.reject(
        new ApiError(403, "Xác nhận gửi biểu mẫu chỉ thực hiện trong cửa sổ xác nhận của ứng dụng."),
      );
    },
  };
}

/** Web: authenticated requests to the core through the same-origin proxy. */
export function webWriteConfirm(
  base: string,
  authHeaders: (extra?: Record<string, string>) => Record<string, string>,
): WriteConfirmTransport {
  return {
    async writeConfirmations(status) {
      const query = status ? `?status=${encodeURIComponent(status)}` : "";
      const response = await fetch(`${base}/devices/write-confirmations${query}`, {
        headers: authHeaders(),
      });
      if (!response.ok) {
        throw new ApiError(response.status, `Không đọc được biểu mẫu chờ xác nhận (${response.status}).`);
      }
      return (await response.json()) as unknown;
    },

    async reviewWriteConfirmation() {
      // No host window in the browser; the inbox answers in place.
    },

    async decideWriteConfirmation(confirmationId, decision, standing) {
      const response = await fetch(
        `${base}/devices/write-confirmations/${encodeURIComponent(confirmationId)}/decide`,
        {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          // `standing` only ever accompanies a confirm (contract: "only with confirm").
          body: JSON.stringify({ decision, standing: decision === "confirm" && standing, reason: null }),
        },
      );
      if (!response.ok) {
        throw new ApiError(response.status, `Không ghi được xác nhận (${response.status}).`);
      }
      return (await response.json()) as unknown;
    },
  };
}
