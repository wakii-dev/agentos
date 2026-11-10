import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { MissionEvent, MissionStep } from "@/domain/types";
import { DEMO_WORKERS } from "@/demo/workers";
import { MODEL_PRICING } from "@/domain/pricing";
import type { HumanColleague } from "@/domain/types";
import { getLocale, setLocale, type Locale } from "@/i18n";
import { describeEvent, eventTone } from "./describeEvent";

/** Fixture names on purpose: this tests the sentence, not the demo roster, which is re-themed freely. */
const WORKERS = [
  { ...DEMO_WORKERS[0], id: "w_collector", name: "Bảo Long" },
  { ...DEMO_WORKERS[0], id: "w_incident", name: "Minh Quân" },
];
const MODEL = Object.values(MODEL_PRICING).find((m) => m.kind === "self-hosted")!;

const STEPS: MissionStep[] = [
  { id: "s1", name: { vi: "Thu thập log", en: "Collect logs" }, workerId: "w_collector", inputs: [] },
  { id: "s2", name: { vi: "Phân tích sự cố", en: "Analyse incident" }, workerId: "w_incident", inputs: ["s1"], requiresApproval: true },
];

const EVENTS: Record<MissionEvent["type"] | "approval.rejected", MissionEvent> = {
  "mission.started": { t: 0, type: "mission.started" },
  "step.started": { t: 1000, type: "step.started", stepId: "s1" },
  handoff: { t: 2000, type: "handoff", stepId: "s2", from: "w_collector", to: "w_incident", label: { vi: "Gói log", en: "Log bundle" } },
  tokens: { t: 3000, type: "tokens", stepId: "s2", model: MODEL.model, usage: { input: 12_000, output: 800, cached: 4_000 }, latencyMs: 2_300 },
  output: { t: 4000, type: "output", stepId: "s2", text: { vi: "3 nhóm lỗi", en: "3 error groups" } },
  "approval.requested": { t: 5000, type: "approval.requested", stepId: "s2", title: { vi: "Mở ticket", en: "Open ticket" }, risk: "high" },
  "approval.decided": { t: 6000, type: "approval.decided", stepId: "s2", decision: "approved", by: "CTO" },
  "approval.rejected": { t: 6500, type: "approval.decided", stepId: "s2", decision: "rejected", by: "CTO" },
  "step.failed": { t: 7000, type: "step.failed", stepId: "s1", error: { vi: "Hết thời gian chờ", en: "Timed out" } },
  "step.retried": { t: 8000, type: "step.retried", stepId: "s1" },
  "step.completed": { t: 9000, type: "step.completed", stepId: "s2" },
  "mission.completed": { t: 10_000, type: "mission.completed", outcome: { vi: "Đã xử lý", en: "Resolved" } },
};

const EXPECT: Record<keyof typeof EVENTS, Record<Locale, string[]>> = {
  "mission.started": { vi: ["Nhiệm vụ bắt đầu"], en: ["Mission started"] },
  "step.started": { vi: ["Bảo Long", "bắt đầu", "Thu thập log"], en: ["Bảo Long", "started", "Collect logs"] },
  handoff: { vi: ["Bảo Long", "Minh Quân", "Gói log"], en: ["Bảo Long", "Minh Quân", "Log bundle"] },
  tokens: { vi: ["Minh Quân", "12,8K", "token", "Mô hình AI nội bộ"], en: ["Minh Quân", "12.8K", "tokens", "In-house AI model"] },
  output: { vi: ["Minh Quân", "3 nhóm lỗi"], en: ["Minh Quân", "3 error groups"] },
  "approval.requested": { vi: ["Minh Quân", "phê duyệt", "Mở ticket", "cao"], en: ["Minh Quân", "approval", "Open ticket", "high"] },
  "approval.decided": { vi: ["CTO", "đã duyệt", "Phân tích sự cố"], en: ["CTO", "approved", "Analyse incident"] },
  "approval.rejected": { vi: ["CTO", "từ chối"], en: ["CTO", "rejected"] },
  "step.failed": { vi: ["Bảo Long", "lỗi", "Hết thời gian chờ"], en: ["Bảo Long", "failed", "Timed out"] },
  "step.retried": { vi: ["Bảo Long", "thử lại"], en: ["Bảo Long", "retried"] },
  "step.completed": { vi: ["Minh Quân", "hoàn thành", "Phân tích sự cố"], en: ["Minh Quân", "completed", "Analyse incident"] },
  "mission.completed": { vi: ["kết thúc", "Đã xử lý"], en: ["Mission over", "Resolved"] },
};

describe("describeEvent", () => {
  let initial: Locale;
  beforeEach(() => { initial = getLocale(); });
  afterEach(() => { setLocale(initial); });

  for (const locale of ["vi", "en"] as const) {
    describe(locale, () => {
      for (const key of Object.keys(EVENTS) as (keyof typeof EVENTS)[]) {
        it(`describes ${key}`, () => {
          setLocale(locale);
          const text = describeEvent(EVENTS[key], WORKERS, STEPS);
          for (const part of EXPECT[key][locale]) expect(text).toContain(part);
          expect(text).not.toMatch(/\{\w+\}/); // every placeholder substituted
        });
      }
    });
  }

  it("degrades to raw ids when the step/worker is unknown", () => {
    setLocale("en");
    const text = describeEvent({ t: 0, type: "step.started", stepId: "ghost" }, WORKERS, STEPS);
    expect(text).toBe("ghost started: ghost");
    expect(describeEvent(EVENTS.handoff, [], STEPS)).toContain("w_collector");
  });

  describe("human colleagues", () => {
    const HUMANS: HumanColleague[] = [{
      id: "h_cfo", role: { vi: "Giám đốc Tài chính", en: "Chief Financial Officer" }, department: "finance",
      responsibility: { vi: "x", en: "x" }, look: DEMO_WORKERS[0].look, workstation: DEMO_WORKERS[0].workstation, baseState: "IDLE",
    }];
    const fromHuman: MissionEvent = { t: 1, type: "handoff", stepId: "s2", from: "h_cfo", to: "w_incident", label: { vi: "Phạm vi", en: "Scope" } };
    const toHuman: MissionEvent = { t: 2, type: "handoff", stepId: "s2", from: "w_incident", to: "h_cfo", label: { vi: "Đề nghị duyệt", en: "Approval request" } };

    it("resolves a person in a handoff by role, in both languages", () => {
      setLocale("vi");
      expect(describeEvent(fromHuman, WORKERS, STEPS, HUMANS)).toBe("Giám đốc Tài chính chuyển cho Minh Quân: Phạm vi");
      expect(describeEvent(toHuman, WORKERS, STEPS, HUMANS)).toBe("Minh Quân chuyển cho Giám đốc Tài chính: Đề nghị duyệt");
      setLocale("en");
      expect(describeEvent(fromHuman, WORKERS, STEPS, HUMANS)).toBe("Chief Financial Officer handed off to Minh Quân: Scope");
    });

    it("resolves the person who decided an approval, and keeps a role title given as text", () => {
      setLocale("vi");
      const byId: MissionEvent = { t: 3, type: "approval.decided", stepId: "s2", decision: "approved", by: "h_cfo" };
      expect(describeEvent(byId, WORKERS, STEPS, HUMANS)).toContain("Giám đốc Tài chính đã duyệt");
      const byTitle: MissionEvent = { t: 3, type: "approval.decided", stepId: "s2", decision: "approved", by: "Trưởng phòng" };
      expect(describeEvent(byTitle, WORKERS, STEPS, HUMANS)).toContain("Trưởng phòng đã duyệt");
    });

    it("never shows a known person's id", () => {
      for (const locale of ["vi", "en"] as const) {
        setLocale(locale);
        for (const ev of [fromHuman, toHuman]) expect(describeEvent(ev, WORKERS, STEPS, HUMANS)).not.toContain("h_cfo");
      }
    });

    it("works with no people at all, as in Live Mode", () => {
      setLocale("vi");
      expect(describeEvent(EVENTS.handoff, WORKERS, STEPS, [])).toContain("Bảo Long");
      expect(describeEvent(EVENTS.handoff, WORKERS, STEPS)).toContain("Bảo Long");
    });
  });

  it("maps event tones for markers", () => {
    expect(eventTone(EVENTS["approval.requested"])).toBe("warn");
    expect(eventTone(EVENTS["step.failed"])).toBe("err");
    expect(eventTone(EVENTS["step.completed"])).toBe("ok");
    expect(eventTone(EVENTS["approval.rejected"])).toBe("err");
    expect(eventTone(EVENTS.handoff)).toBe("ai");
  });
});
