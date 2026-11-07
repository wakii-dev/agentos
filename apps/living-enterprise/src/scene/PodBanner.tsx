/**
 * One banner per team pod, hung over the pod: the lead's role title and how many digital workers
 * they are responsible for, with the department beneath. Always on and a constant, readable size;
 * at distance they are what identifies a team, so they are laid out first and the name tags keep
 * out of their way. Positioned every frame by `projectBanners`, from inside the Canvas, like the
 * tags: one React layer, no per-banner roots.
 *
 * Round 3: the banner hangs just over the team's heads (not under the ceiling, where it floated in
 * the sky from a high camera), a thin leader line in the pod's colour runs from it down to the
 * middle of the rug, so a nudged banner still plainly belongs to its pod, and when the pod is small
 * on screen the banner shrinks to a one-line plate.
 */
import * as THREE from "three";
import clsx from "clsx";
import { useStore } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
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
        title={`${t(pod.lead.role)} · ${t(n === 1 ? MSG.leadsOne : MSG.leads, { n })}`}
        style={{ visibility: "hidden", zIndex: Z_INDEX }}
        onClick={(e) => { e.stopPropagation(); useStore.getState().focusWorker(pod.lead.id); }}
        className="nameplate-hit group absolute left-0 top-0 flex w-max max-w-[340px] origin-top-left cursor-pointer whitespace-normal items-stretch gap-2 rounded-lg bg-ink px-3 py-1.5 text-bg shadow-float will-change-transform data-[compact=true]:max-w-[260px] data-[compact=true]:py-1"
      >
        <span aria-hidden className="w-1 shrink-0 rounded-full" style={{ background: pod.color }} />
        <span className="flex flex-col">
          <span className={clsx("text-[14px] font-semibold leading-[18px] group-data-[compact=true]:text-[12px] group-data-[compact=true]:leading-4")}>{t(pod.lead.role)} · {t(n === 1 ? MSG.leadsOne : MSG.leads, { n })}</span>
          <span className="text-[11px] leading-4 opacity-80 group-data-[compact=true]:hidden">{departmentName}</span>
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
    const p = project(cx, 0, cz, camera, size);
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
  for (const pod of pods) {
    const el = banners.get(pod.id);
    const leader = leaders.get(pod.id);
    if (!el) continue;
    const hang = project(pod.banner[0], pod.banner[1], pod.banner[2], camera, size);
    const floor = project(pod.rect.x, 0.04, pod.rect.z, camera, size);
    if (!hang || !floor || Math.abs(hang[0] / size.width - 0.5) > 0.55 || Math.abs(hang[1] / size.height - 0.5) > 0.55) {
      el.style.visibility = "hidden";
      if (leader) leader.style.visibility = "hidden";
      continue;
    }
    const compact = rugWidthPx(pod, camera, size) < COMPACT_BELOW_PX;
    if (compact) el.dataset.compact = "true"; else delete el.dataset.compact;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    input.push({ id: pod.id, active: true, rect: { l: hang[0] - w / 2, r: hang[0] + w / 2, t: hang[1] - h, b: hang[1] }, floorX: floor[0], floorY: floor[1], compact });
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
