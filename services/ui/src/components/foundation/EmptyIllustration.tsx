import { cn } from '@/lib/utils';

interface SvgProps { width: number; height: number; className?: string }

function SearchIllustration({ width, height, className }: SvgProps) {
  return (
    <svg width={width} height={height} viewBox="0 0 160 160" fill="none" stroke="currentColor" strokeWidth="1.5" className={className} aria-hidden>
      <circle cx="68" cy="68" r="28" strokeDasharray="4 3" />
      <line x1="88" y1="88" x2="116" y2="116" strokeLinecap="round" />
      <rect x="104" y="104" width="20" height="8" rx="4" transform="rotate(45 104 104)" fill="color-mix(in srgb, currentColor 8%, transparent)" />
    </svg>
  );
}

function ErrorIllustration({ width, height, className }: SvgProps) {
  return (
    <svg width={width} height={height} viewBox="0 0 160 160" fill="none" stroke="currentColor" strokeWidth="1.5" className={className} aria-hidden>
      <path d="M80 40L120 120H40L80 40Z" strokeLinejoin="round" fill="color-mix(in srgb, currentColor 8%, transparent)" />
      <line x1="80" y1="65" x2="80" y2="90" strokeLinecap="round" />
      <circle cx="80" cy="102" r="2" fill="currentColor" stroke="none" />
      <circle cx="80" cy="80" r="50" opacity="0.15" strokeDasharray="2 4" />
    </svg>
  );
}

function SuccessIllustration({ width, height, className }: SvgProps) {
  return (
    <svg width={width} height={height} viewBox="0 0 160 160" fill="none" stroke="currentColor" strokeWidth="1.5" className={className} aria-hidden>
      <circle cx="80" cy="80" r="36" fill="color-mix(in srgb, currentColor 8%, transparent)" />
      <polyline points="64,80 76,92 96,68" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" />
      <circle cx="80" cy="80" r="50" opacity="0.2" strokeDasharray="3 5" />
      <circle cx="50" cy="50" r="2" fill="currentColor" stroke="none" opacity="0.3" />
      <circle cx="115" cy="60" r="2" fill="currentColor" stroke="none" opacity="0.3" />
      <circle cx="105" cy="115" r="2" fill="currentColor" stroke="none" opacity="0.3" />
    </svg>
  );
}

function ListIllustration({ width, height, className }: SvgProps) {
  return (
    <svg width={width} height={height} viewBox="0 0 160 160" fill="none" stroke="currentColor" strokeWidth="1.5" className={className} aria-hidden>
      <rect x="40" y="50" width="80" height="8" rx="4" fill="color-mix(in srgb, currentColor 8%, transparent)" />
      <rect x="40" y="66" width="60" height="8" rx="4" opacity="0.6" />
      <rect x="40" y="82" width="70" height="8" rx="4" opacity="0.4" />
      <rect x="40" y="98" width="50" height="8" rx="4" opacity="0.2" />
    </svg>
  );
}

function GridIllustration({ width, height, className }: SvgProps) {
  return (
    <svg width={width} height={height} viewBox="0 0 160 160" fill="none" stroke="currentColor" strokeWidth="1.5" className={className} aria-hidden>
      {[0, 1, 2].map((row) =>
        [0, 1, 2].map((col) => (
          <circle
            key={`${row}-${col}`}
            cx={56 + col * 24}
            cy={56 + row * 24}
            r={row === 0 && col === 0 ? 6 : 4}
            fill={row === 0 && col === 0 ? 'color-mix(in srgb, currentColor 20%, transparent)' : 'none'}
            opacity={row === 0 && col === 0 ? 1 : 0.4}
          />
        ))
      )}
    </svg>
  );
}

const VARIANTS = { search: SearchIllustration, error: ErrorIllustration, success: SuccessIllustration, list: ListIllustration, grid: GridIllustration };

export interface EmptyIllustrationProps {
  variant: 'search' | 'error' | 'success' | 'list' | 'grid';
  size?: number;
  className?: string;
}

/**
 * Abstract monochrome SVG illustrations for empty states.
 * @example <EmptyIllustration variant="search" size={120} />
 */
export function EmptyIllustration({ variant, size = 120, className }: EmptyIllustrationProps) {
  const Component = VARIANTS[variant];
  return <Component width={size} height={size} className={cn('text-muted', className)} />;
}

export default EmptyIllustration;
