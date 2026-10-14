// ── Trial step panel (Package 3A.3) ─────────────────────────────────────────
// Phase 4 of the ONE wizard workflow (recruit → propose → orchestrate → trial →
// activate), moved VERBATIM out of TeamCreation.tsx (whitespace-only re-indent).
// Presentational: every value arrives as a prop, durable trial state stays in
// `DraftState` and the run callbacks stay in useTrialOrchestration, so step 4 keeps
// consuming step 3's output and producing step 5's input exactly as before (INV-1).
import type { Dispatch, ReactNode, SetStateAction } from 'react';
import { FormattedMessage } from 'react-intl';
import { ArrowRight, Loader2, Play } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Checkbox as ShadcnCheckbox } from '@/components/ui/checkbox';
import { TrialModePicker } from './TrialModePicker';
import { TrialLiveProgress } from './TrialLiveProgress';
import { TrialResultsTable } from './TrialResultsTable';
import type { TrialLiveRow } from './useTrialOrchestration';
import type { AgentData, TrialMode, TrialResult, TrialSlice } from './draftReducer';

export interface TrialPanelProps {
  loading: boolean;
  trialMode: TrialMode;
  setTrialMode: Dispatch<SetStateAction<TrialMode>>;
  sampleAvailable: boolean;
  trialModeGreen: TrialSlice['trialModeGreen'];
  handleTrial: () => Promise<void>;
  /** The shared phase-advance handler — step 4 → step 5 (unchanged host logic). */
  goNextGated: () => void;
  trialRerunConfirmOpen: boolean;
  setTrialRerunConfirmOpen: Dispatch<SetStateAction<boolean>>;
  trialSkipConfirmThisSession: boolean;
  setTrialSkipConfirmThisSession: Dispatch<SetStateAction<boolean>>;
  runTrial: (mode: TrialMode) => Promise<void>;
  showLiveTrial: boolean;
  liveTrialRows: TrialLiveRow[];
  trialResults: TrialResult[];
  agents: AgentData[];
  trialBatchByName: Map<string, { batch: number; concurrent: boolean }>;
  onOpenSpec: (agent: AgentData, trigger: HTMLElement) => void;
  onBindSession: (agentId: string | undefined) => void;
  /** The shared teaching-gate notice, built by the host exactly as before. */
  gateNotice: ReactNode;
}

export function TrialPanel({
  loading,
  trialMode,
  setTrialMode,
  sampleAvailable,
  trialModeGreen,
  handleTrial,
  goNextGated,
  trialRerunConfirmOpen,
  setTrialRerunConfirmOpen,
  trialSkipConfirmThisSession,
  setTrialSkipConfirmThisSession,
  runTrial,
  showLiveTrial,
  liveTrialRows,
  trialResults,
  agents,
  trialBatchByName,
  onOpenSpec,
  onBindSession,
  gateNotice,
}: TrialPanelProps) {
  return (
    <section aria-labelledby="trial-heading">
      <h2 id="trial-heading" className="text-lg font-medium mb-3"><FormattedMessage id="team_creation.trial.title" /></h2>

      <TrialModePicker
        trialMode={trialMode}
        setTrialMode={setTrialMode}
        loading={loading}
        sampleAvailable={sampleAvailable}
        trialModeGreen={trialModeGreen}
      />

      <div className="flex items-center gap-2">
        <Button data-testid="trial-run-button" onClick={handleTrial} disabled={loading}>
          {loading ? (
            <><Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden="true" />
              <FormattedMessage id="team_creation.loading.trial" /></>
          ) : (
            <><Play className="h-4 w-4 mr-1" />
              <FormattedMessage id={trialMode === 'sample' ? 'team_creation.trial.run_sample' : 'team_creation.trial.run_real'} />
            </>
          )}
        </Button>
        <Button data-testid="trial-next" onClick={goNextGated}><FormattedMessage id="team_creation.next" /> <ArrowRight className="ml-1 h-4 w-4" /></Button>
      </div>

      {/* R-07/T-10: re-run confirm (inline, accessible, allows opt-out per session) */}
      {trialRerunConfirmOpen && (
        <div
          data-testid="trial-rerun-confirm"
          role="alertdialog"
          aria-labelledby="trial-rerun-confirm-msg"
          className="mt-3 rounded-md border border-line-soft bg-paper p-3 max-w-md space-y-2"
        >
          <p id="trial-rerun-confirm-msg" className="text-sm text-ink">
            <FormattedMessage id="team_creation.trial.rerun_confirm" />
          </p>
          <label htmlFor="trial-rerun-skip-confirm" className="flex items-center gap-2 text-xs text-muted-foreground">
            <ShadcnCheckbox
              id="trial-rerun-skip-confirm"
              checked={trialSkipConfirmThisSession}
              onCheckedChange={(v) => setTrialSkipConfirmThisSession(!!v)}
            />
            <FormattedMessage id="team_creation.trial.rerun_dont_ask" />
          </label>
          <div className="flex gap-2">
            <Button
              data-testid="trial-rerun-confirm-yes"
              size="sm"
              disabled={loading}
              onClick={() => { setTrialRerunConfirmOpen(false); void runTrial(trialMode); }}
            >
              <FormattedMessage id="team_creation.trial.run" />
            </Button>
            <Button
              data-testid="trial-rerun-confirm-no"
              size="sm"
              variant="ghost"
              onClick={() => setTrialRerunConfirmOpen(false)}
            >
              <FormattedMessage id="directive_panel.discard" defaultMessage="Bỏ" />
            </Button>
          </div>
        </div>
      )}
      <TrialLiveProgress showLiveTrial={showLiveTrial} liveTrialRows={liveTrialRows} />
      <TrialResultsTable
        trialResults={trialResults}
        showLiveTrial={showLiveTrial}
        agents={agents}
        trialBatchByName={trialBatchByName}
        onOpenSpec={onOpenSpec}
        onBindSession={onBindSession}
      />
      {gateNotice}
    </section>
  );
}
