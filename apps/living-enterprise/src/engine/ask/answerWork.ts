/**
 * Answers about the work itself (R-19 catalogue): what is slow, who waits longest for approval, which team is
 * busiest, what failed, and what one digital worker is doing. Every number is read from the feed through the
 * one signal layer (engine/signals.ts); a source the platform did not return is N/A. Pure.
 *
 *   slow              ratio = (now − startedAt) / median(finishedAt − startedAt of done items, same workflow)
 *   longest-approval  waitsOf(feed, now), kind approval, the earliest `since`
 *   busiest           the department with the largest wip + queue (ties: department order), with its overload
 *   failures          failed items, latest first; Demo reason from the mission script (findFailure)
 *   worker-status     the worker's state and its items
 */
import { DEPARTMENT_IDS, type WorkItem } from "@/domain/types";
import { signalsOf, waitsOf } from "@/engine/signals";
import { findFailure } from "@/ui/collab/insights";
import type { Message } from "@/i18n";
import type { AnswerBody, AskInput } from "./types";
import { deptName, isWork, OVERVIEW, personName, targetOfItem, workOf } from "./common";
import { clockVn, duration, fill, NA, num, pct } from "./format";
import { ASK, STATE_WORDS } from "./messages";

const byId = (a: { id: string }, b: { id: string }) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

export function median(xs: readonly number[]): number | null {
  if (xs.length === 0) return null;
  const s = [...xs].sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

/** N/A with its reason: the camera still goes to the whole office, the card says why. */
export const naBody = (text: Message, source: Message | null): AnswerBody => ({ text, figure: NA, figureLabel: null, target: OVERVIEW, source, numbers: {} });

const srcNow = (i: AskInput) => (i.feed.mode === "demo" ? ASK.srcDemoNow : ASK.srcLiveRuns);
const runsMissing = (i: AskInput) => i.feed.mode === "live" && i.feed.missing.has("runs");

export function answerSlow(i: AskInput): AnswerBody {
  if (runsMissing(i)) return naBody(ASK.naRuns, ASK.srcLiveRuns);
  const work = i.feed.items.filter(isWork);
  const done = new Map<string, number[]>();
  for (const it of work) {
    if (it.status !== "done" || it.startedAt === null || it.finishedAt === null || !it.workflowId) continue;
    const list = done.get(it.workflowId) ?? [];
    list.push(it.finishedAt - it.startedAt);
    done.set(it.workflowId, list);
  }
  let best: { it: WorkItem; ratio: number; elapsedMs: number; medianMs: number } | null = null;
  for (const it of work) {
    if (it.status !== "running" || it.startedAt === null || !it.workflowId) continue;
    const med = median(done.get(it.workflowId) ?? []);
    if (med === null || med <= 0) continue;
    const elapsedMs = Math.max(0, i.now - it.startedAt);
    const ratio = elapsedMs / med;
    if (!best || ratio > best.ratio || (ratio === best.ratio && byId(it, best.it) < 0)) best = { it, ratio, elapsedMs, medianMs: med };
  }
  if (!best) return { text: ASK.slowNone, figure: NA, figureLabel: null, target: OVERVIEW, source: srcNow(i), numbers: { ratio: null } };
  const values = {
    worker: personName(best.it.workerIds[0], i.roster, i.ctx), work: workOf(best.it, i.ctx),
    elapsed: duration(best.elapsedMs), median: duration(best.medianMs), ratio: num(best.ratio, 1),
  };
  const ratioText = num(best.ratio, 1);
  return {
    text: fill(best.ratio > 1 ? ASK.slow : ASK.notSlow, values),
    figure: { vi: `${ratioText.vi}×`, en: `${ratioText.en}×` }, figureLabel: ASK.slowLabel,
    target: targetOfItem(best.it, i.roster), source: srcNow(i),
    numbers: { ratio: best.ratio, elapsedMs: best.elapsedMs, medianMs: best.medianMs },
  };
}

export function answerLongestApproval(i: AskInput): AnswerBody {
  const live = i.feed.mode === "live";
  if (live && i.feed.missing.has("approvals")) return naBody(ASK.naApprovals, ASK.srcLiveApprovals);
  const source = live ? ASK.srcLiveApprovals : ASK.srcDemoNow;
  const waits = waitsOf(i.feed, i.now).filter((w) => w.kind === "approval");
  const unknownSince = i.feed.items.filter((it) => isWork(it) && it.status === "waiting_approval" && it.waitingSince === null).length;
  const note = unknownSince > 0 ? fill(ASK.approvalUnknownSince, { n: num(unknownSince) }) : null;
  const first = waits[0];
  const it = first ? i.feed.items.find((x) => x.id === first.itemId) : undefined;
  if (!first || !it) {
    const text = note ? { vi: `${ASK.approvalNone.vi} ${note.vi}`, en: `${ASK.approvalNone.en} ${note.en}` } : ASK.approvalNone;
    return { text, figure: note ? NA : num(0), figureLabel: ASK.approvalLabel, target: OVERVIEW, source, numbers: { waitMs: null, count: waits.length, unknownSince } };
  }
  const text = fill(ASK.approval, {
    worker: personName(it.workerIds[0], i.roster, i.ctx), role: it.approverRole ?? ASK.approver, work: workOf(it, i.ctx),
    since: clockVn(first.since), n: num(waits.length + unknownSince),
  });
  // Demo: the camera goes to the person who decides; Live has no people, so to the work that waits.
  const approver = !live && it.approverId && i.ctx.humans.some((h) => h.id === it.approverId) ? it.approverId : null;
  return {
    text: note ? { vi: `${text.vi} ${note.vi}`, en: `${text.en} ${note.en}` } : text,
    figure: duration(first.waitMs), figureLabel: ASK.approvalLabel,
    target: approver ? { kind: "worker", id: approver } : targetOfItem(it, i.roster), source,
    numbers: { waitMs: first.waitMs, count: waits.length + unknownSince, unknownSince },
  };
}

export function answerBusiest(i: AskInput): AnswerBody {
  if (runsMissing(i)) return naBody(ASK.naRuns, ASK.srcLiveRuns);
  const sig = signalsOf(i.feed, i.roster, i.now);
  let best: (typeof sig)[string] | null = null;
  for (const id of DEPARTMENT_IDS) {
    const s = sig[id];
    if (s && (!best || s.wip + s.queue > best.wip + best.queue)) best = s;
  }
  if (!best || best.wip + best.queue === 0 || best.groupId === "company") {
    return { text: ASK.busiestNone, figure: num(0), figureLabel: ASK.busiestLabel, target: OVERVIEW, source: srcNow(i), numbers: { total: 0 } };
  }
  const total = best.wip + best.queue;
  return {
    text: fill(ASK.busiest, {
      dept: deptName(best.groupId, i.ctx), wip: num(best.wip), queue: num(best.queue), capacity: num(best.capacity),
      overload: best.overload === null ? NA : best.overload < 2 ? pct(best.overload) : fill(ASK.overloadTimes, { x: num(best.overload, 1) }),
    }),
    figure: num(total), figureLabel: ASK.busiestLabel, target: { kind: "department", id: best.groupId }, source: srcNow(i),
    numbers: { total, wip: best.wip, queue: best.queue, capacity: best.capacity, overload: best.overload },
  };
}

export function answerFailures(i: AskInput): AnswerBody {
  if (runsMissing(i)) return naBody(ASK.naRuns, ASK.srcLiveRuns);
  const failed = i.feed.items.filter((it) => isWork(it) && it.status === "failed")
    .sort((a, b) => (b.finishedAt ?? -Infinity) - (a.finishedAt ?? -Infinity) || byId(a, b));
  const it = failed[0];
  if (!it) return { text: ASK.failNone, figure: num(0), figureLabel: ASK.failLabel, target: OVERVIEW, source: srcNow(i), numbers: { count: 0 } };
  const m = i.ctx.mission;
  const cause = i.feed.mode === "demo" && m ? findFailure(m) : null;
  const reason = cause && `${m?.id}:${cause.stepId}` === it.id ? cause.error : ASK.failReasonNa;
  const text = fill(ASK.fail, { worker: personName(it.workerIds[0], i.roster, i.ctx), work: workOf(it, i.ctx), at: it.finishedAt === null ? NA : clockVn(it.finishedAt), reason });
  const more = failed.length > 1 ? fill(ASK.failMore, { n: num(failed.length) }) : null;
  return {
    text: more ? { vi: `${text.vi} ${more.vi}`, en: `${text.en} ${more.en}` } : text,
    figure: num(failed.length), figureLabel: ASK.failLabel, target: targetOfItem(it, i.roster), source: srcNow(i),
    numbers: { count: failed.length, at: it.finishedAt },
  };
}

const capital = (m: Message): Message => ({ vi: m.vi.charAt(0).toUpperCase() + m.vi.slice(1), en: m.en.charAt(0).toUpperCase() + m.en.slice(1) });

export function answerWorkerStatus(i: AskInput): AnswerBody {
  const w = i.roster.find((x) => x.id === i.workerId);
  if (!w) return { text: ASK.unknown, figure: null, figureLabel: null, target: null, source: null, numbers: {} };
  const state = i.ctx.states[w.id] ?? w.baseState;
  const line = fill(ASK.workerLine, { name: w.name, dept: deptName(w.department, i.ctx), state: STATE_WORDS[state] });
  const live = i.feed.mode === "live";
  const source = live ? ASK.srcLiveStates : ASK.srcDemoNow;
  const target = { kind: "worker" as const, id: w.id };
  if (runsMissing(i)) {
    return { text: { vi: `${line.vi} ${ASK.naRuns.vi}`, en: `${line.en} ${ASK.naRuns.en}` }, figure: capital(STATE_WORDS[state]), figureLabel: null, target, source, numbers: { wip: null, queue: null, waiting: null } };
  }
  const mine = i.feed.items.filter((it) => it.workerIds.includes(w.id));
  const wip = mine.filter((it) => it.status === "running").length;
  const queue = mine.filter((it) => it.status === "queued").length;
  const waiting = mine.filter((it) => it.status.startsWith("waiting_")).length;
  const now = mine.find((it) => it.status === "running" && isWork(it)) ?? mine.find((it) => it.status === "running");
  const parts = [line];
  if (wip + queue + waiting > 0) parts.push(fill(ASK.workerCounts, { wip: num(wip), queue: num(queue), waiting: num(waiting) }));
  if (now) parts.push(fill(ASK.workerNow, { work: workOf(now, i.ctx) }));
  return {
    text: { vi: parts.map((p) => p.vi).join(" "), en: parts.map((p) => p.en).join(" ") },
    figure: capital(STATE_WORDS[state]), figureLabel: null, target, source, numbers: { wip, queue, waiting },
  };
}
