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
  "partially_failed",
  "failed",
  "cancelled",
  "degraded",
];

/**
 * Phases where the shift has PARKED waiting for a person — it is not finished
 * and it will not move on its own, but it will continue once the person acts.
 *
 * Mirrors the server's `ai/chat_card_schema.py::PARKED_RUN_PHASES`, and is a
 * SET for the same reason that one is: `awaiting_approval` used to be compared
 * as a single value here, so when the server added a second park state
 * (`awaiting_login`, v3-teach-byot O-5) this side read a parked shift as "still
 * running" and waited for an event the server had already stopped sending. A new
 * park state now has exactly one place to be added.
 */
export const PARKED_PHASES: readonly RunPhase[] = ["awaiting_approval", "awaiting_login"];

/** `true` when the run will not move again on its own. */
export function isTerminal(phase: RunPhase): boolean {
  return TERMINAL_PHASES.includes(phase);
}

/** `true` when the run is parked waiting for a person. */
export function isWaitingForPerson(phase: RunPhase): boolean {
  return PARKED_PHASES.includes(phase);
}

/**
 * What to tell the person when the shift parks — WHO it waits for differs, so
 * the copy does too: a manager's approval is out of their hands, a missing login
 * is something only they can fix. One owner for both sentences, next to the set
 * that decides when they are shown.
 */
export function parkedNotice(phase: RunPhase): string {
  if (phase === "awaiting_login") {
    return "Ca làm đang chờ anh chị đăng nhập hệ thống liên quan. Đăng nhập xong em chạy tiếp ạ.";
  }
  return "Phiếu đã gửi tới người duyệt. Có kết quả em chạy tiếp và báo anh chị.";
}

/** Short Vietnamese label for a phase. */
export function phaseLabel(phase: RunPhase): string {
  switch (phase) {
    case "pending":
      return "Đang chờ khởi động";
    case "running":
      return "Đang chạy";
    case "awaiting_approval":
      return "Chờ duyệt";  // whoever may decide: for some processes that is the person who ran it
    case "awaiting_login":
      return "Chờ anh chị đăng nhập";
    case "degraded":
      return "Dừng có lý do";
    case "succeeded":
      return "Xong";
    case "partially_failed":
      return "Xong một phần";
    case "failed":
      return "Lỗi";
    case "cancelled":
      return "Đã huỷ";
  }
}
