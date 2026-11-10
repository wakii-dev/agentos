/**
 * Evidence of work: one card per step that ran, in order, with the worker, what the step put out,
 * tokens and time. Every card is on screen when they fit: as many equal columns as the width allows
 * (useColumns), and on a tall stage two rows of them (evidenceLayout), so a six-step mission shows
 * all six at 1440×900. Only more cards than that page: one row snapping by whole cards, reached with
 * ‹ ›, the last visible card never cut by the edge. No edge fade: a faded whole card read as a cropped
 * one in review. A card opens that worker's profile (the drawer sits above the reveal).
 */
import { useEffect, type ReactNode } from "react";
import clsx from "clsx";
import { Check, ChevronLeft, ChevronRight, OctagonX, ShieldCheck, Timer } from "lucide-react";
import { useStore } from "@/engine/store";
import type { Worker } from "@/domain/types";
import { fmt, t, useLocale } from "@/i18n";
import { IconButton } from "@/ui/common";
import { AvatarDisc } from "../AvatarDisc";
import { useColumns } from "../useColumns";
import { useScrollFade } from "../useScrollFade";
import { useTallStage } from "../useTallStage";
import { evidenceLayout } from "./evidenceLayout";
import { REVEAL_MSG as MSG } from "./messages";
import type { EvidenceCard } from "./revealModel";

/** Narrowest a card may be: a long name wraps, it never squeezes. */
export const CARD_MIN_W = 224;
export const CARD_GAP = 8;
/** The most a card lists, the latest kept: three, since a step can end on three decisions (with two, the film's card lost decision 1). */
const MAX_OUTPUT_LINES = 3;

function StatusMark({ status }: { status: EvidenceCard["status"] }) {
  if (status === "succeeded") return <span className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-status-ok"><Check aria-hidden className="h-3 w-3" />{t(MSG.statusSucceeded)}</span>;
  if (status === "failed") return <span className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-status-err"><OctagonX aria-hidden className="h-3 w-3" />{t(MSG.statusFailed)}</span>;
  return <span className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-status-warn"><Timer aria-hidden className="h-3 w-3" />{t(MSG.statusRunning)}</span>;
}

function Card({ card, worker, width, onOpen }: { card: EvidenceCard; worker: Worker | undefined; width: number; onOpen: (workerId: string) => void }) {
  const name = worker?.name ?? card.workerId;
  // The card shows the worker's own name; which parallel run did it is in the accessible name and on the profile it opens.
  const shown = worker?.baseName ?? name;
  const outputs = card.outputs.slice(-MAX_OUTPUT_LINES);
  return (
    <li className="shrink-0 [scroll-snap-align:start]" style={{ width }}>
      <button
        type="button"
        data-testid={`evidence-${card.stepId}`}
        data-status={card.status}
        aria-label={t(MSG.openProfile, { name })}
        onClick={() => onOpen(card.workerId)}
        className={clsx(
          "flex h-full w-full flex-col gap-1 rounded-xl border p-2.5 text-left transition-colors hover:bg-card-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent",
          card.status === "failed" ? "border-status-err/50 bg-status-err-bg/40" : "border-line bg-card-2/40",
        )}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] uppercase tracking-wide text-muted">{t(MSG.stepN, { i: card.index + 1 })}</span>
          <StatusMark status={card.status} />
        </div>
        <div className="flex items-start gap-2">
          {worker && <AvatarDisc name={worker.name} kind={worker.kind} look={worker.look} size="sm" glow={false} />}
          <span className="min-w-0">
            <span title={name} className="block break-words text-xs font-semibold leading-tight text-ink">{shown}</span>
            <span className="block text-[11px] leading-tight text-ink-2">{t(card.name)}</span>
          </span>
        </div>
        <ul className="m-0 flex min-h-[16px] flex-1 list-none flex-col gap-0.5 p-0 text-[11px] leading-4 text-ink-2">
          {card.status === "failed" && card.error
            ? <li className="line-clamp-2 text-status-err">{t(card.error)}</li>
            : outputs.length === 0
              ? <li className="text-muted">{t(MSG.noOutput)}</li>
              : outputs.map((o, i) => <li key={i} className="line-clamp-2 break-words">{t(o)}</li>)}
          {card.approvedBy && (
            <li className="flex items-center gap-1 text-[10px] leading-3 text-human">
              <ShieldCheck aria-hidden className="h-3 w-3 shrink-0" />
              {t(MSG.approvedBy)} {card.approvedBy}
            </li>
          )}
        </ul>
        {/* Footers line up across cards: the row stretches every card to the tallest, and this sits at the bottom. */}
        <div className="flex items-center justify-between gap-2 border-t border-line-soft pt-1.5 text-[10px] tabular-nums text-muted">
          <span>{t(MSG.tokens)} <span className="text-ink-2">{fmt.tokens(card.tokens)}</span></span>
          <span>{t(MSG.duration)} <span className="text-ink-2">{card.durationMs === null ? "—" : fmt.duration(card.durationMs)}</span></span>
        </div>
      </button>
    </li>
  );
}

/** Only the scroll edges are read from it (for ‹ › and the count); its fade mask is not applied. */
const NO_FADE_PX = 0;

/**
 * `action` sits in the header row (the way on, "Tiếp tục"), so the strip and the button share one line
 * of height. `focusStepId` is brought into view on mount: a stopped run opens on the step that failed.
 */
export function EvidenceStrip({ cards, action, focusStepId, runMs }: { cards: EvidenceCard[]; action?: ReactNode; focusStepId?: string | null; /** Start to end of the run (missionStatus.missionRunMs). */ runMs?: number }) {
  useLocale();
  const workers = useStore((s) => s.workers);
  const selectWorker = useStore((s) => s.selectWorker);
  const { ref, edges } = useScrollFade<HTMLDivElement>("x", NO_FADE_PX);
  const { ref: measureRef, columns } = useColumns<HTMLDivElement>(CARD_MIN_W, CARD_GAP);
  const tall = useTallStage();
  const layout = evidenceLayout(cards.length, columns.available, CARD_MIN_W, CARD_GAP, tall ? 2 : 1);
  const stride = layout.width + CARD_GAP;
  useEffect(() => {
    const scroller = ref.current;
    if (!scroller || !focusStepId || !layout.paged) return;
    const card = scroller.querySelector<HTMLElement>(`[data-testid="evidence-${focusStepId}"]`);
    if (!card) return;
    // Scroll the row only (never the page), by whole cards, so the failed card is the last whole one in view.
    const index = Math.round(card.offsetLeft / stride);
    scroller.scrollLeft = Math.max(0, index - layout.columns + 1) * stride;
  }, [ref, focusStepId, cards.length, stride, layout.columns, layout.paged]);
  const scrollBy = (dir: 1 | -1) => ref.current?.scrollBy({ left: dir * stride, behavior: "smooth" });
  const overflowing = layout.paged && (edges.start || edges.end);
  return (
    <section aria-label={t(MSG.evidence)} data-testid="reveal-evidence" className="min-w-0">
      <header className="mb-2 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <h3 className="m-0 whitespace-nowrap text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-2">{t(MSG.evidence)}</h3>
          <span className="whitespace-nowrap text-[10px] tabular-nums text-muted">{t(MSG.evidenceCount, { n: cards.length })}</span>
          {runMs !== undefined && <span data-testid="reveal-run-time" className="truncate text-[10px] tabular-nums text-muted">{t(MSG.runTime, { run: fmt.duration(runMs), work: fmt.duration(cards.reduce((a, c) => a + (c.durationMs ?? 0), 0)) })}</span>}
          {/* More cards than the row shows: the way to them is visible, not a hidden scrollbar. */}
          {overflowing && (
            <span data-testid="reveal-scroll-controls" className="ml-1 flex items-center">
              <IconButton label={t(MSG.scrollBack)} onClick={() => scrollBy(-1)} disabled={!edges.start} className="h-6 w-6"><ChevronLeft aria-hidden className="h-3.5 w-3.5" /></IconButton>
              <IconButton label={t(MSG.scrollForward)} onClick={() => scrollBy(1)} disabled={!edges.end} className="h-6 w-6"><ChevronRight aria-hidden className="h-3.5 w-3.5" /></IconButton>
            </span>
          )}
        </div>
        {action}
      </header>
      {/* The measured box has no scrollbar and no mask: the width every card is cut from. */}
      <div ref={measureRef} data-testid="reveal-evidence-row" data-columns={layout.columns} data-rows={layout.rows} data-paged={layout.paged ? "true" : "false"} className="min-w-0">
        <div ref={ref} data-testid="reveal-evidence-scroller" className={clsx("scroll-thin pb-0.5", layout.paged ? "overflow-x-auto [scroll-snap-type:x_mandatory]" : "overflow-hidden")}>
          <ol
            className={clsx("m-0 list-none p-0", layout.rows === 2 ? "grid items-stretch" : "flex w-max items-stretch")}
            style={layout.rows === 2 ? { gap: CARD_GAP, gridTemplateColumns: `repeat(${layout.columns}, ${layout.width}px)` } : { gap: CARD_GAP }}
          >
            {cards.map((card) => <Card key={card.stepId} card={card} worker={workers.find((w) => w.id === card.workerId)} width={layout.width} onOpen={selectWorker} />)}
          </ol>
        </div>
      </div>
    </section>
  );
}
