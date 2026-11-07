/** Economy: tokens · digital salary · value/ROI · 5 dimensions · digital trust · model mix + mission-time tokens. */
import { useMemo } from "react";
import { useStore } from "@/engine/store";
import type { Worker } from "@/domain/types";
import { economyOf } from "./economyModel";
import { DimensionBars } from "./DimensionBars";
import { ModelMix, SalaryBreakdown, TokenEconomics } from "./EconomySections";
import { TrustSection } from "./TrustSection";

export function EconomyTab({ worker }: { worker: Worker }) {
  const roster = useStore((s) => s.workers);
  const missionTokens = useStore((s) => s.snapshot.tokensByWorker[worker.id]);
  const missionCostUsd = useStore((s) => s.snapshot.llmCostByWorker[worker.id] ?? 0);
  const e = useMemo(() => economyOf(worker), [worker]);
  return (
    <div className="flex flex-col gap-5" data-testid="tab-economy">
      <TokenEconomics worker={worker} e={e} />
      <SalaryBreakdown worker={worker} e={e} />
      <DimensionBars worker={worker} roster={roster} />
      <TrustSection worker={worker} />
      <ModelMix worker={worker} missionTokens={missionTokens} missionCostUsd={missionCostUsd} />
    </div>
  );
}
