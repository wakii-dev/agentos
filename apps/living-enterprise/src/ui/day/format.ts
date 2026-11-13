/** How the replay's numbers read on screen (formatting only: every number comes from engine/dayReplay.ts). */
import { fmt, intlTag, t } from "@/i18n";
import type { Counters, ReplayMoment } from "@/engine/dayReplay";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { DAY_MSG as MSG } from "./messages";

/** "HH:mm" in Vietnam time, whatever the visitor's own time zone. */
export function vnTime(ms: number): string {
  return new Intl.DateTimeFormat(intlTag(), { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Ho_Chi_Minh" }).format(ms);
}

/** "06/11/2026" from YYYY-MM-DD (day first in both languages). */
export function dayDate(date: string): string {
  const [y, m, d] = date.split("-");
  return `${d}/${m}/${y}`;
}

export type CounterKey = "tasks" | "hours" | "usd";
export const COUNTER_KEYS: readonly CounterKey[] = ["tasks", "hours", "usd"];
export const COUNTER_LABEL = { tasks: MSG.tasks, hours: MSG.hours, usd: MSG.usd } as const;

/** A counter as shown: whole numbers, never rounded up (it only ever grows); null ⇒ N/A. */
export function counterText(c: Counters, key: CounterKey): string | null {
  const v = c[key];
  if (v === null) return null;
  const n = Math.floor(v + 1e-9);
  if (key === "usd") return fmt.usd(n, 0);
  if (key === "hours") return t(MSG.hoursValue, { n: fmt.int(n) });
  return c.atLeast ? t(MSG.atLeast, { n: fmt.int(n) }) : fmt.int(n);
}

export function momentCaption(m: ReplayMoment): string {
  if (m.label.kind === "script") return t(m.label.caption);
  const time = vnTime(m.at);
  return m.label.groupId
    ? t(MSG.busy, { time, n: fmt.int(m.label.done), dept: t(DEPARTMENT_SHORT[m.label.groupId]) })
    : t(MSG.busyNoDept, { time, n: fmt.int(m.label.done) });
}
