// Shared tokens + tiny presentational helpers for the intake op-chain editor.
// Extracted so OpChainEditor.tsx + DryRunResult.tsx share one styling source and each
// file stays under the 500-LOC guardrail.
import { FormattedMessage } from 'react-intl';

// Shared native-control styling so <select>/<input> match the design tokens.
export const SELECT_CLS =
  'h-8 rounded-md border border-line-soft bg-paper px-2 text-xs text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';
export const INPUT_CLS =
  'h-8 rounded-md border border-line-soft bg-paper px-2 text-xs text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

export function PickerLabel({ id, defaultMessage }: { id: string; defaultMessage: string }) {
  return (
    <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
      <FormattedMessage id={id} defaultMessage={defaultMessage} />
    </span>
  );
}

export function stringifyCell(v: unknown): string {
  if (v === null || v === undefined) return '';
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}
