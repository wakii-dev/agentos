/** Five transparent ratio bars (raw ÷ roster max) — methodology stated inline, no opaque score. */
import { useMemo } from "react";
import type { Worker } from "@/domain/types";
import { COMMON, fmt, t } from "@/i18n";
import { dimensionsOf } from "./economyModel";
import { Section } from "./Section";
import { PROFILE_MSG as MSG } from "./messages";

export function DimensionBars({ worker, roster }: { worker: Worker; roster: readonly Worker[] }) {
  const dims = useMemo(() => dimensionsOf(worker, roster), [worker, roster]);
  return (
    <Section title={t(MSG.dimensions)} hint={t(MSG.dimHint)} testId="dimension-bars">
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {dims.map((d) => {
          const pct = d.ratio === null ? 0 : Math.round(d.ratio * 100);
          return (
            <li key={d.id} className="flex flex-col gap-1">
              <div className="flex items-baseline justify-between gap-2 text-xs">
                <span className="font-medium text-ink">
                  {t(d.label)} <span className="font-normal text-muted">· {t(d.rawLabel)}</span>
                </span>
                <span className="tabular-nums text-ink-2">
                  {d.raw === null ? t(COMMON.na) : d.format(d.raw)}
                  <span className="text-muted"> · {d.ratio === null ? t(COMMON.na) : fmt.pct(d.ratio, 0)}</span>
                </span>
              </div>
              <div
                role="meter"
                aria-label={t(d.label)}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={pct}
                aria-valuetext={d.ratio === null ? t(COMMON.na) : fmt.pct(d.ratio, 0)}
                className="h-1.5 w-full overflow-hidden rounded-full bg-card-2"
              >
                <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
              </div>
            </li>
          );
        })}
      </ul>
    </Section>
  );
}
