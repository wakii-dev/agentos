/**
 * The walker's floor from above: walls and furniture (the building's walkable), the walker as an arrow
 * with their heading, a pin per team lead on this floor (click: walk there), and the worker on the
 * running mission's current step, pulsing. Static parts are drawn once per floor; the arrow moves in
 * its own animation frame from `walkPose`, so the map never re-renders per frame.
 */
import { useEffect, useMemo, useRef } from "react";
import { floorOf, walkable, type FloorIndex } from "@/engine/levels";
import { selectMission, useStore } from "@/engine/store";
import { useWalk } from "@/engine/walkStore";
import { t, useLocale } from "@/i18n";
import { podsOf } from "@/scene/pods";
import { walkPose } from "@/scene/walk/walkPose";
import { displayName, findPerson } from "@/scene/people";
import { WALK } from "./messages";

const W = 168;

/** Plan (x, z) → map px: north (−z) up, so the map reads like the building seen from the front. */
function projector(floor: FloorIndex) {
  const b = walkable().bounds(floor);
  const k = W / (b.maxX - b.minX);
  const h = (b.maxZ - b.minZ) * k;
  return { k, h, b, px: (x: number) => (x - b.minX) * k, py: (z: number) => (z - b.minZ) * k };
}

function useCurrentWorker(floor: FloorIndex): { id: string; x: number; z: number; name: string } | null {
  // Mission and step in one key: two missions may share step ids.
  const key = useStore((s) => (s.playback === "running" || s.playback === "paused" ? `${s.missionId}|${s.snapshot.currentStepId ?? ""}` : null));
  return useMemo(() => {
    const s = useStore.getState();
    const stepId = key ? key.split("|")[1] : null;
    const step = stepId ? selectMission(s).steps.find((x) => x.id === stepId) : undefined;
    const p = step ? findPerson(s, step.workerId) : undefined;
    if (!p || floorOf(p.workstation.position[1] ?? 0) !== floor) return null;
    return { id: p.id, x: p.workstation.position[0], z: p.workstation.position[2], name: displayName(p) };
  }, [key, floor]);
}

export function MiniMap() {
  useLocale();
  const floor = useWalk((s) => s.floor);
  const walkTo = useWalk((s) => s.walkTo);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const departments = useStore((s) => s.departments);
  const arrow = useRef<SVGGElement>(null);
  const proj = useMemo(() => projector(floor), [floor]);
  const obstacles = useMemo(() => walkable().obstacles(floor), [floor]);
  const pins = useMemo(
    () => podsOf({ workers, humans, departments }).filter((p) => floorOf(p.lead.workstation.position[1] ?? 0) === floor),
    [workers, humans, departments, floor],
  );
  const current = useCurrentWorker(floor);

  useEffect(() => {
    let raf = 0;
    const draw = () => {
      const g = arrow.current;
      if (g) g.setAttribute("transform", `translate(${proj.px(walkPose.x).toFixed(1)} ${proj.py(walkPose.z).toFixed(1)}) rotate(${(-walkPose.yaw * 180) / Math.PI + 180})`);
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [proj]);

  return (
    <figure aria-label={t(WALK.map)} data-testid="walk-minimap" className="m-0 overflow-hidden rounded-xl border border-line bg-bg/70">
      <svg width={W} height={proj.h} viewBox={`0 0 ${W} ${proj.h}`} className="block">
        <rect x={0.5} y={0.5} width={W - 1} height={proj.h - 1} rx={6} className="fill-card-2 stroke-line" />
        {obstacles.map((o, i) => (
          <rect key={i} x={proj.px(o.minX)} y={proj.py(o.minZ)} width={Math.max(0.5, (o.maxX - o.minX) * proj.k)} height={Math.max(0.5, (o.maxZ - o.minZ) * proj.k)} className="fill-line-strong" />
        ))}
        {pins.map((p) => {
          const label = t(WALK.pin, { name: displayName(p.lead) });
          const go = () => walkTo(p.lead.id);
          return (
            <g
              key={p.id}
              role="button"
              tabIndex={0}
              aria-label={label}
              data-testid={`walk-pin-${p.lead.id}`}
              onClick={go}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } }}
              className="cursor-pointer outline-none [&:focus-visible>circle]:stroke-ink"
            >
              <title>{label}</title>
              <circle cx={proj.px(p.lead.workstation.position[0])} cy={proj.py(p.lead.workstation.position[2])} r={4.5} className="fill-human stroke-bg transition hover:stroke-ink" strokeWidth={1.2} />
            </g>
          );
        })}
        {current && (
          <circle cx={proj.px(current.x)} cy={proj.py(current.z)} r={4} className="fill-ai animate-pulse-soft" data-testid="walk-minimap-current">
            <title>{t(WALK.missionPin, { name: current.name })}</title>
          </circle>
        )}
        <g ref={arrow} data-testid="walk-minimap-you" aria-label={t(WALK.you)}>
          <path d="M0 -6 L4.5 5 L0 2.6 L-4.5 5 Z" className="fill-accent stroke-ink" strokeWidth={0.8} />
        </g>
      </svg>
    </figure>
  );
}
