// ── Activate form (Phase 5 of the ONE wizard workflow) ───────────────────────
// recruit → propose → orchestrate → trial → activate. Moved VERBATIM out of
// TeamCreation.tsx (TD-0092; whitespace-only re-indent). Presentational: every
// value arrives as a prop; durable draft state stays in `DraftState` and the ONLY
// durable write here (the workflow name) goes back through the host's dispatch-
// backed `setName` (INV-1). The activation ORCHESTRATION (requestActivate /
// handleActivate — client validation + POST /activate + dispatch + nav) STAYS in
// the host; this component only renders + invokes the passed callbacks. The three
// blocked banners + the contract-issue text reuse the shared ErrorMessage +
// phaseHelpers — no new op-chain editor is introduced (INV-2).
import type { Dispatch, MutableRefObject, SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { AlertTriangle, Zap, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Checkbox as ShadcnCheckbox } from '@/components/ui/checkbox';
import { ErrorMessage } from '@/components/composite/ErrorMessage';
import { type IntakeReadinessIssueDetail, type Unresolved } from '@/lib/api';
import { type ScheduleMode } from './ScheduleEditor';
import { type PublishGate } from './draftTrialSlice';
import { buildContractBlockedError } from './contractError';
import { ActivateConfirmModal } from './ActivateConfirmModal';

export interface ActivateFormProps {
  /** Team/workflow name (DraftState.name — the single SoT shared with recruit). */
  name: string;
  /** Host writer that dispatches SET_NAME (dispatch stays in the host, INV-1). */
  setName: (name: string) => void;
  schedule: string;
  setSchedule: Dispatch<SetStateAction<string>>;
  scheduleMode: ScheduleMode;
  setScheduleMode: Dispatch<SetStateAction<ScheduleMode>>;
  notifyOn: string[];
  setNotifyOn: Dispatch<SetStateAction<string[]>>;
  supervisor: string;
  setSupervisor: Dispatch<SetStateAction<string>>;
  /** CSV of department slugs (persisted form_draft shape) — read for the confirm summary. */
  departments: string;
  activateFieldErrors: Record<string, string>;
  setActivateFieldErrors: Dispatch<SetStateAction<Record<string, string>>>;
  loading: boolean;
  /** Open resolvable-input gaps (DraftState SoT) — count drives the blocked banner. */
  unresolved: Unresolved[];
  unresolvedBlocksActivate: boolean;
  publishGate: PublishGate;
  contractBlocksActivate: boolean;
  contractBlocking: IntakeReadinessIssueDetail[];
  activateConfirmOpen: boolean;
  setActivateConfirmOpen: Dispatch<SetStateAction<boolean>>;
  activateConfirmYesRef: MutableRefObject<HTMLButtonElement | null>;
  /** Open the confirm modal after client-side validation — host callback. */
  requestActivate: () => void;
  /** Host activation orchestration — POST /activate + dispatch + nav (INV-1). */
  handleActivate: () => Promise<void>;
}

export function ActivateForm({
  name,
  setName,
  schedule,
  setSchedule,
  scheduleMode,
  setScheduleMode,
  notifyOn,
  setNotifyOn,
  supervisor,
  setSupervisor,
  departments,
  activateFieldErrors,
  setActivateFieldErrors,
  loading,
  unresolved,
  unresolvedBlocksActivate,
  publishGate,
  contractBlocksActivate,
  contractBlocking,
  activateConfirmOpen,
  setActivateConfirmOpen,
  activateConfirmYesRef,
  requestActivate,
  handleActivate,
}: ActivateFormProps) {
  const intl = useIntl();
  return (
    <div data-testid="activate-form" className="space-y-3 max-w-md">
      <div>
        <label htmlFor="tc-workflow-name" className="text-sm font-medium">
          <FormattedMessage id="team_creation.activate.workflow_name" defaultMessage="Tên workflow" />
          <span className="text-status-err-text ml-1" aria-hidden="true">*</span>
        </label>
        <Input
          id="tc-workflow-name"
          data-testid="tc-workflow-name"
          className={`mt-1 ${activateFieldErrors.workflow_name ? 'border-status-err-text focus-visible:ring-status-err-text' : ''}`}
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            if (activateFieldErrors.workflow_name) {
              setActivateFieldErrors((prev) => { const { workflow_name: _drop, ...rest } = prev; return rest; });
            }
          }}
          aria-required="true"
          aria-invalid={!!activateFieldErrors.workflow_name}
          aria-describedby={activateFieldErrors.workflow_name ? 'tc-workflow-name-error' : undefined}
        />
        {activateFieldErrors.workflow_name && (
          <p id="tc-workflow-name-error" data-testid="tc-workflow-name-error" className="mt-1 text-xs text-status-err-text" role="alert">
            {activateFieldErrors.workflow_name === 'required'
              ? <FormattedMessage id="team_creation.activate.workflow_name.required" defaultMessage="Vui lòng nhập tên workflow" />
              : activateFieldErrors.workflow_name}
          </p>
        )}
      </div>
      {/* R-4 (Issue 4): run-mode picker. 'auto' → schedule required +
          Temporal schedule; 'manual' → run-on-demand, no schedule input. */}
      <fieldset>
        <legend className="text-sm font-medium"><FormattedMessage id="team_creation.activate.schedule_mode" /></legend>
        <div className="mt-1 flex flex-col gap-1.5">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="tc-activate-schedule-mode"
              data-testid="tc-schedule-mode-auto"
              checked={scheduleMode === 'auto'}
              onChange={() => setScheduleMode('auto')}
            />
            <FormattedMessage id="team_creation.activate.schedule_mode_auto" />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="tc-activate-schedule-mode"
              data-testid="tc-schedule-mode-manual"
              checked={scheduleMode === 'manual'}
              onChange={() => {
                setScheduleMode('manual');
                // Drop a stale schedule-required error when switching to manual.
                setActivateFieldErrors((prev) => { const { schedule: _drop, ...rest } = prev; return rest; });
              }}
            />
            <FormattedMessage id="team_creation.activate.schedule_mode_manual" />
          </label>
        </div>
      </fieldset>
      {scheduleMode === 'auto' ? (
        <div>
          <label htmlFor="tc-schedule" className="text-sm font-medium">
            <FormattedMessage id="team_creation.activate.schedule" />
            <span className="text-status-err-text ml-1" aria-hidden="true">*</span>
          </label>
          <Input
            id="tc-schedule"
            className={`mt-1 ${activateFieldErrors.schedule ? 'border-status-err-text focus-visible:ring-status-err-text' : ''}`}
            value={schedule}
            onChange={(e) => {
              setSchedule(e.target.value);
              if (activateFieldErrors.schedule) {
                setActivateFieldErrors((prev) => { const { schedule: _drop, ...rest } = prev; return rest; });
              }
            }}
            placeholder={intl.formatMessage({ id: 'team_creation.activate.schedule_placeholder' })}
            aria-required="true"
            aria-invalid={!!activateFieldErrors.schedule}
            aria-describedby={activateFieldErrors.schedule ? 'tc-schedule-error' : undefined}
          />
          {activateFieldErrors.schedule && (
            <p id="tc-schedule-error" data-testid="tc-schedule-error" className="mt-1 text-xs text-status-err-text" role="alert">
              {activateFieldErrors.schedule === 'required'
                ? <FormattedMessage id="team_creation.activate.schedule.required" defaultMessage="Vui lòng nhập lịch chạy" />
                : activateFieldErrors.schedule}
            </p>
          )}
        </div>
      ) : (
        <p data-testid="tc-manual-mode-hint" className="text-xs text-muted-foreground">
          <FormattedMessage id="team_creation.activate.manual_mode_hint" />
        </p>
      )}
      {/* Department + Domain moved to step 1 (recruit) — see below the
          team-name input. The activate step keeps only workflow_name /
          schedule / notify / supervisor. */}
      <fieldset>
        <legend className="text-sm font-medium"><FormattedMessage id="team_creation.activate.notify" /></legend>
        {/* NOTE (intentional keep — no backend source): notify-on event
            kinds are a fixed run-outcome set (success/failure/warning).
            There is no notification-event catalog endpoint to source from,
            so this stays inline. Re-wire only if such a registry is added. */}
        <div className="flex gap-3 mt-1">
          {['success', 'failure', 'warning'].map((opt) => (
            <label key={opt} className="flex items-center gap-1 text-sm">
              <ShadcnCheckbox
                checked={notifyOn.includes(opt)}
                onCheckedChange={(v) => setNotifyOn((prev) => v ? [...prev, opt] : prev.filter((x) => x !== opt))}
              />
              {intl.formatMessage({ id: `team_creation.activate.notify.${opt}` })}
            </label>
          ))}
        </div>
      </fieldset>
      <div>
        <label htmlFor="tc-supervisor" className="text-sm font-medium"><FormattedMessage id="team_creation.activate.supervisor" /></label>
        <Input id="tc-supervisor" className="mt-1" value={supervisor} onChange={(e) => setSupervisor(e.target.value)} />
      </div>
      {/* intake-resolvable-inputs (R-5): a clear reason when a degraded draft
          still has open resolvable gaps — activation stays blocked until the
          "Cần bạn xác nhận" panel (Cổng vào) is cleared. */}
      {unresolvedBlocksActivate && (
        <div
          data-testid="activate-unresolved-blocked"
          role="status"
          className="rounded-md border border-status-warn-border bg-status-warn-bg/30 px-3 py-2 text-sm text-status-warn-text flex items-start gap-2"
        >
          <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
          <span>
            <FormattedMessage
              id="team_creation.activate.unresolved_blocked"
              defaultMessage="Còn {count} mục cần xác nhận ở Cổng vào (bảng ‘Cần bạn xác nhận’) trước khi kích hoạt."
              values={{ count: unresolved.length }}
            />
          </span>
        </div>
      )}
      {/* R-13 publish gate: a clear reason when blocked — the user can't
          publish until Mode B has genuinely run end-to-end (a 'simulated'
          pass never qualifies), and Mode A green is required first when
          sample data exists. Maps the gate `reason` to a localized line. */}
      {!publishGate.canPublish && (
        <div
          data-testid="publish-gate-blocked"
          role="status"
          className="rounded-md border border-status-warn-border bg-status-warn-bg/30 px-3 py-2 text-sm text-status-warn-text flex items-start gap-2"
        >
          <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
          <span><FormattedMessage id={`team_creation.publish_gate.${publishGate.reason}`} /></span>
        </div>
      )}
      {/* P2-B: the front-door contract gate's blocking issues — surfaced HERE
          (not only as a 422 after clicking activate) so the checklist + the
          activate button stay in lock-step with the gate. Uses the shared
          ErrorMessage presenter for canonical what/where/fix presentation. */}
      {contractBlocksActivate && (
        <ErrorMessage
          data-testid="activate-contract-blocked"
          issueTestId="activate-contract-issue"
          error={buildContractBlockedError(contractBlocking, intl)}
          surface="team_creation.activate"
        />
      )}
      <Button
        data-testid="activate-submit"
        onClick={requestActivate}
        // NOT gated on `validatingContract` (the brief in-flight window) — only
        // on a CONFIRMED block; the server gate + the on-422 re-validate cover
        // the race where validation resolves after a click.
        disabled={loading || !publishGate.canPublish || contractBlocksActivate || unresolvedBlocksActivate}
        aria-disabled={loading || !publishGate.canPublish || contractBlocksActivate || unresolvedBlocksActivate}
      >
        {loading ? (
          <><Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden="true" />
            <FormattedMessage id="team_creation.loading.activating" /></>
        ) : (
          <><Zap className="h-4 w-4 mr-1" /><FormattedMessage id="team_creation.activate.submit" /></>
        )}
      </Button>

      {/* R-22/T-22: Activate confirm modal — show user what will happen before committing */}
      {activateConfirmOpen && (
        <ActivateConfirmModal
          name={name}
          scheduleMode={scheduleMode}
          schedule={schedule}
          departments={departments}
          notifyOn={notifyOn}
          supervisor={supervisor}
          loading={loading}
          activateConfirmYesRef={activateConfirmYesRef}
          setActivateConfirmOpen={setActivateConfirmOpen}
          handleActivate={handleActivate}
        />
      )}
    </div>
  );
}
