/**
 * A proposal in words (spec R-27): one sentence and the evidence rows, every number from the proposal's
 * SlaEvidence (engine/watch.ts → domain/forecast.ts). Formatting only, nothing is computed here but the
 * minutes late shown from the hours the forecast gives.
 */
import { fmt, t } from "@/i18n";
import type { WatchProposal } from "@/engine/watch";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { vnTime } from "@/ui/day/format";
import { WATCH_MSG as MSG } from "./messages";

export interface EvidenceRow {
  id: string; label: string; value: string;
  /** A value in words (not one number): it takes the card's full width instead of half. */
  wide?: boolean;
}

const dept = (id: WatchProposal["groupId"]) => t(DEPARTMENT_SHORT[id]);
const unitOf = (p: WatchProposal) => t(p.unit ?? MSG.items);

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
    { id: "arrivals", label: t(MSG.evArrivals), value: t(MSG.perHour, { n: fmt.int(e.arrivalsPerHour) }) },
    { id: "throughput", label: t(MSG.evThroughput), value: t(MSG.perHour, { n: fmt.int(e.throughputPerHour) }) },
    { id: "sla", label: t(MSG.evSla), value: e.slaTarget },
    { id: "eta", label: t(MSG.evEta), value: e.breachAt === null ? t(MSG.never) : vnTime(e.breachAt) },
  ];
  if (e.lateHours !== null && e.lateHours > 0) rows.push({ id: "late", label: t(MSG.evLate), value: t(MSG.minutes, { n: fmt.int(Math.round(e.lateHours * 60)) }) });
  if (e.extraWorkers !== null && !e.approvalBottleneck) rows.push({ id: "extra", label: t(MSG.evExtra), value: t(MSG.workers, { n: fmt.int(e.extraWorkers) }) });
  if (e.donor) rows.push({ id: "donor", label: t(MSG.evDonor), value: t(MSG.donorWorkers, { dept: dept(e.donor.groupId), n: fmt.int(e.donor.workers) }), wide: true });
  return rows;
}
