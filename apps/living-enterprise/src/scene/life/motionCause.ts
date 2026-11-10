/**
 * Why somebody got up (spec R-22: "mọi chuyển động do dữ liệu, không trang trí ngẫu nhiên"): every walk, meeting, page
 * carried to an approver and lobby visit traces to one item of the feed. Pure. The scene never moves anyone for no
 * reason, and this is the test of it: `motionCause` returns the feed item a motion belongs to, or null (a motion with
 * no cause is a bug, caught by motionCause.test.ts over every scripted mission).
 *
 *   an encounter (walk · meet · call · brief)   the step it hands over: "<missionId>:<stepId>", or a background handoff's own id
 *   an approval (visit · wait · approver)       the step that asked for the sign-off: the one `approval.requested` names
 *   a lobby visit                               the visit's own item ("lobby:<missionId>:<n>")
 */
import type { Mission, WorkFeed } from "@/domain/types";
import type { ApprovalSpan, ApprovalVisit, ApproverSpan, Encounter } from "../encounterPose";

export type Motion =
  | { kind: "encounter"; encounter: Pick<Encounter, "stepId"> }
  | { kind: "approval-visit"; visit: Pick<ApprovalVisit, "worker" | "approver"> }
  | { kind: "approval-wait"; span: Pick<ApprovalSpan, "worker" | "approver"> }
  | { kind: "approver"; span: Pick<ApproverSpan, "worker" | "approver"> }
  | { kind: "lobby"; visitId: string };

/** The step that asked `approver` for a sign-off on `worker`'s behalf (approver null: any), else null. */
function approvalStep(mission: Mission, worker: string, approver: string | null): string | null {
  for (const e of mission.events) {
    if (e.type !== "approval.requested") continue;
    const owner = mission.steps.find((s) => s.id === e.stepId)?.workerId;
    if (owner === worker && (approver === null || e.approverId === approver || e.approverId === undefined)) return e.stepId;
  }
  return null;
}

/** The id of the feed item the motion belongs to, or null when the feed has none (a motion with no cause). */
export function motionCause(motion: Motion, mission: Mission, feed: Pick<WorkFeed, "items">): string | null {
  const has = (id: string) => feed.items.some((it) => it.id === id);
  switch (motion.kind) {
    case "encounter": {
      const id = motion.encounter.stepId;
      // A mission step is "<mission>:<step>"; a background handoff is its own item.
      return has(`${mission.id}:${id}`) ? `${mission.id}:${id}` : has(id) ? id : null;
    }
    case "approval-visit":
    case "approval-wait":
    case "approver": {
      const m = motion.kind === "approval-visit" ? motion.visit : motion.kind === "approval-wait" ? motion.span : motion.span;
      const step = approvalStep(mission, m.worker, m.approver);
      return step && has(`${mission.id}:${step}`) ? `${mission.id}:${step}` : null;
    }
    case "lobby":
      return has(motion.visitId) ? motion.visitId : null;
  }
}
