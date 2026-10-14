import { FormattedMessage } from 'react-intl';
import { FileQuestion, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AgentSpecForm } from '@/components/builder/AgentSpecForm';

interface AgentSpecTabProps {
  sessionId: string;
  agentId: string;
  /** Bumped by the container to force the spec form to re-fetch (R-04 visible result). */
  specRefreshKey: number;
  /** R-1 degrade: the spec was never generated (GET …/spec → 404 SPEC_NOT_FOUND). */
  specMissing: boolean;
  regenerating: boolean;
  regenError: string | null;
  onRegenerate: () => void;
  onSaved: () => void;
  /** spec intake-column-provenance-picker R-3: columns from upstream agents with live
   *  step-ordinal labels. Passed through to AgentSpecForm → AgentOpChainContainer. */
  upstreamColumns?: { column: string; sourceLabel: string }[];
}

/**
 * The "Đặc tả" tab body — the editable executable spec (inputs/outputs/operations/
 * acceptance). Three states, in order:
 *   • no session → spec is read/edit-only inside a team-creation session;
 *   • R-1 degrade → a friendly "no spec yet" block + regenerate action (never a dead error);
 *   • otherwise → the editable AgentSpecForm.
 * Presentational: the container owns the spec-fetch effect that sets `specMissing`
 * and the regenerate orchestration.
 */
export function AgentSpecTab({
  sessionId,
  agentId,
  specRefreshKey,
  specMissing,
  regenerating,
  regenError,
  onRegenerate,
  onSaved,
  upstreamColumns,
}: AgentSpecTabProps) {
  if (!sessionId) {
    return (
      <p className="text-sm text-muted-foreground py-4">
        <FormattedMessage id="agent_spec.no_session" defaultMessage="Đặc tả chỉ chỉnh sửa được trong phiên tạo đội." />
      </p>
    );
  }

  if (specMissing) {
    /* R-1 degrade: the spec was never generated (GET …/spec → 404). Show a
       friendly state + a regenerate action instead of a dead error. */
    return (
      <div
        data-testid="agent-spec-missing"
        role="status"
        className="flex flex-col items-start gap-3 rounded-md border border-line-soft bg-paper-2 px-4 py-5"
      >
        <div className="flex items-start gap-2">
          <FileQuestion className="h-5 w-5 mt-0.5 shrink-0 text-status-warn" strokeWidth={1.75} aria-hidden />
          <div className="space-y-1">
            <p className="text-sm font-medium text-ink">
              <FormattedMessage id="agent_spec.missing.title" defaultMessage="Đặc tả chưa được tạo cho đồng đội này" />
            </p>
            <p className="text-xs text-muted-foreground">
              <FormattedMessage id="agent_spec.missing.hint" defaultMessage="Tạo lại đặc tả để xem và chỉnh sửa đầu vào, thao tác, đầu ra." />
            </p>
          </div>
        </div>
        <Button
          size="sm"
          data-testid="agent-spec-regenerate"
          onClick={onRegenerate}
          disabled={regenerating}
        >
          {regenerating && <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden />}
          <FormattedMessage id="agent_spec.missing.regenerate" defaultMessage="Tạo lại đặc tả" />
        </Button>
        {regenError && (
          <p data-testid="agent-spec-regenerate-error" role="alert" className="text-xs text-status-err">
            {regenError}
          </p>
        )}
      </div>
    );
  }

  return (
    <AgentSpecForm
      sessionId={sessionId}
      agentId={agentId}
      refreshKey={specRefreshKey}
      onSaved={onSaved}
      upstreamColumns={upstreamColumns}
    />
  );
}
