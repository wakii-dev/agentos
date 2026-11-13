/**
 * Scripted DEMO missions (the hero, then A/B/C/D): deterministic timelines the engine projects onto any `t`, on the
 * real workers and workflows of `platformSnapshot.ts` with synthetic data.
 * Every mission is validated once at store load (`validateMission`, src/engine/store.ts).
 */
import type { Mission } from "@/domain/types";
import type { Message } from "@/i18n";
import { missionA } from "./missionA";
import { missionB } from "./missionB";
import { missionC } from "./missionC";
import { missionD } from "./missionD";
import { missionToday } from "./missionToday";

export const DEMO_MISSIONS: Mission[] = [missionToday, missionA, missionB, missionC, missionD];

export interface MissionTemplate {
  id: string;
  title: Message;
  prompt: Message;
}

/** Prefilled instructions offered by Mission Control (one per scripted mission). */
export const MISSION_TEMPLATES: MissionTemplate[] = DEMO_MISSIONS.map((m) => ({
  id: m.id, title: m.title, prompt: m.prompt,
}));

export const DEMO_MISSION_BY_ID: Record<string, Mission> = Object.fromEntries(
  DEMO_MISSIONS.map((m) => [m.id, m]),
);
