// ── Activate step panel (Phase 5 of the ONE wizard workflow) ─────────────────
// recruit → propose → orchestrate → trial → activate. Moved VERBATIM out of
// TeamCreation.tsx (TD-0092; whitespace-only re-indent). Presentational: every
// value arrives as a prop; durable draft state stays in `DraftState` and the only
// durable write (the workflow name) round-trips through the host's dispatch-backed
// `setName` (INV-1). The activation ORCHESTRATION (requestActivate / handleActivate
// / handleSaveSchedule / handleCopyWorkflowId — client validation + POST /activate +
// PATCH /schedule + clipboard + dispatch + nav) STAYS in the host; this tree only
// renders + invokes the passed callbacks. The pre/post-activation split delegates to
// ActivateForm (with its ActivateConfirmModal) and ActivateSuccessCard (which reuses
// the EXISTING shared ScheduleEditor). No new op-chain editor is introduced (INV-2).
import type { Dispatch, MutableRefObject, SetStateAction } from 'react';
import { FormattedMessage } from 'react-intl';
import { type IntakeReadinessIssueDetail, type Unresolved } from '@/lib/api';
import { type ScheduleMode } from './ScheduleEditor';
import { type PublishGate } from './draftTrialSlice';
import { type ActivationResult } from './draftReducer';
import { ActivateForm } from './ActivateForm';
import { ActivateSuccessCard } from './ActivateSuccessCard';

export interface ActivatePhaseProps {
  /** The activated workflow, or null while the pre-activation form is shown. */
  activationResult: ActivationResult | null;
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
  copyFlash: boolean;
  editingSchedule: boolean;
  setEditingSchedule: Dispatch<SetStateAction<boolean>>;
  /** Copy the workflow_id to the clipboard — host callback. */
  handleCopyWorkflowId: () => Promise<void>;
  /** Persist an edited schedule from the success card — host callback (PATCH + dispatch). */
  handleSaveSchedule: (mode: ScheduleMode, schedule: string, defaultInputs?: Record<string, unknown>) => Promise<void>;
}

export function ActivatePhase({
  activationResult,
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
  copyFlash,
  editingSchedule,
  setEditingSchedule,
  handleCopyWorkflowId,
  handleSaveSchedule,
}: ActivatePhaseProps) {
  return (
    <section aria-labelledby="activate-heading">
      <h2 id="activate-heading" className="text-lg font-medium mb-3"><FormattedMessage id="team_creation.activate.title" /></h2>
      {!activationResult ? (
        <ActivateForm
          name={name}
          setName={setName}
          schedule={schedule}
          setSchedule={setSchedule}
          scheduleMode={scheduleMode}
          setScheduleMode={setScheduleMode}
          notifyOn={notifyOn}
          setNotifyOn={setNotifyOn}
          supervisor={supervisor}
          setSupervisor={setSupervisor}
          departments={departments}
          activateFieldErrors={activateFieldErrors}
          setActivateFieldErrors={setActivateFieldErrors}
          loading={loading}
          unresolved={unresolved}
          unresolvedBlocksActivate={unresolvedBlocksActivate}
          publishGate={publishGate}
          contractBlocksActivate={contractBlocksActivate}
          contractBlocking={contractBlocking}
          activateConfirmOpen={activateConfirmOpen}
          setActivateConfirmOpen={setActivateConfirmOpen}
          activateConfirmYesRef={activateConfirmYesRef}
          requestActivate={requestActivate}
          handleActivate={handleActivate}
        />
      ) : (
        <ActivateSuccessCard
          activationResult={activationResult}
          schedule={schedule}
          copyFlash={copyFlash}
          editingSchedule={editingSchedule}
          setEditingSchedule={setEditingSchedule}
          handleCopyWorkflowId={handleCopyWorkflowId}
          handleSaveSchedule={handleSaveSchedule}
        />
      )}
    </section>
  );
}
