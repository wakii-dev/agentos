/**
 * The roster against its evidence: identity from the platform snapshot, kind from the skill types,
 * a self-hosted model only, operating numbers simulated and calibrated, and desks that work. Stage 5:
 * the 14 real workers run in parallel (src/demo/instances.ts) beside demo roles built from the platform's
 * skill types (src/demo/rosterRoles.ts); counts are read from the data, never typed.
 */
import { describe, expect, it } from "vitest";
import { setLocale, type Message } from "@/i18n";
import type { Worker } from "@/domain/types";
import { floorOf } from "@/engine/levels";
import { MODEL_PRICING, totalTokens } from "@/domain/pricing";
import { successRate } from "@/domain/economics";
import { BODY_RADIUS, blockedAt, findRoute, floorObstacles, fromSeat, type P2, type Seated } from "@/scene/floorplan";
import { COLUMN_XY, PLANT_SPOTS } from "@/scene/floorplan";
import { DEMO_HUMANS, DEMO_HUMAN_BY_ID } from "./humans";
import { DEPARTMENTS, DEPARTMENT_BY_ID } from "./departments";
import { LLM_SKILL_TYPES, PLATFORM_CI_TOTALS, PLATFORM_WORKERS } from "./platformSnapshot";
import { DEMO_WORKERS, DEMO_WORKER_BY_ID } from "./workers";
import { MAX_INSTANCES, expandInstances, instanceCount, instanceId, spacedName, splitStats } from "./instances";
import { PLATFORM_SKILL_TYPES, castRole } from "./rosterCast";
import { ROSTER_ROLES } from "./rosterRoles";

const BANNED_COPY = /\b(agent|archetype)s?\b/i; // naming-ignore: this regex IS the banned-copy check
const UNCONFIRMED_SYSTEM = /\b(ERP|CRM|SAP|Prometheus|Zalo|TikTok|Google|Meta|Slack|Salesforce)\b/;
/** The worker's own name: with several runs, `name` carries the desk ("· bàn 2"). */
const own = (w: Worker) => w.baseName ?? w.name;
const snapshotOf = (w: Worker) => PLATFORM_WORKERS.find((s) => spacedName(s.name) === own(w))!;
/** The 14 real workers, once each: the first run keeps the worker's own id. */
const primaries = DEMO_WORKERS.filter((w) => w.source === "platform" && w.instance === 1);
const runsOf = (w: Worker) => DEMO_WORKERS.filter((r) => r.instanceOf === w.id);
const roster = DEMO_WORKERS.filter((w) => w.source === "roster");
const ai = primaries.filter((w) => w.kind === "ai");
const automation = primaries.filter((w) => w.kind === "automation");
/** A real worker's period, all its runs together. */
const sum = (w: Worker, f: (x: Worker) => number) => runsOf(w).reduce((a, r) => a + f(r), 0);

/** Everyone with a desk. */
const seated = [...DEMO_WORKERS, ...DEMO_HUMANS];
/** Plan distance on one floor; desks on different floors (Stage 6B) are never neighbours. */
const distance = (a: Seated, b: Seated) => (a.workstation.position[1] !== b.workstation.position[1] ? Infinity
  : Math.hypot(a.workstation.position[0] - b.workstation.position[0], a.workstation.position[2] - b.workstation.position[2]));

describe("identity comes from the platform snapshot", () => {
  it("casts every real worker exactly once as its first run, and every desk is a platform run or a roster role", () => {
    expect(primaries).toHaveLength(PLATFORM_WORKERS.length);
    expect(primaries.map(own).sort()).toEqual(PLATFORM_WORKERS.map((s) => spacedName(s.name)).sort());
    expect(new Set(DEMO_WORKERS.map((w) => w.id)).size).toBe(DEMO_WORKERS.length);
    expect(own(DEMO_WORKER_BY_ID.w_coordinator)).toBe("An Điều Phối Ticket AMS");
    for (const w of DEMO_WORKERS) expect(["platform", "roster"], w.id).toContain(w.source);
    expect(DEMO_WORKERS.filter((w) => w.source === "platform").length + roster.length).toBe(DEMO_WORKERS.length);
  });

  it("keeps the older internal ids stable", () => {
    for (const id of ["w_coordinator", "w_incident", "w_collector", "w_integrator", "w_sentinel", "w_invoice", "w_business", "w_reporting", "w_marketing", "w_docgen", "w_legal", "w_reviewer"]) {
      expect(DEMO_WORKER_BY_ID[id], id).toBeDefined();
      expect(DEMO_WORKER_BY_ID[id].instance, id).toBe(1);
    }
  });

  it.each(primaries.map((w) => [own(w), w] as const))("%s: level, skill types and workflows are the real ones, in every run", (_n, w) => {
    const real = snapshotOf(w);
    for (const r of runsOf(w)) {
      expect(own(r)).toBe(spacedName(real.name));
      expect(r.delegationLevel).toBe(real.delegationLevel);
      expect(r.skillTypes).toEqual(real.skillTypes);
      expect(r.capabilities).toHaveLength(real.workflows.length);
      expect(r.stats.workflowsParticipated).toBe(real.workflowCount);
      expect(r.supervisorId).toBe(w.supervisorId);
      expect(r.look).toEqual(w.look);
    }
  });
});

describe("capabilities are the real workflow names, and none is cut mid-sentence", () => {
  /** Quotes dropped and case folded: the only liberties a clean name may take with the real one. */
  const fold = (text: string) => text.replaceAll('"', "").toLowerCase();

  it.each(primaries.map((w) => [own(w), w] as const))("%s", (_n, w) => {
    snapshotOf(w).workflows.forEach((real, i) => {
      const shown = w.capabilities[i];
      if (real.endsWith("…")) {
        // Cut in the snapshot: shows what comes before the cut and adds nothing.
        expect(fold(real).startsWith(fold(shown.vi)), shown.vi).toBe(true);
        expect(shown.vi.length, shown.vi).toBeGreaterThanOrEqual(30);
        expect(shown.en, shown.en).not.toBe(shown.vi);
      } else {
        expect(shown).toEqual({ vi: real, en: real });
      }
      for (const text of [shown.vi, shown.en]) {
        expect(text, text).not.toMatch(/…|\.\.\.$/);
        expect((text.match(/"/g) ?? []).length % 2, `unbalanced quote: ${text}`).toBe(0);
        expect(text, text).not.toMatch(/[\s,:_–-]$/);
      }
    });
  });

  it("really is exercising cut names: the snapshot has some, and they are all handled", () => {
    const cut = PLATFORM_WORKERS.flatMap((s) => s.workflows).filter((wf) => wf.endsWith("…"));
    expect(cut.length).toBeGreaterThan(0);
    const shown = DEMO_WORKERS.flatMap((w) => w.capabilities.map((c) => c.vi));
    for (const wf of cut) expect(shown, wf).not.toContain(wf);
  });

  it("keeps the platform's record of the one with the unusual spelling verbatim, and shows it with its spaces (review r3-2)", () => {
    expect(PLATFORM_WORKERS.map((s) => s.name)).toContain("An Kiểm Tra KênhTíchHợp");
    expect(own(DEMO_WORKER_BY_ID.w_docgen)).toBe("An Kiểm Tra Kênh Tích Hợp");
    expect(DEMO_WORKER_BY_ID.w_docgen.name.startsWith("An Kiểm Tra Kênh Tích Hợp")).toBe(true);
  });

  it("no name on the roster runs its words together; acronyms stay whole", () => {
    for (const w of DEMO_WORKERS) expect(own(w), w.id).not.toMatch(/\p{Ll}\p{Lu}/u);
    expect(spacedName("An Phân Tích Nhân Sự HRBP")).toBe("An Phân Tích Nhân Sự HRBP");
    expect(spacedName("An Xử Lý BHXH")).toBe("An Xử Lý BHXH");
  });
});

describe("parallel runs follow the CI volume", () => {
  const maxRuns = Math.max(...PLATFORM_WORKERS.map((p) => p.ciRuns30d));

  it("numbers each worker's runs 1..N, with N from ciRuns30d on the documented log scale, 1–6", () => {
    for (const w of primaries) {
      const runs = runsOf(w);
      const n = instanceCount(snapshotOf(w).ciRuns30d, maxRuns, w.baseState === "OFFLINE");
      expect(runs.map((r) => r.instance), w.name).toEqual(Array.from({ length: n }, (_, i) => i + 1));
      for (const r of runs) {
        expect(r.instances, r.id).toBe(n);
        expect(r.id, r.id).toBe(instanceId(w.id, r.instance as number));
      }
      expect(n).toBeGreaterThanOrEqual(1);
      expect(n).toBeLessThanOrEqual(MAX_INSTANCES);
    }
    expect(runsOf(DEMO_WORKER_BY_ID.w_coordinator)).toHaveLength(MAX_INSTANCES); // the busiest CI worker
    expect(runsOf(DEMO_WORKER_BY_ID.w_sentinel)).toHaveLength(1); // offline: no copies
  });

  it("names every run by its desk in the active language: \"<name> · bàn k\" (vi), \"<name> · desk k\" (en), never a fraction; a single run keeps its name", () => {
    const bhxh = runsOf(DEMO_WORKER_BY_ID.w_reviewer);
    expect(bhxh.length).toBeGreaterThan(1);
    setLocale("vi");
    expect(bhxh.map((r) => r.name)).toEqual(bhxh.map((r) => `An Xử Lý BHXH · bàn ${r.instance}`));
    setLocale("en");
    expect(bhxh[1].name).toBe("An Xử Lý BHXH · desk 2");
    setLocale("vi");
    expect(DEMO_WORKER_BY_ID.w_sentinel.name).toBe("An Dữ Liệu Tuyển Dụng TA");
    expect(DEMO_WORKER_BY_ID.w_sentinel.baseName).toBeUndefined();
    for (const w of roster) expect(w.name, w.id).not.toMatch(/·/);
  });

  it("ranks the run count with the CI volume, and lands at 35–40 runs in all", () => {
    const sorted = primaries.filter((w) => w.baseState !== "OFFLINE").sort((a, b) => snapshotOf(b).ciRuns30d - snapshotOf(a).ciRuns30d);
    for (let i = 1; i < sorted.length; i++) {
      expect(runsOf(sorted[i - 1]).length, sorted[i].name).toBeGreaterThanOrEqual(runsOf(sorted[i]).length);
    }
    const total = DEMO_WORKERS.filter((w) => w.source === "platform").length;
    expect(total).toBeGreaterThanOrEqual(35);
    expect(total).toBeLessThanOrEqual(40);
  });

  it("shares the period between the runs: totals are the real worker's, the average duration is everyone's", () => {
    for (const w of primaries) {
      const runs = runsOf(w);
      for (const r of runs) expect(r.stats.avgExecutionMs).toBe(w.stats.avgExecutionMs);
      const k = (f: (x: Worker) => number) => sum(w, f);
      expect(k((r) => r.stats.tasksCompleted), w.name).toBeGreaterThan(0);
      expect(runs.every((r) => Number.isInteger(r.stats.tasksCompleted) && r.stats.tasksCompleted >= 0)).toBe(true);
    }
  });

  it("splitStats keeps every total and expandInstances numbers the runs", () => {
    const base = DEMO_WORKER_BY_ID.w_reviewer;
    const one = { ...base, stats: { ...base.stats, tasksCompleted: 10, tasksFailed: 1, businessValueUsd: 101, tokens: { input: 7, output: 5, cached: 3 } } };
    const runs = expandInstances(one, 3);
    expect(runs.map((r) => [r.id, r.instance, r.instances, r.instanceOf])).toEqual([["w_reviewer", 1, 3, "w_reviewer"], ["w_reviewer__2", 2, 3, "w_reviewer"], ["w_reviewer__3", 3, 3, "w_reviewer"]]);
    expect(runs.reduce((a, r) => a + r.stats.tasksCompleted, 0)).toBe(10);
    expect(runs.reduce((a, r) => a + r.stats.businessValueUsd, 0)).toBe(101);
    expect(runs.reduce((a, r) => a + r.stats.tokens.input, 0)).toBe(7);
    expect(splitStats(one.stats, 1, 1)).toBe(one.stats);
    expect(instanceCount(0, 1121)).toBe(2);
    expect(instanceCount(1121, 1121)).toBe(6);
    expect(instanceCount(500, 1121, true)).toBe(1);
  });
});

describe("demo roles are built from the platform's skill types, one job each", () => {
  it("uses only registered skill types, and between them all 17", () => {
    expect(PLATFORM_SKILL_TYPES).toHaveLength(PLATFORM_CI_TOTALS.skillTypes);
    for (const w of roster) for (const s of w.skillTypes) expect(PLATFORM_SKILL_TYPES, `${w.name}: ${s}`).toContain(s);
    expect(new Set(roster.flatMap((w) => w.skillTypes)).size).toBe(PLATFORM_SKILL_TYPES.length);
    expect(() => castRole({ ...ROSTER_ROLES[0], skillTypes: ["teleport"] })).toThrow(/teleport/);
    expect(() => castRole({ ...ROSTER_ROLES[0], delegationLevel: 3, skillTypes: ["fetch"] })).toThrow(/approval/);
  });

  it("adds 45-50 roles (R3 DENSITY: FPT Shop and the pharmacies grew to three teams each, then the pods of the ground floor and floor 1 as far as the cameras frame them) across FPT Shop, Long Châu pharmacies and vaccination, and the back office", () => {
    expect(roster.length).toBeGreaterThanOrEqual(45);
    expect(roster.length).toBeLessThanOrEqual(50);
    const depts = new Set(roster.map((w) => w.department));
    for (const d of ["fpt_shop", "pharmacy", "vaccination", "it_ops", "finance", "legal"] as const) expect(depts, d).toContain(d);
    for (const w of roster) {
      expect(w.name, w.id).toMatch(/^An /);
      expect(w.instanceOf, w.id).toBeUndefined();
      expect(w.capabilities, w.id).toHaveLength(1); // one job
    }
    expect(new Set(DEMO_WORKERS.map(own)).size).toBe(primaries.length + roster.length);
    expect(new Set(DEMO_WORKERS.map((w) => w.name)).size, "every desk has its own visible name").toBe(DEMO_WORKERS.length);
  });

  it("tags no single worker as an illustration (owner): the DEMO badge is app-level", () => {
    for (const w of DEMO_WORKERS) {
      for (const text of [w.summary.vi, w.summary.en, w.role.vi, w.role.en]) expect(text, w.id).not.toMatch(/minh hoạ|minh họa|illustrative/i);
    }
  });
});

describe("kind follows the evidence, and the AI share is not inflated", () => {
  it("is ai exactly when a skill type runs on a language model, for every desk", () => {
    for (const w of DEMO_WORKERS) {
      const usesLlm = w.skillTypes.some((s) => LLM_SKILL_TYPES.includes(s));
      expect(w.kind, w.id).toBe(usesLlm ? "ai" : "automation");
    }
  });

  it("gives as many AI workers among the real ones as the snapshot holds, and the rest automation", () => {
    const expected = PLATFORM_WORKERS.filter((s) => s.skillTypes.some((t) => LLM_SKILL_TYPES.includes(t))).map((s) => s.name).sort();
    expect(ai.map(own).sort()).toEqual(expected);
    expect(ai.length).toBe(4);
    expect(automation.length).toBe(primaries.length - 4);
  });

  it("AI workers run on the self-hosted tier only; automation has no model and no tokens", () => {
    for (const w of DEMO_WORKERS.filter((x) => x.kind === "ai")) {
      expect(w.model, w.id).toBe("gemma-4-26b");
      expect(MODEL_PRICING[w.model as string].kind).toBe("self-hosted");
      expect(totalTokens(w.stats.tokens), w.id).toBeGreaterThan(0);
      expect(w.stats.tokens.cached).toBeLessThanOrEqual(w.stats.tokens.input);
      expect(w.stats.tokens.reasoning).toBeUndefined();
    }
    for (const w of DEMO_WORKERS.filter((x) => x.kind === "automation")) {
      expect(w.model, w.id).toBeUndefined();
      expect(w.stats.tokens, w.id).toEqual({ input: 0, output: 0, cached: 0 });
    }
  });
});

describe("operating numbers are simulated, labelled and calibrated", () => {
  const platformRuns = DEMO_WORKERS.filter((w) => w.source === "platform");

  it("are all labelled simulated", () => {
    for (const w of DEMO_WORKERS) expect(w.stats.provenance, w.id).toBe("simulated");
  });

  it("the real workers' tokens, all runs together, sit in the order of magnitude of the CI totals (within a factor of 2)", () => {
    const input = platformRuns.reduce((a, w) => a + w.stats.tokens.input, 0);
    const output = platformRuns.reduce((a, w) => a + w.stats.tokens.output, 0);
    for (const [ours, ci] of [[input, PLATFORM_CI_TOTALS.inputTokens], [output, PLATFORM_CI_TOTALS.outputTokens]] as const) {
      expect(ours / ci).toBeGreaterThan(0.5);
      expect(ours / ci).toBeLessThan(2);
    }
  });

  it("task volume ranks with ciRuns30d where that is nonzero, and the busiest CI worker is the busiest here", () => {
    const volume = (w: Worker) => sum(w, (r) => r.stats.tasksCompleted + r.stats.tasksFailed);
    const ranked = primaries.filter((w) => snapshotOf(w).ciRuns30d > 0).sort((a, b) => snapshotOf(b).ciRuns30d - snapshotOf(a).ciRuns30d);
    expect(ranked.length).toBeGreaterThanOrEqual(2);
    for (let i = 1; i < ranked.length; i++) expect(volume(ranked[i - 1]), ranked[i].name).toBeGreaterThan(volume(ranked[i]));
    expect(Math.max(...primaries.map(volume))).toBe(volume(ranked[0]));
  });

  it("success rates are plausible, and never a perfect score, per real worker and per role", () => {
    const rates: [string, number][] = [
      ...primaries.map((w): [string, number] => [w.name, successRate(sum(w, (r) => r.stats.tasksCompleted), sum(w, (r) => r.stats.tasksFailed)) as number]),
      ...roster.map((w): [string, number] => [w.name, successRate(w.stats.tasksCompleted, w.stats.tasksFailed) as number]),
    ];
    for (const [name, rate] of rates) {
      expect(rate, name).toBeGreaterThan(0.9);
      expect(rate, name).toBeLessThan(1);
    }
  });

  it("approvals match the skill types and the delegation level", () => {
    for (const w of DEMO_WORKERS) {
      if (!w.skillTypes.includes("approval")) expect(w.stats.approvalsRequested, w.id).toBe(0);
      if (w.delegationLevel >= 3) expect(w.stats.approvalsRequested, w.id).toBeGreaterThanOrEqual(w.stats.tasksCompleted);
      expect(w.stats.approvalsCompliant, w.id).toBeLessThanOrEqual(w.stats.approvalsRequested);
    }
  });

  it("exactly one colleague is offline, to show that state, and the copy says so", () => {
    const offline = DEMO_WORKERS.filter((w) => w.baseState === "OFFLINE");
    expect(offline.map((w) => w.id)).toEqual(["w_sentinel"]);
    expect(offline[0].summary.vi).toMatch(/DEMO/);
    expect(offline[0].summary.en).toMatch(/DEMO/);
    for (const h of DEMO_HUMANS) expect(h.baseState, h.id).toBe("IDLE");
  });
});

describe("one person leads many digital workers", () => {
  const teamOf = (humanId: string) => DEMO_WORKERS.filter((w) => w.supervisorId === humanId);

  it("keeps the real workers with the people the missions expect, and gives every run the same lead", () => {
    const realTeams = Object.fromEntries(DEMO_HUMANS.map((h) => [h.id, [...new Set(teamOf(h.id).filter((w) => w.source === "platform").map((w) => w.instanceOf))].sort()]));
    expect(realTeams).toEqual({
      h_ams_lead: ["w_coordinator"], h_ams_orders: ["w_incident"], h_it_access: ["w_collector", "w_integrator"],
      h_hr_director: ["w_hrbp", "w_marketing", "w_reporting", "w_sentinel"], h_labour: ["w_legal", "w_reviewer"],
      h_cfo: ["w_business", "w_invoice"], h_ops_director: ["w_docgen", "w_export"],
      h_fptshop_lead: [], h_pharmacy_lead: [], h_vaccine_lead: [], h_fptshop_care: [], h_fptshop_repair: [], h_pharmacy_wh: [], h_pharmacy_care: [],
    });
  });

  it("gives every digital worker exactly one supervisor who exists", () => {
    for (const w of DEMO_WORKERS) {
      expect(typeof w.supervisorId, w.id).toBe("string");
      expect(DEMO_HUMAN_BY_ID[w.supervisorId as string], `${w.id} → ${w.supervisorId}`).toBeDefined();
    }
    expect(DEMO_HUMANS.flatMap((h) => teamOf(h.id).map((w) => w.id)).sort()).toEqual(DEMO_WORKERS.map((w) => w.id).sort());
  });

  it("has every person lead a pod of 4-8, and puts about 100 people on the floor (R3 DENSITY: was about 70, then 91)", () => {
    for (const h of DEMO_HUMANS) {
      expect(teamOf(h.id).length, h.id).toBeGreaterThanOrEqual(4);
      expect(teamOf(h.id).length, h.id).toBeLessThanOrEqual(8);
    }
    expect(DEMO_HUMANS.length).toBeGreaterThanOrEqual(13);
    expect(DEMO_HUMANS.length).toBeLessThanOrEqual(14);
    expect(seated.length).toBeGreaterThanOrEqual(96);
    expect(seated.length).toBeLessThanOrEqual(104);
  });

  it("balances the floors (R3 DENSITY, owner: \"nhìn 1 lượt 3 tầng thấy cty trống nhiều\"): every floor seats at least 27 people and 60 % of the busiest floor's count", () => {
    const perFloor = [0, 1, 2].map((f) => seated.filter((s) => floorOf(s.workstation.position[1]) === f).length);
    for (const [f, n] of perFloor.entries()) {
      expect(n, `floor ${f}`).toBeGreaterThanOrEqual(27);
      expect(n, `floor ${f}`).toBeGreaterThanOrEqual(0.6 * Math.max(...perFloor));
    }
  });

  it("describes each person as leading a team, by role title, never by a personal name", () => {
    for (const h of DEMO_HUMANS) {
      expect(h.role.vi, h.id).toMatch(/^(Giám đốc|Trưởng nhóm|Chuyên viên) /);
      expect(h.responsibility.vi, h.id).toMatch(/^Phụ trách /);
      expect(h.responsibility.en, h.id).toMatch(/^Leads /);
      expect(DEMO_WORKER_BY_ID[h.id], h.id).toBeUndefined();
    }
    expect(new Set(DEMO_HUMANS.map((h) => h.role.vi)).size).toBe(DEMO_HUMANS.length);
  });

  it.each(DEMO_HUMANS.map((h) => [h.id, h] as const))("%s sits with the team: their nearest desk is their own team's, and each member's nearest lead is them", (id, h) => {
    // Stage 5: pods two rows deep stand one aisle behind the next row of pods, so the lead's far members can be
    // further than the next pod's back row. What reads as a team: nobody is nearer to another lead.
    const team = teamOf(id);
    for (const w of team) expect(w.department, w.id).toBe(h.department);
    const others = seated.filter((s) => s.id !== id && !team.some((w) => w.id === s.id));
    const nearestOther = Math.min(...others.map((o) => distance(h, o)));
    expect(Math.min(...team.map((w) => distance(h, w)))).toBeLessThan(nearestOther);
    for (const w of team) {
      const nearestLead = [...DEMO_HUMANS].sort((a, b) => distance(w, a) - distance(w, b))[0];
      expect(nearestLead.id, w.id).toBe(id);
    }
  });

  it("seats the AMS coordinator in the AMS zone with the rest of its team, not in a zone of its own", () => {
    const coordinator = DEMO_WORKER_BY_ID.w_coordinator;
    expect(coordinator.department).toBe("it_ops");
    for (const w of teamOf("h_ams_lead")) expect(w.department, w.id).toBe("it_ops");
    expect(DEMO_HUMAN_BY_ID.h_ams_lead.department).toBe("it_ops");
  });
});

describe("the desks", () => {
  it("number one per person", () => {
    expect(seated).toHaveLength(DEMO_WORKERS.length + DEMO_HUMANS.length);
    expect(new Set(seated.map((s) => s.id)).size).toBe(seated.length);
  });

  it.each(seated.map((s) => [s.id, s] as const))("%s sits inside its zone with room", (_id, s) => {
    const { zone } = DEPARTMENT_BY_ID[s.department];
    const [x, , z] = s.workstation.position;
    expect(Math.abs(x - zone.x)).toBeLessThanOrEqual(zone.w / 2 - 1.5);
    expect(Math.abs(z - zone.z)).toBeLessThanOrEqual(zone.d / 2 - 1.5);
  });

  it("leave the executive zone for the executive meeting space: nobody has a desk there", () => {
    expect(seated.filter((s) => s.department === "executive")).toEqual([]);
  });

  it("are at least 2.2 m apart, and clear of columns and plants", () => {
    for (let i = 0; i < seated.length; i++) {
      for (let j = i + 1; j < seated.length; j++) {
        expect(distance(seated[i], seated[j]), `${seated[i].id} ↔ ${seated[j].id}`).toBeGreaterThanOrEqual(2.2);
      }
      const [x, , z] = seated[i].workstation.position;
      for (const [cx, cz] of [...COLUMN_XY, ...PLANT_SPOTS.map((p): P2 => [p[0], p[2]])]) {
        expect(Math.hypot(x - cx, z - cz), seated[i].id).toBeGreaterThan(1.5);
      }
    }
  });

  it("leave an aisle: from every desk a person can reach the coordinator's, or on another floor its first lead's", () => {
    for (const y of new Set(seated.map((s) => s.workstation.position[1]))) {
      const here = seated.filter((s) => s.workstation.position[1] === y);
      const boxes = floorObstacles(here, DEPARTMENTS);
      const freeSpot = (s: Seated): P2 => {
        const spot = ([[-0.85, -0.2], [0.85, -0.2], [0, -1.05]] as P2[]).map(([lx, lz]) => fromSeat(s, lx, lz)).find(([x, z]) => !blockedAt(x, z, boxes, BODY_RADIUS));
        expect(spot, `${s.id} has nowhere to stand`).toBeDefined();
        return spot as P2;
      };
      const hubSeat = here.find((s) => s.id === "w_coordinator") ?? here.find((s) => DEMO_HUMAN_BY_ID[s.id]) ?? here[0];
      const hub = freeSpot(hubSeat);
      for (const s of here) if (s.id !== hubSeat.id) expect(findRoute(freeSpot(s), hub, boxes), s.id).not.toBeNull();
    }
  });
});

describe("copy", () => {
  const copyOf = (w: Worker): Message[] => [w.role, w.summary, ...w.skills];

  it("is bilingual, free of banned words and of systems the snapshot does not show", () => {
    const all = [...DEMO_WORKERS.flatMap(copyOf), ...DEPARTMENTS.map((d) => d.name), ...DEMO_HUMANS.flatMap((h) => [h.role, h.responsibility])];
    for (const m of all) {
      for (const text of [m.vi, m.en]) {
        expect(text.trim().length).toBeGreaterThan(0);
        expect(text).not.toMatch(BANNED_COPY);
        expect(text).not.toMatch(UNCONFIRMED_SYSTEM);
      }
    }
  });

  it("names zones from reality, short enough to read on a hanging sign", () => {
    expect(DEPARTMENTS.map((d) => d.id)).toEqual(["executive", "it_ops", "finance", "hr", "legal", "business_ops", "fpt_shop", "pharmacy", "vaccination"]);
    for (const d of DEPARTMENTS) {
      expect(d.name.vi.length, d.name.vi).toBeLessThanOrEqual(24);
      expect(d.name.en.length, d.name.en).toBeLessThanOrEqual(24);
      expect(d.token).not.toBe("marketing");
    }
    expect(DEPARTMENT_BY_ID.hr.name.vi).toBe("Nhân sự");
  });
});
