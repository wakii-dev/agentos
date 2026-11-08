/**
 * Who is who, and who leads whom, always on the Living Office: a legend for the three kinds of
 * colleague (the colours of their rings in 3D) and one chip per team. A chip moves the camera to the
 * person at the head; their card lists the team, so this strip never repeats the roster. Counts come
 * from the data (shell/pods.ts), and Live Mode has no people, so there it shows nothing at all.
 *
 * Geometry: a band of PODS_BAND_H right under the KPI strip, fixed height. The chips scroll with an
 * edge fade rather than wrap, so the rail, the mission beat and the HUD slots can step aside by one
 * constant. The band itself (`pod-strip`) spans the free stage from the KPI strip's bottom edge to the
 * chips' bottom edge at full width: the scene reads that rect to keep nameplates out of this band, so
 * a plate can never wedge between the strip and the legend.
 */
import { useMemo } from "react";
import clsx from "clsx";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useStore } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
import { MARGIN, PODS_BAND_H, TOP_BAND_BOTTOM } from "./layout";
import { inPod, podsOf, type Pod } from "./pods";
import { rightInset } from "./useHudSlot";
import { useScrollFade } from "./useScrollFade";

const MSG = defineMessages({
  legend: { vi: "Chú giải màu", en: "Colour key" },
  human: { vi: "Nhân viên (con người)", en: "Employee (human)" },
  ai: { vi: "Nhân viên số AI", en: "Digital worker, AI" },
  automation: { vi: "Nhân viên số tự động", en: "Digital worker, automation" },
  lead: { vi: "1 người phụ trách cả đội", en: "1 person leads a whole team" },
  teams: { vi: "Đội", en: "Teams" },
  teamList: { vi: "Các đội", en: "Teams" },
  chipMany: { vi: "{role} · {n} nhân viên số", en: "{role} · {n} digital workers" },
  chipOne: { vi: "{role} · {n} nhân viên số", en: "{role} · {n} digital worker" },
  focus: { vi: "Đưa camera tới đội: {label}", en: "Move the camera to the team: {label}" },
  prev: { vi: "Các đội trước", en: "Previous teams" },
  next: { vi: "Các đội tiếp theo", en: "More teams" },
});

/** The gap under the KPI strip that the band also covers. */
const BAND_GAP = 8;

function Dot({ className }: { className: string }) {
  return <span aria-hidden className={clsx("h-2 w-2 shrink-0", className.includes("rounded-") ? "" : "rounded-full", className)} />;
}

function Legend({ human, ai, automation, lead }: { human: boolean; ai: boolean; automation: boolean; lead: boolean }) {
  // KINDS: the same marks as the roster's discs: a person round, an AI round and lit, an automation worker squared.
  const items = [
    { show: human, dot: "bg-human", label: MSG.human, id: "human" },
    { show: ai, dot: "bg-ai shadow-[var(--shadow-glow-ai)]", label: MSG.ai, id: "ai" },
    { show: automation, dot: "bg-automation rounded-[2px] shadow-[var(--shadow-glow-automation)]", label: MSG.automation, id: "automation" },
  ].filter((i) => i.show);
  return (
    <ul
      aria-label={t(MSG.legend)}
      data-testid="pod-legend"
      className="glass pointer-events-auto m-0 flex h-[28px] w-fit max-w-full list-none items-center gap-3 overflow-hidden whitespace-nowrap rounded-xl px-2.5 text-[11px] text-ink-2"
    >
      {items.map((i) => (
        <li key={i.id} data-legend={i.id} className="flex items-center gap-1.5">
          <Dot className={i.dot} />
          {t(i.label)}
        </li>
      ))}
      {lead && <li data-legend="lead" className="border-l border-line pl-3 text-ink">{t(MSG.lead)}</li>}
    </ul>
  );
}

function PodChips({ pods }: { pods: Pod[] }) {
  useLocale();
  const selected = useStore((s) => s.selectedWorkerId);
  const focusWorker = useStore((s) => s.focusWorker);
  const { ref, style, edges } = useScrollFade<HTMLDivElement>("x");
  // More teams than fit: arrows say so and page through them, rather than a chip cut mid-word at the edge.
  const page = (dir: 1 | -1) => { const el = ref.current; if (el) el.scrollBy({ left: dir * el.clientWidth * 0.7, behavior: "smooth" }); };
  return (
    <nav aria-label={t(MSG.teamList)} data-testid="pod-chips" className="glass pointer-events-auto flex h-8 w-fit max-w-full items-center gap-2 rounded-xl px-2">
      <span className="shrink-0 text-[10px] font-semibold uppercase tracking-wide text-human">{t(MSG.teams)}</span>
      {edges.start && (
        <button type="button" aria-label={t(MSG.prev)} data-testid="pod-chips-prev" onClick={() => page(-1)} className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-ink-2 hover:bg-card-2 hover:text-ink">
          <ChevronLeft aria-hidden className="h-3.5 w-3.5" />
        </button>
      )}
      <div ref={ref} style={style} className="min-w-0 overflow-x-auto [scrollbar-width:none]">
        <ol className="m-0 flex w-max list-none items-center gap-1.5 p-0">
          {pods.map((pod) => {
            const n = pod.members.length;
            const label = t(n === 1 ? MSG.chipOne : MSG.chipMany, { role: t(pod.lead.role), n });
            const active = inPod(pod, selected);
            return (
              <li key={pod.lead.id}>
                <button
                  type="button"
                  data-testid={`pod-${pod.lead.id}`}
                  aria-pressed={active}
                  aria-label={t(MSG.focus, { label })}
                  title={pod.members.map((m) => m.name).join(", ")}
                  onClick={() => focusWorker(pod.lead.id)}
                  className={clsx(
                    "flex h-6 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 text-[11px] font-medium transition-colors",
                    active ? "border-human bg-human/25 font-semibold text-ink ring-1 ring-human/70" : "border-line text-ink-2 hover:border-human/60 hover:text-ink",
                  )}
                >
                  <Dot className="bg-human" />
                  {label}
                </button>
              </li>
            );
          })}
        </ol>
      </div>
      {edges.end && (
        <button type="button" aria-label={t(MSG.next)} data-testid="pod-chips-next" onClick={() => page(1)} className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-ink-2 hover:bg-card-2 hover:text-ink">
          <ChevronRight aria-hidden className="h-3.5 w-3.5" />
        </button>
      )}
    </nav>
  );
}

function PodStripBody() {
  useLocale();
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const inset = useStore(rightInset);
  const pods = useMemo(() => podsOf(workers, humans), [workers, humans]);
  return (
    <div
      data-testid="pod-strip"
      className="pointer-events-none absolute flex"
      style={{ left: MARGIN, top: TOP_BAND_BOTTOM, right: inset, height: BAND_GAP + PODS_BAND_H, paddingTop: BAND_GAP }}
    >
      <div className="flex min-w-0 max-w-full flex-col items-start gap-1">
        <Legend
          human={humans.length > 0}
          ai={workers.some((w) => w.kind === "ai")}
          automation={workers.some((w) => w.kind === "automation")}
          lead={pods.length > 0}
        />
        {pods.length > 0 && <PodChips pods={pods} />}
      </div>
    </div>
  );
}

/** Demo Mode, on the Living Office, with people in it. Anywhere else the roster panel is the place for this. */
export function PodStrip() {
  const show = useStore((s) => s.mode === "demo" && s.view === "office" && s.humans.length > 0);
  return show ? <PodStripBody /> : null;
}
