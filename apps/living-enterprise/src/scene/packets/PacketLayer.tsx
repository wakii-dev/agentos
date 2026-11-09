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
 * A mission packet is a page (review, intro 04: a pale ball that could be taken for a lens flare): a sheet in front of a
 * soft halo, trailing the status colour. The page is never shorter on the screen than MIN_PAGE_PX and its halo never narrower
 * than MIN_HEAD_PX, the trail scaled with them, so it reads as a document from any shot; ambient traffic keeps its world
 * size and stays light, so the background stays quiet. The page sits under the bloom threshold and moves steadily; the docking light
 * too, and it is drawn over the monitor (packetSlots DOT_UNCUT), so no edge of the desk or the screen cuts it.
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
import { liveAnchor } from "../liveAnchor";
import { headHidden } from "../sightline";
import { packetDebug } from "./debug";
import { HEAD_M, PAGE_M, packetDots, TAIL_GAIN, type DotKind } from "./glow";
import { addDot, beginFrame, createPacketLights, disposePacketLights, DOT_GLOW, DOT_PAGE, DOT_SOFT, DOT_UNCUT, endFrame, PAGE_CELL } from "./packetSlots";
import { packetPoint, routeStats } from "./route";
import { blankPhase, packetPhase, packetsOf, travellingPacket } from "./timeline";
import { packetShownAt, routeOf } from "./where";

/** The head's hot core leans to white; the trail keeps the packet's colour. */
const CORE_WHITE = 0.35;
const FLASH_WHITE = 0.25;

const PACKET = new THREE.Color(LED_STATE_HEX.WORKING.hex);
const WHITE = new THREE.Color("#ffffff");
const TINT: Record<DotKind, THREE.Color> = { head: PACKET.clone().lerp(WHITE, CORE_WHITE), tail: PACKET.clone(), flash: PACKET.clone().lerp(WHITE, FLASH_WHITE), page: WHITE };
/** A mission head's halo is at least this many screen (CSS) px across, whatever the distance. */
export const MIN_HEAD_PX = 92;
/** A mission page is at least this many screen (CSS) px tall, whatever the distance. */
export const MIN_PAGE_PX = 50;
/** The trail's on-screen length follows the halo at this share: about four page heights behind it, not a beam across the frame. */
const TRAIL_STRETCH = 0.55;
/** The docking light seen from behind the receiver's monitor: only what spills round it. */
const FLASH_BEHIND = 0.35;
/** From this far along its route the head's halo is at the desk: nothing there may cut it (monitors, a head). */
const UNCUT_FROM_U = 0.92;

const _at = new THREE.Vector3();
const _h = { x: 0, y: 0, z: 0 };

export function PacketLayer({ lite }: { lite: boolean }) {
  const lights = useMemo(() => createPacketLights(LED_STATE_HEX.WORKING.hex), []);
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
      // Metres per screen px where the packet is: how much a mission packet grows to stay readable. Ambient keeps its world size.
      let grow = 1;
      let pageGrow = 1;
      if (!p.ambient && phase.shown) {
        packetPoint(route, phase.u, phase.lift, phase.dock, _h);
        const mppCss = (px.pxPerDepth * camera.position.distanceTo(_at.set(_h.x, _h.y, _h.z)) + px.pxFlat) * viewport.dpr;
        grow = Math.max(1, (MIN_HEAD_PX * mppCss) / HEAD_M);
        pageGrow = Math.max(1, (MIN_PAGE_PX * mppCss) / (PAGE_M * PAGE_CELL));
      }
      // The docking light is drawn over the monitor, so a wall or a column in front of the receiver hides it by a test, not by depth.
      const to = !p.ambient && (phase.flash > 0 || phase.u > UNCUT_FROM_U) ? findPerson(s, p.link.to) : undefined;
      const seen = !!to && !headHidden(camera.position.toArray(), liveAnchor(s, to).head);
      const facing = to && (to.workstation.position[0] - route.to[0]) * (camera.position.x - route.to[0]) + (to.workstation.position[2] - route.to[2]) * (camera.position.z - route.to[2]) > 0;
      packetDots(route, phase, { ambient: p.ambient, lite, reducedMotion: s.reducedMotion, stretch: Math.max(1, grow * TRAIL_STRETCH) }, (x, y, z, size, gain, kind) => {
        // Only over a floor drawn in full, on that floor's mesh: never on a shell floor or a hidden one.
        if (!packetShownAt(view, y, z)) return;
        const floor = floorOf(y);
        if (kind === "page") addDot(lights, floor, x, y, z, size * pageGrow, TINT.page, gain, camera.quaternion, DOT_PAGE, gain);
        else if (kind === "tail" && !p.ambient) addDot(lights, floor, x, y, z, size * grow, TINT.tail, TAIL_GAIN, camera.quaternion, DOT_SOFT, Math.min(1, gain));
        else if (kind === "flash") { if (seen) addDot(lights, floor, x, y, z, size, TINT.flash, facing ? gain : gain * FLASH_BEHIND, camera.quaternion, DOT_UNCUT); }
        else addDot(lights, floor, x, y, z, size * grow, TINT[kind], gain, camera.quaternion, seen ? DOT_UNCUT : DOT_GLOW);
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
