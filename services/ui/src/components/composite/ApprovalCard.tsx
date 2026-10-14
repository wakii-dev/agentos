import { useIntl } from 'react-intl';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import type { ApprovalReason } from '@/types/approvals';

type Status = 'pending' | 'approved' | 'rejected';

interface Props {
  title?: string;
  summary?: string;
  status?: Status;
  /**
   * Optional structured reason payload (ADR-0002). When the caller already has
   * the {reason_category, reason_note} pair (e.g. a swipe-confirm modal or the
   * Approvals slide-over) it is forwarded verbatim. Card-only usages (e.g. the
   * RunDetail navigation shortcut) may omit it — the downstream consumer is
   * then responsible for prompting the user before submitting to the API.
   */
  onApprove?: (reason?: ApprovalReason) => void;
  onReject?: (reason?: ApprovalReason) => void;
  /**
   * If provided, the card forwards this reason to onApprove/onReject so callers
   * can pre-fill it (e.g. from a parent modal). Strictly presentational —
   * the card does NOT render category/note inputs itself; that lives in
   * `pages-next/Approvals.tsx` per ADR-0002 implementation tasks.
   */
  reason?: ApprovalReason;
}

const statusVariant: Record<Status, 'default' | 'secondary' | 'destructive'> = {
  pending: 'secondary',
  approved: 'default',
  rejected: 'destructive',
};

export function ApprovalCard({
  title,
  summary,
  status = 'pending',
  onApprove,
  onReject,
  reason,
}: Props) {
  const intl = useIntl();

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between pb-2">
        <CardTitle className="text-base">{title ?? intl.formatMessage({ id: 'approval.card.title' })}</CardTitle>
        <Badge variant={statusVariant[status]}>{status}</Badge>
      </CardHeader>
      <CardContent>
        {summary && <p className="mb-4 text-sm text-muted-foreground">{summary}</p>}
        {status === 'pending' && (
          <div className="flex gap-2">
            <Button size="sm" onClick={() => onApprove?.(reason)}>{intl.formatMessage({ id: 'approval.card.approve' })}</Button>
            <Button size="sm" variant="destructive" onClick={() => onReject?.(reason)}>{intl.formatMessage({ id: 'approval.card.reject' })}</Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
