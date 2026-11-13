import { describe, expect, it, vi } from "vitest";
import type { WorkItem } from "@/domain/types";
import { APPROVALS_PATH, isApprovalList, readApprovals, withApprovals, type PortalApproval } from "./liveApprovals";

const T = (hhmm: string) => Date.parse(`2026-11-08T${hhmm}:00+07:00`);
const appr = (over: Partial<PortalApproval> = {}): PortalApproval => ({
  approval_id: "a1", run_id: "r1", step_id: "s1", approver_role: "Kế toán trưởng", status: "pending", created_at: "2026-11-08T09:00:00+07:00", ...over,
});
const item = (over: Partial<WorkItem> = {}): WorkItem => ({
  id: "r1", groupId: "finance", workerIds: ["A"], status: "running", createdAt: T("08:00"), startedAt: T("08:00"), finishedAt: null, waitingSince: null, workflowId: "wf", ...over,
});

describe("isApprovalList / readApprovals", () => {
  it("accepts the flat array the portal returns, rejects other shapes", () => {
    expect(isApprovalList([appr()])).toBe(true);
    expect(isApprovalList([])).toBe(true);
    expect(isApprovalList({ items: [appr()] })).toBe(false);
    expect(isApprovalList([{ approval_id: "a", run_id: 1, status: "pending" }])).toBe(false);
    expect(isApprovalList([{ run_id: "r", status: "pending" }])).toBe(false);
  });

  it("asks only for pending approvals, GET path fixed, and keeps only pending ones", async () => {
    const getJson = vi.fn(async () => [appr(), appr({ approval_id: "a2", status: "approved" })]);
    const out = await readApprovals(getJson);
    expect(getJson).toHaveBeenCalledWith(APPROVALS_PATH);
    expect(APPROVALS_PATH).toBe("/approvals?status=pending");
    expect(out.map((a) => a.approval_id)).toEqual(["a1"]);
  });

  it("a bad body throws (the caller marks approvals missing)", async () => {
    await expect(readApprovals(async () => ({ nope: 1 }))).rejects.toThrow("bad_payload");
  });
});

describe("withApprovals", () => {
  it("a pending approval makes its run wait since the approval was created, approver by role", () => {
    const out = withApprovals([item()], [appr()]);
    expect(out).toEqual([{ ...item(), status: "waiting_approval", waitingSince: T("09:00"), approverRole: { vi: "Kế toán trưởng", en: "Kế toán trưởng" } }]);
  });

  it("several pending on one run ⇒ the oldest; an unknown start never beats a known one", () => {
    const out = withApprovals([item()], [
      appr({ approval_id: "x", created_at: null }),
      appr({ approval_id: "y", created_at: "2026-11-08T10:00:00+07:00", approver_role: "Giám đốc" }),
      appr({ approval_id: "z", created_at: "2026-11-08T09:30:00+07:00", approver_role: "Trưởng phòng" }),
    ]);
    expect(out[0].waitingSince).toBe(T("09:30"));
    expect(out[0].approverRole).toEqual({ vi: "Trưởng phòng", en: "Trưởng phòng" });
  });

  it("created_at null ⇒ the wait is N/A (waitingSince null); approver_role null or blank ⇒ null", () => {
    expect(withApprovals([item()], [appr({ created_at: null })])[0]).toMatchObject({ status: "waiting_approval", waitingSince: null });
    expect(withApprovals([item()], [appr({ approver_role: null })])[0].approverRole).toBeNull();
    expect(withApprovals([item()], [appr({ approver_role: "  " })])[0].approverRole).toBeNull();
  });

  it("a stale pending approval on a finished run changes nothing", () => {
    const done = item({ status: "done", finishedAt: T("09:10") });
    const failed = item({ id: "r2", status: "failed", finishedAt: T("09:10") });
    const out = withApprovals([done, failed], [appr(), appr({ approval_id: "a2", run_id: "r2" })]);
    expect(out).toEqual([done, failed]);
  });

  it("an approval whose run was not read becomes its own waiting item, department not known", () => {
    const out = withApprovals([item({ id: "other" })], [appr({ run_id: "old" })]);
    expect(out[1]).toEqual({
      id: "old", groupId: null, workerIds: [], status: "waiting_approval", createdAt: null, startedAt: null, finishedAt: null,
      waitingSince: T("09:00"), approverRole: { vi: "Kế toán trưởng", en: "Kế toán trưởng" }, workflowId: null,
    });
  });

  it("never mutates its input; no approvals ⇒ the same items", () => {
    const items = [item()];
    const frozen = JSON.stringify(items);
    withApprovals(items, [appr()]);
    expect(JSON.stringify(items)).toBe(frozen);
    expect(withApprovals(items, [])).toEqual(items);
    expect(withApprovals(items, [appr({ status: "approved" })])).toEqual(items);
  });
});
