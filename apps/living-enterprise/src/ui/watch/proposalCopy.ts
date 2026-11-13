/**
 * A proposal in words (spec R-27): one sentence and the evidence rows, every number from the proposal's
 * SlaEvidence (engine/watch.ts → domain/forecast.ts). Formatting only, nothing is computed here but the
 * minutes late shown from the hours the forecast gives.
 */
import { fmt, t } from "@/i18n";
import type { WatchProposal } from "@/engine/watch";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { vnTime } from "@/ui/day/format";
import { clockText } from "@/ui/xray/format";
import { WATCH_MSG as MSG } from "./messages";

export interface EvidenceRow {
  id: string; label: string; value: string;
  /** A value in words (not one number): it takes the card's full width instead of half. */
  wide?: boolean;
}

const dept = (id: WatchProposal["groupId"]) => t(DEPARTMENT_SHORT[id]);
const unitOf = (p: WatchProposal) => t(p.unit ?? MSG.items);

const MS_PER_MIN = 60_000;

/**
 * How late, in the minutes the card shows: done at 17:41 against 17:30 reads 11 whatever the seconds behind them (rounding the exact
 * hours said 12 beside those two clocks). Past the deadline there is no such pair to read: the time still needed.
 */
export function lateMinutes(e: Pick<WatchProposal["evidence"], "lateHours" | "breachAt" | "deadlineMs" | "hoursLeft">): number {
  if (e.breachAt !== null && e.hoursLeft > 0) return Math.max(0, Math.floor(e.breachAt / MS_PER_MIN) - Math.floor(e.deadlineMs / MS_PER_MIN));
  return Math.round((e.lateHours ?? 0) * 60);
}

export function proposalSentence(p: WatchProposal): string {
  const e = p.evidence;
  const values = { dept: dept(p.groupId), backlog: fmt.int(e.backlog), unit: unitOf(p), sla: e.slaTarget, n: fmt.int(e.extraWorkers ?? 0), eta: e.breachAt === null ? "" : vnTime(e.breachAt) };
  switch (p.kind) {
    case "past-deadline": return t(MSG.pastDeadline, values);
    case "approval-bound": return t(MSG.approvalBound, values);
    case "move-workers": return t(MSG.moveWorkers, { ...values, donor: e.donor ? dept(e.donor.groupId) : "" });
    case "add-workers": return t(e.clearHours === null ? MSG.addWorkersNever : MSG.addWorkers, values);
    default: {
      const never: never = p.kind;
      throw new Error(`proposalSentence: unknown kind ${String(never)}`);
    }
  }
}

export function evidenceRows(p: WatchProposal): EvidenceRow[] {
  const e = p.evidence;
  const rows: EvidenceRow[] = [
    { id: "backlog", label: t(MSG.evBacklog), value: `${fmt.int(e.backlog)} ${unitOf(p)}` },
    // The queue moves with the clock: the split opened later reads a later number, and both say when.
    { id: "asof", label: t(MSG.evAsOf), value: clockText(e.deadlineMs - e.hoursLeft * 3_600_000) },
    { id: "arrivals", label: t(MSG.evArrivals), value: t(MSG.perHour, { n: fmt.int(e.arrivalsPerHour) }) },
    { id: "throughput", label: t(MSG.evThroughput), value: t(MSG.perHour, { n: fmt.int(e.throughputPerHour) }) },
    { id: "sla", label: t(MSG.evSla), value: e.slaTarget },
    { id: "eta", label: t(MSG.evEta), value: e.breachAt === null ? t(MSG.never) : vnTime(e.breachAt) },
  ];
  if (e.lateHours !== null && e.lateHours > 0) rows.push({ id: "late", label: t(MSG.evLate), value: t(MSG.minutes, { n: fmt.int(lateMinutes(e)) }) });
  if (e.extraWorkers !== null && !e.approvalBottleneck) rows.push({ id: "extra", label: t(MSG.evExtra), value: t(MSG.workers, { n: fmt.int(e.extraWorkers) }) });
  if (e.donor) rows.push({ id: "donor", label: t(MSG.evDonor), value: t(MSG.donorWorkers, { dept: dept(e.donor.groupId), n: fmt.int(e.donor.workers) }), wide: true });
  return rows;
}
