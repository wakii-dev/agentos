import { cn } from '@/lib/utils';

const DOMAIN_LETTERS: Record<string, string> = {
  finance: 'FT',
  longchau_cash: 'LC',
  longchau_revenue_cogs: 'LC',
  longchau_tax: 'LC',
  longchau_ewallet: 'LC',
  longchau_cod_gsm: 'LC',
  bank_reconciliation: 'BR',
  tax_reconciliation: 'TX',
};

export interface BrandAvatarProps {
  domain: string;
  size?: 32 | 40 | 56;
  className?: string;
}

/**
 * Brand monogram avatar — replaces emoji avatars.
 * @example <BrandAvatar domain="finance" size={40} />
 */
export function BrandAvatar({ domain, size = 40, className }: BrandAvatarProps) {
  // Defense in depth: a missing/undefined domain must degrade to a neutral
  // avatar, never throw and white-screen the whole page (regression guard —
  // an absent agent field once crashed the entire /agents catalog).
  const d = domain || 'other';
  const letters = DOMAIN_LETTERS[d] ?? d.slice(0, 2).toUpperCase();
  // Generate a unique hue from domain name for personality
  let hash = 0;
  for (let i = 0; i < d.length; i++) hash = d.charCodeAt(i) + ((hash << 5) - hash);
  const h = Math.abs(hash) % 360;
  return (
    <span
      className={cn('inline-flex items-center justify-center rounded-full font-bold select-none text-white', className)}
      style={{
        width: size,
        height: size,
        background: `hsl(${h}, 70%, 45%)`,
        fontSize: size * 0.4,
        letterSpacing: '-0.02em',
      }}
      aria-label={d}
    >
      {letters}
    </span>
  );
}

export default BrandAvatar;
