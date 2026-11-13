/**
 * A recording request from Dạy việc (spec `tax-reconciliation-onboarding` R-4).
 *
 * The Portal's teach step opens `rai-cowork://record?teach_session_id=…&step_key=…`;
 * the host validates the link (`ipc_links.rs`) and hands the window a
 * [`RecordRequest`]. Pure, and separate from the panel like `machine.ts`: what
 * the card says and what the save sends are decisions worth testing alone.
 *
 * The request only FILLS the recording card in. Recording starts when the
 * person presses "Bắt đầu ghi" — never from the link.
 */

/** Mirror of `cowork::ipc_links::RecordRequest`. */
export type RecordRequest = {
  readonly teach_session_id: string;
  readonly step_key: string;
  readonly start_url: string | null;
  readonly label: string | null;
};

/** `[A-Za-z0-9_-]{1,128}` — the id rule the host applies, re-checked here. */
const OPAQUE_ID = /^[A-Za-z0-9_-]{1,128}$/;

/** What the host pushed: a request, a refused link (by rule code), or noise. */
export type RecordRequestEvent =
  | { readonly kind: "request"; readonly request: RecordRequest }
  | { readonly kind: "refused"; readonly code: string };

/**
 * Narrows a host payload. The host already validated it; this side checks
 * again because a request it cannot trust must not prefill a recording that
 * will be filed under someone's teach session.
 */
export function readRecordRequest(payload: unknown): RecordRequestEvent | null {
  if (!payload || typeof payload !== "object") return null;
  const value = payload as Record<string, unknown>;
  if (typeof value.error === "string") return { kind: "refused", code: value.error };
  const { teach_session_id: session, step_key: step, start_url: start, label } = value;
  if (typeof session !== "string" || !OPAQUE_ID.test(session)) return null;
  if (typeof step !== "string" || !OPAQUE_ID.test(step)) return null;
  const startUrl = typeof start === "string" && /^https?:\/\//i.test(start) ? start : null;
  return {
    kind: "request",
    request: {
      teach_session_id: session,
      step_key: step,
      start_url: startUrl,
      label: typeof label === "string" && label.trim() ? label.trim() : null,
    },
  };
}

/** "Ghi cho bước: <label>" — the step key when the Portal sent no label. */
export function describeRecordFor(request: RecordRequest): string {
  return `Ghi cho bước: ${request.label ?? request.step_key}`;
}

/** Why a link was refused, in the person's words (the code itself is not shown). */
export function describeRefusedLink(): string {
  return "Liên kết ghi thao tác từ Portal không hợp lệ. Mở lại bước trên Portal rồi bấm “Ghi trên máy” lần nữa.";
}

/** The owner half of `recordSave`'s arguments. */
export type RecordingOwnerArgs =
  | { readonly teachStep: { teachSessionId: string; stepKey: string }; readonly name: string }
  | { readonly sourceKey: string; readonly teamSessionId: string; readonly name: string };

/**
 * Who the saved recording belongs to.
 *
 * With a request: the teach step (`teach_session_id` + `step_key`), so the
 * server binds it to that step. Without one: the free recording's provisional
 * pair — the capture id as `team_session_id`, the portal host as `source_key`.
 */
export function recordingOwner(
  request: RecordRequest | null,
  capture: { session: string; source: string },
): RecordingOwnerArgs {
  if (request) {
    return {
      teachStep: { teachSessionId: request.teach_session_id, stepKey: request.step_key },
      name: `${describeRecordFor(request)} — ${capture.source}`,
    };
  }
  return {
    sourceKey: capture.source,
    teamSessionId: capture.session,
    name: `Ghi trên máy — ${capture.source}`,
  };
}
