/**
 * Agent-type proposals inbox (authoring-loop R-B4).
 * Lists proposals by status; reviewers approve/reject pending ones. After an
 * approve the new archetype is registered and appears in the authoring picker.
 */
import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { useIntl } from 'react-intl';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { toast } from 'sonner';
import { CheckCircle2, Clock, XCircle, Loader2 } from 'lucide-react';
import { Card, CardContent } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { ErrorState } from '@/components/composite/ErrorState';
import { StatusBadge, Toolbar, TimestampRelative, EmptyIllustration, DiffViewer } from '@/components/foundation';
import { useAgentTypes } from '@/hooks/useAgentTypes';
import { ReferenceCatalog } from '@/components/archetypes/ReferenceCatalog';
import { fadeInUp, stagger } from '@/lib/motion';
import { api } from '@/lib/api';
import { ApiError, extractErrorCode, formatApiError } from '@/lib/api-errors';
import type { Archetype, AgentTypeProposal, AgentTypeProposalDetail } from '@/types/api';

// pending/approved/rejected/all drive the listing query; 'propose' is the
// authoring tab (form + read-only reference panel) and is NOT a list filter.
type ProposalStatus = 'pending' | 'approved' | 'rejected' | 'all';
type ProposalTab = ProposalStatus | 'propose';

const DEFAULT_SCHEMA = '{\n  "type": "object",\n  "properties": {}\n}';

export default function AgentTypeProposals() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<ProposalTab>('pending');
  const [rejectTarget, setRejectTarget] = useState<AgentTypeProposal | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  const [detailTarget, setDetailTarget] = useState<AgentTypeProposal | null>(null);
  const [editTarget, setEditTarget] = useState<AgentTypeProposal | null>(null);
  const [withdrawTarget, setWithdrawTarget] = useState<AgentTypeProposal | null>(null);
  // Owner check is FE convenience only — the BE enforces it (403). A row's Edit /
  // Withdraw affordances show only on the current user's OWN pending proposals.
  const currentUsername = api.user()?.username ?? '';

  const isList = tab !== 'propose';
  const { data: items = [], isLoading, error, refetch } = useQuery<AgentTypeProposal[]>({
    queryKey: ['agent-type-proposals', tab],
    queryFn: () => api.listAgentTypeProposals(tab === 'all' ? undefined : (tab as ProposalStatus)),
    enabled: isList,
  });

  const { data: pendingData } = useQuery<AgentTypeProposal[]>({
    queryKey: ['agent-type-proposals', 'pending'],
    queryFn: () => api.listAgentTypeProposals('pending'),
  });
  const pendingCount = pendingData?.length ?? 0;

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['agent-type-proposals'] });
    // A newly-approved type joins the authoring picker.
    queryClient.invalidateQueries({ queryKey: ['archetypes'] });
  };

  const approveMutation = useMutation({
    mutationFn: (id: string) => api.approveAgentTypeProposal(id),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'atp.toast.approved' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'atp.toast.failed')),
  });

  const rejectMutation = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) => api.rejectAgentTypeProposal(id, reason),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'atp.toast.rejected' }));
      setRejectTarget(null);
      setRejectReason('');
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'atp.toast.failed')),
  });

  const withdrawMutation = useMutation({
    mutationFn: (id: string) => api.withdrawAgentTypeProposal(id),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'atp.withdraw.toast.done' }));
      setWithdrawTarget(null);
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'atp.toast.failed')),
  });

  const deciding = approveMutation.isPending || rejectMutation.isPending || withdrawMutation.isPending;

  return (
    <div className="space-y-6">
      <PageHeader title={intl.formatMessage({ id: 'atp.title' })} subtitle={intl.formatMessage({ id: 'atp.subtitle' })} />

      <Tabs value={tab} onValueChange={(v) => setTab(v as ProposalTab)}>
        <Toolbar>
          <TabsList>
            <TabsTrigger value="pending">
              {intl.formatMessage({ id: 'atp.tab.pending' })}
              {pendingCount > 0 && <Badge variant="secondary" className="ml-2">{pendingCount}</Badge>}
            </TabsTrigger>
            <TabsTrigger value="approved">{intl.formatMessage({ id: 'atp.tab.approved' })}</TabsTrigger>
            <TabsTrigger value="rejected">{intl.formatMessage({ id: 'atp.tab.rejected' })}</TabsTrigger>
            <TabsTrigger value="all">{intl.formatMessage({ id: 'atp.tab.all' })}</TabsTrigger>
            <TabsTrigger value="propose">{intl.formatMessage({ id: 'atp.tab.propose' })}</TabsTrigger>
          </TabsList>
        </Toolbar>

        {isList && (
          <TabsContent value={tab} className="mt-4">
            {isLoading ? (
              <div className="space-y-2">
                {Array.from({ length: 3 }).map((_, i) => (
                  <Skeleton key={i} className="h-24 w-full rounded-lg" />
                ))}
              </div>
            ) : error ? (
              <ErrorState message={formatApiError(error, intl)} onRetry={() => refetch()} />
            ) : items.length === 0 ? (
              <EmptyState
                icon={<EmptyIllustration variant="search" size={80} />}
                title={intl.formatMessage({ id: `atp.empty.${tab}` })}
              />
            ) : (
              <motion.div className="grid gap-2" variants={stagger()} initial="hidden" animate="visible">
                {items.map((p) => (
                  <ProposalRow
                    key={p.id}
                    proposal={p}
                    deciding={deciding}
                    isOwner={p.proposed_by === currentUsername}
                    onApprove={() => approveMutation.mutate(p.id)}
                    onReject={() => { setRejectTarget(p); setRejectReason(''); }}
                    onDetail={() => setDetailTarget(p)}
                    onEdit={() => setEditTarget(p)}
                    onWithdraw={() => setWithdrawTarget(p)}
                  />
                ))}
              </motion.div>
            )}
          </TabsContent>
        )}

        <TabsContent value="propose" className="mt-4">
          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <ProposePanel onProposed={invalidate} />
            <ReferenceCatalog />
          </div>
        </TabsContent>
      </Tabs>

      {/* Reject dialog — a reason is mandatory (mirrors POST /reject 422). */}
      <Dialog open={rejectTarget !== null} onOpenChange={(o) => { if (!o) { setRejectTarget(null); setRejectReason(''); } }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'atp.reject.title' })}</DialogTitle>
            <DialogDescription>
              {intl.formatMessage({ id: 'atp.reject.body' }, { id: rejectTarget?.proposed_id ?? '' })}
            </DialogDescription>
          </DialogHeader>
          <textarea
            data-testid="atp-reject-reason"
            className="w-full rounded-md border border-line-soft bg-paper px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            rows={3}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder={intl.formatMessage({ id: 'atp.reject.placeholder' })}
          />
          <DialogFooter>
            <Button variant="ghost" onClick={() => { setRejectTarget(null); setRejectReason(''); }} disabled={rejectMutation.isPending}>
              {intl.formatMessage({ id: 'common.cancel' })}
            </Button>
            <Button
              data-testid="atp-reject-confirm"
              variant="destructive"
              disabled={!rejectReason.trim() || rejectMutation.isPending}
              onClick={() => { if (rejectTarget && rejectReason.trim()) rejectMutation.mutate({ id: rejectTarget.id, reason: rejectReason.trim() }); }}
            >
              {rejectMutation.isPending && <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden="true" />}
              {intl.formatMessage({ id: 'atp.action.reject' })}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Detail dialog — reviewer diff (existing vs proposed) + status history. */}
      <DetailDialog
        proposal={detailTarget}
        onClose={() => setDetailTarget(null)}
      />

      {/* Edit dialog — owner edits reason + schema (proposed_id immutable). */}
      <EditDialog
        proposal={editTarget}
        onClose={() => setEditTarget(null)}
        onSaved={invalidate}
      />

      {/* Withdraw confirm — owner cancels a pending proposal. */}
      <Dialog open={withdrawTarget !== null} onOpenChange={(o) => { if (!o) setWithdrawTarget(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'atp.withdraw.title' })}</DialogTitle>
            <DialogDescription>
              {intl.formatMessage({ id: 'atp.withdraw.body' }, { id: withdrawTarget?.proposed_id ?? '' })}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setWithdrawTarget(null)} disabled={withdrawMutation.isPending}>
              {intl.formatMessage({ id: 'common.cancel' })}
            </Button>
            <Button
              data-testid="atp-withdraw-confirm"
              variant="destructive"
              disabled={withdrawMutation.isPending}
              onClick={() => { if (withdrawTarget) withdrawMutation.mutate(withdrawTarget.id); }}
            >
              {withdrawMutation.isPending && <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden="true" />}
              {intl.formatMessage({ id: 'atp.withdraw.confirm' })}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function ProposalRow({
  proposal,
  deciding,
  isOwner,
  onApprove,
  onReject,
  onDetail,
  onEdit,
  onWithdraw,
}: {
  proposal: AgentTypeProposal;
  deciding: boolean;
  isOwner: boolean;
  onApprove: () => void;
  onReject: () => void;
  onDetail: () => void;
  onEdit: () => void;
  onWithdraw: () => void;
}) {
  const intl = useIntl();
  const statusIcon = proposal.status === 'approved'
    ? <CheckCircle2 size={14} strokeWidth={1.5} style={{ color: 'var(--status-ok)' }} />
    : proposal.status === 'rejected'
      ? <XCircle size={14} strokeWidth={1.5} style={{ color: 'var(--status-err)' }} />
      : <Clock size={14} strokeWidth={1.5} className="text-muted-foreground" />;
  const ownerCanManage = isOwner && proposal.status === 'pending';

  return (
    <motion.div variants={fadeInUp}>
      <Card data-testid="proposal-card" className="shadow-1 border-line-soft">
        <CardContent className="p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex items-center gap-2">
                {statusIcon}
                <button
                  type="button"
                  data-testid="atp-row-detail"
                  onClick={onDetail}
                  className="font-mono text-[14px] font-medium truncate text-left hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"
                >
                  {proposal.proposed_id}
                </button>
              </div>
              <p className="text-[13px] leading-[1.5] text-ink-2">{proposal.reason}</p>
              <div className="flex flex-wrap items-center gap-2 text-[12px] text-muted-foreground">
                <span>{intl.formatMessage({ id: 'atp.proposedBy' })}: <strong className="text-ink font-medium">{proposal.proposed_by}</strong></span>
                {proposal.created_at && (<span>· <TimestampRelative value={proposal.created_at} /></span>)}
                {proposal.status === 'rejected' && proposal.rejection_reason && (
                  <span>· {intl.formatMessage({ id: 'atp.rejectionReason' })}: {proposal.rejection_reason}</span>
                )}
              </div>
            </div>
            <div className="flex flex-col items-end gap-2 shrink-0">
              {proposal.status === 'pending' ? (
                <div className="flex flex-wrap justify-end gap-2">
                  <Button data-testid="atp-approve" size="sm" disabled={deciding} onClick={onApprove}>
                    {intl.formatMessage({ id: 'atp.action.approve' })}
                  </Button>
                  <Button data-testid="atp-reject-open" size="sm" variant="outline" disabled={deciding} onClick={onReject}>
                    {intl.formatMessage({ id: 'atp.action.reject' })}
                  </Button>
                  {ownerCanManage && (
                    <>
                      <Button data-testid="atp-edit-open" size="sm" variant="outline" disabled={deciding} onClick={onEdit}>
                        {intl.formatMessage({ id: 'atp.action.edit' })}
                      </Button>
                      <Button data-testid="atp-withdraw-open" size="sm" variant="outline" disabled={deciding} onClick={onWithdraw}>
                        {intl.formatMessage({ id: 'atp.action.withdraw' })}
                      </Button>
                    </>
                  )}
                </div>
              ) : (
                <StatusBadge
                  status={proposal.status === 'approved' ? 'ok' : proposal.status === 'withdrawn' ? 'neutral' : 'err'}
                  label={intl.formatMessage({ id: `atp.status.${proposal.status}` })}
                  size="sm"
                />
              )}
            </div>
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );
}

const TEXTAREA_CLASS =
  'w-full rounded-md border border-line-soft bg-paper px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

/**
 * Propose form (authoring-loop Gap B — propose half). Wired to
 * api.proposeAgentType. Blocks submit on an empty proposed_id (the BE returns 422
 * otherwise) or malformed JSON in the config schema (validated client-side before
 * submit), and surfaces a 409 PROPOSAL_INVALID (duplicate id) inline. On success
 * it invalidates the shared [agent-type-proposals] query via {@link onProposed}.
 */
const BASE_NONE = '__none__';

function ProposePanel({ onProposed }: { onProposed: () => void }) {
  const intl = useIntl();
  const { agentTypes } = useAgentTypes();
  const [proposedId, setProposedId] = useState('');
  const [reason, setReason] = useState('');
  const [schemaText, setSchemaText] = useState(DEFAULT_SCHEMA);
  const [formError, setFormError] = useState<string | null>(null);
  // Smart-form base prefill: the selected archetype id (or BASE_NONE) and a
  // visible "prefilled from X" note shown ONLY when the prefill overwrote a
  // schema the user had already edited (so it is never silent data-loss).
  const [baseId, setBaseId] = useState<string>(BASE_NONE);
  const [appliedFrom, setAppliedFrom] = useState<string | null>(null);

  const selectedBase: Archetype | undefined =
    baseId === BASE_NONE ? undefined : agentTypes.find((t) => t.type_id === baseId);

  /**
   * Prefill the schema textarea from the chosen base archetype. Non-destructive:
   * when the textarea is still the default/empty we overwrite silently; otherwise
   * we overwrite AND surface a "prefilled from {name}" note so the user is never
   * silently robbed of an edit. "Start blank" resets nothing (just clears the
   * note + base) — it must not wipe the user's in-progress schema.
   */
  const onBaseChange = (value: string) => {
    setBaseId(value);
    if (value === BASE_NONE) {
      setAppliedFrom(null);
      return;
    }
    const base = agentTypes.find((t) => t.type_id === value);
    if (!base) return;
    const prefilled = JSON.stringify(base.config_schema, null, 2);
    const isPristine = schemaText.trim() === '' || schemaText === DEFAULT_SCHEMA;
    setSchemaText(prefilled);
    setAppliedFrom(isPristine ? null : base.display_name);
  };

  const proposeMutation = useMutation({
    mutationFn: (body: { proposed_id: string; reason: string; suggested_config_schema: Record<string, unknown> }) =>
      api.proposeAgentType(body),
    onSuccess: () => {
      onProposed();
      toast.success(intl.formatMessage({ id: 'atp.propose.toast.success' }));
      setProposedId('');
      setReason('');
      setSchemaText(DEFAULT_SCHEMA);
      setFormError(null);
      setBaseId(BASE_NONE);
      setAppliedFrom(null);
    },
    onError: (e: unknown) => {
      // 409 PROPOSAL_INVALID (duplicate id) → inline duplicate message. Anything
      // else → generic toast (mirrors the approve/reject error handling).
      if (e instanceof ApiError && e.status === 409 && extractErrorCode(e.body) === 'PROPOSAL_INVALID') {
        setFormError(intl.formatMessage({ id: 'atp.propose.error.duplicate' }));
        return;
      }
      toast.error(intl.formatMessage({ id: 'atp.toast.failed' }), {
        description: e instanceof Error ? e.message : undefined,
      });
    },
  });

  const trimmedId = proposedId.trim();

  const onSubmit = () => {
    setFormError(null);
    if (!trimmedId) {
      setFormError(intl.formatMessage({ id: 'atp.propose.error.idRequired' }));
      return;
    }
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(schemaText) as Record<string, unknown>;
    } catch {
      setFormError(intl.formatMessage({ id: 'atp.propose.error.invalidJson' }));
      return;
    }
    proposeMutation.mutate({ proposed_id: trimmedId, reason: reason.trim(), suggested_config_schema: parsed });
  };

  return (
    <Card data-testid="atp-propose-panel" className="shadow-1 border-line-soft">
      <CardContent className="p-5 space-y-4">
        <div className="space-y-1">
          <h3 className="text-sm font-semibold text-ink">{intl.formatMessage({ id: 'atp.propose.title' })}</h3>
          <p className="text-[13px] text-muted-foreground">{intl.formatMessage({ id: 'atp.propose.subtitle' })}</p>
        </div>

        {/* Smart-form base prefill — guidance only; the POST body is unchanged. */}
        <div className="space-y-1.5">
          <Label htmlFor="atp-base">{intl.formatMessage({ id: 'atp.propose.base.label' })}</Label>
          <Select value={baseId} onValueChange={onBaseChange}>
            <SelectTrigger id="atp-base" data-testid="atp-base-select">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={BASE_NONE}>{intl.formatMessage({ id: 'atp.propose.base.none' })}</SelectItem>
              {agentTypes.map((t) => (
                <SelectItem key={t.type_id} value={t.type_id}>{t.display_name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'atp.propose.base.hint' })}</p>
          {selectedBase?.default_tools && selectedBase.default_tools.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-0.5" data-testid="atp-base-default-tools">
              {selectedBase.default_tools.map((tool) => (
                <Badge key={tool} variant="secondary" className="font-mono text-[11px]">{tool}</Badge>
              ))}
            </div>
          )}
          {appliedFrom && (
            <p data-testid="atp-base-applied" role="status" className="text-xs text-status-warn-text">
              {intl.formatMessage({ id: 'atp.propose.base.applied' }, { name: appliedFrom })}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="atp-proposed-id">{intl.formatMessage({ id: 'atp.propose.id.label' })}</Label>
          <Input
            id="atp-proposed-id"
            data-testid="atp-proposed-id"
            value={proposedId}
            onChange={(e) => setProposedId(e.target.value)}
            placeholder={
              selectedBase
                ? `${selectedBase.type_id}_custom`
                : intl.formatMessage({ id: 'atp.propose.id.placeholder' })
            }
            className="font-mono"
          />
          <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'atp.propose.id.hint' })}</p>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="atp-reason">{intl.formatMessage({ id: 'atp.propose.reason.label' })}</Label>
          <textarea
            id="atp-reason"
            data-testid="atp-reason"
            className={TEXTAREA_CLASS}
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder={intl.formatMessage({ id: 'atp.propose.reason.placeholder' })}
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="atp-schema">{intl.formatMessage({ id: 'atp.propose.schema.label' })}</Label>
          <textarea
            id="atp-schema"
            data-testid="atp-schema"
            className={`${TEXTAREA_CLASS} font-mono`}
            rows={6}
            value={schemaText}
            onChange={(e) => setSchemaText(e.target.value)}
            spellCheck={false}
          />
          <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'atp.propose.schema.hint' })}</p>
        </div>

        {formError && (
          <p data-testid="atp-propose-error" role="alert" className="text-[13px] text-status-err-text">
            {formError}
          </p>
        )}

        <Button
          data-testid="atp-propose-submit"
          onClick={onSubmit}
          disabled={!trimmedId || proposeMutation.isPending}
        >
          {proposeMutation.isPending && <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden="true" />}
          {intl.formatMessage({ id: 'atp.propose.submit' })}
        </Button>
      </CardContent>
    </Card>
  );
}

const HISTORY_ICON: Record<string, ReactNode> = {
  approved: <CheckCircle2 size={14} strokeWidth={1.5} style={{ color: 'var(--status-ok)' }} />,
  rejected: <XCircle size={14} strokeWidth={1.5} style={{ color: 'var(--status-err)' }} />,
  withdrawn: <XCircle size={14} strokeWidth={1.5} className="text-muted-foreground" />,
};

/**
 * Reviewer detail dialog (proposal-lifecycle): renders a side-by-side schema diff
 * (existing archetype config_schema vs the proposed schema) and a vertical status
 * timeline from {@link AgentTypeProposal.history}. Fetches GET /{id} for the
 * authoritative existing-archetype baseline; falls back to the row's own schema
 * while loading. A brand-new id has no existing archetype → before={} (all added).
 */
function DetailDialog({ proposal, onClose }: { proposal: AgentTypeProposal | null; onClose: () => void }) {
  const intl = useIntl();
  const { data: detail } = useQuery<AgentTypeProposalDetail>({
    queryKey: ['agent-type-proposals', 'detail', proposal?.id],
    queryFn: () => api.getAgentTypeProposal(proposal!.id),
    enabled: proposal !== null,
  });

  const existing = detail?.existing_archetype ?? null;
  // Authoritative proposal comes from the detail fetch; the row is the fallback.
  const p = detail?.proposal ?? proposal;
  const before = existing?.config_schema ?? {};
  const after = p?.suggested_config_schema ?? {};
  const isBrandNew = detail != null && existing == null;

  return (
    <Dialog open={proposal !== null} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent data-testid="atp-detail-dialog" className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>{intl.formatMessage({ id: 'atp.detail.title' })}</DialogTitle>
          <DialogDescription>
            <span className="font-mono">{p?.proposed_id}</span>
          </DialogDescription>
        </DialogHeader>

        {/* Existing-archetype metadata header (only when one exists). */}
        {existing && (
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-muted-foreground" data-testid="atp-detail-existing-meta">
            {existing.display_name && (
              <span>{intl.formatMessage({ id: 'atp.detail.existing.displayName' })}: <strong className="text-ink">{existing.display_name}</strong></span>
            )}
            <span>{intl.formatMessage({ id: 'atp.detail.existing.delegation' })}: <strong className="text-ink">L{existing.delegation_level}</strong></span>
            {existing.default_tools.length > 0 && (
              <span className="flex items-center gap-1">
                {intl.formatMessage({ id: 'atp.detail.existing.defaultTools' })}:
                {existing.default_tools.map((t) => (
                  <Badge key={t} variant="secondary" className="font-mono text-[11px]">{t}</Badge>
                ))}
              </span>
            )}
          </div>
        )}

        {/* Schema diff — existing (before) vs proposed (after). */}
        <div className="space-y-1.5">
          <Label>{intl.formatMessage({ id: 'atp.detail.diff' })}</Label>
          {isBrandNew && (
            <p className="text-[12px] text-muted-foreground" data-testid="atp-detail-brandnew">
              {intl.formatMessage({ id: 'atp.detail.diff.brandNew' })}
            </p>
          )}
          <div data-testid="atp-detail-diff">
            <DiffViewer before={before} after={after} mode="json" className="max-h-72" />
          </div>
        </div>

        {/* Status history timeline. */}
        <div className="space-y-2">
          <Label>{intl.formatMessage({ id: 'atp.detail.history' })}</Label>
          <ol data-testid="atp-detail-history" className="space-y-2 border-l border-line-soft pl-4">
            {(p?.history ?? []).map((h, i) => (
              <li key={i} className="relative" data-testid={`atp-history-${h.action}`}>
                <span className="absolute -left-[21px] top-0.5">
                  {HISTORY_ICON[h.action] ?? <Clock size={14} strokeWidth={1.5} className="text-muted-foreground" />}
                </span>
                <div className="text-[13px] text-ink">
                  {intl.formatMessage({ id: `atp.history.action.${h.action}`, defaultMessage: h.action })}
                  <span className="text-muted-foreground"> — {h.by}</span>
                </div>
                <div className="text-[12px] text-muted-foreground">
                  <TimestampRelative value={h.at} />
                  {h.reason && <span> · {h.reason}</span>}
                  {h.fields && h.fields.length > 0 && (
                    <span> · {intl.formatMessage({ id: 'atp.history.fields' }, { fields: h.fields.join(', ') })}</span>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{intl.formatMessage({ id: 'common.close' })}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Owner edit dialog (proposal-lifecycle): prefills reason + config schema and
 * PATCHes /{id}. proposed_id is immutable and shown read-only. JSON is validated
 * client-side before submit (mirrors the propose form). On success it invalidates
 * the shared [agent-type-proposals] query via {@link onSaved}.
 */
function EditDialog({
  proposal,
  onClose,
  onSaved,
}: {
  proposal: AgentTypeProposal | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const intl = useIntl();
  const [reason, setReason] = useState('');
  const [schemaText, setSchemaText] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  // Prefill from the target whenever it changes (dialog opens for a new row).
  useEffect(() => {
    if (proposal) {
      setReason(proposal.reason ?? '');
      setSchemaText(JSON.stringify(proposal.suggested_config_schema ?? {}, null, 2));
      setFormError(null);
    }
  }, [proposal]);

  const editMutation = useMutation({
    mutationFn: (body: { reason?: string; suggested_config_schema?: Record<string, unknown> }) =>
      api.editAgentTypeProposal(proposal!.id, body),
    onSuccess: () => {
      onSaved();
      toast.success(intl.formatMessage({ id: 'atp.edit.toast.saved' }));
      onClose();
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'atp.toast.failed')),
  });

  const onSubmit = () => {
    setFormError(null);
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(schemaText) as Record<string, unknown>;
    } catch {
      setFormError(intl.formatMessage({ id: 'atp.edit.error.invalidJson' }));
      return;
    }
    editMutation.mutate({ reason: reason.trim(), suggested_config_schema: parsed });
  };

  return (
    <Dialog open={proposal !== null} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent data-testid="atp-edit-dialog">
        <DialogHeader>
          <DialogTitle>{intl.formatMessage({ id: 'atp.edit.title' })}</DialogTitle>
          <DialogDescription>
            {intl.formatMessage({ id: 'atp.edit.body' }, { id: proposal?.proposed_id ?? '' })}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-1.5">
          <Label htmlFor="atp-edit-reason">{intl.formatMessage({ id: 'atp.edit.reason.label' })}</Label>
          <textarea
            id="atp-edit-reason"
            data-testid="atp-edit-reason"
            className={TEXTAREA_CLASS}
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="atp-edit-schema">{intl.formatMessage({ id: 'atp.edit.schema.label' })}</Label>
          <textarea
            id="atp-edit-schema"
            data-testid="atp-edit-schema"
            className={`${TEXTAREA_CLASS} font-mono`}
            rows={6}
            value={schemaText}
            onChange={(e) => setSchemaText(e.target.value)}
            spellCheck={false}
          />
        </div>

        {formError && (
          <p data-testid="atp-edit-error" role="alert" className="text-[13px] text-status-err-text">{formError}</p>
        )}

        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={editMutation.isPending}>
            {intl.formatMessage({ id: 'common.cancel' })}
          </Button>
          <Button data-testid="atp-edit-save" onClick={onSubmit} disabled={editMutation.isPending}>
            {editMutation.isPending && <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden="true" />}
            {intl.formatMessage({ id: 'atp.edit.save' })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

