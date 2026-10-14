// Controlled "Cần bạn xác nhận" batch-resolution surface. DraftState owns the
// durable gap list; this host renders it and delegates each staged pick upward.
import { FormattedMessage } from 'react-intl';
import { AlertTriangle, Loader2 } from 'lucide-react';
import type { Unresolved } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { UnresolvedPanelRow } from './UnresolvedPanelRow';
import { allGapsFilled } from './UnresolvedPanelModel';

export { allGapsFilled, gapFilled } from './UnresolvedPanelModel';

export interface UnresolvedPanelProps {
  unresolved: Unresolved[];
  intake: Record<string, unknown> | null;
  columns: string[];
  busy?: boolean;
  onResolveSource: (unresolved: Unresolved, fromRef: string) => void;
  onResolveUnion: (
    unresolved: Unresolved,
    params: Record<string, unknown>,
  ) => void;
  onResolveJoin: (
    unresolved: Unresolved,
    leftRef: string,
    rightRef: string,
  ) => void;
  onResolveSheets?: (
    unresolved: Unresolved,
    sheets: string[],
    patterns: Record<string, string>,
  ) => void;
  onApply: () => void;
}

export function UnresolvedPanel({
  unresolved,
  intake,
  columns,
  busy = false,
  onResolveSource,
  onResolveUnion,
  onResolveJoin,
  onResolveSheets,
  onApply,
}: UnresolvedPanelProps) {
  if (!unresolved || unresolved.length === 0) return null;
  const canApply = allGapsFilled(unresolved, intake);

  return (
    <section
      data-testid="unresolved-panel"
      aria-labelledby="unresolved-heading"
      className="rounded-lg border border-status-warn-border bg-status-warn-bg/20 p-4 space-y-3"
    >
      <div className="flex items-start gap-2">
        <AlertTriangle
          className="mt-0.5 h-4 w-4 shrink-0 text-status-warn-text"
          strokeWidth={1.75}
          aria-hidden="true"
        />
        <div>
          <h4 id="unresolved-heading" className="text-sm font-semibold text-ink">
            <FormattedMessage
              id="team_creation.intake.unresolved.title"
              defaultMessage="Cần bạn xác nhận"
            />
          </h4>
          <p className="text-xs text-muted-foreground" data-testid="unresolved-count">
            <FormattedMessage
              id="team_creation.intake.unresolved.subtitle"
              defaultMessage="Bản nháp đã dựng nhưng còn {count} mục cần bạn xác nhận trước khi kích hoạt."
              values={{ count: unresolved.length }}
            />
          </p>
        </div>
      </div>

      <ol className="space-y-3 list-none" data-testid="unresolved-list">
        {unresolved.map((gap) => (
          <UnresolvedPanelRow
            key={`${gap.step_id}-${gap.field}`}
            unresolved={gap}
            intake={intake}
            columns={columns}
            busy={busy}
            onResolveSource={onResolveSource}
            onResolveUnion={onResolveUnion}
            onResolveJoin={onResolveJoin}
            onResolveSheets={onResolveSheets}
          />
        ))}
      </ol>

      <div className="flex flex-wrap items-center gap-3 pt-1">
        <Button
          type="button"
          size="sm"
          data-testid="unresolved-apply"
          disabled={!canApply || busy}
          aria-describedby={!canApply ? 'unresolved-apply-hint' : undefined}
          onClick={onApply}
        >
          {busy && (
            <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          )}
          <FormattedMessage
            id="team_creation.intake.unresolved.apply"
            defaultMessage="Áp dụng"
          />
        </Button>
        {!canApply && (
          <span
            id="unresolved-apply-hint"
            data-testid="unresolved-apply-hint"
            className="text-xs text-muted-foreground"
          >
            <FormattedMessage
              id="team_creation.intake.unresolved.applyHint"
              defaultMessage="Chọn đủ tất cả mục trước khi áp dụng."
            />
          </span>
        )}
      </div>
    </section>
  );
}
