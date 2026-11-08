/**
 * Work packets as light (Stage 6B round 2): each handoff between digital colleagues is a small glowing
 * point in the sender's colour with a short fading trail, travelling the aisles (and the lift shaft
 * between floors) from the sender's monitor to the receiver's, where it ends in a soft flash. What is
 * handed over is said by the sender's bubble (packets/speech.ts, through the name-tag layer), so the
 * floor carries no cards or badges. Reads `snapshot.links` inside useFrame through packets/timeline.ts,
 * never subscribing to the per-tick array. Every dot is drawn by its own floor's instanced mesh
 * (packetSlots.ts): at most one draw call per floor in full view, none for the others (floor
 * integrity: a shell or hidden floor shows no light, a dot between floors belongs to the storey it is
 * in). `lite` (low quality / degraded tier) shortens the trails and draws fewer ambient packets.
 */
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { floorOf, FLOORS } from "@/engine/levels";
import { useStore } from "@/engine/store";
import type { WorkerKind } from "@/domain/types";
import { KIND_HEX } from "@/ui/labels";
import { currentFloorView } from "../building/floorView";
import { findPerson, isHuman } from "../people";
import { sceneDebug } from "../sceneDebug";
import { packetDebug } from "./debug";
import { packetDots, type DotKind } from "./glow";
import { addDot, beginFrame, createPacketLights, disposePacketLights, endFrame } from "./packetSlots";
import { routeStats } from "./route";
import { blankPhase, packetPhase, packetsOf, travellingPacket } from "./timeline";
import { packetShownAt, routeOf } from "./where";

/** The head's hot core leans to white; the trail keeps the sender's colour. */
const CORE_WHITE = 0.35;
const FLASH_WHITE = 0.25;

type Tint = Record<DotKind, THREE.Color>;
const TINT: Record<WorkerKind, Tint> = Object.fromEntries(
  (Object.keys(KIND_HEX) as WorkerKind[]).map((k) => {
    const c = new THREE.Color(KIND_HEX[k]);
    const white = new THREE.Color("#ffffff");
    return [k, { head: c.clone().lerp(white, CORE_WHITE), tail: c.clone(), flash: c.clone().lerp(white, FLASH_WHITE) }];
  }),
) as Record<WorkerKind, Tint>;

export function PacketLayer({ lite }: { lite: boolean }) {
  const lights = useMemo(() => createPacketLights(), []);
  useEffect(() => () => disposePacketLights(lights), [lights]);
  const scratch = useMemo(() => ({ phase: blankPhase() }), []);

  useFrame(({ camera }) => {
    const s = useStore.getState();
    const view = currentFloorView();
    const packets = packetsOf(s, lite);
    const { phase } = scratch;
    const dev = import.meta.env.DEV;
    if (dev) { packetDebug.positions.length = 0; packetDebug.keys.length = 0; }
    beginFrame(lights);
    let mission = 0;
    let ambient = 0;
    for (const p of packets) {
      const route = routeOf(s, p);
      const sender = findPerson(s, p.link.from);
      if (!route || !sender || isHuman(sender)) continue;
      packetPhase(p.local, s.reducedMotion, phase);
      const tint = TINT[sender.kind];
      let head = false;
      packetDots(route, phase, { ambient: p.ambient, lite, reducedMotion: s.reducedMotion }, (x, y, z, size, gain, kind) => {
        // Only over a floor drawn in full, on that floor's mesh: never on a shell floor or a hidden one.
        if (!packetShownAt(view, y, z)) return;
        addDot(lights, floorOf(y), x, y, z, size, tint[kind], gain, camera.quaternion);
        if (kind === "head") {
          head = true;
          if (dev) { packetDebug.positions.push([x, y, z]); packetDebug.keys.push(p.key); }
        }
      });
      // A mission handoff counts while it travels and through its landing moment at the receiver (the
      // name tag's pulse, up to timeline.ts BADGE_END), on a floor in view.
      const landing = (phase.flash > 0 || phase.badge > 0) && packetShownAt(view, route.to[1], route.to[2]);
      if (p.ambient) { if (head) ambient++; } else if (head || landing) mission++;
    }
    endFrame(lights);
    sceneDebug.streams = mission;
    sceneDebug.activeLinks = s.snapshot.links.length;
    const flying = travellingPacket(s);
    const flyingRoute = flying ? routeOf(s, flying) : null;
    sceneDebug.streamHead = flying && flyingRoute ? packetPhase(flying.local, s.reducedMotion, phase).u : null;
    if (dev) {
      packetDebug.count = mission + ambient;
      packetDebug.mission = mission;
      packetDebug.ambient = ambient;
      packetDebug.route = flyingRoute ? flyingRoute.plan : null;
      packetDebug.routeKey = flying?.key ?? null;
      packetDebug.head = sceneDebug.streamHead;
      packetDebug.routesWarmed = routeStats.warmed;
      packetDebug.routesInFrame = routeStats.inFrame;
    }
  });
  return <>{FLOORS.map((f) => <primitive key={f} object={lights.floors[f].mesh} />)}</>;
}
