/**
 * Token Intelligence (meta-prompt §12): period view (roster stats) vs the current mission. Each scope
 * leads with one chart; breakdowns and the plain-language cost rules sit one click below.
 */
import { useState } from "react";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { DemoBadge, Panel, Tabs } from "@/ui/common";
import { useWorkforceEconomy } from "@/ui/economy/useWorkforceEconomy";
import { LiveTokenTotals } from "@/ui/economy/LiveNotice";
import { PeriodView } from "@/ui/tokens/PeriodView";
import { MissionView } from "@/ui/tokens/MissionView";
import { TOK } from "@/ui/tokens/messages";

type Scope = "period" | "mission";

export function TokenIntelligencePanel() {
  useLocale();
  const wf = useWorkforceEconomy();
  const demo = useStore((s) => s.mode === "demo");
  const [scope, setScope] = useState<Scope>("period");
  return (
    <Panel title={t(TOK.title)} actions={demo || scope === "mission" ? <DemoBadge /> : undefined} testId="token-intelligence-panel">
      <Tabs<Scope> value={scope} onChange={setScope} label={t(TOK.tabsLabel)} items={[{ id: "period", label: TOK.tabPeriod }, { id: "mission", label: TOK.tabMission }]} />
      <div className="mt-3">
        {scope === "mission" ? <MissionView /> : demo ? <PeriodView wf={wf} /> : <LiveTokenTotals />}
      </div>
    </Panel>
  );
}
