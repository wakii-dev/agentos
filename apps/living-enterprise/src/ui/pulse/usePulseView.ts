/**
 * What the heartbeat HUD shows: the company's pulse, or the pulse of the group under the pointer (spec R-23).
 * Demo's group is a pod (the person hovered or selected, or their team's lead); Live has no people, so its group is a
 * department (the one in focus, or the hovered worker's). Read twice a second from engine/pulse.ts `pulseNow`, the
 * same frame the scene lights the pods with.
 */
import { useEffect, useState } from "react";
import type { Pulse, PulseFrame } from "@/engine/pulse";
import { pulseNow } from "@/engine/pulse";
import { useStore, type AppState } from "@/engine/store";
import { t, type Message } from "@/i18n";
import { PULSE } from "./messages";

const EVERY_MS = 500;

export interface PulseView { pulse: Pulse; scope: string; scopeId: string }

/** The group id the pointer is on, if the frame has a pulse for it. Pure. */
export function groupOf(s: Pick<AppState, "mode" | "workers" | "humans" | "hoveredWorkerId" | "selectedWorkerId" | "focusedDepartment">, frame: Pick<PulseFrame, "groups">): string | null {
  const id = s.hoveredWorkerId ?? s.selectedWorkerId;
  const worker = id ? s.workers.find((w) => w.id === id) : undefined;
  const human = id ? s.humans.find((h) => h.id === id) : undefined;
  const candidates = s.mode === "live"
    ? [worker?.department, s.focusedDepartment ?? undefined]
    : [human?.id, worker?.supervisorId];
  return candidates.find((c): c is string => !!c && c in frame.groups) ?? null;
}

/** The words for a group: "Đội <chức danh>" in Demo, "Khối <tên>" in Live, "Cả công ty" for none. */
export function scopeText(s: Pick<AppState, "mode" | "humans" | "departments">, groupId: string | null): string {
  if (groupId === null) return t(PULSE.company);
  if (s.mode === "live") {
    const name: Message | undefined = s.departments.find((d) => d.id === groupId)?.name;
    return name ? t(PULSE.department, { name: t(name) }) : t(PULSE.company);
  }
  const role = s.humans.find((h) => h.id === groupId)?.role;
  return role ? t(PULSE.team, { name: t(role) }) : t(PULSE.company);
}

export function usePulseView(): PulseView {
  const [frame, setFrame] = useState<PulseFrame>(() => pulseNow(useStore.getState(), Date.now()));
  useEffect(() => {
    const read = () => setFrame(pulseNow(useStore.getState(), Date.now()));
    read();
    const id = window.setInterval(read, EVERY_MS);
    return () => window.clearInterval(id);
  }, []);
  // The pointer's group changes with the store, between two reads.
  const groupId = useStore((s) => groupOf(s, frame));
  const mode = useStore((s) => s.mode);
  const humans = useStore((s) => s.humans);
  const departments = useStore((s) => s.departments);
  const pulse = (groupId !== null ? frame.groups[groupId] : undefined) ?? frame.company;
  return { pulse, scope: scopeText({ mode, humans, departments }, groupId), scopeId: groupId ?? "company" };
}
