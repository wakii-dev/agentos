import type { Approval } from "@/lib/approvalsApi";

/** Một việc sẽ chạy sau khi duyệt (`payload.planned_actions`, approval_preview.py). */
export interface PlannedAction {
  step_id: string;
  server: string;
  tool: string;
  conditional: boolean;
  arguments: Record<string, string>;
  /** `item`: người đứng tên của TỪNG mục (vd Monitor của ticket, `item_actor_pat`). */
  actor: "owner" | "approver" | "runner" | "service" | "item" | "unknown";
  actor_name: string;
  ticket: string;
  ticket_url: string;
}

export function plannedActionsOf(approval: Approval): PlannedAction[] {
  const raw = (approval.payload as { planned_actions?: unknown } | null | undefined)?.planned_actions;
  return Array.isArray(raw) ? (raw as PlannedAction[]) : [];
}
