/**
 * The proposal in words (ui/watch/proposalCopy.ts, spec R-27): the sentence per kind and the evidence rows,
 * every number taken from the evidence.
 */
import { afterEach, describe, expect, it } from "vitest";
import { setLocale } from "@/i18n";
import type { WatchProposal } from "@/engine/watch";
import { clockText } from "@/ui/xray/format";
import { evidenceRows, lateMinutes, proposalSentence } from "./proposalCopy";

const AT = Date.parse("2026-11-06T16:30:00+07:00");
const base: WatchProposal = {
  id: "sla:finance:1", groupId: "finance", kind: "add-workers", unit: { vi: "hoá đơn", en: "invoices" },
  change: { groupId: "finance", workers: 8, capacity: 1, budgetUsd: 900 }, provenance: "simulated", assumptions: null,
  evidence: {
    groupId: "finance", slaTarget: "17:30", deadlineMs: AT + 3_600_000, hoursLeft: 1, backlog: 2_000, arrivalsPerHour: 120, throughputPerHour: 1_800,
    clearHours: 2_000 / 1_680, breach: true, breachAt: AT + (2_000 / 1_680) * 3_600_000, lateHours: 2_000 / 1_680 - 1, requiredPerHour: 2_120,
    extraWorkers: 2, approvalBottleneck: false, donor: null, provenance: "simulated",
  },
};
const rows = (p: WatchProposal) => Object.fromEntries(evidenceRows(p).map((r) => [r.id, r.value]));

afterEach(() => setLocale("vi"));

describe("proposalSentence", () => {
  it("Accounting: the queue, the expected finish, the deadline and the workers to add", () => {
    setLocale("vi");
    expect(proposalSentence(base)).toBe("Tài chính: 2.000 hoá đơn đang chờ, dự kiến xong lúc 17:41, trễ hạn 17:30. Đề xuất thêm 2 nhân viên số.");
    setLocale("en");
    expect(proposalSentence(base)).toBe("Finance: 2,000 invoices waiting, expected done at 17:41, past the 17:30 deadline. Suggest adding 2 digital workers.");
  });

  it("the approval step as the bottleneck says the spec's words", () => {
    setLocale("vi");
    expect(proposalSentence({ ...base, kind: "approval-bound", evidence: { ...base.evidence, approvalBottleneck: true } })).toContain("Nghẽn ở khâu duyệt: thêm nhân viên số không đủ");
  });

  it("moving workers names the department they come from; never clearing and past the deadline say so", () => {
    setLocale("vi");
    expect(proposalSentence({ ...base, kind: "move-workers", evidence: { ...base.evidence, donor: { groupId: "it_ops", workers: 2 } } })).toContain("chuyển 2 nhân viên số từ Vận hành CNTT");
    expect(proposalSentence({ ...base, evidence: { ...base.evidence, clearHours: null, breachAt: null, lateHours: null } })).toContain("việc đến nhanh hơn việc xong");
    expect(proposalSentence({ ...base, kind: "past-deadline", unit: null })).toBe("Tài chính: đã quá hạn 17:30, còn 2.000 việc đang chờ.");
  });
});

describe("how late", () => {
  const at = (hhmmss: string) => Date.parse(`2026-11-06T${hhmmss}+07:00`);
  it("reads the two clocks on the card: done 17:41 (and 55 s) against 17:30 is 11 minutes", () => {
    expect(lateMinutes({ breachAt: at("17:41:55"), deadlineMs: at("17:30:00"), hoursLeft: 1, lateHours: 11.92 / 60 })).toBe(11);
  });
  it("past the deadline there is no such pair: the time still needed", () => {
    expect(lateMinutes({ breachAt: at("17:41:55"), deadlineMs: at("17:30:00"), hoursLeft: -1, lateHours: 0.5 })).toBe(30);
  });
});

describe("evidenceRows", () => {
  it("lists the numbers behind the sentence, with units", () => {
    setLocale("vi");
    expect(rows(base)).toEqual({ backlog: "2.000 hoá đơn", arrivals: "120 /giờ", throughput: "1.800 /giờ", sla: "17:30", eta: "17:41", late: "11 phút", extra: "2 nhân viên số", asof: clockText(base.evidence.deadlineMs - base.evidence.hoursLeft * 3_600_000) });
  });

  it("never clearing reads 'Không kịp'; the approval bottleneck shows no worker count; a donor is listed", () => {
    setLocale("vi");
    const r = rows({ ...base, evidence: { ...base.evidence, clearHours: null, breachAt: null, lateHours: null, approvalBottleneck: true, donor: { groupId: "it_ops", workers: 3 } } });
    expect(r.eta).toBe("Không kịp");
    expect(r.late).toBeUndefined();
    expect(r.extra).toBeUndefined();
    expect(r.donor).toBe("Vận hành CNTT (3 nhân viên số rảnh)");
  });

  it("only the donor row, a value in words, takes the full width of the card; the numbers share it in two", () => {
    const all = evidenceRows({ ...base, evidence: { ...base.evidence, donor: { groupId: "it_ops", workers: 3 } } });
    expect(all.filter((r) => r.wide).map((r) => r.id)).toEqual(["donor"]);
  });
});
