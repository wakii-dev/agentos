/**
 * The ONE error surface that understands a session refusal (MR !394 package 2B, op 5).
 *
 * A 409 `application/problem+json` from any dispatch lane (`POST /runs`, the Mode-B
 * trial, the scheduled activity) carries the REQUIRED top-level `session_outcomes[]`
 * extension. When it is present, the typed per-row banner is the right surface: each row
 * has its own `recommended_action`, which the generic canonical banner cannot express.
 * Everything else falls through to the canonical `ErrorMessage`.
 *
 * Both consumers (RunNew and the team-creation wizard) render through here, so a lane
 * can never regress to a session refusal without the per-row actions.
 */
import { ErrorMessage } from '@/components/composite/ErrorMessage';
import { SessionOutcomesBanner } from '@/components/composite/SessionOutcomesBanner';
import { extractSessionOutcomes } from '@/lib/sessionContracts';

export function SessionAwareErrorBanner({
  error,
  surface,
  id,
  'data-testid': dataTestId,
  workflowId,
  rerunInputs,
  onRerun,
}: {
  error: unknown;
  surface: string;
  id?: string;
  'data-testid'?: string;
  workflowId?: string;
  rerunInputs?: Record<string, unknown>;
  /** Re-submit through the same server gate (used by `retry` rows and the rerun CTA). */
  onRerun?: () => void;
}) {
  const outcomes = extractSessionOutcomes(error);
  if (outcomes.length > 0) {
    return (
      <SessionOutcomesBanner
        outcomes={outcomes}
        workflowId={workflowId}
        rerunInputs={rerunInputs}
        onRerun={onRerun}
      />
    );
  }
  return <ErrorMessage id={id} error={error} surface={surface} data-testid={dataTestId} />;
}
