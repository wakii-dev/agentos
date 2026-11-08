/**
 * Inside the Canvas: projects every person's live head anchor and positions the registered cards
 * (Nameplate.tsx) each frame. Order of claim on the screen: speech bubbles first (a bubble must stay
 * on its speaker's head, tail pointing at them, and never cover a person: `layoutBubbles`), then the pod banners, then the name tags, nearest
 * first — never overlapping, never under the floating UI. A tag hides with its figure: when a
 * column or a plant stands between the camera and the head there is no one to label. The follow
 * beat's subject is marked (`data-follow`) so a still frame shows who the camera is on.
 */
import { useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { selectWorkerState, useStore, type AppState } from "@/engine/store";
import type { WorkerState } from "@/domain/types";
import { BRAND_PANELS } from "./BrandWall";
import { currentFloorView } from "./building/floorView";
import { emblemTop } from "./emblem";
import { encounterAt, scheduleOf } from "./encounters";
import { followFocus } from "./followFocus";
import { floorHidden, liveAnchor, markerExempt } from "./liveAnchor";
import { cards } from "./Nameplate";
import { chromeDue, layoutBubbles, layoutPlates, personRects, placeCard, tagKind, type PlateInput, type Rect } from "./nameplateLayout";
import { ledCard } from "./NameplateLed";
import { isHuman, usePeople } from "./people";
import { projectBanners } from "./PodBanner";
import { podsOf } from "./pods";
import { sceneDebug } from "./sceneDebug";
import { headHidden } from "./sightline";
import { setUiPanels } from "./signGuard";
import { missionPacketsOf } from "./packets/timeline";
import { packetWorld } from "./packets/where";
import { speechOf } from "./packets/speech";
import { inStream, landingAt } from "./streams";

const HIDE_BEYOND_M = 60;
/** Further than this, only active people keep a tag: the pod banners say who is who. */
const IDLE_TAG_RANGE_M = 21;
const PLATE_LIFT = 0.32;
/** A bubble sits just above the speaker's head, so its tail plainly points at them. */
const SPEECH_LIFT = 0.3;
/** Clearance between the top of an emblem and the tag above it. */
const EMBLEM_GAP_M = 0.05;
const Z_RANGE: [number, number] = [20, 1];
const EDGE_PAD = 6;
const SELECTED_SCALE = 1.08;
/**
 * The floating UI: plates and banners stay out from under it. `top-band` is the whole header + KPI band,
 * full width (AppShell): the header and KPI rects alone left the band's right half looking free, and a
 * pod banner hung there under the header (Stage 6A).
 */
const CHROME_TEST_IDS = [
  "nav-rail", "top-band", "panel-toggle", "header", "kpi-bar", "timeline-bar", "right-panel", "mission-hud", "worker-profile", "pod-legend", "pod-strip", "value-reveal",
  "command-bar", "command-stage", "command-composer", "command-pill-wrap", "mobilisation",
  "display-menu", "figure-menu", "walk-dock",
];

/** The tail may slide this close to a bubble's corner and still point at the head. */
const TAIL_INSET = 14;
/** A tag nudged further than this from its head is hidden: it would label the wrong person. */
const MAX_SHIFT_PX = 150;
/** Half-width of the lane kept clear between a priority tag and its head. */
const LANE_HALF_PX = 26;
const isActiveState = (st: WorkerState) => st !== "IDLE" && st !== "OFFLINE";

/** Rects of the visible floating UI, relative to the stage. */
function chromeRects(stage: HTMLElement): Rect[] {
  const origin = stage.getBoundingClientRect();
  const out: Rect[] = [];
  for (const id of CHROME_TEST_IDS) {
    const el = document.querySelector(`[data-testid="${id}"]`);
    if (!el) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    out.push({ l: r.left - origin.left, t: r.top - origin.top, r: r.right - origin.left, b: r.bottom - origin.top });
  }
  return out;
}

const _v = new THREE.Vector3();
const _p = new THREE.Vector3();
const _pk = { x: 0, y: 0, z: 0 };
/** Half-size of the screen box a packet card in flight occupies. */
const PACKET_HALF_PX = 28;

/** A screen box around every mission packet where it is right now, so the DOM layer keeps off the card. */
function packetRects(s: AppState, camera: THREE.Camera, size: { width: number; height: number }): Rect[] {
  const out: Rect[] = [];
  for (const p of missionPacketsOf(s)) {
    if (!packetWorld(s, p, _pk)) continue;
    _v.set(_pk.x, _pk.y, _pk.z).project(camera);
    if (_v.z > 1) continue;
    const x = (_v.x * 0.5 + 0.5) * size.width;
    const y = (0.5 - _v.y * 0.5) * size.height;
    out.push({ l: x - PACKET_HALF_PX, r: x + PACKET_HALF_PX, t: y - PACKET_HALF_PX, b: y + PACKET_HALF_PX });
  }
  return out;
}

interface Plate extends PlateInput { dist: number; scale: number; speech: boolean; first: boolean; headX: number; headY: number }

/** Head top above the head anchor. */
const BODY_TOP_M = 0.15;
/** The face and shoulders: what a bubble that cannot clear a whole figure must still keep off. */
const HEAD_BOX_M = 0.32;

/**
 * Who is on screen this frame, as stage rects (head top to feet, and the head alone): a speech bubble
 * never covers a person (Gate 6B blind review: a bubble over the floor-2 team in the tower section).
 * Exported for the browser lane (e2e/scene.spec.ts), which checks every visible bubble against them.
 */
export const onScreen: { bodies: (Rect & { id: string })[]; heads: (Rect & { id: string })[] } = { bodies: [], heads: [] };

export function NameplateProjector() {
  const workers = usePeople();
  const chrome = useRef<Rect[]>([]);
  const chromeAt = useRef(Number.NEGATIVE_INFINITY);
  useFrame(({ camera, size, gl }) => {
    if (cards.size === 0 && !ledCard.el) return;
    camera.updateMatrixWorld();
    const now = performance.now();
    if (chromeDue(chromeAt.current, now)) {
      chromeAt.current = now;
      chrome.current = chromeRects(gl.domElement);
      setUiPanels(chrome.current.map((r) => ({ l: (r.l / size.width) * 2 - 1, r: (r.r / size.width) * 2 - 1, t: 1 - (r.t / size.height) * 2, b: 1 - (r.b / size.height) * 2 })));
    }
    const s = useStore.getState();
    const cam: [number, number, number] = [camera.position.x, camera.position.y, camera.position.z];
    const subject = followFocus.id;
    const plates: Plate[] = [];
    const heads: Record<string, [number, number]> = {};
    const bodies: (Rect & { id: string })[] = [];
    const faces: (Rect & { id: string })[] = [];
    const schedule = scheduleOf(s);
    const names = s.display.names;
    const emblems = s.display.emblems;
    const hovered = s.hoveredWorkerId;
    let hoverHead: { x: number; y: number } | null = null;
    const encounterOn = schedule !== null && (encounterAt(schedule, s.tMs) !== null || schedule.visits.some((v) => s.tMs >= v.t0 && s.tMs < v.tSat));
    // One floor view for the frame (building/floorView.ts).
    const view = currentFloorView();
    for (const w of workers) {
      const el = cards.get(w.id);
      if (!el) continue;
      // Follow the person: a plate belongs above their head wherever they have walked to, and above
      // the kind emblem (or the lead's diamond) when they wear one, never through it.
      const a = liveAnchor(s, w);
      const pose = a.pose;
      // Who is talking: an encounter line, else a mission handoff line (packets/speech.ts).
      const speech = speechOf(s, w.id, pose);
      // On a floor not drawn in full (a shell below, lifted off above, cut away, or not the walker's): no figure to label.
      if (floorHidden(w, view)) { el.style.visibility = "hidden"; continue; }
      _p.set(a.head[0], a.head[1], a.head[2]).project(camera);
      heads[w.id] = [(_p.x * 0.5 + 0.5) * size.width, (0.5 - _p.y * 0.5) * size.height];
      const headBehind = _p.z > 1;
      const streamed = inStream(s, w.id);
      // No figure to label: a column or a plant hides them, and a tag over it would float over nothing.
      const concealed = !markerExempt(s, w.id, pose, streamed, subject) && headHidden(cam, a.head);
      if (!concealed && !headBehind) {
        _p.set(a.head[0], a.head[1] + BODY_TOP_M, a.head[2]).project(camera);
        const top = { x: (_p.x * 0.5 + 0.5) * size.width, y: (0.5 - _p.y * 0.5) * size.height };
        _p.set(a.feet[0], a.floorY, a.feet[1]).project(camera);
        if (_p.z <= 1) {
          const feet = { x: (_p.x * 0.5 + 0.5) * size.width, y: (0.5 - _p.y * 0.5) * size.height };
          const tall = Math.max(0.5, a.head[1] + BODY_TOP_M - a.floorY);
          const r = personRects({ x: heads[w.id][0], y: heads[w.id][1] }, top, feet, ((feet.y - top.y) * HEAD_BOX_M) / tall);
          bodies.push({ id: w.id, ...r.body });
          faces.push({ id: w.id, ...r.head });
        }
      }
      _p.set(a.head[0], a.head[1], a.head[2]);
      const headDist = camera.position.distanceTo(_p);
      const wearsEmblem = !isHuman(w) && emblems;
      const lift = wearsEmblem ? emblemTop(headDist) + EMBLEM_GAP_M : speech ? SPEECH_LIFT : PLATE_LIFT;
      _p.set(a.head[0], a.head[1] + lift, a.head[2]);
      _v.copy(_p).project(camera);
      const dist = camera.position.distanceTo(_p);
      if (_v.z > 1 || dist > HIDE_BEYOND_M || Math.abs(_v.x) > 1.05 || Math.abs(_v.y) > 1.05) { el.style.visibility = "hidden"; continue; }
      const landing = landingAt(s, w.id) > 0;
      const wanted = w.id === s.selectedWorkerId || w.id === hovered || streamed || w.id === subject;
      if (concealed) { el.style.visibility = "hidden"; continue; }
      // The person under the pointer gets the LED card, anchored to the top of their head.
      if (w.id === hovered) hoverHead = { x: (_v.x * 0.5 + 0.5) * size.width, y: (0.5 - _v.y * 0.5) * size.height };
      const kind = tagKind(names, { speech: speech !== null, hovered: w.id === hovered, selected: w.id === s.selectedWorkerId, subject: w.id === subject, streamed, landing });
      if (kind === "none") { el.style.visibility = "hidden"; continue; }
      // The person being spoken to steps aside for the bubble, unless the user asked to see them or
      // a stream runs to or from them: the two names are what make the stream read as "A hands to B".
      if (pose?.activity === "listening" && !wanted) { el.style.visibility = "hidden"; continue; }
      const scale = w.id === s.selectedWorkerId ? SELECTED_SCALE : 1;
      const width = el.offsetWidth * scale;
      const h = el.offsetHeight * scale;
      const x = (_v.x * 0.5 + 0.5) * size.width;
      const y = (0.5 - _v.y * 0.5) * size.height;
      const engaged = speech !== null || (pose !== null && pose.activity !== "desk");
      // While something is happening, idle tags step back: a stranger's tag on the speaker's head misleads.
      if (encounterOn && !engaged && !wanted) { el.style.visibility = "hidden"; continue; }
      const active = engaged || streamed || isActiveState(selectWorkerState(s, w.id)) || wanted;
      if (!active && dist > IDLE_TAG_RANGE_M) { el.style.visibility = "hidden"; continue; }
      const first = speech !== null || landing || streamed || w.id === subject;
      plates.push({ id: w.id, active, first, dist: first ? 0 : dist, scale, speech: speech !== null, headX: heads[w.id][0], headY: heads[w.id][1], rect: { l: x - width / 2, r: x + width / 2, t: y - h, b: y } });
    }
    sceneDebug.heads = heads;
    onScreen.bodies = bodies;
    onScreen.heads = faces;
    plates.sort((p, q) => p.dist - q.dist);
    // The brand wall and the pod banners count as occupied too: a tag on top of one garbles both.
    const signs: Rect[] = [];
    for (const b of BRAND_PANELS) {
      _v.set(b.l, b.top, b.z).project(camera);
      if (_v.z > 1) continue;
      const x1 = (_v.x * 0.5 + 0.5) * size.width;
      const y1 = (0.5 - _v.y * 0.5) * size.height;
      _v.set(b.r, b.bottom, b.z).project(camera);
      if (_v.z > 1) continue;
      const x2 = (_v.x * 0.5 + 0.5) * size.width;
      const y2 = (0.5 - _v.y * 0.5) * size.height;
      signs.push({ l: Math.min(x1, x2), r: Math.max(x1, x2), t: Math.min(y1, y2), b: Math.max(y1, y2) });
    }
    const bounds = { l: EDGE_PAD, t: EDGE_PAD, r: size.width - EDGE_PAD, b: size.height - EDGE_PAD };
    // A packet in flight is occupied too: a banner laid over it hides the handoff.
    const paths = packetRects(s, camera, size);
    // Who matters most claims the screen first: speakers and the people a stream or the camera is on
    // (their tags are what make "A hands to B" readable); the banners then keep out of their way;
    // everyone else fits in last. Any tag that would have to stray far from its head is hidden instead.
    const priority = plates.filter((p) => p.first);
    // Speech bubbles claim first, and never over a person (layoutBubbles); then the tags the story is on.
    const front = layoutBubbles(priority.filter((p) => p.speech), [...chrome.current, ...signs], bodies, faces, bounds, MAX_SHIFT_PX);
    const firstTags = layoutPlates(priority.filter((p) => !p.speech), [...chrome.current, ...signs, ...front.values()], bounds, MAX_SHIFT_PX);
    for (const [id, r] of firstTags) front.set(id, r);
    // The lane from each of those tags down to its head is taken too: a banner that slid in between
    // a bubble and its speaker would be the one the tail points at.
    const lanes: Rect[] = [];
    for (const p of priority) {
      const r = front.get(p.id);
      if (r && p.headY > r.b) lanes.push({ l: p.headX - LANE_HALF_PX, r: p.headX + LANE_HALF_PX, t: r.b, b: p.headY });
    }
    const taken = [...chrome.current, ...signs, ...front.values(), ...lanes];
    // The LED card claims its place next: it is what the visitor is looking at.
    const card = ledCard.el;
    if (card) {
      if (hoverHead) {
        const at = placeCard(hoverHead, card.offsetWidth, card.offsetHeight, taken, bounds);
        card.style.visibility = "visible";
        card.style.opacity = "1";
        card.style.transform = `translate3d(${at.rect.l.toFixed(1)}px, ${at.rect.t.toFixed(1)}px, 0)`;
        taken.push(at.rect);
        const line = ledCard.line;
        if (line) {
          const dx = at.joint.x - hoverHead.x;
          const dy = at.joint.y - hoverHead.y;
          line.style.opacity = "0.8";
          line.style.width = `${Math.hypot(dx, dy).toFixed(1)}px`;
          line.style.transform = `translate3d(${hoverHead.x.toFixed(1)}px, ${hoverHead.y.toFixed(1)}px, 0) rotate(${Math.atan2(dy, dx).toFixed(4)}rad)`;
        }
      } else if (card.style.opacity !== "0") {
        // Fade out where it is (120 ms, NameplateLed.tsx), then out of the way of the pointer.
        card.style.opacity = "0";
        if (ledCard.line) ledCard.line.style.opacity = "0";
        window.setTimeout(() => { if (card.style.opacity === "0") card.style.visibility = "hidden"; }, 130);
      }
    }
    const hung = projectBanners(podsOf(s), camera, size, [...taken, ...paths], bounds);
    const placed = layoutPlates(plates.filter((p) => !p.first), [...taken, ...hung, ...paths], bounds, MAX_SHIFT_PX);
    for (const p of plates) {
      const el = cards.get(p.id);
      if (!el) continue;
      const rect = (p.first ? front : placed).get(p.id);
      if (!rect) { el.style.visibility = "hidden"; continue; }
      el.style.visibility = "visible";
      el.style.transform = `translate3d(${rect.l.toFixed(1)}px, ${rect.t.toFixed(1)}px, 0) scale(${p.scale.toFixed(3)})`;
      el.style.zIndex = String(Math.round(Z_RANGE[0] - (Z_RANGE[0] - Z_RANGE[1]) * Math.min(1, p.dist / HIDE_BEYOND_M)));
      if (p.id === subject) el.dataset.follow = "true"; else delete el.dataset.follow;
      if (p.speech) {
        // The tail points at the head wherever the bubble was nudged: along the bottom edge, or the
        // top edge when the bubble had to go below the head (under the floating UI, say).
        const w = rect.r - rect.l;
        const tailX = Math.max(TAIL_INSET, Math.min(w - TAIL_INSET, (p.headX - rect.l) / p.scale));
        el.style.setProperty("--tail-x", `${tailX.toFixed(1)}px`);
        el.dataset.tail = rect.t > p.headY ? "up" : "down";
      }
    }
  });
  return null;
}
