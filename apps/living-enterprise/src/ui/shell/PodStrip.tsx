/**
 * Who is who, and who leads whom, always on the Living Office: a legend for how to read a figure, and one chip per
 * team. Owner design sheet 2026-11-08: a digital worker's LED colour is its status (the five colours the data can
 * show; purple "updating" has no state yet and is never shown), and the icon on its shoulder is its kind: a spark for
 * AI, a cog for automation, joined nodes for a coordinator (figureShaderBadge.ts). People wear no light. A chip moves the camera to the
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
import { ChevronLeft, ChevronRight, Cog, Network, Sparkle, type LucideIcon } from "lucide-react";
import type { LedStatus } from "@/ui/labels";
import { useStore } from "@/engine/store";
import { coordinatorsOf } from "@/scene/figureProfileRole";
import { defineMessages, t, useLocale } from "@/i18n";
import { MARGIN, PODS_BAND_H, TOP_BAND_BOTTOM } from "./layout";
import { inPod, podsOf, type Pod } from "./pods";
import { rightInset } from "./useHudSlot";
import { useScrollFade } from "./useScrollFade";

const MSG = defineMessages({
  legend: { vi: "Chú giải", en: "Key" },
  led: { vi: "Đèn = trạng thái", en: "Light = status" },
  online: { vi: "sẵn sàng", en: "ready" },
  processing: { vi: "đang xử lý", en: "processing" },
  approval: { vi: "chờ duyệt", en: "awaiting approval" },
  error: { vi: "lỗi", en: "error" },
  resting: { vi: "nghỉ", en: "resting" },
  role: { vi: "Biểu tượng vai = loại", en: "Shoulder icon = kind" },
  human: { vi: "Con người", en: "Human" },
  ai: { vi: "AI", en: "AI" },
  automation: { vi: "Tự động", en: "Automation" },
  coordinator: { vi: "Điều phối", en: "Coordinator" },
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

/**
 * The LED statuses a figure can show, in the LEDs' own colours (`--color-led-*`, equal to ui/labels.ts LED_HEX). Resting
 * is a dim white on the figure, so its dot is dimmed too. `updating` is left out: no state shows it.
 */
const LED_KEY: { id: Exclude<LedStatus, "updating">; dot: string }[] = [
  { id: "online", dot: "bg-led-online" },
  { id: "processing", dot: "bg-led-processing" },
  { id: "approval", dot: "bg-led-approval" },
  { id: "error", dot: "bg-led-error" },
  { id: "resting", dot: "bg-led-resting/60" },
];

interface Kinds { human: boolean; ai: boolean; automation: boolean; coordinator: boolean }

function Legend({ kinds, lead }: { kinds: Kinds; lead: boolean }) {
  const digital = kinds.ai || kinds.automation || kinds.coordinator;
  const icons: { id: "ai" | "automation" | "coordinator"; Icon: LucideIcon }[] = [
    { id: "ai" as const, Icon: Sparkle },
    { id: "automation" as const, Icon: Cog },
    { id: "coordinator" as const, Icon: Network },
  ].filter((i) => kinds[i.id]);
  return (
    <ul
      aria-label={t(MSG.legend)}
      data-testid="pod-legend"
      className="glass pointer-events-auto m-0 flex h-[28px] w-fit max-w-full list-none items-center gap-2.5 overflow-hidden whitespace-nowrap rounded-xl px-2.5 text-[11px] text-ink-2"
    >
      {digital && (
        <li data-legend="led" className="flex items-center gap-1.5">
          <span className="text-ink">{t(MSG.led)}</span>
          {LED_KEY.map((k) => (
            <span key={k.id} data-led={k.id} className="flex items-center gap-1">
              <Dot className={k.dot} />
              {t(MSG[k.id])}
            </span>
          ))}
        </li>
      )}
      {icons.length > 0 && (
        <li data-legend="role" className="flex items-center gap-1.5 border-l border-line pl-2.5">
          <span className="text-ink">{t(MSG.role)}</span>
          {icons.map(({ id, Icon }) => (
            <span key={id} data-legend={id} className="flex items-center gap-1">
              <Icon aria-hidden className="h-3 w-3 shrink-0 text-ink" strokeWidth={2.25} />
              {t(MSG[id])}
            </span>
          ))}
        </li>
      )}
      {kinds.human && <li data-legend="human" className="flex items-center gap-1.5 border-l border-line pl-2.5"><Dot className="bg-human" />{t(MSG.human)}</li>}
      {lead && <li data-legend="lead" className="border-l border-line pl-2.5 text-ink">{t(MSG.lead)}</li>}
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
  const missions = useStore((s) => s.missions);
  const inset = useStore(rightInset);
  const pods = useMemo(() => podsOf(workers, humans), [workers, humans]);
  // The role on the shoulder, as figureProfileRole.roleOf reads it: a coordinator opens and closes a mission.
  const kinds = useMemo<Kinds>(() => {
    const coordinators = coordinatorsOf(missions);
    const role = (w: (typeof workers)[number]) => (coordinators.has(w.instanceOf ?? w.id) ? "coordinator" : w.kind);
    return { human: humans.length > 0, ai: workers.some((w) => role(w) === "ai"), automation: workers.some((w) => role(w) === "automation"), coordinator: workers.some((w) => role(w) === "coordinator") };
  }, [workers, humans, missions]);
  return (
    <div
      data-testid="pod-strip"
      className="pointer-events-none absolute flex"
      style={{ left: MARGIN, top: TOP_BAND_BOTTOM, right: inset, height: BAND_GAP + PODS_BAND_H, paddingTop: BAND_GAP }}
    >
      <div className="flex min-w-0 max-w-full flex-col items-start gap-1">
        <Legend kinds={kinds} lead={pods.length > 0} />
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
