import { describe, expect, it } from "vitest";
import { DEPARTMENT_BY_ID } from "@/demo/departments";
import { reportedStat } from "@/domain/types";
import {
  DESKS_PER_ZONE, DESK_SPACING_M, RunResolver, TRANSIENT_STATES, hashId, isValueSummary, isWorkerPage, lookFor,
  mapDepartment, mapKind, UNMAPPED_SEAT_ZONE, mapSummary, mapWorker, mapWorkers, normalise, runGroupIndex, stateForEvent, workflowIndex, workstationFor,
  type PortalWorker,
} from "./liveMapping";

const PERIOD = { from: "2026-10-07", to: "2026-11-06" };

/** As the portal returns it (services/ui-v2/src/lib/workforceApi.ts::Worker) — extra fields dropped. */
function portalWorker(over: Partial<PortalWorker> = {}): PortalWorker {
  return {
    worker_id: "wk_01HZX",
    display_name: "Thanh Hà",
    job_role: { id: "jr_fin_analyst", name: "Phân tích tài chính" },
    org_unit: { id: "ou_fin", slug: "tai-chinh", name: "Tài chính", path: ["FPT Retail", "Khối Tài chính"] },
    status: "active",
    delegation_level: 2,
    workflows: [{ id: "wf_recon", name: "Đối soát hoá đơn", version: "1.0.0", status: "active" }],
    usage: { runs_30d: 40, ok_rate: 0.95, last_run_at: "2026-11-05T08:00:00Z" },
    open_issues: 1,
    ...over,
  };
}

describe("normalise", () => {
  it("strips diacritics and lower-cases", () => {
    expect(normalise("Tài chính")).toBe("tai chinh");
    expect(normalise("Pháp chế & Đầu tư")).toBe("phap che & dau tu");
  });
});

describe("mapDepartment (org-unit keyword heuristic)", () => {
  const ou = (name: string, path: string[] = [], slug = "x") => ({ id: "ou", slug, name, path });
  it.each([
    ["Tài chính", "finance"], ["Finance & Accounting", "finance"], ["Kế toán", "finance"],
    ["Nhân sự", "hr"], ["Human Resources", "hr"], ["HRBP", "hr"], ["Tuyển dụng", "hr"],
    ["Marketing", "business_ops"], ["Truyền thông", "business_ops"],
    ["Pháp chế", "legal"], ["Legal", "legal"], ["Tuân thủ", "legal"],
    ["Vận hành CNTT", "it_ops"], ["IT Operations", "it_ops"], ["Công nghệ", "it_ops"],
    ["Vận hành kinh doanh", "business_ops"], ["Operations", "business_ops"], ["CSKH", "business_ops"],
    ["Ban Giám đốc", null], ["", null], ["Đội dự án X", null],
  ])("%s → %s", (name, dept) => {
    expect(mapDepartment(ou(name))).toBe(dept);
  });
  it("falls back to the ancestor path and slug; no org unit, or one that matches none, is null (never a guess)", () => {
    expect(mapDepartment(ou("Đội A", ["FPT Retail", "Khối Tài chính"]))).toBe("finance");
    expect(mapDepartment(ou("Đội B", [], "marketing-north"))).toBe("business_ops");
    expect(mapDepartment(null)).toBeNull();
  });
  it("'it' is matched as a word, not inside 'marketing'", () => {
    expect(mapDepartment(ou("Digital Marketing"))).toBe("business_ops");
  });
});

describe("mapKind (the roster does not say)", () => {
  it("is unknown whatever the names say: no AI or automation claim is made from a name", () => {
    expect(mapKind(portalWorker())).toBe("unknown");
    expect(mapKind(portalWorker({ job_role: { id: "r", name: "AI Reviewer" }, workflows: [] }))).toBe("unknown");
    expect(mapKind(portalWorker({ job_role: { id: "r", name: "Đồng bộ dữ liệu" }, workflows: [{ id: "w", name: "Sync ERP nightly" }] }))).toBe("unknown");
  });
});

describe("hashId / lookFor", () => {
  it("is FNV-1a 32-bit (stable across sessions)", () => {
    expect(hashId("a")).toBe(0xe40c292c);
    expect(hashId("")).toBe(0x811c9dc5);
    expect(hashId("wk_01HZX")).toBe(hashId("wk_01HZX"));
    expect(hashId("wk_01HZX")).not.toBe(hashId("wk_01HZY"));
  });
  it("picks a complete, deterministic look", () => {
    const a = lookFor("wk_01HZX");
    expect(a).toEqual(lookFor("wk_01HZX"));
    for (const k of ["skin", "hair", "outfit", "accent"] as const) expect(a[k]).toMatch(/^#[0-9a-f]{6}$/);
    expect(["a", "b"]).toContain(a.build);
    const builds = new Set(Array.from({ length: 40 }, (_, i) => lookFor(`w${i}`).build));
    expect(builds.size).toBe(2);
  });
});

describe("workstationFor (round-robin desks inside the zone)", () => {
  it("places up to 6 desks 3 m apart inside the department rectangle and wraps after that", () => {
    const { zone } = DEPARTMENT_BY_ID.finance;
    const desks = Array.from({ length: DESKS_PER_ZONE }, (_, i) => workstationFor("finance", i));
    const keys = new Set(desks.map((d) => d.position.join(",")));
    expect(keys.size).toBe(DESKS_PER_ZONE);
    for (const d of desks) {
      expect(Math.abs(d.position[0] - zone.x)).toBeLessThanOrEqual(zone.w / 2);
      expect(Math.abs(d.position[2] - zone.z)).toBeLessThanOrEqual(zone.d / 2);
      expect(d.position[1]).toBe(0);
    }
    expect(desks[1].position[0] - desks[0].position[0]).toBe(DESK_SPACING_M);
    expect(desks[3].position[2] - desks[0].position[2]).toBe(DESK_SPACING_M);
    expect(workstationFor("finance", 6)).toEqual(desks[0]);
    expect(workstationFor("finance", -1)).toEqual(desks[5]);
  });
});

describe("mapWorker / mapWorkers", () => {
  it("maps a portal worker to the domain shape with measured provenance and exposed counters only", () => {
    const w = mapWorker(portalWorker(), 0, PERIOD);
    expect(w.id).toBe("wk_01HZX");
    expect(w.name).toBe("Thanh Hà");
    expect(w.role).toEqual({ vi: "Phân tích tài chính", en: "Phân tích tài chính" });
    expect(w.kind).toBe("unknown");
    expect(w.department).toBe("finance");
    expect(w.delegationLevel).toBe(2);
    expect(w.baseState).toBe("IDLE");
    expect(w.model).toBeUndefined(); // not exposed by the roster endpoint
    expect(w.skills).toEqual([{ vi: "Đối soát hoá đơn", en: "Đối soát hoá đơn" }]);
    expect(w.capabilities).toEqual([]);
    expect(w.skillTypes).toEqual([]);
    expect(w.stats.provenance).toBe("measured");
    // Only runs (with their ok rate) and workflows are reported; every other number renders N/A.
    expect(w.stats.reported).toEqual(["tasks", "workflows"]);
    for (const g of ["duration", "hoursSaved", "interventions", "approvals", "handoffs", "tokens", "cost", "value"] as const) expect(reportedStat(w.stats, g), g).toBe(false);
    expect(w.stats.period).toEqual(PERIOD);
    expect(w.stats.tasksCompleted).toBe(38);
    expect(w.stats.tasksFailed).toBe(2);
    expect(w.stats.workflowsParticipated).toBe(1);
    expect(w.stats.tokens).toEqual({ input: 0, output: 0, cached: 0 });
    expect(w.stats.businessValueUsd).toBe(0);
    expect(w.stats.infraCostUsd + w.stats.toolCostUsd + w.stats.platformCostUsd).toBe(0);
    expect(w.summary.vi).toContain("1 quy trình");
    expect(w.summary.en).toContain("1 open issues");
    expect(w.workstation).toEqual(workstationFor("finance", 0));
  });

  it("never fabricates counters: ok_rate null or usage null ⇒ tasks not reported (UI shows N/A); zero runs is a fact", () => {
    const a = mapWorker(portalWorker({ usage: { runs_30d: 12, ok_rate: null, last_run_at: null } }), 0, PERIOD);
    expect([a.stats.tasksCompleted, a.stats.tasksFailed]).toEqual([0, 0]);
    expect(reportedStat(a.stats, "tasks")).toBe(false);
    const b = mapWorker(portalWorker({ usage: null }), 0, PERIOD);
    expect(reportedStat(b.stats, "tasks")).toBe(false);
    const c = mapWorker(portalWorker({ usage: { runs_30d: 0, ok_rate: null, last_run_at: null } }), 0, PERIOD);
    expect(reportedStat(c.stats, "tasks")).toBe(true);
  });

  it("an org unit that maps to no department: department null, the desk in the unmapped seat zone", () => {
    const w = mapWorker(portalWorker({ org_unit: { id: "ou", slug: "x", name: "Đội dự án X", path: [] } }), 0, PERIOD);
    expect(w.department).toBeNull();
    expect(w.workstation).toEqual(workstationFor(UNMAPPED_SEAT_ZONE, 0));
  });

  it("archived / inactive workers are OFFLINE; a missing job role gets the generic bilingual role", () => {
    expect(mapWorker(portalWorker({ status: "archived" }), 0, PERIOD).baseState).toBe("OFFLINE");
    expect(mapWorker(portalWorker({ status: "inactive" }), 0, PERIOD).baseState).toBe("OFFLINE");
    const w = mapWorker(portalWorker({ job_role: null }), 0, PERIOD);
    expect(w.role).toEqual({ vi: "Nhân viên số", en: "Digital worker" });
  });

  it("assigns desks round-robin per department, deterministically", () => {
    const items = [
      portalWorker({ worker_id: "f1" }), portalWorker({ worker_id: "f2" }),
      portalWorker({ worker_id: "m1", org_unit: { id: "ou", slug: "mkt", name: "Marketing", path: [] } }),
      portalWorker({ worker_id: "f3" }),
    ];
    const a = mapWorkers(items, PERIOD);
    const b = mapWorkers(items, PERIOD);
    expect(a).toEqual(b);
    expect(a.map((w) => w.workstation)).toEqual([
      workstationFor("finance", 0), workstationFor("finance", 1), workstationFor("business_ops", 0), workstationFor("finance", 2),
    ]);
    expect(new Set(a.map((w) => w.workstation.position.join(","))).size).toBe(4);
  });
});

describe("mapSummary / type guards", () => {
  it("maps cost_value, keeps roi null, and keeps null hours/value as null (rendered N/A, never 0)", () => {
    const s = mapSummary({
      window: { from: "2026-10-07", to: "2026-11-06" },
      cost_value: { cost_usd: 12.5, input_tokens: 1_000_000, output_tokens: 150_000, hours_saved: 42.5, value_usd: 1_900, net_value_usd: 1_887.5, roi_ratio: 151 },
    });
    expect(s).toEqual({ window: { from: "2026-10-07", to: "2026-11-06" }, costUsd: 12.5, inputTokens: 1_000_000, outputTokens: 150_000, hoursSaved: 42.5, valueUsd: 1_900, netValueUsd: 1_887.5, roiRatio: 151 });
    const n = mapSummary({ window: { from: "a", to: "b" }, cost_value: { cost_usd: 0, input_tokens: 0, output_tokens: 0, hours_saved: null, value_usd: null, net_value_usd: null, roi_ratio: null } });
    expect(n.roiRatio).toBeNull();
    expect([n.hoursSaved, n.valueUsd, n.netValueUsd]).toEqual([null, null, null]);
  });
  it("guards reject malformed payloads", () => {
    expect(isWorkerPage({ items: [portalWorker()], next_cursor: null, has_more: false })).toBe(true);
    expect(isWorkerPage({ items: [{ nope: 1 }] })).toBe(false);
    expect(isWorkerPage([])).toBe(false);
    expect(isWorkerPage(null)).toBe(false);
    expect(isValueSummary({ window: {}, cost_value: { cost_usd: 1 } })).toBe(true);
    expect(isValueSummary({ window: {}, cost_value: {} })).toBe(false);
    expect(isValueSummary("x")).toBe(false);
  });
});

describe("stateForEvent", () => {
  it.each([
    ["run.created", "WORKING"], ["step.started", "WORKING"], ["run.running", "WORKING"], ["step.retried", "WORKING"], ["run.login_resolved", "WORKING"],
    ["step.succeeded", "COMPLETED"], ["run.succeeded", "COMPLETED"], ["step.completed", "COMPLETED"],
    ["step.failed", "FAILED"], ["step.degraded", "FAILED"], ["run.partially_failed", "FAILED"], ["run.cancelled", "FAILED"],
    ["awaiting_login", "WAITING_APPROVAL"], ["run.awaiting_login", "WAITING_APPROVAL"], ["run.awaiting_approval", "WAITING_APPROVAL"],
    ["run.handoff", "COLLABORATING"],
  ])("%s ⇒ %s", (name, state) => {
    expect(stateForEvent(name)).toBe(state);
  });
  it("ignores unknown names", () => {
    for (const n of ["map_item", "run_result", "run.handoff.reused", "kb.chat", ""]) expect(stateForEvent(n)).toBeNull();
    expect(TRANSIENT_STATES.has("COMPLETED")).toBe(true);
    expect(TRANSIENT_STATES.has("WORKING")).toBe(false);
  });
});

describe("RunResolver (envelope → workers)", () => {
  const roster = [
    portalWorker({ worker_id: "A", workflows: [{ id: "wf_1", name: "x" }, { id: "wf_shared", name: "y" }] }),
    portalWorker({ worker_id: "B", workflows: [{ id: "wf_shared", name: "y" }] }),
    portalWorker({ worker_id: "C", workflows: [] }),
  ];
  const index = workflowIndex(mapWorkers(roster, PERIOD), roster);

  it("indexes workflows to every worker that owns them", () => {
    expect(index.get("wf_1")).toEqual(["A"]);
    expect(index.get("wf_shared")).toEqual(["A", "B"]);
    expect(index.has("wf_none")).toBe(false);
  });

  it("resolves run.created by workflow_id, then later run.* events by remembered run_id, and forgets on terminal", () => {
    const r = new RunResolver(index);
    expect(r.resolve({ event: "run.created", run_id: "run_9", data: { workflow_id: "wf_1", version: "1.0.0" } }))
      .toEqual({ workerIds: ["A"], state: "WORKING", terminal: false });
    expect(r.resolve({ event: "run.awaiting_login", run_id: "run_9", data: { run_id: "run_9" } }))
      .toEqual({ workerIds: ["A"], state: "WAITING_APPROVAL", terminal: false });
    expect(r.resolve({ event: "run.succeeded", run_id: "run_9", data: {} }))
      .toEqual({ workerIds: ["A"], state: "COMPLETED", terminal: true });
    expect(r.resolve({ event: "run.failed", run_id: "run_9", data: {} })).toBeNull(); // forgotten after terminal
  });

  it("ignores unknown runs/workflows and non-state events, but still learns run → workflow from them", () => {
    const r = new RunResolver(index);
    expect(r.resolve({ event: "run.succeeded", run_id: "run_unknown", data: {} })).toBeNull();
    expect(r.resolve({ event: "run.created", run_id: "run_x", data: { workflow_id: "wf_none" } })).toBeNull();
    expect(r.resolve({ event: "run.handoff.reused", run_id: "run_s", data: { workflow_id: "wf_shared" } })).toBeNull();
    expect(r.resolve({ event: "run.succeeded", run_id: "run_s" })).toEqual({ workerIds: ["A", "B"], state: "COMPLETED", terminal: true });
    expect(r.resolve({ event: "run.created", data: { workflow_id: "wf_1" } })).toEqual({ workerIds: ["A"], state: "WORKING", terminal: false });
    expect(r.resolve({ event: "run.created", data: "not-an-object" })).toBeNull();
  });
});

describe("runGroupIndex (Round 3 feed: a run's department through its workflow)", () => {
  const workers = [
    { id: "A", department: "finance" as const },
    { id: "B", department: "finance" as const },
    { id: "C", department: "hr" as const },
  ];
  const index = new Map([["wf_fin", ["A", "B"]], ["wf_mixed", ["A", "C"]], ["wf_ghost", ["Z"]]]);

  it("one department for all the workflow's workers ⇒ that department", () => {
    expect(runGroupIndex(workers, index).get("wf_fin")).toEqual({ workerIds: ["A", "B"], groupId: "finance" });
  });

  it("workers of different departments ⇒ department not known (null), never a guess", () => {
    expect(runGroupIndex(workers, index).get("wf_mixed")).toEqual({ workerIds: ["A", "C"], groupId: null });
  });

  it("one of the workflow's workers of no known department ⇒ null, not the other's department", () => {
    const withUnknown = [...workers, { id: "U", department: null }];
    expect(runGroupIndex(withUnknown, new Map([["wf_u", ["A", "U"]]])).get("wf_u")).toEqual({ workerIds: ["A", "U"], groupId: null });
  });

  it("a worker not in the roster gives no department; a workflow nobody owns is absent", () => {
    const out = runGroupIndex(workers, index);
    expect(out.get("wf_ghost")).toEqual({ workerIds: ["Z"], groupId: null });
    expect(out.has("wf_none")).toBe(false);
  });

  it("does not share arrays with its input", () => {
    const out = runGroupIndex(workers, index);
    out.get("wf_fin")!.workerIds.push("X");
    expect(index.get("wf_fin")).toEqual(["A", "B"]);
  });
});
