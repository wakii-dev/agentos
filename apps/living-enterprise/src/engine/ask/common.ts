/** Helpers every answerer shares: names in words, the work an item is, and the "Nguồn" line. Pure. */
import type { AskTarget, DepartmentId, WorkItem, Worker } from "@/domain/types";
import type { Message } from "@/i18n";
import type { AskContext } from "./types";
import { fill } from "./format";
import { ASK } from "./messages";

/** A Live worker whose org unit maps to none of our departments (null) is said to be so, never guessed (R-28). */
export const deptName = (id: DepartmentId | null, ctx: AskContext): Message =>
  id === null ? ASK.deptUnknown : ctx.departments.find((d) => d.id === id)?.name ?? { vi: id, en: id };

/** A digital worker's name (the same in both languages); a Demo approver by role only. */
export function personName(id: string | undefined, roster: readonly Worker[], ctx: AskContext): Message {
  const w = id ? roster.find((x) => x.id === id) : undefined;
  if (w) return { vi: w.name, en: w.name };
  const h = id ? ctx.humans.find((x) => x.id === id) : undefined;
  return h ? h.role : ASK.unknownWorker;
}

/** What an item is, in words: the mission step's name, else its department's work, else "a run". */
export function workOf(it: WorkItem, ctx: AskContext): Message {
  const m = ctx.mission;
  if (m && it.id.startsWith(`${m.id}:`)) {
    const step = m.steps.find((s) => `${m.id}:${s.id}` === it.id);
    if (step) return { vi: `“${step.name.vi}”`, en: `“${step.name.en}”` };
  }
  return it.groupId ? fill(ASK.workOfDept, { dept: deptName(it.groupId, ctx) }) : ASK.workRun;
}

/** Where the camera goes for an item: its first worker, else its department, else the whole office. */
export function targetOfItem(it: WorkItem, roster: readonly Worker[]): AskTarget {
  const w = it.workerIds.find((id) => roster.some((r) => r.id === id));
  if (w) return { kind: "worker", id: w };
  return it.groupId ? { kind: "department", id: it.groupId } : { kind: "overview" };
}

/** Sources joined with " · ". */
export function sources(...parts: Message[]): Message {
  return { vi: parts.map((p) => p.vi).join(" · "), en: parts.map((p) => p.en).join(" · ") };
}

/** Work that is the department's own (background work never answers a question about work, waits or money). */
export const isWork = (it: WorkItem): boolean => !it.ambient;

export const OVERVIEW: AskTarget = { kind: "overview" };
