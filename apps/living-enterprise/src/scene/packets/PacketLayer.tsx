/**
 * Work packets as light (Stage 6B round 2): each handoff between digital colleagues is a small glowing
 * point with a short fading trail, in the processing LED's blue (work on its way; never the sender's kind: the kind is
 * told by the badge and the shoulder icon, owner design sheet 2026-11-08), travelling the aisles (and the lift shaft
 * between floors) from the sender's monitor to the receiver's, where it ends in a soft flash. What is
 * handed over is said by the sender's bubble (packets/speech.ts, through the name-tag layer), so the
 * floor carries no cards or badges. Reads `snapshot.links` inside useFrame through packets/timeline.ts,
 * never subscribing to the per-tick array. Every dot is drawn by its own floor's instanced mesh
 * (packetSlots.ts): at most one draw call per floor in full view, none for the others (floor
 * integrity: a shell or hidden floor shows no light, a dot between floors belongs to the storey it is
 * in). `lite` (low quality / degraded tier) shortens the trails and draws fewer ambient packets.
 * A mission packet's head is never smaller on the screen than MIN_HEAD_PX, its trail scaled with it (final-fix review:
 * the work passing between two colleagues was a 24 px dot, too small to notice from a two-shot); ambient traffic keeps
 * its world size, so the background stays quiet.
 */
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { floorOf, FLOORS } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { LED_STATE_HEX } from "@/ui/labels";
import { currentFloorView } from "../building/floorView";
import { cameraPixel } from "../figureShaderLed";
import { findPerson, isHuman } from "../people";
import { sceneDebug } from "../sceneDebug";
import { packetDebug } from "./debug";
import { packetDots, type DotKind } from "./glow";
import { addDot, beginFrame, createPacketLights, disposePacketLights, endFrame } from "./packetSlots";
import { routeStats } from "./route";
import { blankPhase, packetPhase, packetsOf, travellingPacket } from "./timeline";
import { packetShownAt, routeOf } from "./where";

/** The head's hot core leans to white; the trail keeps the packet's colour. */
const CORE_WHITE = 0.35;
const FLASH_WHITE = 0.25;

const PACKET = new THREE.Color(LED_STATE_HEX.WORKING.hex);
const WHITE = new THREE.Color("#ffffff");
const TINT: Record<DotKind, THREE.Color> = { head: PACKET.clone().lerp(WHITE, CORE_WHITE), tail: PACKET.clone(), flash: PACKET.clone().lerp(WHITE, FLASH_WHITE) };
/** A mission head's glow is at least this many screen (CSS) px across, whatever the distance. */
export const MIN_HEAD_PX = 46;

const _at = new THREE.Vector3();

export function PacketLayer({ lite }: { lite: boolean }) {
  const lights = useMemo(() => createPacketLights(), []);
  useEffect(() => () => disposePacketLights(lights), [lights]);
  const scratch = useMemo(() => ({ phase: blankPhase() }), []);

  useFrame(({ camera, size: stage, viewport }) => {
    const s = useStore.getState();
    const px = cameraPixel(camera, stage.height * viewport.dpr);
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
      let head = false;
      // The head comes first (glow.packetDots): its growth to MIN_HEAD_PX is the trail's too.
      let grow = 1;
      packetDots(route, phase, { ambient: p.ambient, lite, reducedMotion: s.reducedMotion }, (x, y, z, size, gain, kind) => {
        // Only over a floor drawn in full, on that floor's mesh: never on a shell floor or a hidden one.
        if (!packetShownAt(view, y, z)) return;
        if (kind === "head" && !p.ambient && size > 0) {
          const mppCss = (px.pxPerDepth * camera.position.distanceTo(_at.set(x, y, z)) + px.pxFlat) * viewport.dpr;
          grow = Math.max(1, (MIN_HEAD_PX * mppCss) / size);
        }
        addDot(lights, floorOf(y), x, y, z, kind === "flash" ? size : size * grow, TINT[kind], gain, camera.quaternion);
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
