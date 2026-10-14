/**
 * Session-refusal banner (MR !394 package 2B, operation 5).
 *
 * Renders the REQUIRED top-level `session_outcomes[]` of a 409
 * `application/problem+json` run/trial refusal — one typed row per blocking session,
 * each with its own `recommended_action`. It replaces the pre-2B `dead_sessions[]`
 * banner, whose shape (`name` · `owner` · `bound_agents`, no status, no evidence) is
 * gone by design: it could not express `unknown`, and the client had to guess the
 * action from the reason.
 *
 * Routing per row — the CTA is the only thing the client contributes:
 * - a row that carries a server descriptor → the opaque-id-only repair deep link;
 * - `relogin` without a descriptor → the Sessions page, flagged for scroll (the expired
 *   session is still listed, so the owner re-logins in place);
 * - `rebind`/`configure` without a descriptor → generic Sessions capture page (no
 *   `?highlight=`: a revoked tile is hidden, and no durable target context exists to
 *   promise automatic binding);
 * - `retry` → re-submit through the same server gate (nothing to repair).
 *
 * The rerun CTA stays enabled: the server re-validates every session on the next
 * submit, which is the authoritative gate — the per-row fade is a visual cue only.
 */
import { useCallback, useState } from 'react';
import { useIntl } from 'react-intl';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { SessionOutcomeRow } from './SessionOutcomeRow';
import { useSessionNameResolver } from '@/pages-next/sessions/useSessionNameResolver';
import { remediationPath, type RunSessionOutcome } from '@/lib/sessionContracts';

interface Props {
  /** Typed rejection rows, exactly as the server ordered them (by session key). */
  outcomes: RunSessionOutcome[];
  /** The workflow_id to navigate to for rerun once resolved. */
  workflowId?: string;
  /** The prefill inputs for rerun. */
  rerunInputs?: Record<string, unknown>;
  /** Called from the localized rerun CTA (overrides the workflow navigation). */
  onRerun?: () => void;
}

export function SessionOutcomesBanner({ outcomes, workflowId, rerunInputs, onRerun }: Props) {
  const intl = useIntl();
  const navigate = useNavigate();
  // session-name-continuity R-04: recover a friendly name for each redacted row — from
  // the cached list (fast-path) or a targeted getSession for keys not in it (revoked).
  // undefined → the row shows the key (as before).
  const resolveName = useSessionNameResolver(outcomes.map((o) => o.session_key));
  // Optimistic per-row fade only — a VISUAL cue, never a gate: it cannot prove a portal
  // re-login succeeded, and every remediation navigates away and remounts this banner.
  const [resolved, setResolved] = useState<Set<string>>(new Set());

  const handleRerun = useCallback(() => {
    if (onRerun) {
      onRerun();
    } else if (workflowId) {
      navigate(`/workflows/${workflowId}/run`, { state: { prefillInputs: rerunInputs ?? {} } });
    }
  }, [onRerun, workflowId, rerunInputs, navigate]);

  const handleAction = useCallback((outcome: RunSessionOutcome) => {
    if (outcome.remediation_id) {
      // Opaque id ONLY — the action, targets, owner and resume route stay server-side.
      navigate(remediationPath(outcome.remediation_id));
    } else if (outcome.recommended_action === 'retry') {
      // Infra degradation: nothing about the session is known to be wrong, so the typed
      // action is to submit again and let the same gate re-decide.
      handleRerun();
      return;
    } else if (
      outcome.recommended_action === 'configure' ||
      outcome.recommended_action === 'rebind'
    ) {
      // configure: fix capture/portal on the Sessions page.
      // rebind WITHOUT a descriptor has no immutable target set or agent binding context.
      // Navigate only to the generic Sessions capture surface. NOT `?highlight=` — the
      // revoked row is hidden, and this fallback deliberately promises no auto-bind
      // completion (narrowed R-6, session-rebind-ttl-decouple).
      navigate('/sessions');
    } else {
      // relogin without a descriptor: the (expired) session is still listed, so flag it
      // for scroll+flash so the owner can re-login in place.
      navigate(`/sessions?highlight=${encodeURIComponent(outcome.session_key)}`);
    }
    setResolved((prev) => new Set([...prev, outcome.session_key]));
  }, [navigate, handleRerun]);

  return (
    <div
      role="alert"
      data-testid="dead-sessions-banner"
      className="rounded-lg border border-status-err/30 bg-status-err-bg p-4 space-y-3"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="h-5 w-5 shrink-0 text-status-err mt-0.5" aria-hidden="true" />
        <div className="min-w-0">
          <p className="text-[14px] leading-[1.5] font-semibold text-status-err">
            {intl.formatMessage({ id: 'deadSessions.title' })}
          </p>
          <p className="text-[13px] leading-[1.55] text-muted-foreground">
            {intl.formatMessage({ id: 'deadSessions.subtitle' })}
          </p>
        </div>
      </div>

      <ul className="space-y-2 pl-8" aria-label={intl.formatMessage({ id: 'deadSessions.listLabel' })}>
        {outcomes.map((outcome) => (
          <SessionOutcomeRow
            key={outcome.session_key}
            outcome={outcome}
            label={resolveName(outcome.session_key)}
            resolved={resolved.has(outcome.session_key)}
            onAction={handleAction}
          />
        ))}
      </ul>

      <div className="flex items-center gap-2 pl-8 pt-1">
        <Button size="sm" data-testid="dead-sessions-rerun" onClick={handleRerun}>
          {intl.formatMessage({ id: 'deadSessions.rerun' })}
        </Button>
        <span className="text-xs text-muted-foreground">
          {intl.formatMessage({ id: 'deadSessions.resolveAll' })}
        </span>
      </div>
    </div>
  );
}
