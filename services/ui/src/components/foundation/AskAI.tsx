import { Sparkles } from 'lucide-react';
import { cn } from '@/lib/utils';

export interface AskAIProps {
  onClick?: () => void;
  label?: string;
  size?: 'sm' | 'md';
  className?: string;
}

/**
 * AI feature trigger button with gradient + glow.
 * @example <AskAI onClick={openChat} />
 */
export function AskAI({ onClick, label = 'Hỏi AI', size = 'md', className }: AskAIProps) {
  const iconSize = size === 'sm' ? 12 : 14;
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'inline-flex items-center gap-2 rounded-md font-medium text-accent-ink',
        size === 'sm' ? 'px-2 py-1 text-[11px] leading-[1.4]' : 'px-3 py-1.5 text-[13px] leading-[1.5]',
        className,
      )}
      style={{
        background: 'linear-gradient(135deg, var(--accent) 0%, color-mix(in srgb, var(--accent) 80%, var(--brand)) 100%)',
        boxShadow: 'var(--depth-1), var(--glow-ai)',
      }}
    >
      <Sparkles size={iconSize} strokeWidth={1.5} />
      {label}
    </button>
  );
}

export default AskAI;
