import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useIntl, FormattedMessage } from 'react-intl';
import { Loader2, FileText, CheckCircle2, XCircle, ExternalLink, Sparkles } from 'lucide-react';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription } from '@/components/ui/sheet';
import { Button } from '@/components/ui/button';
import { Separator } from '@/components/ui/separator';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { StatusBadge, DiffViewer } from '@/components/foundation';
import { EscalatedBadge, QuorumProgress } from '@/components/approvals/GovernanceBadges';
import { cn } from '@/lib/utils';
// P5 dedup: REASON_CATEGORIES + ReasonCategory are the canonical PO-taxonomy enum
// (ADR-0002). Sourced from types/approvals.ts so the picker can't drift from the
// type guard used by the offline-cache migration.
import { REASON_CATEGORIES, type ReasonCategory } from '@/types/approvals';

interface ApprovalPayload {
  title?: string;
  template?: string;
  submittedBy?: string;
  age?: string;
  deadline?: string;
  risk?: 'low' | 'med' | 'high';
  summary?: string;
  why?: string;
  diff?: { label: string; before: string; after: string }[];
  artifacts?: { name: string; size?: string; id?: string }[];
  pastDecisions?: { when: string; count?: number; by: string; outcome: 'approved' | 'rejected'; note?: string }[];
  ai_summary?: { text: string; fallback: boolean; model: string };
}

export interface Approval {
  approval_id: string;
  run_id: string;
  step_id: string;
  approver_role?: string;
  status?: string;
  payload?: ApprovalPayload;
  created_at?: string;
  workflow_id?: string;
  /** Governance quorum: distinct approvers required for terminal approve (≥1). */
  required_approvers?: number;
  /** Governance quorum: distinct approvals collected so far. */
  approvals?: number;
  /** Governance: amount ≥ escalation_threshold → senior review required. */
  escalated?: boolean;
  /** Governance: declared amount resolved from the step's amount_expr. */
  amount?: number;
}

interface ApprovalDetailSheetProps {
  approval: Approval | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onApprove: (approvalId: string, category: string, note: string) => void;
  onReject: (approvalId: string, category: string, note: string) => void;
  deciding?: boolean;
}

const RISK_STATUS_MAP = { low: 'ok', med: 'warn', high: 'err' } as const;

export function ApprovalDetailSheet({ approval, open, onOpenChange, onApprove, onReject, deciding = false }: ApprovalDetailSheetProps) {
  const intl = useIntl();
  const [category, setCategory] = useState<ReasonCategory | ''>('');
  const [note, setNote] = useState('');
  const [showValidation, setShowValidation] = useState(false);

  const noteValid = note.length >= 10;
  const categoryValid = category !== '';

  function handleClose(o: boolean) {
    if (!o) {
      setCategory('');
      setNote('');
      setShowValidation(false);
    }
    onOpenChange(o);
  }

  function handleDecide(status: 'approved' | 'rejected') {
    if (!approval || deciding) return;
    if (!categoryValid || !noteValid) {
      setShowValidation(true);
      return;
    }
    if (status === 'approved') {
      onApprove(approval.approval_id, category, note);
    } else {
      onReject(approval.approval_id, category, note);
    }
    setCategory('');
    setNote('');
    setShowValidation(false);
  }

  if (!approval) return null;

  const p = approval.payload ?? {};
  const title = p.title ?? `${approval.step_id} (${approval.run_id})`;
  const sub = [p.template, approval.run_id, p.submittedBy].filter(Boolean).join(' · ');
  const risk = p.risk;

  return (
    <Sheet open={open} onOpenChange={handleClose}>
      <SheetContent side="right" className="w-full sm:max-w-xl flex flex-col">
        <SheetHeader>
          <SheetTitle className="text-[16px] leading-[1.4] font-semibold">{title}</SheetTitle>
          <SheetDescription className="text-[13px] leading-[1.5]">{sub || `Run ${approval.run_id}`}</SheetDescription>
        </SheetHeader>

        <div className="flex-1 overflow-y-auto space-y-5 py-4">
          {/* Governance: escalated badge + quorum progress + amount (SDD D-4) */}
          {(approval.escalated || (approval.required_approvers ?? 1) > 1 || approval.amount != null) && (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              {approval.escalated && <EscalatedBadge />}
              <QuorumProgress
                approvals={approval.approvals}
                requiredApprovers={approval.required_approvers}
              />
              {approval.amount != null && (
                <span className="text-[13px] leading-[1.5] text-muted-foreground">
                  {intl.formatMessage({ id: 'approvals.amount.label' })}:{' '}
                  <strong className="text-ink font-medium">
                    {approval.amount.toLocaleString('vi-VN')}&nbsp;₫
                  </strong>
                </span>
              )}
            </div>
          )}

          {/* Risk + summary */}
          {(risk || p.summary) && (
            <div className={cn(
              'rounded-md border p-3 space-y-2',
              risk === 'high' && 'border-status-err bg-status-err-bg',
              risk === 'med' && 'border-status-warn bg-status-warn-bg',
              risk === 'low' && 'border-status-ok bg-status-ok-bg',
              !risk && 'border-line bg-paper-2',
            )}>
              {risk && (
                <div className="flex items-center justify-between">
                  <StatusBadge
                    status={RISK_STATUS_MAP[risk]}
                    label={intl.formatMessage({ id: `approvals.risk.${risk}` })}
                  />
                  {p.deadline && (
                    <span className="text-[11px] leading-[1.4] tracking-[0.04em] font-medium text-muted-foreground">
                      {intl.formatMessage({ id: 'approvals.deadline' })}: {p.deadline}
                    </span>
                  )}
                </div>
              )}
              {p.summary && <p className="text-[14px] leading-[1.55]">{p.summary}</p>}
            </div>
          )}

          {/* Link to run */}
          <Link
            to={`/runs/${approval.run_id}`}
            className="inline-flex items-center gap-1.5 text-[13px] leading-[1.5] font-medium text-accent hover:underline"
          >
            <ExternalLink size={14} strokeWidth={1.5} />
            {intl.formatMessage({ id: 'approvals.v2.viewRun', defaultMessage: 'Xem lượt chạy' })}
          </Link>

          {/* AI Summary — D1.3 */}
          {p.ai_summary && (
            <div className="rounded-lg border border-line-soft bg-surface-2 p-4">
              <div className="flex items-center gap-2 mb-2">
                <Sparkles className="h-4 w-4 text-accent" aria-hidden="true" />
                <span className="text-[13px] font-semibold text-ink">
                  <FormattedMessage id="approvals.aiSummary.title" defaultMessage="AI tóm tắt (không thay thế quyết định)" />
                </span>
                {p.ai_summary.fallback && (
                  <span className="text-[11px] px-2 py-0.5 rounded-full bg-status-warn-bg text-status-warn-fg">
                    <FormattedMessage id="approvals.aiSummary.fallback" defaultMessage="Deterministic fallback" />
                  </span>
                )}
              </div>
              <p className="text-[13px] leading-[1.5] text-ink whitespace-pre-wrap">{p.ai_summary.text}</p>
            </div>
          )}

          {/* Why */}
          {p.why && (
            <section>
              <h3 className="mb-2 text-[14px] leading-[1.55] font-medium">
                {intl.formatMessage({ id: 'approvals.detail.why.v2' })}
              </h3>
              <p className="text-[14px] leading-[1.55] text-muted-foreground">{p.why}</p>
            </section>
          )}

          {/* Diff — use DiffViewer foundation */}
          {p.diff && p.diff.length > 0 && (
            <section>
              <h3 className="mb-2 text-[14px] leading-[1.55] font-medium">
                {intl.formatMessage({ id: 'approvals.detail.diff.v2' })}
              </h3>
              {p.diff.map((d, i) => (
                <div key={i} className="mb-2">
                  <p className="text-[11px] leading-[1.4] tracking-[0.04em] font-medium text-muted-foreground mb-1 uppercase">{d.label}</p>
                  <DiffViewer before={d.before} after={d.after} mode="text" />
                </div>
              ))}
            </section>
          )}

          {/* Artifacts */}
          {p.artifacts && p.artifacts.length > 0 && (
            <section>
              <h3 className="mb-2 text-[14px] leading-[1.55] font-medium">
                {intl.formatMessage({ id: 'approvals.detail.artifacts.v2' })}
              </h3>
              <ul className="space-y-1">
                {p.artifacts.map((x, i) => (
                  <li key={i} className="flex items-center justify-between rounded-md border border-line-soft px-3 py-2 text-[14px] leading-[1.55]">
                    <span className="flex items-center gap-2">
                      <FileText size={14} strokeWidth={1.5} className="text-muted-foreground" />
                      {x.name}
                    </span>
                    {x.size && <span className="text-[13px] leading-[1.5] text-muted-foreground">{x.size}</span>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Past decisions */}
          {p.pastDecisions && p.pastDecisions.length > 0 && (
            <section>
              <h3 className="mb-2 text-[14px] leading-[1.55] font-medium">
                {intl.formatMessage({ id: 'approvals.detail.past.v2' })}
              </h3>
              <ul className="space-y-1">
                {p.pastDecisions.map((d, i) => (
                  <li key={i} className="flex items-start justify-between gap-3 rounded-md border border-line-soft px-3 py-2 text-[14px] leading-[1.55]">
                    <div className="min-w-0">
                      <div className="font-medium">{d.when}</div>
                      <div className="text-[13px] leading-[1.5] text-muted-foreground">
                        {d.count !== undefined && `${d.count} ${intl.formatMessage({ id: 'approvals.detail.rows', defaultMessage: 'rows' })} · `}{d.by}
                      </div>
                      {d.note && <div className="mt-1 text-[13px] leading-[1.5] text-muted-foreground italic">&ldquo;{d.note}&rdquo;</div>}
                    </div>
                    {d.outcome === 'approved'
                      ? <CheckCircle2 size={16} strokeWidth={1.5} className="shrink-0 mt-0.5" style={{ color: 'var(--status-ok)' }} aria-label={intl.formatMessage({ id: 'common.approve' })} />
                      : <XCircle size={16} strokeWidth={1.5} className="shrink-0 mt-0.5" style={{ color: 'var(--status-err)' }} aria-label={intl.formatMessage({ id: 'common.reject' })} />
                    }
                  </li>
                ))}
              </ul>
            </section>
          )}

          <Separator />

          {/* Reason form */}
          <section className="space-y-3">
            <div>
              <label htmlFor="approval-reason-cat" className="text-[14px] leading-[1.55] font-medium block mb-1">
                {intl.formatMessage({ id: 'approvals.reason.category' })}
              </label>
              <Select value={category} onValueChange={(v) => setCategory(v as ReasonCategory)}>
                <SelectTrigger id="approval-reason-cat" aria-required="true" className="w-full">
                  <SelectValue placeholder={intl.formatMessage({ id: 'approvals.reason.categoryRequired' })} />
                </SelectTrigger>
                <SelectContent>
                  {REASON_CATEGORIES.map((c) => (
                    <SelectItem key={c} value={c}>
                      {intl.formatMessage({ id: `approvals.reason.${c}` })}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {showValidation && !categoryValid && (
                <p className="text-[13px] leading-[1.5] mt-1" style={{ color: 'var(--status-err)' }}>
                  {intl.formatMessage({ id: 'approvals.reason.categoryRequired' })}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="approval-reason-note" className="text-[14px] leading-[1.55] font-medium block mb-1">
                {intl.formatMessage({ id: 'approvals.reason.note' })}
              </label>
              <textarea
                id="approval-reason-note"
                className="w-full rounded-md border border-line bg-paper p-2 text-[14px] leading-[1.55] min-h-[80px] focus:outline-none focus:ring-2 focus:ring-accent/25 focus:border-accent"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                aria-invalid={showValidation && !noteValid}
              />
              {showValidation && !noteValid && (
                <p className="text-[13px] leading-[1.5] mt-1" style={{ color: 'var(--status-err)' }}>
                  {intl.formatMessage({ id: 'approvals.reason.noteError' })}
                </p>
              )}
              <p className="text-[13px] leading-[1.5] text-muted-foreground mt-1">
                {intl.formatMessage({ id: 'approvals.reason.charCount' }, { n: note.length })}
              </p>
            </div>
          </section>

          {/* Tech payload */}
          {approval.payload && (
            <details className="text-[13px] leading-[1.5]">
              <summary className="cursor-pointer text-accent font-medium">
                {intl.formatMessage({ id: 'approvals.detail.showJson' })}
              </summary>
              <pre className="mt-2 max-h-64 overflow-auto rounded bg-paper-2 p-3 text-[13px] leading-[1.4] font-mono">
                {JSON.stringify(approval.payload, null, 2)}
              </pre>
            </details>
          )}
        </div>

        {/* Action buttons */}
        <div className="flex flex-col gap-2 pt-3 border-t border-line">
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={deciding}
              onClick={() => handleDecide('rejected')}
              className="border-status-err/30 text-status-err hover:bg-status-err-bg"
            >
              {deciding && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}
              {intl.formatMessage({ id: 'common.reject' })}
            </Button>
            <div className="flex-1" />
            <Button
              size="sm"
              disabled={deciding}
              onClick={() => handleDecide('approved')}
              className="text-accent-ink hover:brightness-110"
              style={{
                background: 'linear-gradient(135deg, var(--accent) 0%, color-mix(in srgb, var(--accent) 80%, var(--brand)) 100%)',
              }}
            >
              {deciding && <Loader2 className="mr-1 h-4 w-4 animate-spin" />}
              {intl.formatMessage({ id: 'common.approve' })}
            </Button>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
