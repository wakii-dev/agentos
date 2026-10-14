/**
 * ONE typed row of a session refusal — shared by every surface that renders a 409
 * `session_outcomes[]` (the run/trial banner and the remediation panel's failure state),
 * so there is a single place where a blocking session is described and actioned.
 *
 * What it shows is exactly what the producer classified: the reason, the redacted
 * evidence kind, the check time, and the CTA for the row's own
 * `recommended_action` (`rebind` · `relogin` · `retry` · `configure`). It never invents
 * an action from the reason.
 *
 * Human label (TD-0129/TD-0132): the WIRE row deliberately carries no session name or
 * owner — that redaction stays. But printing a bare `sess_ab12cd34…` is strictly worse to
 * read than the old banner, so the parent may pass an already-loaded `label` (resolved from
 * the sessions list the page has anyway). No new field crosses the boundary, nothing is
 * disclosed that the user could not already see, and the key remains visible as the
 * unambiguous identifier.
 *
 * Routing is the parent's job (`onAction`): the row is presentational.
 */
import type { IntlShape } from 'react-intl';
import { useIntl } from 'react-intl';
import { ExternalLink, Link2, RefreshCw, Settings2, Wrench } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { formatTime } from '@/lib/format';
import {
  evidenceKindKey,
  probeReasonKey,
  recommendedActionKey,
  type RunSessionOutcome,
} from '@/lib/sessionContracts';

/**
 * The CTA copy key for a row. A row that carries a server descriptor gets the
 * repair CTA (one click into the owner-authorized flow); otherwise the typed
 * recommended action is shown as-is.
 */
export function ctaKeyFor(outcome: RunSessionOutcome): string {
  return outcome.remediation_id
    ? 'sessionOutcome.action.repair'
    : recommendedActionKey(outcome.recommended_action);
}

function CtaIcon({ outcome }: { outcome: RunSessionOutcome }) {
  const className = 'h-3.5 w-3.5 mr-1.5';
  if (outcome.remediation_id) return <Wrench className={className} strokeWidth={1.5} aria-hidden="true" />;
  switch (outcome.recommended_action) {
    case 'relogin':
      return <ExternalLink className={className} strokeWidth={1.5} aria-hidden="true" />;
    case 'rebind':
      return <Link2 className={className} strokeWidth={1.5} aria-hidden="true" />;
    case 'retry':
      return <RefreshCw className={className} strokeWidth={1.5} aria-hidden="true" />;
    default:
      return <Settings2 className={className} strokeWidth={1.5} aria-hidden="true" />;
  }
}

/** Redacted evidence caption: the classification only — never a page URL, DOM excerpt,
 *  cookie, storage state or any target byte. */
function evidenceText(outcome: RunSessionOutcome, intl: IntlShape): string {
  return intl.formatMessage(
    { id: 'sessionOutcome.evidenceAt' },
    {
      evidence: intl.formatMessage({ id: evidenceKindKey(outcome.evidence_kind) }),
      time: formatTime(outcome.checked_at),
    },
  );
}

export function SessionOutcomeRow({
  outcome,
  resolved = false,
  label,
  onAction,
}: {
  outcome: RunSessionOutcome;
  /** Optimistic visual fade after the user actioned this row — a cue, never a gate. */
  resolved?: boolean;
  /** Human name for this session, resolved by the PARENT from data it already holds
   *  (TD-0132). Absent → the key is shown alone, exactly as before. */
  label?: string;
  onAction: (outcome: RunSessionOutcome) => void;
}) {
  const intl = useIntl();
  const ctaLabel = intl.formatMessage({ id: ctaKeyFor(outcome) });
  return (
    <li
      data-testid={`dead-session-row-${outcome.session_key}`}
      data-status={outcome.status}
      data-reason={outcome.reason}
      data-action={outcome.recommended_action}
      className={cn(
        'flex items-center justify-between gap-3 rounded-md border border-line-soft p-3 transition-opacity',
        resolved && 'opacity-40 pointer-events-none',
      )}
    >
      <div className="min-w-0 space-y-0.5">
        <p className="text-sm font-medium text-ink truncate">{label ?? outcome.session_key}</p>
        {label ? (
          <p className="text-xs text-muted-foreground truncate">{outcome.session_key}</p>
        ) : null}
        <p className="text-xs text-muted-foreground">
          {intl.formatMessage({ id: probeReasonKey(outcome.reason) })}
        </p>
        <p className="text-xs text-muted-foreground">{evidenceText(outcome, intl)}</p>
      </div>
      <Button
        size="sm"
        variant="outline"
        disabled={resolved}
        data-testid={`dead-session-action-${outcome.session_key}`}
        aria-label={ctaLabel}
        onClick={() => onAction(outcome)}
      >
        <CtaIcon outcome={outcome} />
        {ctaLabel}
      </Button>
    </li>
  );
}
