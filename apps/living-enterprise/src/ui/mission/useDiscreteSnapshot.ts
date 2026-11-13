/**
 * The snapshot for components that only need discrete data (steps, tokens, status). The store
 * replaces `snapshot` on every clock tick, so subscribing to it re-renders at 60 Hz; these two
 * subscriptions fire only when an event is crossed or the mission changes.
 */
import type { MissionSnapshot } from "@/domain/types";
import { useStore } from "@/engine/store";

export function useDiscreteSnapshot(): MissionSnapshot {
  useStore((s) => s.snapshot.eventIndex);
  useStore((s) => s.snapshot.missionId);
  return useStore.getState().snapshot;
}
