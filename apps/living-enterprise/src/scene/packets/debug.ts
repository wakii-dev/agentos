/**
 * DEV-only view of the work packets for the browser lane (e2e/scene.spec.ts), hung on the scene's
 * existing debug window as `window.__le_scene.packets`. Written by the packet layer each frame.
 */
import { sceneDebug, type SceneDebug } from "../sceneDebug";

export interface PacketDebug {
  /** Packets drawn this frame, mission + ambient. */
  count: number;
  mission: number;
  ambient: number;
  /** World position of each drawn packet card, in draw order. */
  positions: [number, number, number][];
  /** Keys (`from>to#stepId`) of the drawn packets, same order. */
  keys: string[];
  /** The route the camera rides with (plan view), and that packet's key and position along it (0..1). */
  route: [number, number][] | null;
  routeKey: string | null;
  head: number | null;
  /** Routes planned ahead in idle time, and routes that had to be planned inside a frame (should stay 0). */
  routesWarmed: number;
  routesInFrame: number;
}

export const packetDebug: PacketDebug = { count: 0, mission: 0, ambient: 0, positions: [], keys: [], route: null, routeKey: null, head: null, routesWarmed: 0, routesInFrame: 0 };

export type SceneDebugWithPackets = SceneDebug & { packets: PacketDebug };

if (import.meta.env.DEV) (sceneDebug as SceneDebugWithPackets).packets = packetDebug;

/** Reset the counts when the packet layer is switched off. */
export function clearPacketDebug(): void {
  sceneDebug.streams = 0;
  sceneDebug.streamHead = null;
  packetDebug.count = 0; packetDebug.mission = 0; packetDebug.ambient = 0;
  packetDebug.positions.length = 0; packetDebug.keys.length = 0;
  packetDebug.route = null; packetDebug.routeKey = null; packetDebug.head = null;
}
