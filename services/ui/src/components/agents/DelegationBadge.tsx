import { useIntl } from 'react-intl';

const LEVEL_COLORS: Record<string, string> = {
  L0: 'bg-status-info-bg text-status-info-fg',
  L1: 'bg-status-info-bg text-status-info-fg',
  L2: 'bg-status-warning-bg text-status-warning-fg',
  L3: 'bg-status-error-bg text-status-error-fg',
  L4: 'bg-status-error-bg text-status-error-fg',
  L5: 'bg-surface-raised text-ink',
};

interface DelegationBadgeProps {
  level: number;
}

export function DelegationBadge({ level }: DelegationBadgeProps) {
  const intl = useIntl();
  const key = `L${level}` as keyof typeof LEVEL_COLORS;
  const color = LEVEL_COLORS[key] ?? LEVEL_COLORS.L0;
  const label = intl.formatMessage({ id: `delegation.${key}` });

  return (
    <span
      className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-xs font-medium ${color}`}
      aria-label={label}
    >
      {label}
    </span>
  );
}
