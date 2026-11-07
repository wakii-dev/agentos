/** How cost is calculated, in plain language, with the DEMO price list and the cache/reasoning counts. */
import { fmt, t } from "@/i18n";
import { MODEL_PRICING } from "@/domain/pricing";
import { Metric } from "@/ui/common";
import { Disclosure, usd } from "@/ui/charts";
import { TOK } from "./messages";

const NUM = "px-1 py-1.5 text-right tabular-nums text-ink";
const HEAD = "px-1 pb-1.5 text-right font-medium";

export function RulesPanel({ cached, reasoning, provenance, models }: { cached?: number; reasoning?: number; provenance?: "simulated" | "measured" | "estimated"; /** Only the models in use: a price list of unused models raises questions it cannot answer. */ models: readonly string[] }) {
  return (
    <Disclosure title={t(TOK.rules)} testId="token-rules">
      {cached !== undefined && (
        <div className="grid grid-cols-2 gap-1.5">
          <div className={reasoning ? undefined : "col-span-2"}><Metric size="sm" label={t(TOK.cached)} value={fmt.tokens(cached)} provenance={provenance} /></div>
          {/* Only some models report reasoning tokens: no tile, rather than an N/A that means nothing. */}
          {!!reasoning && <Metric size="sm" label={t(TOK.reasoning)} value={fmt.tokens(reasoning)} provenance={provenance} />}
        </div>
      )}
      <ul className="list-disc space-y-1 pl-4 text-[11px] leading-snug text-ink-2">
        <li>{t(TOK.rule1)}</li>
        <li>{t(TOK.rule2)}</li>
        <li>{t(TOK.rule3)}</li>
        <li>{t(TOK.rule4)}</li>
      </ul>
      <table className="w-full border-collapse text-xs">
        <caption className="sr-only">{t(TOK.rules)}</caption>
        <thead className="text-[10px] leading-tight text-muted">
          <tr>
            <th scope="col" className="px-1 pb-1.5 text-left font-medium">{t(TOK.model)}</th>
            <th scope="col" className={HEAD}>{t(TOK.inPer1M)}</th>
            <th scope="col" className={HEAD}>{t(TOK.cachedPer1M)}</th>
            <th scope="col" className={HEAD}>{t(TOK.outPer1M)}</th>
          </tr>
        </thead>
        <tbody>
          {Object.values(MODEL_PRICING).filter((m) => models.includes(m.model)).map((m) => (
            <tr key={m.model} className="border-t border-line-soft">
              <th scope="row" className="px-1 py-1.5 text-left font-normal text-ink">{m.label}<span className="block text-[10px] text-muted">{m.provider}</span></th>
              <td className={NUM}>{usd(m.inputPer1M)}</td>
              <td className={NUM}>{usd(m.cachedInputPer1M)}</td>
              <td className={NUM}>{usd(m.outputPer1M)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Disclosure>
  );
}
