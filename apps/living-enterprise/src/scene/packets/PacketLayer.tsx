/**
 * Work packets on the floor (owner, 2026-11-07: work that visibly moves between colleagues and says
 * what it is, instead of light beams). Reads `snapshot.links` inside useFrame through
 * packets/timeline.ts, never subscribing to the per-tick array. Mission handoffs get the full
 * treatment (titled card, glow, floor trace, monitor glow and "+1" on docking); ambient traffic a
 * small untitled card only. `lite` (low quality / degraded tier) drops the glow and the trace and
 * draws fewer ambient packets. Bubbles are not drawn here: they go through the name-tag layer
 * (packets/speech.ts).
 */
import { useEffect, useMemo } from "react";
import { useFrame } from "@react-three/fiber";
import { getLocale, type Locale } from "@/i18n";
import { floorOf } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { useWalk } from "@/engine/walkStore";
import { KIND_HEX } from "@/ui/labels";
import { findPerson, isHuman } from "../people";
import { sceneDebug } from "../sceneDebug";
import { packetDebug } from "./debug";
import { BADGE_GEO, CARD_GEO, GLOW_GEO, assignPacket, createPacketSlot, disposePacketSlot, type PacketSlot } from "./packetSlots";
import { packetPoint, routeStats } from "./route";
import { blankPhase, DOCK_AT, MAX_PACKETS, packetPhase, packetsOf, travellingPacket, type Packet } from "./timeline";
import { packetTitle } from "./title";
import { routeOf } from "./where";

const AMBIENT_SCALE = 0.55;
const AMBIENT_OPACITY = 0.55;
const BADGE_LIFT = 0.5;
const FLASH_LIFT = 0.12;

function PacketSlotView({ slot }: { slot: PacketSlot }) {
  const o = slot.objects;
  return (
    <group ref={(g) => { o.group = g; }} visible={false}>
      <mesh ref={(m) => { o.trace = m; }} geometry={slot.traceGeo} material={slot.traceMat} frustumCulled={false} renderOrder={2} />
      <mesh ref={(m) => { o.glow = m; }} geometry={GLOW_GEO} material={slot.glowMat} frustumCulled={false} renderOrder={4} />
      <mesh ref={(m) => { o.card = m; }} geometry={CARD_GEO} material={slot.cardMat} frustumCulled={false} renderOrder={5} />
      <mesh ref={(m) => { o.flash = m; }} geometry={GLOW_GEO} material={slot.flashMat} frustumCulled={false} renderOrder={4} />
      <mesh ref={(m) => { o.badge = m; }} geometry={BADGE_GEO} material={slot.badgeMat} frustumCulled={false} renderOrder={6} />
    </group>
  );
}

export function PacketLayer({ lite }: { lite: boolean }) {
  const slots = useMemo<PacketSlot[]>(() => Array.from({ length: MAX_PACKETS }, createPacketSlot), []);
  useEffect(() => () => { for (const s of slots) disposePacketSlot(s); }, [slots]);
  // Per-frame scratch, allocated once.
  const scratch = useMemo(() => ({ owner: new Array<Packet | null>(MAX_PACKETS).fill(null), locale: new Array<Locale | "">(MAX_PACKETS).fill(""), phase: blankPhase(), pt: { x: 0, y: 0, z: 0 } }), []);

  useFrame(({ camera, clock }) => {
    const s = useStore.getState();
    const view = useWalk.getState();
    const packets = packetsOf(s, lite);
    const { owner, locale, phase, pt } = scratch;
    const loc = getLocale();
    // Keep each packet in the slot it already has; free the slots whose packet is gone.
    for (let i = 0; i < MAX_PACKETS; i++) {
      owner[i] = null;
      if (!slots[i].key) continue;
      for (const p of packets) if (p.key === slots[i].key) { owner[i] = p; break; }
      if (!owner[i]) slots[i].key = "";
    }
    for (const p of packets) {
      if (owner.includes(p)) continue;
      let free = -1;
      for (let i = 0; i < MAX_PACKETS && free < 0; i++) if (!slots[i].key && !owner[i]) free = i;
      if (free < 0) break;
      owner[free] = p;
    }
    let mission = 0;
    let ambient = 0;
    const dev = import.meta.env.DEV;
    if (dev) { packetDebug.positions.length = 0; packetDebug.keys.length = 0; }
    for (let i = 0; i < MAX_PACKETS; i++) {
      const slot = slots[i];
      const o = slot.objects;
      const p = owner[i];
      if (!o.group) continue;
      if (!p) { o.group.visible = false; continue; }
      if (slot.key !== p.key || locale[i] !== loc) {
        const route = routeOf(s, p);
        const sender = findPerson(s, p.link.from);
        if (!route || !sender || isHuman(sender)) { o.group.visible = false; slot.key = ""; continue; }
        assignPacket(slot, p.key, route, KIND_HEX[sender.kind], p.ambient ? null : packetTitle(p.link.label, loc), p.ambient);
        locale[i] = loc;
      }
      const route = slot.route!;
      packetPhase(p.local, s.reducedMotion, phase);
      packetPoint(route, phase.u, phase.lift, phase.dock, pt);
      // A floor out of view (cut away above the one in focus; walking, every floor but one's own) shows none of its packets.
      const pf = floorOf(pt.y);
      o.group.visible = view.viewFloor === null || (view.mode === "walk" ? pf === view.viewFloor : pf <= view.viewFloor);
      if (!o.group.visible) continue;
      const amb = p.ambient;
      const bob = phase.travelling && !s.reducedMotion ? Math.sin(clock.elapsedTime * 3 + i) * 0.04 : 0;
      const size = (amb ? AMBIENT_SCALE : 1) * (1 - phase.dock * 0.75);
      if (o.card) {
        o.card.visible = phase.shown;
        o.card.position.set(pt.x, pt.y + bob, pt.z);
        o.card.quaternion.copy(camera.quaternion);
        o.card.scale.setScalar(size);
        slot.cardMat.opacity = phase.opacity * (amb ? AMBIENT_OPACITY : 1);
      }
      if (o.glow) {
        o.glow.visible = phase.shown && !lite && !amb;
        o.glow.position.set(pt.x, pt.y + bob, pt.z);
        o.glow.quaternion.copy(camera.quaternion);
        o.glow.scale.setScalar(size);
        slot.glowMat.opacity = phase.opacity * 0.45;
      }
      // Docking: the receiver's monitor lights up and their inbox shows "+1". Mission only.
      if (o.flash) {
        o.flash.visible = !amb && phase.flash > 0;
        o.flash.position.set(route.to[0], route.to[1] + FLASH_LIFT, route.to[2]);
        o.flash.quaternion.copy(camera.quaternion);
        o.flash.scale.setScalar(s.reducedMotion ? 0.8 : 0.6 + 0.6 * phase.flash);
        slot.flashMat.opacity = phase.flash * 0.9;
      }
      if (o.badge) {
        o.badge.visible = !amb && phase.badge > 0;
        o.badge.position.set(route.to[0], route.to[1] + BADGE_LIFT, route.to[2]);
        o.badge.quaternion.copy(camera.quaternion);
        slot.badgeMat.opacity = phase.badge;
      }
      // The floor trace: where the work goes, ahead of the packet, fading behind it. Mission, full tier, with motion.
      if (o.trace) {
        const on = !amb && !lite && !s.reducedMotion && p.local < DOCK_AT + 0.06;
        o.trace.visible = on;
        if (on) {
          slot.traceMat.uniforms.uHead.value = phase.u;
          slot.traceMat.uniforms.uOpacity.value = 0.6 * phase.lift * (phase.travelling ? 1 : Math.max(0, 1 - (p.local - DOCK_AT) / 0.06));
        }
      }
      if (amb) ambient++; else if (phase.shown || phase.badge > 0) mission++;
      if (dev && phase.shown) { packetDebug.positions.push([pt.x, pt.y, pt.z]); packetDebug.keys.push(p.key); }
    }
    sceneDebug.streams = mission;
    sceneDebug.activeLinks = s.snapshot.links.length;
    const flying = travellingPacket(s);
    const flyingSlot = flying ? slots.find((sl) => sl.key === flying.key) : undefined;
    sceneDebug.streamHead = flying && flyingSlot?.route ? packetPhase(flying.local, s.reducedMotion, phase).u : null;
    if (dev) {
      packetDebug.count = mission + ambient;
      packetDebug.mission = mission;
      packetDebug.ambient = ambient;
      packetDebug.route = flyingSlot?.route ? flyingSlot.route.plan : null;
      packetDebug.routeKey = flying?.key ?? null;
      packetDebug.head = sceneDebug.streamHead;
      packetDebug.routesWarmed = routeStats.warmed;
      packetDebug.routesInFrame = routeStats.inFrame;
    }
  });
  return <>{slots.map((slot, i) => <PacketSlotView key={i} slot={slot} />)}</>;
}

