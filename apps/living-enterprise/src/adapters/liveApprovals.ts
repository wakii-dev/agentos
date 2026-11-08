/**
 * Live approvals for the Round 3 feed (spec R-21, R-28): `GET /approvals?status=pending`, read-only.
 *
 * Source contract (both sides read, G8): `Approval` ← services/ui-v2/src/lib/approvalsApi.ts, returned as a flat
 * array, newest first, by services/api/routes_approvals.py::list_approvals (tenant- and approver-scoped).
 *
 *   waiting_approval   a pending approval of a run that is not finished: the run waits since the approval's
 *                      `created_at` (several pending on one run ⇒ the oldest); `created_at` null ⇒ wait N/A
 *   approver           by role only (`approver_role`), never a person; null ⇒ the consumer says "Người duyệt"
 *   run not read       (older than the runs read, or not visible) ⇒ its own item, department not known
 *   finished run       a stale pending approval on a done/failed run changes nothing
 */
import type { WorkItem } from "@/domain/types";
import { isRecord } from "./liveMapping";
import { parseTime, type GetJson } from "./liveRuns";

export interface PortalApproval {
  approval_id: string;
  run_id: string;
  step_id: string;
  approver_role?: string | null;
  status: string;
  created_at?: string | null;
  decided_at?: string | null;
  escalated?: boolean;
}

export const APPROVALS_PATH = "/approvals?status=pending";

export function isApprovalList(v: unknown): v is PortalApproval[] {
  return Array.isArray(v) && v.every((a) => isRecord(a) && typeof a.approval_id === "string" && typeof a.run_id === "string" && typeof a.status === "string");
}

/** Throws on HTTP, network or shape errors: the caller marks `approvals` missing. */
export async function readApprovals(getJson: GetJson): Promise<PortalApproval[]> {
  const body = await getJson(APPROVALS_PATH);
  if (!isApprovalList(body)) throw new Error("bad_payload");
  return body.filter((a) => a.status === "pending");
}

interface Wait { since: number | null; role: string | null }

/** Per run, the oldest pending approval (an unknown start sorts last, so a known one wins). */
function waitsByRun(approvals: readonly PortalApproval[]): Map<string, Wait> {
  const out = new Map<string, Wait>();
  for (const a of approvals) {
    if (a.status !== "pending" || a.run_id === "") continue;
    const since = parseTime(a.created_at);
    const role = typeof a.approver_role === "string" && a.approver_role.trim() !== "" ? a.approver_role.trim() : null;
    const prev = out.get(a.run_id);
    if (!prev || (since !== null && (prev.since === null || since < prev.since))) out.set(a.run_id, { since, role });
  }
  return out;
}

const FINISHED = new Set<WorkItem["status"]>(["done", "failed"]);

/** Items with the pending approvals put on them; never mutates the input. */
export function withApprovals(items: readonly WorkItem[], approvals: readonly PortalApproval[]): WorkItem[] {
  const waits = waitsByRun(approvals);
  const out = items.map((it) => {
    const w = waits.get(it.id);
    if (!w) return it;
    waits.delete(it.id);
    if (FINISHED.has(it.status)) return it;
    return { ...it, status: "waiting_approval" as const, waitingSince: w.since, approverRole: w.role ? { vi: w.role, en: w.role } : null };
  });
  for (const [runId, w] of waits) {
    out.push({
      id: runId, groupId: null, workerIds: [], status: "waiting_approval",
      createdAt: null, startedAt: null, finishedAt: null, waitingSince: w.since,
      approverRole: w.role ? { vi: w.role, en: w.role } : null, workflowId: null,
    });
  }
  return out;
}
