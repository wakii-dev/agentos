/**
 * Following the shift ("theo dõi ca làm") — ONE live card per run.
 *
 * Plan AD-5 collapses the SDD's `run_progress` + `run_result` into a single
 * `run_status{phase}`, so this module keeps one node per run and replaces its
 * contents as phases arrive. Two cards would let a stale "đang chạy" sit under a
 * "xong", which is exactly the kind of thing a user reads as a stuck run.
 *
 * `phase` is `runs.status` verbatim; the Vietnamese wording lives here and the
 * raw value stays on `data-phase` so the e2e lane asserts the server's value,
 * not a translation.
 */
import type { RunPhase } from "./cards";

/** Phases after which no further event is expected. */
export const TERMINAL_PHASES: readonly RunPhase[] = [
  "succeeded",
  "failed",
  "cancelled",
  "degraded",
];

/** `true` when the run will not move again on its own. */
export function isTerminal(phase: RunPhase): boolean {
  return TERMINAL_PHASES.includes(phase);
}

/** `true` when the run is parked waiting for a person. */
export function isWaitingForPerson(phase: RunPhase): boolean {
  return phase === "awaiting_approval";
}

/** Short Vietnamese label for a phase. */
export function phaseLabel(phase: RunPhase): string {
  switch (phase) {
    case "pending":
      return "Đang chờ khởi động";
    case "running":
      return "Đang chạy";
    case "awaiting_approval":
      return "Chờ quản lý duyệt";
    case "degraded":
      return "Dừng có lý do";
    case "succeeded":
      return "Xong";
    case "failed":
      return "Lỗi";
    case "cancelled":
      return "Đã huỷ";
  }
}
