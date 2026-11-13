/**
 * The command moment: the executive gives a mission over the office, typed or spoken, and Demo Mode maps
 * its words to the closest scripted scenario (scenarioMatch) and says so. Opened for asking (the "ask" face,
 * from the "Thêm" menu: Ask-and-fly is a secondary feature since the owner's 2026-11-08 decision), the same
 * field takes a question or a mission (spec R-19): a question is answered over the office and the camera
 * flies to the answer (engine/ask). Live Mode only asks, whichever face opened it. Modal while open: focus trapped, Esc closes. A draft
 * another writer put in the store (Mission Control, the show) arrives through `commandBar.draft`; during
 * the show it is typed out, so the audience sees the words being given.
 */
import { missionRunMs } from "@/ui/shell/missionStatus";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion } from "motion/react";
import { Mic, MicOff, MessageCircleQuestionMark, PauseCircle, Send, X } from "lucide-react";
import clsx from "clsx";
import { COMMON, fmt, t, useLocale } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { ask, askOnlyHere, closeAnswer, routeOf, type AskRoute } from "@/engine/ask";
import { ASK } from "@/engine/ask/messages";
import { DEPARTMENT_BY_ID } from "@/demo/departments";
import { Button, Chip, DemoBadge, IconButton, Kbd } from "@/ui/common";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { useFocusTrap } from "@/ui/shell/useFocusTrap";
import { AskQuick } from "./AskQuick";
import { matchScenario } from "./scenarioMatch";
import { useSpeechInput } from "./useSpeechInput";
import { useReduced } from "./useCommissionSequence";
import { ASK_UI, COMMAND, MISSION } from "./messages";

/** The work face never reads the words as a question. */
const WORK: AskRoute = { kind: "mission" };

/** Characters per second when the show types a draft. */
export const TYPEWRITER_CPS = 28;

/**
 * How many characters are typed after `elapsedMs` (pure): wall-clock, so a late or skipped tick
 * (a slow frame, a busy main thread) never stretches the typing — it catches up on the next one.
 */
export function typedLength(elapsedMs: number, length: number, cps: number = TYPEWRITER_CPS): number {
  return Math.max(0, Math.min(length, Math.floor((elapsedMs * cps) / 1000)));
}

/** A draft put in the store appears: whole at once unless `animate`, then typed at TYPEWRITER_CPS. An empty draft leaves the text alone. */
export function useTypewriter(target: string, seq: number, animate: boolean, onChange: (text: string) => void): void {
  useEffect(() => {
    if (seq === 0 || !target) return;
    if (!animate) { onChange(target); return; }
    const start = Date.now();
    let shown = 0;
    onChange("");
    const id = window.setInterval(() => {
      const n = typedLength(Date.now() - start, target.length);
      if (n !== shown) { shown = n; onChange(target.slice(0, n)); }
      if (n >= target.length) window.clearInterval(id);
    }, 1000 / TYPEWRITER_CPS);
    return () => window.clearInterval(id);
    // `onChange` is a state setter: stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target, seq, animate]);
}

export function CommandComposer() {
  const locale = useLocale();
  const reduced = useReduced();
  const ref = useRef<HTMLDivElement>(null);
  const missions = useStore((s) => s.missions);
  const workers = useStore((s) => s.workers);
  const live = useStore((s) => s.mode === "live");
  // The ask face reads a question or a mission; the work face only missions; Live Mode only asks, whichever face opened it.
  const asking = useStore((s) => s.commandBar.face === "ask") || live;
  const current = useStore(selectMission);
  const draft = useStore((s) => s.commandBar.draft);
  const seq = useStore((s) => s.commandBar.seq);
  const presenting = useStore((s) => s.presentation.active);
  // The attract loop is held behind the composer: say so, where the executive is looking.
  const held = useStore((s) => s.commandBar.heldPlayback !== null);
  const giveMission = useStore((s) => s.giveMission);
  const close = useStore((s) => s.closeCommandBar);
  // Asking starts from an empty field, for a question; giving work from the selected scenario's words.
  const [text, setText] = useState(() => draft || (asking ? "" : t(current.prompt)));
  useTypewriter(draft, seq, presenting && !reduced, setText);
  const speech = useSpeechInput(setText);
  const match = useMemo(() => matchScenario(text, missions, current), [text, missions, current]);
  const route = useMemo((): AskRoute => (asking ? routeOf({ workers, missions }, text) : WORK), [asking, text, workers, missions]);
  const question = route.kind === "question";
  const matched = t(match.mission.title);
  const onClose = useCallback(() => close(), [close]);
  const title = live ? COMMAND.composerTitleLive : asking ? COMMAND.composerTitle : COMMAND.composerTitleWork;
  const lead = live ? COMMAND.composerLeadLive : asking ? COMMAND.composerLead : COMMAND.composerLeadWork;
  useFocusTrap(ref, true, onClose);
  // Locale flips: a template's text follows, free text stays the executive's.
  useEffect(() => { setText((prev) => { const tpl = missions.find((m) => m.prompt.vi === prev || m.prompt.en === prev); return tpl ? t(tpl.prompt) : prev; }); }, [locale, missions]);

  /** A question is answered over the office; a mission goes to the team (Demo); Live only asks. */
  const submit = (words: string) => {
    const typed = words.trim();
    const r = !asking ? WORK : words === text ? route : routeOf({ workers, missions }, typed);
    if (r.kind === "question" || live) {
      if (!typed) return;
      close();
      if (r.kind === "question") ask(typed);
      else askOnlyHere(typed);
      return;
    }
    closeAnswer();
    giveMission(match.mission.id, match.kind === "template" || !typed ? t(match.mission.prompt) : typed);
  };
  const start = () => submit(text);
  const mapping = question
    ? t(route.intent ? ASK_UI.routeQuestion : ASK_UI.routeQuestionUnknown)
    : live
      ? t(ASK.liveAskOnly)
      : match.kind === "template"
        ? t(MISSION.scenarioTemplate, { title: matched })
        : match.kind === "keywords"
          ? t(MISSION.scenarioKeywords, { words: match.words.slice(0, 4).join(", "), title: matched })
          : t(MISSION.scenarioNone, { title: matched });

  return (
    <motion.div
      ref={ref}
      role="dialog"
      aria-modal="true"
      aria-label={t(title)}
      data-testid="command-composer"
      data-route={route.kind}
      tabIndex={-1}
      initial={reduced ? false : { opacity: 0, y: 14, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: reduced ? 0 : 0.3 }}
      className="glass-strong scroll-thin pointer-events-auto min-h-0 w-full overflow-y-auto rounded-[var(--radius-card)] px-5 py-4 outline-none"
      onKeyDown={(e) => {
        // ⌘/Ctrl+Enter anywhere; plain Enter in the field (Shift+Enter keeps a new line).
        const inField = e.target instanceof HTMLTextAreaElement;
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey || (inField && !e.shiftKey && !e.nativeEvent.isComposing))) { e.preventDefault(); start(); }
      }}
    >
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-human">{t(title)}</div>
          <p className="m-0 mt-0.5 text-[12px] leading-snug text-ink-2">{t(lead)}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {held && <Chip tone="idle" className="hidden whitespace-nowrap sm:inline-flex" testId="command-hold"><PauseCircle size={11} aria-hidden />{t(COMMAND.holdNote)}</Chip>}
          {live ? <Chip tone="ok" testId="command-live-chip">{t(COMMON.live)}</Chip> : <DemoBadge />}
          <IconButton label={t(COMMAND.close)} onClick={onClose} data-testid="command-close"><X size={16} aria-hidden /></IconButton>
        </div>
      </div>
      <div className="relative mt-3">
        <textarea
          aria-label={t(live ? ASK_UI.inputLive : asking ? ASK_UI.input : MISSION.composer)} value={text} onChange={(e) => setText(e.target.value)} rows={live ? 2 : 3} autoFocus
          placeholder={t(asking ? ASK_UI.placeholder : MISSION.composerPlaceholder)} data-testid="command-input"
          className="scroll-thin w-full resize-none rounded-xl border border-line bg-card-2 py-2.5 pl-3.5 pr-11 text-[15px] leading-relaxed text-ink placeholder:text-muted focus:border-accent"
        />
        {speech.supported && (
          <IconButton label={t(speech.listening ? MISSION.micStop : MISSION.micStart)} aria-pressed={speech.listening} onClick={speech.toggle} data-testid="command-mic" className={clsx("absolute right-2 top-2", speech.listening && "bg-status-err-bg text-status-err")}>
            {speech.listening ? <MicOff size={16} aria-hidden /> : <Mic size={16} aria-hidden />}
          </IconButton>
        )}
      </div>
      {speech.supported && <p data-testid="command-mic-note" className="m-0 mt-1 text-[11px] leading-snug text-muted">{t(MISSION.micNote)}</p>}
      {speech.error && <p role="status" className="m-0 mt-1 text-[11px] leading-snug text-status-warn">{t(MISSION.micError, { error: speech.error })}</p>}
      <p data-testid="scenario-map" className={clsx("m-0 mt-1.5 text-[11px] leading-snug", question || match.kind === "template" ? "text-muted" : "text-status-warn")}>{mapping}</p>

      {asking && <AskQuick onAsk={submit} />}
      {!live && (
        <>
          <div className="mt-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{t(COMMAND.templates)}</div>
          <ul className="mt-1.5 flex flex-wrap gap-1.5" aria-label={t(MISSION.templates)}>
            {missions.map((m) => {
              const active = !question && m.id === match.mission.id;
              return (
                <li key={m.id}>
                  <button
                    type="button" aria-pressed={active} onClick={() => setText(t(m.prompt))} data-testid={`command-template-${m.id}`}
                    title={`${t(m.prompt)} · ${fmt.duration(missionRunMs(m))} · ${t(MISSION.stepsCount, { n: m.steps.length })}`}
                    className={clsx("flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition hover:bg-card-2", active ? "border-accent/60 bg-accent-soft text-ink" : "border-line-soft text-ink-2")}
                  >
                    <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ background: DEPARTMENT_BY_ID[m.department].color }} />
                    <span className="sr-only">{t(DEPARTMENT_SHORT[m.department])}</span>
                    {t(m.title)}
                  </button>
                </li>
              );
            })}
          </ul>
        </>
      )}

      <div className="mt-3 flex items-center justify-between gap-3">
        <p className="m-0 text-[11px] leading-snug text-muted">{t(live ? ASK_UI.liveNote : MISSION.demoNote)} <Kbd>Enter</Kbd></p>
        <Button variant="primary" size="lg" className="shrink-0 whitespace-nowrap" data-testid="command-start" onClick={start} disabled={(question || live) && !text.trim()}>
          {question || live ? <MessageCircleQuestionMark size={16} aria-hidden /> : <Send size={16} aria-hidden />}{t(question || live ? ASK_UI.ask : COMMAND.start)}
        </Button>
      </div>
    </motion.div>
  );
}
