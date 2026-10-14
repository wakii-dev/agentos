/**
 * RunNew run-start error surface (MR !394 Package 2A.3 split; retyped in 2B/operation 5).
 *
 * Delegates to the ONE session-aware banner: a 409 carrying the required top-level
 * `session_outcomes[]` renders the typed per-row surface (with the last attempted inputs
 * for rerun); anything else renders the canonical ErrorMessage. No envelope is
 * reinterpreted here — the extraction and enum parsing live in `lib/sessionContracts`.
 */
import { SessionAwareErrorBanner } from "@/components/composite/SessionAwareErrorBanner";

export function RunNewErrorBanner({
  runError,
  workflowId,
  rerunInputs,
}: {
  runError: unknown;
  workflowId?: string;
  rerunInputs?: Record<string, unknown>;
}) {
  return (
    <SessionAwareErrorBanner
      error={runError}
      surface="run_new.start"
      data-testid="run-new-error-banner"
      workflowId={workflowId}
      rerunInputs={rerunInputs}
    />
  );
}
