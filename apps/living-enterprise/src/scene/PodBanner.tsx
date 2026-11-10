/**
 * One banner per team pod, hung over the pod: the lead's role title, and beneath it how many digital
 * workers they are responsible for (the department is in its tooltip). Dark glass with an edge in
 * the pod's colour, like the LED card (Stage 6B r2), and compact: at most 248 px wide and two short
 * lines, so all ten fit the tower in section beside the floating UI. At distance they are what
 * identifies a team, so they are laid out first and the name tags keep out of their way. Positioned
 * every frame by `projectBanners`, from inside the Canvas, like the tags: one React layer, no
 * per-banner roots.
 *
 * Round 3: the banner hangs just over the team's heads (not under the ceiling, where it floated in
 * the sky from a high camera), a thin leader line in the pod's colour runs from it down to the
 * middle of the rug, so a nudged banner still plainly belongs to its pod, and when the pod is small
 * on screen the banner shrinks to a one-line plate.
 */
import * as THREE from "three";
import { useStore } from "@/engine/store";
import { floorOf } from "@/engine/levels";
import { defineMessages, t, useLocale } from "@/i18n";
import { currentFloorView, keepsZ } from "./building/floorView";
import { layoutPlates, type PlateInput, type Rect } from "./nameplateLayout";
import type { Pod } from "./pods";

const MSG = defineMessages({
  leads: { vi: "phụ trách {n} nhân viên số", en: "leads {n} digital workers" },
  leadsOne: { vi: "phụ trách 1 nhân viên số", en: "leads 1 digital worker" },
});

const Z_INDEX = 30;
/** A pod narrower than this on screen gets the one-line plate. */
export const COMPACT_BELOW_PX = 160;
/** A banner pushed further than this from over its pod is hidden: the rug and leader would point elsewhere. */
export const BANNER_MAX_SHIFT_PX = 260;
const _v = new THREE.Vector3();

/** Banner elements by pod id: written by ref callbacks, read by the projector each frame. */
const banners = new Map<string, HTMLDivElement>();
/** The leader line from each banner down to its rug. */
const leaders = new Map<string, HTMLSpanElement>();

export function PodBanner({ pod, departmentName }: { pod: Pod; departmentName: string }) {
  useLocale();
  const n = pod.members.length;
  const leads = t(n === 1 ? MSG.leadsOne : MSG.leads, { n });
  return (
    <>
      <span
        aria-hidden
        ref={(el) => { if (el) leaders.set(pod.id, el); else leaders.delete(pod.id); }}
        data-testid={`pod-leader-${pod.id}`}
        style={{ visibility: "hidden", zIndex: Z_INDEX - 1, background: pod.color }}
        className="absolute left-0 top-0 h-px w-0.5 origin-top opacity-80 will-change-transform"
      />
      <div
        ref={(el) => { if (el) banners.set(pod.id, el); else banners.delete(pod.id); }}
        data-testid={`pod-banner-${pod.id}`}
        role="button"
        tabIndex={-1}
        title={`${t(pod.lead.role)} · ${leads} · ${departmentName}`}
        style={{ visibility: "hidden", zIndex: Z_INDEX, borderColor: `color-mix(in srgb, ${pod.color} 55%, transparent)`, boxShadow: `0 0 14px color-mix(in srgb, ${pod.color} 22%, transparent), var(--shadow-float)` }}
        onClick={(e) => { e.stopPropagation(); useStore.getState().focusWorker(pod.lead.id); }}
        className="nameplate-hit group absolute left-0 top-0 flex w-max max-w-[248px] origin-top-left cursor-pointer items-stretch gap-1.5 whitespace-nowrap rounded-[10px] border bg-bg/85 py-1 pl-1.5 pr-2.5 text-ink backdrop-blur-md will-change-transform data-[compact=true]:py-0.5"
      >
        <span aria-hidden className="w-[3px] shrink-0 rounded-full" style={{ background: pod.color, boxShadow: `0 0 6px ${pod.color}` }} />
        <span className="flex min-w-0 flex-col">
          <span className="text-[12.5px] font-semibold leading-4 group-data-[compact=true]:text-[11.5px]">{t(pod.lead.role)}</span>
          <span className="text-[11px] leading-[14px] text-ink-2 group-data-[compact=true]:hidden">{leads}</span>
        </span>
      </div>
    </>
  );
}

/**
 * Lays the banners out: none on another, none on the floating UI or the tags already placed, none
 * pushed so far it leaves its pod (the leader line still runs back to the rug). Unplaceable ⇒ hidden.
 */
export function layoutBanners(input: PlateInput[], obstacles: Rect[], bounds: Rect): Map<string, Rect> {
  return layoutPlates(input, obstacles, bounds, BANNER_MAX_SHIFT_PX, true);
}

interface Hung extends PlateInput { floorX: number; floorY: number; compact: boolean }

/** Screen px of a world point for this camera, or null when it is behind the lens. */
function project(x: number, y: number, z: number, camera: THREE.Camera, size: { width: number; height: number }): [number, number] | null {
  _v.set(x, y, z).project(camera);
  if (_v.z > 1) return null;
  return [(_v.x * 0.5 + 0.5) * size.width, (0.5 - _v.y * 0.5) * size.height];
}

/** How wide the pod's rug is on screen: the widest spread of its four corners. */
function rugWidthPx(pod: Pod, camera: THREE.Camera, size: { width: number; height: number }): number {
  const { x, z, w, d } = pod.rect;
  let min = Infinity;
  let max = -Infinity;
  for (const [cx, cz] of [[x - w / 2, z - d / 2], [x + w / 2, z - d / 2], [x - w / 2, z + d / 2], [x + w / 2, z + d / 2]]) {
    const p = project(cx, pod.floorY, cz, camera, size);
    if (!p) continue;
    min = Math.min(min, p[0]);
    max = Math.max(max, p[0]);
  }
  return max > min ? max - min : 0;
}

/**
 * Projects each banner's anchor, lays the banners out (they never overlap one another or the
 * floating UI), writes their transforms and leader lines, and returns the rects they occupy so the
 * tags can avoid them.
 */
export function projectBanners(pods: Pod[], camera: THREE.Camera, size: { width: number; height: number }, obstacles: Rect[], bounds: Rect): Rect[] {
  const input: Hung[] = [];
  const view = currentFloorView();
  for (const pod of pods) {
    const el = banners.get(pod.id);
    const leader = leaders.get(pod.id);
    if (!el) continue;
    const floor = floorOf(pod.floorY);
    // A floor that is not drawn in full (a shell below, or lifted off above) has no team on show to name.
    const drawn = view.show[floor] === "full" && keepsZ(view, floor, pod.rect.z);
    const hang = drawn ? project(pod.banner[0], pod.banner[1], pod.banner[2], camera, size) : null;
    const rug = drawn ? project(pod.rect.x, pod.floorY + 0.04, pod.rect.z, camera, size) : null;
    if (!hang || !rug || Math.abs(hang[0] / size.width - 0.5) > 0.55 || Math.abs(hang[1] / size.height - 0.5) > 0.55) {
      el.style.visibility = "hidden";
      if (leader) leader.style.visibility = "hidden";
      continue;
    }
    const compact = rugWidthPx(pod, camera, size) < COMPACT_BELOW_PX;
    if (compact) el.dataset.compact = "true"; else delete el.dataset.compact;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    input.push({ id: pod.id, active: true, rect: { l: hang[0] - w / 2, r: hang[0] + w / 2, t: hang[1] - h, b: hang[1] }, floorX: rug[0], floorY: rug[1], compact });
  }
  const placed = layoutBanners(input, obstacles, bounds);
  for (const p of input) {
    const el = banners.get(p.id);
    const leader = leaders.get(p.id);
    const rect = placed.get(p.id);
    if (!el) continue;
    if (!rect) { el.style.visibility = "hidden"; if (leader) leader.style.visibility = "hidden"; continue; }
    el.style.visibility = "visible";
    el.style.transform = `translate3d(${rect.l.toFixed(1)}px, ${rect.t.toFixed(1)}px, 0)`;
    if (!leader) continue;
    // From the banner's bottom centre straight to the middle of the rug: the pod it names.
    const x0 = (rect.l + rect.r) / 2;
    const y0 = rect.b;
    const dx = p.floorX - x0;
    const dy = p.floorY - y0;
    const len = Math.hypot(dx, dy);
    if (len < 8) { leader.style.visibility = "hidden"; continue; }
    leader.style.visibility = "visible";
    leader.style.height = `${len.toFixed(1)}px`;
    leader.style.transform = `translate3d(${x0.toFixed(1)}px, ${y0.toFixed(1)}px, 0) rotate(${(Math.atan2(-dx, dy)).toFixed(4)}rad)`;
  }
  return [...placed.values()];
}
