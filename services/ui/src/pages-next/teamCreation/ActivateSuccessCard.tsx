// ── Activate success card (R-3/R-4/R-23) ────────────────────────────────────
// Part of the Activate step (Phase 5 of the ONE wizard workflow). Moved VERBATIM
// out of TeamCreation.tsx (TD-0092; whitespace-only re-indent). Presentational:
// reads the activation result via props; the copy + schedule-update ORCHESTRATION
// (handleCopyWorkflowId / handleSaveSchedule — clipboard + PATCH /schedule +
// dispatch) STAYS in the host (INV-1). Reuses the EXISTING shared ScheduleEditor
// (already in teamCreation/) for the inline edit — no new editor (INV-2).
import type { Dispatch, SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Copy, Check as CheckIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { ScheduleEditor, type ScheduleMode } from './ScheduleEditor';
import { type ActivationResult } from './draftReducer';

export interface ActivateSuccessCardProps {
  /** The activated workflow (non-null in this branch). */
  activationResult: ActivationResult;
  /** Natural-language schedule the user typed (seeds the inline editor). */
  schedule: string;
  copyFlash: boolean;
  editingSchedule: boolean;
  setEditingSchedule: Dispatch<SetStateAction<boolean>>;
  /** Copy the workflow_id to the clipboard — host callback. */
  handleCopyWorkflowId: () => Promise<void>;
  /** Persist an edited schedule from the success card — host callback (PATCH + dispatch). */
  handleSaveSchedule: (mode: ScheduleMode, schedule: string, defaultInputs?: Record<string, unknown>) => Promise<void>;
}

export function ActivateSuccessCard({
  activationResult,
  schedule,
  copyFlash,
  editingSchedule,
  setEditingSchedule,
  handleCopyWorkflowId,
  handleSaveSchedule,
}: ActivateSuccessCardProps) {
  const intl = useIntl();
  return (
    <Card data-testid="activate-success">
      <CardContent className="pt-4 space-y-2">
        <p className="text-lg font-medium text-status-ok"><FormattedMessage id="team_creation.activate.success" /></p>
        {/* R-23/T-23: copy workflow_id button */}
        <div className="flex items-center gap-2 text-sm">
          <FormattedMessage id="team_creation.activate.workflowId" values={{ id: activationResult.workflow_id }} />
          <Button
            data-testid="copy-workflow-id"
            size="icon"
            variant="ghost"
            className="h-6 w-6"
            onClick={handleCopyWorkflowId}
            aria-label={intl.formatMessage({ id: 'team_creation.activate.copy_aria' })}
          >
            {copyFlash ? <CheckIcon className="h-3 w-3 text-status-ok-text" /> : <Copy className="h-3 w-3" />}
          </Button>
          {copyFlash && (
            <span data-testid="copy-workflow-id-toast" className="text-[11px] text-status-ok-text" aria-live="polite">
              <FormattedMessage id="team_creation.activate.copied" />
            </span>
          )}
        </div>
        {/* R-3/R-4 (Issue 3+4): surface the current run-mode + next_run and
            let the user edit the schedule after activation. */}
        {(() => {
          const mode: ScheduleMode = activationResult.schedule_mode === 'manual' ? 'manual' : 'auto';
          return (
            <>
              <p className="text-sm" data-testid="tc-current-schedule-mode">
                <FormattedMessage
                  id="team_creation.activate.current_schedule_mode"
                  values={{ mode: intl.formatMessage({ id: `team_creation.activate.schedule_mode_${mode}` }) }}
                />
              </p>
              {mode === 'auto' && activationResult.next_run && (
                <p className="text-sm"><FormattedMessage id="team_creation.activate.nextRun" values={{ time: activationResult.next_run }} /></p>
              )}
              {mode === 'manual' && (
                <p className="text-xs text-muted-foreground" data-testid="tc-success-manual-hint">
                  <FormattedMessage id="team_creation.activate.manual_mode_hint" />
                </p>
              )}
              {!editingSchedule ? (
                <Button
                  data-testid="tc-schedule-edit-button"
                  variant="outline"
                  size="sm"
                  className="mt-1"
                  onClick={() => setEditingSchedule(true)}
                >
                  <FormattedMessage id="team_creation.activate.edit_schedule" />
                </Button>
              ) : (
                <ScheduleEditor
                  workflowId={activationResult.workflow_id}
                  initialMode={mode}
                  initialSchedule={schedule}
                  onSave={handleSaveSchedule}
                  onCancel={() => setEditingSchedule(false)}
                />
              )}
            </>
          );
        })()}
      </CardContent>
    </Card>
  );
}
