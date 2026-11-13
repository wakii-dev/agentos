/**
 * Mission Control — the detail view of the commission the executive gave on the stage (meta-prompt §8):
 * what was asked, the coordinator's plan as it runs, the trace behind every figure, the results. Giving
 * a mission happens on the office floor (ui/mission/CommandBar.tsx); the button here opens that same
 * bar. Playback controls live in the bottom timeline bar.
 */
import { useState } from "react";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { DemoBadge, Panel } from "@/ui/common";
import { MissionComposer } from "@/ui/mission/MissionComposer";
import { PlanView } from "@/ui/mission/PlanView";
import { ResultsView } from "@/ui/mission/ResultsView";
import { COMMAND, MISSION } from "@/ui/mission/messages";

export function MissionControlPanel() {
  useLocale();
  const finished = useStore((s) => s.snapshot.status === "finished");
  const started = useStore((s) => s.playback !== "idle");
  const [showResults, setShowResults] = useState(false);
  return (
    <Panel title={t(MISSION.title)} subtitle={started ? t(COMMAND.detailView) : undefined} actions={<DemoBadge />} testId="mission-control">
      <MissionComposer showResults={showResults} onToggleResults={() => setShowResults((v) => !v)}>
        {(finished || (showResults && started)) && (
          <section>
            <h3 className="mb-2 text-[13px] font-semibold text-ink">{t(MISSION.results)}</h3>
            <ResultsView />
          </section>
        )}
        {started && <PlanView />}
      </MissionComposer>
    </Panel>
  );
}
