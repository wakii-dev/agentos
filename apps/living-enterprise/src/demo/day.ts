/**
 * "A day in 60 seconds" (spec R-20, T-12): the scripted working day the replay plays back, 08:00–18:00 on
 * the date every mission runs (demo/clock.ts). engine/dayReplay.ts (T-17) builds the 60 s schedule from it.
 *
 *   DEMO_DAY.moments     6 moments, in clock order: a mission, the mission time to seek to, where the camera
 *                        goes (an AskTarget for focusWorker / focusDepartment / the overview) and one line
 *                        of caption; 3 are marked for the summary card
 *   DEMO_DAY.daily       Σ_w perDay(tasksCompleted_w), Σ_w perDay(humanHoursSaved_w)   (domain/economics.ts)
 *   DEMO_DAY.rate        impliedRatePerHourUsd over the missions run to their end        [USD/h]
 *   demoDayCountersAt(ms) = dayCountersAt(daily, rate, hour of ms in Vietnam time)        (non-decreasing)
 * The missions are moments inside the day, never added on top of the daily totals (no double count).
 * Every number is simulated (DEMO).
 */
import type { AskTarget, DepartmentId, Mission } from "@/domain/types";
import { intlTag, type Locale, type Message } from "@/i18n";
import {
  dailyTotals, dayCountersAt, DAY_END_HOUR, DAY_START_HOUR, impliedRatePerHourUsd, missionEconomy,
  type DailyTotals, type DayCounters,
} from "@/domain/economics";
import { projectMission } from "@/engine/projection";
import { DEMO_MISSIONS, DEMO_MISSION_BY_ID } from "./missions";
import { DEMO_WORKERS } from "./workers";
import { DEMO_HUMANS } from "./humans";
import { DEMO_DAY_DATE, clockAt, vnHourOf } from "./clock";
import { DEMO_BACKLOG_BY_GROUP, flowStateAt } from "./backlog";

export interface DayMoment {
  id: string;
  missionId: string;
  /** Mission time to seek to: a little before the beat, so the beat plays inside the moment. */
  tMs: number;
  /** The script's clock at `tMs` (ms epoch). */
  at: number;
  focus: AskTarget;
  caption: Message;
  /** Shown again on the summary card (exactly 3). */
  highlight: boolean;
}

export interface DemoDay {
  date: string;
  startMs: number;
  endMs: number;
  moments: readonly DayMoment[];
  daily: DailyTotals;
  /** USD per hour saved; null when no mission saved hours. */
  ratePerHourUsd: number | null;
}

/** How long before a beat a moment starts (mission ms). */
export const MOMENT_LEAD_MS = 2_000;

const pad = (n: number) => String(n).padStart(2, "0");
const hhmm = (ms: number) => { const h = vnHourOf(ms); return `${pad(Math.floor(h))}:${pad(Math.floor((h % 1) * 60 + 1e-9))}`; };

interface Beat { id: string; missionId: string; beatS: number; focus: AskTarget; caption: (at: string, ms: number) => Message; highlight?: boolean }

const worker = (id: string): AskTarget => ({ kind: "worker", id });
const dept = (id: DepartmentId): AskTarget => ({ kind: "department", id });

/** A count written the way each language writes it (2.000 / 2,000). */
const count = (n: number, l: Locale) => new Intl.NumberFormat(intlTag(l), { maximumFractionDigits: 0 }).format(n);

/** The finance queue at a clock, read from the backlog script (never retyped in a caption). */
function invoicesWaiting(at: number): { queued: number; sla: string } {
  const st = flowStateAt("finance", at);
  const sla = DEMO_BACKLOG_BY_GROUP.finance?.slaTarget.value;
  if (!st || !sla) throw new Error("day: the finance backlog script is missing");
  return { queued: st.queued, sla };
}

const BEATS: readonly Beat[] = [
  { id: "trace-retry", missionId: "m_incident", beatS: 118, focus: worker("w_collector"),
    caption: (at) => ({ vi: `${at} · Truy vết lần đầu thiếu log, nhân viên số tự thử lại`, en: `${at} · The first trace misses logs, and the digital worker retries on its own` }) },
  { id: "cfo-approval", missionId: "m_finance", beatS: 348, focus: dept("finance"), highlight: true,
    caption: (at) => ({ vi: `${at} · Bước rủi ro cao chờ Giám đốc Tài chính duyệt`, en: `${at} · A high-risk step waits for the Finance Director's approval` }) },
  { id: "settle-stop", missionId: "m_finance", beatS: 522, focus: worker("w_incident"), highlight: true,
    caption: (at) => ({ vi: `${at} · Số liệu lệch: nhân viên số dừng lại và báo người kiểm tra`, en: `${at} · The data changed: the digital worker stops and asks a person to check` }) },
  { id: "contracts", missionId: "m_hr", beatS: 282, focus: dept("hr"),
    caption: (at) => ({ vi: `${at} · 8 hồ sơ đạt, chuyển sang chạy hợp đồng`, en: `${at} · 8 candidates pass and move on to contracts` }) },
  { id: "invoice-queue", missionId: "m_today", beatS: 2, focus: dept("finance"),
    caption: (at, ms) => { const q = invoicesWaiting(ms); return { vi: `${at} · Kế toán còn ${count(q.queued, "vi")} hoá đơn chờ, hạn chốt ${q.sla}`, en: `${at} · Accounting has ${count(q.queued, "en")} invoices waiting, close at ${q.sla}` }; } },
  { id: "decisions", missionId: "m_today", beatS: 650, focus: worker("w_coordinator"), highlight: true,
    caption: (at) => ({ vi: `${at} · 3 việc cần quyết định được trao cho Giám đốc Vận hành`, en: `${at} · 3 decisions are handed to the Operations Director` }) },
];

function momentOf(b: Beat): DayMoment {
  const mission = DEMO_MISSION_BY_ID[b.missionId];
  if (!mission) throw new Error(`day: moment "${b.id}" names unknown mission "${b.missionId}"`);
  const tMs = Math.max(0, b.beatS * 1000 - MOMENT_LEAD_MS);
  const at = Date.parse(mission.startedAt) + tMs;
  return { id: b.id, missionId: b.missionId, tMs, at, focus: b.focus, caption: b.caption(hhmm(at), at), highlight: b.highlight === true };
}

/** Savings and hours of each mission run to its end (a mission that stopped saved nothing). */
function missionValues(missions: readonly Mission[]): { savingsUsd: number; timeSavedHours: number }[] {
  const actors = [...DEMO_WORKERS, ...DEMO_HUMANS];
  return missions.map((m) => missionEconomy(m, projectMission(m, actors, m.durationMs)));
}

export const DEMO_DAY: DemoDay = {
  date: DEMO_DAY_DATE,
  startMs: clockAt(`${pad(DAY_START_HOUR)}:00`),
  endMs: clockAt(`${pad(DAY_END_HOUR)}:00`),
  moments: BEATS.map(momentOf).sort((a, b) => a.at - b.at),
  daily: dailyTotals(DEMO_WORKERS.map((w) => w.stats)),
  ratePerHourUsd: impliedRatePerHourUsd(missionValues(DEMO_MISSIONS)),
};

/** The three counters at a clock on the scripted day: tasks, hours saved, USD saved (DEMO). */
export function demoDayCountersAt(ms: number): DayCounters {
  return dayCountersAt(DEMO_DAY.daily, DEMO_DAY.ratePerHourUsd, vnHourOf(ms));
}
