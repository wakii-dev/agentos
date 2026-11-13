/**
 * The answer card of "Hỏi là bay tới" (R-19), low over the office where the question was typed: one big
 * figure, one or two sentences with the numbers, the "Nguồn" line with the time of the figures, and two
 * questions to ask next (three suggestions when the question was not understood). Its tag says where the
 * numbers come from: DEMO (the R6-6 switch), "theo giả định · bản n · ngày" (always on, R-32) or measured.
 * Not modal: the office stays usable behind it; Esc or the close button puts it away.
 */
import { useEffect } from "react";
import { motion } from "motion/react";
import { MessageCircleQuestionMark, X } from "lucide-react";
import { COMMON, t, useLocale, type Message } from "@/i18n";
import { useStore } from "@/engine/store";
import { ask, askAnswerOf, assumedTagMessage, closeAnswer, targetKey, type AskAnswer } from "@/engine/ask";
import { Chip, DemoBadge, IconButton } from "@/ui/common";
import { useReduced } from "./useCommissionSequence";
import { ASK_UI } from "./messages";

const VN_TIME = { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Ho_Chi_Minh" } as const;

/** The answer to show: the store's, when this module wrote it and it belongs to the mode on screen. */
export function useShownAnswer(): AskAnswer | null {
  const answer = useStore((s) => s.ask.answer);
  const mode = useStore((s) => s.mode);
  const a = askAnswerOf(answer);
  return a && a.mode === mode ? a : null;
}

function Tag({ answer }: { answer: AskAnswer }) {
  if (answer.mode === "demo") return <DemoBadge />;
  if (answer.provenance === "assumed" && answer.assumption) {
    return <Chip tone="warn" testId="ask-assumed">{t(assumedTagMessage(answer.assumption))}</Chip>;
  }
  // "Measured" only next to a measured number: an answer that is all N/A says Live, nothing more.
  const measured = Object.values(answer.numbers).some((v) => v !== null);
  return measured
    ? <Chip tone="ok" testId="ask-measured">{t(COMMON.measured)}</Chip>
    : <Chip tone="idle" testId="ask-live">{t(COMMON.live)}</Chip>;
}

function Questions({ title, items, testId }: { title: Message; items: Message[]; testId: string }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-2.5">
      <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{t(title)}</div>
      <ul className="mt-1 flex flex-wrap gap-1.5" data-testid={testId}>
        {items.map((q) => (
          <li key={q.vi}>
            <button
              type="button" onClick={() => ask(t(q))} data-testid="ask-follow"
              className="rounded-full border border-line-soft px-2.5 py-1 text-xs font-medium text-ink-2 transition hover:border-accent/60 hover:bg-card-2 hover:text-ink"
            >
              {t(q)}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function AskAnswerCard({ answer }: { answer: AskAnswer }) {
  useLocale();
  const reduced = useReduced();
  const asked = useStore((s) => s.ask.text);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.defaultPrevented) closeAnswer(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const unknown = answer.kind === "unknown";
  const time = answer.asOf > 0 ? new Intl.DateTimeFormat("en-GB", VN_TIME).format(answer.asOf) : t(COMMON.na);

  return (
    <motion.section
      role="region" aria-live="polite" aria-label={t(ASK_UI.title)}
      data-testid="ask-answer" data-ask-target={targetKey(answer.target)} data-ask-kind={answer.kind} data-provenance={answer.provenance}
      initial={reduced ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduced ? 0 : 0.25 }}
      className="glass-strong pointer-events-auto w-full rounded-[var(--radius-card)] px-4 py-3"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-human">
          <MessageCircleQuestionMark size={13} aria-hidden />{t(ASK_UI.title)}
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <Tag answer={answer} />
          <IconButton label={t(ASK_UI.close)} onClick={closeAnswer} data-testid="ask-close" className="-mr-1.5 -mt-1"><X size={15} aria-hidden /></IconButton>
        </div>
      </div>
      {asked && <p data-testid="ask-question" className="m-0 mt-0.5 text-[12px] italic leading-snug text-muted">“{asked}”</p>}
      {answer.figure && (
        <div className="mt-1.5 flex flex-wrap items-baseline gap-x-2.5">
          <span data-testid="ask-figure" className="text-[30px] font-semibold leading-none tracking-tight text-ink tabular-nums">{t(answer.figure)}</span>
          {answer.figureLabel && <span className="text-[12px] text-ink-2">{t(answer.figureLabel)}</span>}
        </div>
      )}
      <p data-testid="ask-text" className="m-0 mt-1.5 text-[14px] leading-snug text-ink">{t(answer.text)}</p>
      {!unknown && (
        <p data-testid="ask-source" title={t(ASK_UI.computed)} className="m-0 mt-1.5 text-[11px] leading-snug text-muted">
          {answer.source ? `${t(ASK_UI.source, { source: t(answer.source) })} · ` : ""}{t(ASK_UI.asOf, { time })}
        </p>
      )}
      <Questions title={unknown ? ASK_UI.suggest : ASK_UI.follow} items={answer.suggestions} testId={unknown ? "ask-suggestions" : "ask-follow-ups"} />
    </motion.section>
  );
}
