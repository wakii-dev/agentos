/**
 * Session-remediation panel (MR !394 package 2B, operation 5) — the authenticated UI
 * surface of the opaque-id flow owned by `useSessionRemediation`.
 *
 * It renders ONLY server state: the action and portal come from the loaded snapshot, the
 * counts from its target set, the resume route from the apply response, and every
 * failure from the canonical formatter plus the server's own typed rows. Nothing here
 * derives a recommended action locally — that mapping belongs to the harness.
 */
import { useId } from 'react';
import { useIntl } from 'react-intl';
import { useNavigate } from 'react-router-dom';
import { Wrench, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorMessage } from '@/components/composite/ErrorMessage';
import { SessionOutcomeRow } from '@/components/composite/SessionOutcomeRow';
import { useSessionNameResolver } from './useSessionNameResolver';
import {
  evidenceKindKey,
  probeReasonKey,
  remediationPath,
  type RunSessionOutcome,
} from '@/lib/sessionContracts';
import { sessionKey, systemLabel, resolveSystem, type SystemMeta } from '../SessionsModel';
import type { SessionRemediationFlow } from './useSessionRemediation';

/** Failed verification: the typed reason + redacted evidence, and a re-check CTA. The
 *  probe verdict carries no recommended action (that is a rejection-row field), so this
 *  surface reports the reason instead of inventing one. */
function VerificationNotice({ flow }: { flow: SessionRemediationFlow }) {
  const intl = useIntl();
  const outcome = flow.verifyOutcome;
  if (!outcome) return null;
  return (
    <div
      data-testid="session-remediation-verify-notice"
      data-status={outcome.status}
      data-reason={outcome.reason}
      className="rounded-md border border-status-warn bg-status-warn-bg p-3 space-y-1"
    >
      <p className="text-sm font-medium text-status-warn">
        {intl.formatMessage({ id: 'remediation.verifyFailed' })}
      </p>
      <p className="text-xs text-muted-foreground">
        {intl.formatMessage({ id: probeReasonKey(outcome.reason) })}
        {' · '}
        {intl.formatMessage({ id: evidenceKindKey(outcome.evidence_kind) })}
      </p>
      <Button size="sm" variant="outline" onClick={flow.verifyAgain}
        data-testid="session-remediation-verify-again">
        {intl.formatMessage({ id: 'remediation.verifyAgain' })}
      </Button>
    </div>
  );
}

export function RemediationPanel({
  flow,
  systems,
}: {
  flow: SessionRemediationFlow;
  systems: SystemMeta[];
}) {
  const intl = useIntl();
  // Intra-app navigation goes through the router (never window.location/history).
  const navigate = useNavigate();
  // session-name-continuity R-04: friendly name for redacted blocking-outcome rows —
  // fast-path from cache, targeted getSession for keys not in it (revoked).
  const resolveName = useSessionNameResolver(flow.blockingOutcomes.map((o) => o.session_key));
  const selectId = useId();
  const errorId = useId();
  const titleId = useId();
  const { snapshot, phase } = flow;
  const busy = phase === 'applying' || phase === 'verifying';
  const hasError = !!flow.error;

  /** Row CTA inside the panel: a row here describes the DESTINATION the server refused,
   *  so the actionable next step is a fresh/different destination — except a `retry` row
   *  (infra degradation: re-submit and let the server re-probe) and a row that carries
   *  its own descriptor (follow that opaque id). */
  const onOutcomeAction = (outcome: RunSessionOutcome) => {
    if (outcome.remediation_id) navigate(remediationPath(outcome.remediation_id));
    else if (outcome.recommended_action === 'retry') flow.apply();
    else flow.captureNew();
  };

  return (
    <section
      data-testid="session-remediation-panel"
      aria-labelledby={titleId}
      className="rounded-lg border border-accent bg-accent-soft p-4 space-y-3"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          <Wrench className="h-5 w-5 shrink-0 text-accent mt-0.5" strokeWidth={1.5} aria-hidden="true" />
          <div className="min-w-0 space-y-0.5">
            <p id={titleId} className="text-sm font-semibold text-ink">
              {intl.formatMessage({
                id: snapshot?.action === 'rebind' ? 'remediation.title.rebind' : 'remediation.title.relogin',
              })}
            </p>
            {snapshot && (
              <p className="text-xs text-muted-foreground">
                {intl.formatMessage(
                  { id: 'remediation.subtitle' },
                  {
                    system: systemLabel(
                      resolveSystem({ source_system: snapshot.source_system, status: 'captured' }, systems),
                      intl,
                    ),
                  },
                )}
              </p>
            )}
          </div>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={flow.dismiss}
          aria-label={intl.formatMessage({ id: 'remediation.close' })}
          data-testid="session-remediation-close"
          className="text-muted-foreground hover:text-ink"
        >
          <X className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
        </Button>
      </div>

      {flow.isLoading && <Skeleton className="h-16 w-full" />}

      {!flow.isLoading && !!flow.loadError && (
        <ErrorMessage
          error={flow.loadError}
          surface="sessions.remediation.load"
          data-testid="session-remediation-load-error"
          className="rounded-md"
        />
      )}

      {snapshot && flow.counts && (
        <p className="text-xs text-muted-foreground" data-testid="session-remediation-counts">
          {intl.formatMessage({ id: 'remediation.counts' }, {
            recordings: flow.counts.recordings,
            workflows: flow.counts.workflow_bindings,
            agents: flow.counts.agent_bindings,
          })}
        </p>
      )}

      {snapshot && snapshot.state !== 'pending' && (
        <p className="text-sm text-ink" data-testid="session-remediation-state">
          {intl.formatMessage({ id: `remediation.state.${snapshot.state}` })}
        </p>
      )}

      {snapshot && snapshot.state === 'pending' && (
        <div className="space-y-2">
          <Label htmlFor={selectId}>{intl.formatMessage({ id: 'remediation.destination.label' })}</Label>
          <Select value={flow.selectedKey} onValueChange={flow.select} disabled={busy}>
            <SelectTrigger
              id={selectId}
              aria-invalid={hasError || undefined}
              aria-describedby={hasError ? errorId : undefined}
              data-testid="session-remediation-destination"
            >
              <SelectValue placeholder={intl.formatMessage({ id: 'remediation.destination.placeholder' })} />
            </SelectTrigger>
            <SelectContent>
              {flow.destinations.map((s) => (
                <SelectItem key={sessionKey(s)} value={sessionKey(s)}>
                  {s.name ?? sessionKey(s)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {flow.destinations.length === 0 && (
            <p className="text-xs text-muted-foreground" data-testid="session-remediation-no-destination">
              {intl.formatMessage({ id: 'remediation.destination.empty' })}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button
              size="sm"
              onClick={flow.apply}
              disabled={!flow.selectedKey || busy}
              data-testid="session-remediation-apply"
            >
              {intl.formatMessage({ id: 'remediation.apply' })}
            </Button>
            <Button size="sm" variant="outline" onClick={flow.captureNew} disabled={busy}
              data-testid="session-remediation-capture">
              {intl.formatMessage({ id: 'remediation.destination.capture' })}
            </Button>
            <span className="text-xs text-muted-foreground" aria-live="polite">
              {phase === 'applying' && intl.formatMessage({ id: 'remediation.applying' })}
              {phase === 'verifying' && intl.formatMessage({ id: 'remediation.verifying' })}
            </span>
          </div>
        </div>
      )}

      {hasError && (
        <div id={errorId} className="space-y-2">
          <ErrorMessage
            error={flow.error}
            surface="sessions.remediation.apply"
            data-testid="session-remediation-error"
            className="rounded-md"
          />
          {flow.blockingOutcomes.length > 0 && (
            <ul className="space-y-2" aria-label={intl.formatMessage({ id: 'deadSessions.listLabel' })}>
              {flow.blockingOutcomes.map((outcome) => (
                <SessionOutcomeRow
                  key={outcome.session_key}
                  outcome={outcome}
                  label={resolveName(outcome.session_key)}
                  onAction={onOutcomeAction}
                />
              ))}
            </ul>
          )}
        </div>
      )}

      {phase === 'blocked' && <VerificationNotice flow={flow} />}
    </section>
  );
}
