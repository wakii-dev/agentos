/**
 * Executive God Mode on the stage. One host, five faces, by store state:
 *   idle        → a "Giao việc" pill low over the office (first time: a hint), `/` or ⌘K opens it;
 *   bar open    → the composer over the office (CommandComposer): a mission; from the "Thêm" menu's
 *                 "Hỏi là bay tới" (`commandBar.face === "ask"`) a question or a mission, one field;
 *   answer      → the answer card low over the office (AskAnswerCard, R-19) while the camera flies to it;
 *   briefing…mobilizing → the coordinator's mobilisation (MobilisationSequence);
 *   running/done → a compact strip low over the office (CommissionStrip), "Đang chờ anh/chị duyệt" when held.
 * It drives the phases (useCommissionSequence) and reads the shell's geometry so it never sits under
 * the panel or the drawer. During the show it docks left, so the presentation card keeps the right
 * (useChromeRect lists `command-stage` and `command-bar` as obstacles). Owner 2026-11-08 (fewer features on the
 * main screen): the pill is for giving work, so Live Mode, which only asks, shows no pill; asking opens from the
 * "Thêm" menu (ui/shell/moreFeatures.ts), questions only, answered from real figures; no mission, nothing simulated.
 */
import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { Mic, Sparkles } from "lucide-react";
import clsx from "clsx";
import { useStore } from "@/engine/store";
import { askAnswerOf, closeAnswer } from "@/engine/ask";
import { t, useLocale } from "@/i18n";
import { Kbd } from "@/ui/common";
import { BOTTOM_INSET, commandDockBottom, PODS_BAND_H, STAGE_LEFT, TOP_BAND_BOTTOM } from "@/ui/shell/layout";
import { useLayer } from "@/ui/shell/useLayer";
import { useWalk } from "@/engine/walkStore";
import { rightInset } from "@/ui/shell/useHudSlot";
import { selectRevealOpen, useReveal } from "@/ui/shell/reveal/revealStore";
import { COMMAND_SCENE } from "@/ui/presentation/script";
import { useIntroCard } from "@/ui/introCard";
import { AskAnswerCard, useShownAnswer } from "./AskAnswer";
import { CommandComposer } from "./CommandComposer";
import { CommissionStrip } from "./CommissionStrip";
import { MobilisationSequence } from "./MobilisationSequence";
import { isSequencePhase } from "./commissionSequence";
import { useCommandShortcut } from "./useCommandShortcut";
import { useCommissionSequence, useReduced } from "./useCommissionSequence";
import { COMMAND } from "./messages";

/** The first-time hint stays this long, or until the bar opens. */
export const HINT_MS = 12_000;

function Pill({ hint }: { hint: boolean }) {
  const reduced = useReduced();
  const open = useStore((s) => s.openCommandBar);
  return (
    <motion.div
      data-testid="command-pill-wrap"
      initial={reduced ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reduced ? 0 : 0.3 }}
      className="pointer-events-auto flex flex-col items-center gap-1.5"
    >
      {hint && (
        <p data-testid="command-hint" role="note" className="glass m-0 max-w-[420px] rounded-xl px-3 py-1.5 text-center text-[12px] leading-snug text-ink-2 animate-rise">
          {t(COMMAND.pillHint)}
        </p>
      )}
      <button
        type="button"
        data-testid="command-pill"
        data-mode="demo"
        title={t(COMMAND.shortcut)}
        onClick={() => open()}
        className="glass-strong inline-flex h-11 items-center gap-2.5 rounded-full pl-4 pr-2 text-sm font-semibold text-ink transition hover:border-accent/60 hover:shadow-[var(--shadow-glow-ai)]"
      >
        <Sparkles aria-hidden className="h-4 w-4 text-human" />
        <span className="whitespace-nowrap">{t(COMMAND.pill)}</span>
        <span className="hidden items-center gap-1 text-[11px] font-normal text-muted sm:inline-flex"><Kbd>/</Kbd><Kbd>⌘K</Kbd></span>
        <span aria-hidden className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-accent text-accent-ink"><Mic className="h-3.5 w-3.5" /></span>
      </button>
    </motion.div>
  );
}

export function CommandBar() {
  useLocale();
  const ready = useStore((s) => s.intro === "done");
  const live = useStore((s) => s.mode === "live");
  const presenting = useStore((s) => s.presentation.active);
  // The show has one act for this: elsewhere the stage shows no command surface at all.
  const elsewhere = useStore((s) => s.presentation.active && s.presentation.scene !== COMMAND_SCENE);
  // Live Mode opens the bar too, for questions only (R-19): no mission is ever given there.
  const open = useStore((s) => s.commandBar.open);
  const phase = useStore((s) => s.commission.phase);
  const answer = useShownAnswer();
  // The shell's Value Reveal is the end of the story (its store is the one truth, see revealStore.ts):
  // while it is on the stage the strip's "done" face waits; it shows once the executive continues.
  const revealUp = useReveal(selectRevealOpen);
  const inset = useStore(rightInset);
  const close = useStore((s) => s.closeCommandBar);
  // The pill floats above the walk dock, which sits on the timeline when that shows (shell/layout.ts).
  const timeline = useLayer("timeline");
  // Walking, the bottom centre belongs to the walk controls: the pill steps aside until the visitor is back.
  const walking = useWalk((s) => s.mode === "walk");
  const [hint, setHint] = useState(true);
  // The X-Ray's legend sits just above the pill: the hint would cover its "Số liệu lúc".
  const xray = useStore((s) => s.xray.on);
  // The intro's closing title card sits low in the centre: the pill and its hint wait until it has gone.
  const card = useIntroCard((s) => s.shown);
  useCommissionSequence();
  useCommandShortcut(ready && !elsewhere);

  // The hint belongs to the first pill after the intro: it leaves once the bar opens, or after a while.
  useEffect(() => {
    if (!ready || !hint || card) return;
    const id = window.setTimeout(() => setHint(false), HINT_MS);
    return () => window.clearTimeout(id);
  }, [ready, hint, card]);
  useEffect(() => { if (open || phase !== "idle") setHint(false); }, [open, phase]);
  useEffect(() => { if (elsewhere) useStore.getState().closeCommandBar(); }, [elsewhere]);
  // An answer belongs to the mode it was asked in: a Demo figure never stays on screen in Live (R-28).
  const stale = useStore((s) => { const a = askAnswerOf(s.ask.answer); return a !== null && a.mode !== s.mode; });
  useEffect(() => { if (stale) closeAnswer(); }, [stale]);

  if (!ready || elsewhere) return null;
  const left = STAGE_LEFT;
  const stageFace = open ? "composer" : !live && isSequencePhase(phase) ? "mobilisation" : null;
  const dockFace = open || stageFace ? null
    : answer ? "answer"
      : !live && (phase === "running" || phase === "done") ? (revealUp ? null : "strip") : presenting || walking || live || card ? null : "pill";
  const dockTop = presenting && dockFace === "strip";
  // One scenario at a time: while the executive composes, the office and its chrome dim behind the words
  // (the store holds the attract loop meanwhile). A click beside the composer closes it. Not in the show:
  // the presentation card and the detail panel stay readable there.
  const scrim = open && !presenting;
  // Under the scrim the legend band is dimmed too, so the composer may start right below the KPI strip:
  // at 1280×720 that is the room it needs to stand whole above the timeline. The mobilisation and the
  // show keep the lower top, clear of the legend and the team chips.
  const stageTop = scrim ? TOP_BAND_BOTTOM + 10 : TOP_BAND_BOTTOM + PODS_BAND_H + 10;

  return (
    <>
      {scrim && (
        // Dim only, no backdrop blur: a full-screen backdrop-filter over the WebGL canvas cost the office
        // most of its frames while the composer was open, and stalled it ~2 s on close (measured on the
        // GPU lane, e2e/ask.spec.ts), which delayed the camera flight to an answer.
        <div
          data-testid="command-scrim"
          aria-hidden
          onClick={close}
          className="pointer-events-auto fixed inset-0 z-[25] bg-bg/60 animate-fade"
        />
      )}
      <div
        data-testid="command-stage-area"
        className={clsx("pointer-events-none fixed z-30 flex items-start", presenting ? "justify-start" : "justify-center")}
        style={{ left, right: inset, top: stageTop, bottom: BOTTOM_INSET, paddingTop: presenting ? 0 : "2vh", visibility: stageFace ? "visible" : "hidden" }}
      >
        {/* Bounded to the stage area: a long plan scrolls inside the card, it never runs under the timeline. */}
        <div data-testid="command-stage" className={clsx("flex max-h-full w-full flex-col", presenting ? "max-w-[480px]" : "max-w-[640px]")}>
          {stageFace === "composer" && <CommandComposer key="composer" />}
          {stageFace === "mobilisation" && <MobilisationSequence key="mobilisation" />}
        </div>
      </div>
      <div
        data-testid="command-dock"
        className="pointer-events-none fixed z-20 flex justify-center"
        style={dockTop
          ? { left, right: inset, top: TOP_BAND_BOTTOM + PODS_BAND_H + 10, visibility: dockFace ? "visible" : "hidden" }
          : { left, right: inset, bottom: commandDockBottom(timeline), visibility: dockFace ? "visible" : "hidden" }}
      >
        <div className="w-full max-w-[560px]">
          {dockFace === "strip" && <CommissionStrip key="strip" />}
          {dockFace === "answer" && answer && <AskAnswerCard key="answer" answer={answer} />}
          {dockFace === "pill" && <div key="pill" className="flex justify-center"><Pill hint={hint && !xray} /></div>}
        </div>
      </div>
    </>
  );
}
