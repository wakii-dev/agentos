/**
 * What the LED info card says about the person under the pointer (owner 2026-11-07: "khi nào đưa
 * chuột vào mới hiển thị thông tin, bảng thông tin kiểu LED"). Pure over the store state, so the card
 * cannot disagree with the profile and its rules are tested: a digital worker shows name, role, team
 * lead, state, the step it is on, today's output and autonomy (and its desk, "bàn k"); a person shows
 * role, responsibility and how many digital workers they lead, never a metric. Live Mode never shows
 * a simulated number: the output line is Demo Mode only.
 */
import { RUN_MSG } from "@/demo/instances";
import type { WorkerState } from "@/domain/types";
import { selectMission, selectWorkerState, type AppState } from "@/engine/store";
import { defineMessages, fmt, t } from "@/i18n";
import { STATE_LABEL } from "@/ui/labels";
import { autonomyOf } from "@/ui/profile/autonomy";
import { plainTerms } from "@/ui/profile/glossary";
import { displayName, findPerson, isHuman } from "./people";

export const CARD_MSG = defineMessages({
  ai: { vi: "Nhân viên số AI", en: "AI digital worker" },
  automation: { vi: "Nhân viên số tự động hoá", en: "Automation digital worker" },
  unknown: { vi: "Nhân viên số", en: "Digital worker" },
  human: { vi: "Nhân viên", en: "Staff" },
  lead: { vi: "Trưởng nhóm", en: "Team lead" },
  step: { vi: "Đang làm", en: "Working on" },
  today: { vi: "Hôm nay", en: "Today" },
  output: { vi: "{n} việc đã xử lý", en: "{n} tasks handled" },
  autonomy: { vi: "Tự chủ", en: "Autonomy" },
  leads: { vi: "Phụ trách {n} nhân viên số", en: "Leads {n} digital workers" },
  open: { vi: "Bấm để xem hồ sơ", en: "Click for the profile" },
});

export type CardKind = "ai" | "automation" | "human" | "unknown";

export interface CardLine { label: string; value: string }

export interface CardInfo {
  id: string;
  kind: CardKind;
  /** The person's own name (a copy's name without "· bàn k"). */
  title: string;
  /** Kind line under the title: "Nhân viên số AI · bàn 2". */
  subtitle: string;
  role: string;
  state: WorkerState;
  stateLabel: string;
  /** Whether the state pulses (anything but idle and offline). */
  live: boolean;
  lines: CardLine[];
}

const DAY_MS = 86_400_000;

/** Tasks a day over the reporting period: the simulated "today" figure, rounded, never below 0. */
export function dailyOutput(stats: { tasksCompleted: number; period: { from: string; to: string } }): number {
  const span = Date.parse(stats.period.to) - Date.parse(stats.period.from);
  const days = Number.isFinite(span) && span > 0 ? Math.max(1, Math.round(span / DAY_MS)) : 1;
  return Math.max(0, Math.round(stats.tasksCompleted / days));
}

/** The step this worker is on right now in the running mission, if any. */
function currentStep(s: AppState, id: string): string | null {
  if (s.mode !== "demo" || s.snapshot.status !== "running") return null;
  const mission = selectMission(s);
  for (const step of mission.steps) {
    if (step.workerId !== id) continue;
    const st = s.snapshot.steps[step.id]?.status;
    if (st === "running" || st === "awaiting_approval") return t(step.name);
  }
  return null;
}

export function cardInfo(s: AppState, id: string): CardInfo | null {
  const p = findPerson(s, id);
  if (!p) return null;
  const state = selectWorkerState(s, id);
  const base = { id, state, stateLabel: t(STATE_LABEL[state]), live: state !== "IDLE" && state !== "OFFLINE" };
  if (isHuman(p)) {
    const team = s.workers.filter((w) => w.supervisorId === p.id).length;
    const lines: CardLine[] = [];
    if (team > 0) lines.push({ label: t(CARD_MSG.lead), value: t(CARD_MSG.leads, { n: team }) });
    return { ...base, kind: "human", title: displayName(p), subtitle: t(CARD_MSG.human), role: t(p.responsibility), lines };
  }
  const run = (p.instances ?? 1) > 1 && p.instance ? t(RUN_MSG.suffix, { k: p.instance }) : null;
  const lines: CardLine[] = [];
  const lead = p.supervisorId ? s.humans.find((h) => h.id === p.supervisorId) : undefined;
  if (lead) lines.push({ label: t(CARD_MSG.lead), value: t(lead.role) });
  const step = currentStep(s, id);
  if (step) lines.push({ label: t(CARD_MSG.step), value: step });
  if (s.mode === "demo") lines.push({ label: t(CARD_MSG.today), value: t(CARD_MSG.output, { n: fmt.int(dailyOutput(p.stats)) }) });
  const autonomy = autonomyOf(p.delegationLevel);
  lines.push({ label: t(CARD_MSG.autonomy), value: `${t(autonomy.level)} · ${t(autonomy.label)}` });
  return {
    ...base,
    kind: p.kind,
    title: p.baseName ?? p.name,
    subtitle: run ? `${t(CARD_MSG[p.kind])} · ${run}` : t(CARD_MSG[p.kind]),
    role: plainTerms(t(p.role)),
    lines,
  };
}
