// ── Activate confirm dialog (R-22/T-22) ─────────────────────────────────────
// Part of the Activate step (Phase 5 of the ONE wizard workflow). Moved VERBATIM
// out of TeamCreation.tsx (TD-0092; whitespace-only re-indent). Presentational:
// the summary reads props; the two actions invoke the host callbacks passed here.
// The activation ORCHESTRATION (handleActivate — POST /activate + dispatch + nav)
// STAYS in the host (INV-1); this component only renders + invokes it. No op-chain
// editor is introduced (INV-2). Rendered by the parent behind `activateConfirmOpen`.
import type { Dispatch, MutableRefObject, SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Zap } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { type ScheduleMode } from './ScheduleEditor';

export interface ActivateConfirmModalProps {
  /** Team/workflow name (DraftState.name) — read-only summary line. */
  name: string;
  scheduleMode: ScheduleMode;
  schedule: string;
  /** CSV of department slugs (persisted form_draft shape) — read-only summary line. */
  departments: string;
  notifyOn: string[];
  supervisor: string;
  loading: boolean;
  /** Autofocus target so the alertdialog announces its primary action (a11y). */
  activateConfirmYesRef: MutableRefObject<HTMLButtonElement | null>;
  setActivateConfirmOpen: Dispatch<SetStateAction<boolean>>;
  /** Host activation orchestration — POST /activate + dispatch + nav (INV-1). */
  handleActivate: () => Promise<void>;
}

export function ActivateConfirmModal({
  name,
  scheduleMode,
  schedule,
  departments,
  notifyOn,
  supervisor,
  loading,
  activateConfirmYesRef,
  setActivateConfirmOpen,
  handleActivate,
}: ActivateConfirmModalProps) {
  const intl = useIntl();
  return (
    <div
      data-testid="activate-confirm-modal"
      role="alertdialog"
      aria-labelledby="activate-confirm-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"
      onClick={(e) => { if (e.target === e.currentTarget) setActivateConfirmOpen(false); }}
    >
      <div className="bg-paper rounded-lg shadow-3 max-w-md w-[92%] p-5 space-y-3">
        <h3 id="activate-confirm-title" className="text-base font-semibold">
          <FormattedMessage id="team_creation.activate.confirm.title" />
        </h3>
        <p className="text-sm text-muted-foreground">
          <FormattedMessage id="team_creation.activate.confirm.body" />
        </p>
        <dl className="text-sm space-y-1 rounded-md bg-paper-2 p-3">
          <div className="flex gap-2"><dt className="font-medium min-w-24"><FormattedMessage id="team_creation.activate.workflow_name" defaultMessage="Tên workflow" />:</dt><dd className="text-ink">{name}</dd></div>
          <div className="flex gap-2"><dt className="font-medium min-w-24"><FormattedMessage id="team_creation.activate.schedule_mode" />:</dt><dd className="text-ink"><FormattedMessage id={`team_creation.activate.schedule_mode_${scheduleMode}`} /></dd></div>
          {scheduleMode === 'auto' && <div className="flex gap-2"><dt className="font-medium min-w-24"><FormattedMessage id="team_creation.activate.schedule" />:</dt><dd className="text-ink">{schedule}</dd></div>}
          {departments && <div className="flex gap-2"><dt className="font-medium min-w-24"><FormattedMessage id="team_creation.activate.departments" />:</dt><dd className="text-ink">{departments}</dd></div>}
          {notifyOn.length > 0 && <div className="flex gap-2"><dt className="font-medium min-w-24"><FormattedMessage id="team_creation.activate.notify" />:</dt><dd className="text-ink">{notifyOn.map((opt) => intl.formatMessage({ id: `team_creation.activate.notify.${opt}` })).join(', ')}</dd></div>}
          {supervisor && <div className="flex gap-2"><dt className="font-medium min-w-24"><FormattedMessage id="team_creation.activate.supervisor" />:</dt><dd className="text-ink">{supervisor}</dd></div>}
        </dl>
        <div className="flex gap-2 justify-end">
          <Button data-testid="activate-confirm-cancel" variant="ghost" size="sm" onClick={() => setActivateConfirmOpen(false)}>
            <FormattedMessage id="team_creation.activate.confirm.cancel" />
          </Button>
          <Button
            ref={activateConfirmYesRef}
            data-testid="activate-confirm-yes"
            size="sm"
            onClick={() => { setActivateConfirmOpen(false); void handleActivate(); }}
            disabled={loading}
          >
            <Zap className="h-4 w-4 mr-1" />
            <FormattedMessage id="team_creation.activate.confirm.yes" />
          </Button>
        </div>
      </div>
    </div>
  );
}
