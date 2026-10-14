/**
 * Governance policy enforcement — presentational badges (SDD D-4).
 *
 * - {@link QuorumProgress}: shows `k/N approved` when an approval requires more
 *   than one distinct approver (required_approvers > 1).
 * - {@link EscalatedBadge}: shows an "Escalated" badge with an explanatory
 *   tooltip when the resolved amount met the escalation threshold.
 *
 * Both are pure / i18n-driven and use semantic status tokens only.
 */
import { useIntl } from 'react-intl';
import { ShieldAlert, Users } from 'lucide-react';
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';

interface QuorumProgressProps {
  /** Distinct approvals collected so far. */
  approvals?: number;
  /** Distinct approvers required for a terminal approve. */
  requiredApprovers?: number;
  size?: 'sm' | 'md';
}

/**
 * Renders `k/N approved` for multi-approver quorum. Returns null when quorum is
 * trivial (required_approvers ≤ 1 or absent) so single-approver approvals look
 * exactly as before (back-compat).
 */
export function QuorumProgress({ approvals, requiredApprovers, size = 'md' }: QuorumProgressProps) {
  const intl = useIntl();
  const required = requiredApprovers ?? 1;
  if (required <= 1) return null;
  const k = approvals ?? 0;

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 font-medium text-muted-foreground',
        size === 'sm' ? 'text-[11px] leading-[1.4] tracking-[0.04em]' : 'text-[13px] leading-[1.5]',
      )}
    >
      <Users
        size={size === 'sm' ? 11 : 13}
        strokeWidth={1.5}
        aria-hidden="true"
        className="text-muted-foreground"
      />
      {intl.formatMessage({ id: 'approvals.quorum.progress' }, { k, n: required })}
    </span>
  );
}

interface EscalatedBadgeProps {
  size?: 'sm' | 'md';
}

/**
 * "Escalated" pill with a tooltip explaining the senior-review reason. Uses the
 * `warn` status token. Caller should only render it when `escalated` is true.
 */
export function EscalatedBadge({ size = 'md' }: EscalatedBadgeProps) {
  const intl = useIntl();
  const label = intl.formatMessage({ id: 'approvals.escalated.badge' });
  const tip = intl.formatMessage({ id: 'approvals.escalated.tooltip' });

  return (
    <TooltipProvider delayDuration={150}>
      <Tooltip>
        <TooltipTrigger asChild>
          <span
            className={cn(
              'inline-flex items-center gap-1 rounded-full bg-status-warn-bg font-medium text-status-warn',
              size === 'sm'
                ? 'px-1.5 py-0.5 text-[11px] leading-[1.4] tracking-[0.04em]'
                : 'px-2 py-0.5 text-[12px] leading-[1.4]',
            )}
            aria-label={`${label}: ${tip}`}
          >
            <ShieldAlert
              size={size === 'sm' ? 11 : 13}
              strokeWidth={1.5}
              aria-hidden="true"
            />
            {label}
          </span>
        </TooltipTrigger>
        <TooltipContent className="max-w-[260px] text-[12px] leading-[1.45]">
          {tip}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
