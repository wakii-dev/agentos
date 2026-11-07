/**
 * Tiny timeline builder for the scripted DEMO missions.
 *
 * A running clock in SECONDS of mission time lets each script read top-to-bottom like a
 * screenplay (`tl.at(118).fail("collect", …)`). The builder is fail-loud on a clock that goes
 * backwards because the projection engine binary-searches events sorted by `t`
 * (`validateMission` re-checks this at store load). No randomness, no wall clock: the same
 * script always yields the same `MissionEvent[]` (meta-prompt §13/§16).
 */
import type { Message } from "@/i18n";
import type { Mission, MissionEvent, MissionStep, TokenUsage } from "@/domain/types";
import { DEMO_HUMAN_BY_ID } from "../humans";

/** The self-hosted tier (rules P5.1): the only model any demo worker uses. */
export const GEMMA = "gemma-4-26b";

/**
 * Who does what in a script, named after the real worker's job (ids are older stable handles, see
 * src/demo/workers.ts). The offline colleague is deliberately absent: an offline worker takes no step.
 */
export const W = {
  coordinator: "w_coordinator", // An Điều Phối Ticket AMS
  tracer: "w_collector", // An Truy Vết Thao Tác
  orderInvestigator: "w_incident", // An Điều Tra Đơn Hàng Thanh Toán
  configAdmin: "w_integrator", // An Quản Trị Truy Cập Cấu Hình
  channelChecker: "w_docgen", // An Kiểm Tra KênhTíchHợp
  reconciler: "w_invoice", // An Đối Soát Tài Chính
  dataControl: "w_business", // An Kiểm Soát Dữ Liệu Tiền Lương
  bhxh: "w_reviewer", // An Xử Lý BHXH
  screener: "w_marketing", // An Sàng Lọc Ứng Viên
  contracts: "w_legal", // An QHLĐ Hợp Đồng Đánh Giá
  employeeSupport: "w_reporting", // An Hỗ Trợ CBNV
  hrAnalyst: "w_hrbp", // An Phân Tích Nhân Sự HRBP
  dataExport: "w_export", // An Xuất Dữ Liệu
} as const;

/** Human colleagues (src/demo/humans.ts): they hand work over and decide, they never own a step. */
export const H = {
  amsLead: "h_ams_lead", // Trưởng nhóm AMS
  opsDirector: "h_ops_director", // Giám đốc Vận hành
  cfo: "h_cfo", // Giám đốc Tài chính
  hrDirector: "h_hr_director", // Giám đốc Nhân sự
  labour: "h_labour", // Chuyên viên Quan hệ lao động
} as const;

export const msg = (vi: string, en: string): Message => ({ vi, en });

export function step(
  id: string,
  workerId: string,
  vi: string,
  en: string,
  inputs: string[] = [],
  requiresApproval = false,
): MissionStep {
  const s: MissionStep = { id, name: msg(vi, en), workerId, inputs };
  if (requiresApproval) s.requiresApproval = true;
  return s;
}

export class Timeline {
  private tMs = 0;
  private readonly out: MissionEvent[] = [];

  constructor(private readonly missionId: string) {}

  /** Move the clock to an absolute second mark. Equal marks are fine; going backwards throws. */
  at(seconds: number): this {
    const t = Math.round(seconds * 1000);
    if (t < this.tMs) {
      throw new Error(`${this.missionId}: timeline goes backwards (${seconds}s < ${this.tMs / 1000}s)`);
    }
    this.tMs = t;
    return this;
  }

  /** Current mark in ms (for `durationMs` sanity in the script). */
  get nowMs(): number {
    return this.tMs;
  }

  private push(ev: MissionEvent): this {
    this.out.push(ev);
    return this;
  }

  started(): this {
    return this.push({ t: this.tMs, type: "mission.started" });
  }

  stepStart(stepId: string): this {
    return this.push({ t: this.tMs, type: "step.started", stepId });
  }

  /** `vi` / `en` show as the sender's speech bubble: write what a colleague would actually say. */
  handoff(stepId: string, from: string, to: string, vi: string, en: string): this {
    return this.push({ t: this.tMs, type: "handoff", stepId, from, to, label: msg(vi, en) });
  }

  tokens(stepId: string, usage: TokenUsage, latencyMs: number): this {
    return this.push({ t: this.tMs, type: "tokens", stepId, model: GEMMA, usage, latencyMs });
  }

  output(stepId: string, vi: string, en: string): this {
    return this.push({ t: this.tMs, type: "output", stepId, text: msg(vi, en) });
  }

  /** Every gate names the human who decides. */
  approvalRequested(stepId: string, risk: "low" | "med" | "high", vi: string, en: string, approverId: string): this {
    return this.push({ t: this.tMs, type: "approval.requested", stepId, title: msg(vi, en), risk, approverId });
  }

  /** `by` is the approver's role title, derived so the two can never disagree. */
  approvalDecided(stepId: string, approverId: string, decision: "approved" | "rejected" = "approved"): this {
    const human = DEMO_HUMAN_BY_ID[approverId];
    if (!human) throw new Error(`${this.missionId}: unknown approver "${approverId}"`);
    return this.push({ t: this.tMs, type: "approval.decided", stepId, decision, by: human.role.vi });
  }

  fail(stepId: string, vi: string, en: string): this {
    return this.push({ t: this.tMs, type: "step.failed", stepId, error: msg(vi, en) });
  }

  retry(stepId: string): this {
    return this.push({ t: this.tMs, type: "step.retried", stepId });
  }

  complete(stepId: string): this {
    return this.push({ t: this.tMs, type: "step.completed", stepId });
  }

  finish(vi: string, en: string): this {
    return this.push({ t: this.tMs, type: "mission.completed", outcome: msg(vi, en) });
  }

  events(): MissionEvent[] {
    return [...this.out];
  }
}

/** Everything a mission needs besides its steps/events: keeps the scripts uniform. */
export interface MissionMeta {
  id: string;
  title: Message;
  prompt: Message;
  department: Mission["department"];
  startedAt: string;
  durationMs: number;
  estimatedValueUsd: number;
  valueSplit: { savings: number; revenue: number };
  manualEffortHours: number;
  humanEffortHours: number;
  infraCostUsd: number;
  summary: Message;
}

export function mission(meta: MissionMeta, steps: MissionStep[], tl: Timeline): Mission {
  if (tl.nowMs > meta.durationMs) {
    throw new Error(`${meta.id}: durationMs ${meta.durationMs} < last event ${tl.nowMs}`);
  }
  return { ...meta, steps, events: tl.events() };
}
