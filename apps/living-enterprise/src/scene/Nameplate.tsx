/**
 * DOM tags above people (owner 2026-11-07, R6-2: small tags, info on hover): a compact one-line tag
 * (status dot + name, ~11.5 px, the whole name on one line, never truncated) for whoever `display.names` and the projector's
 * `tagKind` say, the LED info card (NameplateLed.tsx) for the person under the pointer, and speech
 * bubbles in dark glass whenever someone speaks. Tokens only. Rendered as ONE React layer beside the canvas (`Nameplates`, inside the office
 * wrapper) and positioned every frame by `NameplateProjector` (NameplateProjector.tsx, inside the
 * Canvas), which projects each live head anchor and writes `transform` on the registered card — no
 * per-plate React roots (drei <Html> creates one root per element and unmounts it synchronously,
 * which React 19 StrictMode reports as an error). The layer is pointer-transparent (`.nameplate`)
 * so orbiting still works; cards (`.nameplate-hit`) select on click. A speech bubble's tail follows
 * the speaker's head (`--tail-x`, `data-tail`); the follow beat's subject is lit (`data-follow`).
 */
import clsx from "clsx";
import type { WorkerKind, WorkerState } from "@/domain/types";
import { useStore } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
import { KIND_LABEL, STATE_LABEL, STATE_TONE } from "@/ui/labels";
import { hoverEnter, hoverLeave } from "./NameplateHover";
import { LedCard } from "./NameplateLed";
import { PodBanner } from "./PodBanner";
import { usePods } from "./pods";
import { displayName, isHuman, usePeople, type Person } from "./people";
import { speechOf } from "./packets/speech";
import { landingAt } from "./streams";
import { useIsHovered, useIsSelected, useWorkerState } from "./useSceneState";

const MSG = defineMessages({ staff: { vi: "Nhân viên", en: "Staff" } });


/** Card elements by worker id — written by ref callbacks, read by the projector each frame. */
export const cards = new Map<string, HTMLDivElement>();

/** Literal class strings so Tailwind can see them (tokens from styles.css). */
const DOT_CLASS: Record<(typeof STATE_TONE)[WorkerState], string> = {
  ok: "bg-status-ok",
  warn: "bg-status-warn",
  err: "bg-status-err",
  info: "bg-status-info",
  idle: "bg-status-idle",
  offline: "bg-status-offline",
  ai: "bg-ai",
};
// A kind not known (Live) takes the neutral "no data" token, never one of the two kinds' colours.
const KIND_DOT: Record<WorkerKind | "human", string> = { ai: "bg-ai", automation: "bg-automation", human: "bg-human", unknown: "bg-xray-na" };
const EDGE: Record<WorkerKind | "human", string> = { ai: "var(--color-ai)", automation: "var(--color-automation)", human: "var(--color-human)", unknown: "var(--color-xray-na)" };

function NameplateCard({ worker }: { worker: Person }) {
  useLocale();
  const state = useWorkerState(worker.id);
  const selected = useIsSelected(worker.id);
  const hovered = useIsHovered(worker.id);
  const tone = STATE_TONE[state];
  const human = isHuman(worker);
  const name = displayName(worker);
  // An encounter line, else a mission handoff line: the same answer the projector lays out.
  const speech = useStore((s) => speechOf(s, worker.id));
  // A handoff has just landed on this person: the tag flashes with it.
  const landing = useStore((s) => landingAt(s, worker.id) > 0);
  const kind = human ? "human" : worker.kind;
  return (
    <div
      ref={(el) => { if (el) cards.set(worker.id, el); else cards.delete(worker.id); }}
      data-testid={`nameplate-${worker.id}`}
      data-landing={landing ? "true" : undefined}
      data-kind={kind}
      role="button"
      tabIndex={-1}
      title={`${name} · ${human ? t(MSG.staff) : `${t(worker.role)} · ${t(KIND_LABEL[worker.kind])}`} · ${t(STATE_LABEL[state])}`}
      style={{ visibility: "hidden", ["--edge" as string]: EDGE[kind] }}
      onClick={(e) => { e.stopPropagation(); useStore.getState().focusWorker(worker.id); }}
      onPointerEnter={() => hoverEnter(worker.id)}
      onPointerLeave={() => hoverLeave(worker.id)}
      className={clsx(
        "nameplate-hit group absolute left-0 top-0 flex w-max origin-top-left flex-col whitespace-normal text-left will-change-transform",
        speech
          ? "max-w-[260px] gap-0.5 rounded-2xl border border-line-soft bg-bg-2/90 px-3 py-2 shadow-float backdrop-blur-md"
          : "whitespace-nowrap rounded-full border border-line-soft bg-bg/70 px-2 py-0.5 backdrop-blur-sm",
        selected && "border-accent",
        hovered && !selected && "border-line-strong",
        landing && !speech && "border-accent shadow-[var(--shadow-glow-ai)]",
        // The camera follows this person: their tag is the brightest thing on the stage.
        !speech && "data-[follow=true]:border-accent data-[follow=true]:shadow-[var(--shadow-glow-ai)]",
        state === "OFFLINE" && !selected && "opacity-70",
      )}
    >
      {speech ? (
        <>
          <p data-testid={`speech-${worker.id}`} className="m-0 text-[13px] font-medium leading-[18px] text-ink">{t(speech)}</p>
          <span className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-muted">
            <span aria-hidden className={clsx("h-1.5 w-1.5 rounded-full", KIND_DOT[kind])} />
            {name}
          </span>
          {/* The tail: under the bubble pointing down at the speaker, or on top pointing up when the bubble sits below them. */}
          <span aria-hidden data-testid={`speech-tail-${worker.id}`} style={{ left: "var(--tail-x, 50%)" }} className="absolute -bottom-1.5 h-3 w-3 -translate-x-1/2 rotate-45 border-b border-r border-line-soft bg-bg-2 group-data-[tail=up]:-top-1.5 group-data-[tail=up]:bottom-auto group-data-[tail=up]:border-b-0 group-data-[tail=up]:border-r-0 group-data-[tail=up]:border-l group-data-[tail=up]:border-t" />
        </>
      ) : (
        <span className="flex items-center gap-1.5">
          <span aria-hidden className={clsx("h-1.5 w-1.5 shrink-0 rounded-full", DOT_CLASS[tone])} />
          {/* The whole name, never cut (Gate 6B blind review: "An Kiểm Tra KênhTích…" read as broken). */}
          <span className="text-[11.5px] font-medium leading-4 text-ink">{name}</span>
        </span>
      )}
    </div>
  );
}

/** DOM layer — mount beside the <Canvas> inside the office wrapper. Always on: speech bubbles and the LED card live here whatever `display.names` says. */
export function Nameplates() {
  const workers = usePeople();
  const pods = usePods();
  const teams = useStore((s) => s.display.teams);
  const departments = useStore((s) => s.departments);
  return (
    <div data-testid="nameplate-layer" className="nameplate absolute inset-0 z-20 overflow-hidden" aria-hidden>
      {workers.map((w) => <NameplateCard key={w.id} worker={w} />)}
      {teams && pods.map((p) => <PodBanner key={p.id} pod={p} departmentName={t(departments.find((d) => d.id === p.lead.department)?.name ?? p.lead.role)} />)}
      <LedCard />
    </div>
  );
}
