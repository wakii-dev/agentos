/**
 * One-click questions in the composer (R-19): the catalogue's sample questions, asked as they are. The
 * executive does not have to know what can be asked: the common questions are right there.
 */
import { t, useLocale } from "@/i18n";
import { QUICK_QUESTIONS, sampleQuestion } from "@/engine/ask";
import { ASK_UI } from "./messages";

export function AskQuick({ onAsk }: { onAsk: (text: string) => void }) {
  useLocale();
  return (
    <>
      <div className="mt-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">{t(ASK_UI.quick)}</div>
      <ul className="mt-1.5 flex flex-wrap gap-1.5" aria-label={t(ASK_UI.quick)}>
        {QUICK_QUESTIONS.map((intent) => {
          const q = t(sampleQuestion(intent));
          return (
            <li key={intent}>
              <button
                type="button" onClick={() => onAsk(q)} data-testid={`ask-quick-${intent}`}
                className="rounded-full border border-line-soft px-2.5 py-1 text-xs font-medium text-ink-2 transition hover:border-accent/60 hover:bg-card-2 hover:text-ink"
              >
                {q}
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}
