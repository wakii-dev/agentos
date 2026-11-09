/**
 * How a demo role (Stage 5, owner decision 2026-11-07, choice B) becomes a `Worker`: one job each, built
 * only from skill types the platform registers (`services/runtime/skill_types/`, 17 of them), with
 * simulated operating numbers derived from one volume figure so no number is typed by hand.
 *
 * These workers carry `source: "roster"` and no provenance line: nothing here claims they exist on
 * the platform. The app-level DEMO badge covers them like every other simulated number.
 */
import type { Message } from "@/i18n";
import type { AvatarLook, DemoWorker, DepartmentId } from "@/domain/types";
import { LLM_SKILL_TYPES } from "./platformSnapshot";

/** The platform's skill-type registry, by id (services/runtime/skill_types/__init__.py + dataset_*). */
export const PLATFORM_SKILL_TYPES: readonly string[] = [
  "form_upload", "fetch", "detect", "mapping", "narrative", "reconcile", "approval", "transform", "report",
  "action", "notify", "sentinel", "evaluator", "db_insert", "dataset_sink", "dataset_source", "extractor",
];

const PERIOD = { from: "2026-10-01", to: "2026-10-31" };
const SELF_HOSTED_MODEL = "gemma-4-26b";

export interface RoleSpec {
  id: string;
  name: string;
  department: DepartmentId;
  supervisorId: string;
  skillTypes: string[];
  delegationLevel: number;
  role: Message;
  summary: Message;
  skills: Message[];
  /** Tasks completed in the period: every other simulated number follows from it. */
  volume: number;
}

const SKIN = ["#e8b89a", "#d9a584", "#c98f6c", "#e3b48e", "#f0c7a6", "#d6a681", "#f2cdb0", "#deb08c"];
const HAIR = ["#1b1b1b", "#2a1d14", "#111111", "#3b2a1a", "#2c1a10", "#201612"];
const OUTFIT = ["#1e2a5a", "#243b6b", "#1f3d33", "#2b4a3f", "#4a2c6b", "#5a3a1e", "#6b2d4e", "#2f3b5c", "#3a4b7a", "#264236"];

/** Small deterministic hash (FNV-1a), so a role's look never changes between runs. */
export function hashOf(text: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193); }
  return h >>> 0;
}

function lookOf(id: string, ai: boolean): AvatarLook {
  const h = hashOf(id);
  return {
    skin: SKIN[h % SKIN.length], hair: HAIR[(h >>> 4) % HAIR.length], outfit: OUTFIT[(h >>> 8) % OUTFIT.length],
    accent: ai ? "#22d3ee" : "#34d399", build: (h >>> 12) % 2 === 0 ? "a" : "b", ...((h >>> 13) % 5 === 0 ? { glasses: true } : {}),
  };
}

/** One role → a worker without a desk; the layout seats it (src/demo/workers.ts). Fail-loud on an unknown skill type. */
export function castRole(r: RoleSpec): Omit<DemoWorker, "workstation"> {
  for (const s of r.skillTypes) if (!PLATFORM_SKILL_TYPES.includes(s)) throw new Error(`roster: "${r.name}" uses "${s}", which the platform does not register`);
  if (r.delegationLevel >= 3 && !r.skillTypes.includes("approval")) throw new Error(`roster: "${r.name}" is L${r.delegationLevel} and needs an approval step`);
  const ai = r.skillTypes.some((s) => LLM_SKILL_TYPES.includes(s));
  const v = r.volume;
  const failed = Math.max(1, Math.round(v * 0.02));
  const hours = Math.round(v * 0.25);
  const approvals = !r.skillTypes.includes("approval") ? 0 : r.delegationLevel >= 3 ? v : Math.round(v * 0.3);
  return {
    id: r.id, name: r.name, role: r.role, kind: ai ? "ai" : "automation", department: r.department,
    skills: r.skills, capabilities: [r.role], skillTypes: [...r.skillTypes], delegationLevel: r.delegationLevel,
    ...(ai ? { model: SELF_HOSTED_MODEL } : {}),
    look: lookOf(r.id, ai), supervisorId: r.supervisorId, baseState: "IDLE", summary: r.summary, source: "roster",
    stats: {
      period: PERIOD, tasksCompleted: v, tasksFailed: failed, avgExecutionMs: ai ? 120_000 : 45_000,
      humanHoursSaved: hours, humanInterventions: Math.max(1, Math.round(v * 0.04)), approvalsRequested: approvals, approvalsCompliant: approvals,
      handoffs: Math.round(v * 0.95), workflowsParticipated: 1,
      tokens: ai ? { input: v * 1_800, output: v * 200, cached: v * 600 } : { input: 0, output: 0, cached: 0 },
      infraCostUsd: 8 + Math.round(v * 0.15), toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: hours * 45,
      provenance: "simulated",
    },
  };
}
