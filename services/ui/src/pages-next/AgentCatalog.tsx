import { useCallback, useMemo, useState } from 'react';
import { useIntl } from 'react-intl';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { Plus, Search, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import type { Agent, RetryPolicy } from '@/types/api';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { ErrorState } from '@/components/composite/ErrorState';
import { ConfirmDialog } from '@/components/composite/ConfirmDialog';
import { AgentConfigPanel } from '@/components/builder/AgentConfigPanel';
import { RetryPolicyFields } from '@/components/agents/RetryPolicyFields';
import { BrandAvatar, EmptyIllustration, StatusBadge, Toolbar } from '@/components/foundation';
import { fadeInUp, hoverLift, stagger } from '@/lib/motion';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

export default function AgentCatalogV2() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [selectedAgent, setSelectedAgent] = useState<Agent | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Agent | null>(null);

  const agentsQuery = useQuery<Agent[]>({
    queryKey: ['agents'],
    queryFn: () => api.getAgents(),
  });

  const typesQuery = useQuery<{ type_id: string }[]>({
    queryKey: ['archetypes'],
    queryFn: () => api.getArchetypes(),
  });

  const types = useMemo(() => {
    if (!typesQuery.data) return [];
    return typesQuery.data.map((t) => t.type_id);
  }, [typesQuery.data]);

  const filtered = useMemo(() => {
    if (!agentsQuery.data) return [];
    return agentsQuery.data.filter((a) => {
      if (typeFilter && typeFilter !== '__all__' && a.archetype !== typeFilter) return false;
      if (search && !a.display_name.toLowerCase().includes(search.toLowerCase())) return false;
      return true;
    });
  }, [agentsQuery.data, search, typeFilter]);

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteAgent(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['agents'] });
      toast.success(intl.formatMessage({ id: 'agents.toast.deleted' }));
      setDeleteTarget(null);
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'agents.toast.deleteFailed')),
  });

  const updateConfigMutation = useMutation({
    mutationFn: ({ id, config }: { id: string; config: Record<string, unknown> }) =>
      api.updateAgentConfig(id, config),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['agents'] });
      toast.success(intl.formatMessage({ id: 'agents.toast.configSaved' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'agents.toast.configFailed')),
  });

  const updateRetryMutation = useMutation({
    mutationFn: ({ id, retry_policy }: { id: string; retry_policy: object }) =>
      api.updateAgent(id, { retry_policy: retry_policy as RetryPolicy }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['agents'] });
      toast.success(intl.formatMessage({ id: 'agents.toast.configSaved' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'agents.toast.configFailed')),
  });

  if (agentsQuery.isError) {
    return <ErrorState message={(agentsQuery.error as Error).message} onRetry={() => agentsQuery.refetch()} />;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={intl.formatMessage({ id: 'agents.title' })}
        subtitle={intl.formatMessage({ id: 'agents.subtitle' })}
        action={
          <Button onClick={() => setShowCreate(true)}>
            <Plus className="h-4 w-4 mr-1" aria-hidden />
            {intl.formatMessage({ id: 'agents.create' })}
          </Button>
        }
      />

      {/* Filters */}
      <Toolbar>
        <div className="relative flex-1 max-w-xs">
          <Search strokeWidth={1.5} className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            data-testid="agent-search"
            className="pl-9"
            placeholder={intl.formatMessage({ id: 'agents.searchPlaceholder' })}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label={intl.formatMessage({ id: 'agents.searchPlaceholder' })}
          />
        </div>
        <Select value={typeFilter} onValueChange={setTypeFilter}>
          <SelectTrigger className="w-[180px]" aria-label={intl.formatMessage({ id: 'agents.filterType' })}>
            <SelectValue placeholder={intl.formatMessage({ id: 'agents.allTypes' })} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{intl.formatMessage({ id: 'agents.allTypes' })}</SelectItem>
            {types.map((t) => (
              <SelectItem key={t} value={t}>{t}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Toolbar>

      {/* Grid */}
      {agentsQuery.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <Skeleton key={i} className="h-32 w-full rounded-lg" />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={<EmptyIllustration variant="list" />}
          title={intl.formatMessage({ id: 'agents.empty.title' })}
          description={intl.formatMessage({ id: 'agents.empty.body' })}
        />
      ) : (
        <motion.div
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
          variants={stagger()}
          initial="hidden"
          animate="visible"
        >
          {filtered.map((agent) => (
            <motion.div
              key={agent.id}
              variants={fadeInUp}
              {...hoverLift}
              className="rounded-lg border border-line-soft bg-paper p-5 shadow-1 cursor-pointer transition-shadow hover:shadow-2"
              onClick={() => setSelectedAgent(agent)}
            >
              <div className="flex items-start gap-3">
                <BrandAvatar domain={agent.archetype} size={40} />
                <div className="min-w-0 flex-1">
                  <div className="text-h3 truncate">{agent.display_name}</div>
                  <div className="text-small text-muted-foreground mt-0.5">{agent.archetype}</div>
                </div>
                <StatusBadge
                  status={agent.status === 'active' ? 'ok' : 'neutral'}
                  label={agent.status}
                  size="sm"
                />
              </div>
              {agent.capabilities && agent.capabilities.length > 0 && (
                <div className="flex flex-wrap gap-1 mt-3">
                  {agent.capabilities.slice(0, 3).map((c) => (
                    <span key={c} className="text-tiny px-1.5 py-0.5 rounded bg-accent-soft text-accent">
                      {c}
                    </span>
                  ))}
                  {agent.capabilities.length > 3 && (
                    <span className="text-tiny text-muted-foreground">+{agent.capabilities.length - 3}</span>
                  )}
                </div>
              )}
            </motion.div>
          ))}
        </motion.div>
      )}

      {/* Agent detail / edit panel */}
      <Dialog open={!!selectedAgent} onOpenChange={(open) => !open && setSelectedAgent(null)}>
        <DialogContent className="max-w-lg max-h-[80vh] overflow-y-auto">
          {selectedAgent && (
            <>
              <DialogHeader>
                <DialogTitle>{selectedAgent.display_name}</DialogTitle>
              </DialogHeader>
              <div className="text-small text-muted-foreground mb-2">
                {selectedAgent.archetype} · {selectedAgent.status}
              </div>
              <AgentConfigPanel
                stepType={selectedAgent.archetype}
                config={selectedAgent.config_json ?? {}}
                onChange={(cfg) => {
                  updateConfigMutation.mutate({ id: selectedAgent.id ?? selectedAgent.agent_id, config: cfg });
                  setSelectedAgent({ ...selectedAgent, config_json: cfg });
                }}
              />
              <RetryPolicyFields
                value={selectedAgent.retry_policy ?? {}}
                onChange={(rp) => {
                  updateRetryMutation.mutate({ id: selectedAgent.id ?? selectedAgent.agent_id, retry_policy: rp });
                  setSelectedAgent({ ...selectedAgent, retry_policy: rp as RetryPolicy });
                }}
              />
              <DialogFooter className="mt-4">
                <Button
                  variant="destructive"
                  size="sm"
                  onClick={() => { setSelectedAgent(null); setDeleteTarget(selectedAgent); }}
                >
                  <Trash2 className="h-3.5 w-3.5 mr-1" aria-hidden />
                  {intl.formatMessage({ id: 'common.delete' })}
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* Create modal */}
      <CreateAgentDialogV2
        open={showCreate}
        onOpenChange={setShowCreate}
        types={types}
      />

      {/* Delete confirm */}
      <ConfirmDialog
        open={!!deleteTarget}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={intl.formatMessage({ id: 'agents.delete.title' })}
        description={intl.formatMessage({ id: 'agents.delete.body' }, { name: deleteTarget?.display_name ?? '' })}
        variant="destructive"
        confirmLabel={intl.formatMessage({ id: 'common.delete' })}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id ?? deleteTarget.agent_id)}
      />
    </div>
  );
}

function CreateAgentDialogV2({ open, onOpenChange, types }: { open: boolean; onOpenChange: (v: boolean) => void; types: string[] }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const [name, setName] = useState('An A');
  const [typeId, setTypeId] = useState('');
  const [config, setConfig] = useState<Record<string, unknown>>({});
  const [nameError, setNameError] = useState('');

  const createMutation = useMutation({
    mutationFn: () => api.createAgent({ display_name: name, archetype: typeId, config_json: config }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['agents'] });
      toast.success(intl.formatMessage({ id: 'agents.toast.created' }));
      onOpenChange(false);
      setName('An A');
      setTypeId('');
      setConfig({});
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'agents.toast.createFailed')),
  });

  const validateName = useCallback((v: string) => {
    if (!v.startsWith('An ')) {
      setNameError(intl.formatMessage({ id: 'agents.validation.namePrefix' }));
      return false;
    }
    setNameError('');
    return true;
  }, [intl]);

  const handleSubmit = () => {
    if (!validateName(name)) return;
    if (!typeId) return;
    createMutation.mutate();
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg max-h-[80vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{intl.formatMessage({ id: 'agents.create.title' })}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1">
            <Label htmlFor="agent-name">{intl.formatMessage({ id: 'agents.form.name' })}</Label>
            <Input
              id="agent-name"
              value={name}
              onChange={(e) => { setName(e.target.value); validateName(e.target.value); }}
              placeholder="An ..."
            />
            {nameError && <p className="text-xs text-status-err">{nameError}</p>}
          </div>
          <div className="space-y-1">
            <Label htmlFor="agent-type">{intl.formatMessage({ id: 'agents.form.type' })}</Label>
            <Select value={typeId} onValueChange={(v) => { setTypeId(v); setConfig({}); }}>
              <SelectTrigger id="agent-type">
                <SelectValue placeholder={intl.formatMessage({ id: 'agents.form.selectType' })} />
              </SelectTrigger>
              <SelectContent>
                {types.map((t) => <SelectItem key={t} value={t}>{t}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          {typeId && (
            <AgentConfigPanel stepType={typeId} config={config} onChange={setConfig} />
          )}
        </div>
        <DialogFooter className="mt-4">
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {intl.formatMessage({ id: 'agents.form.cancel' })}
          </Button>
          <Button onClick={handleSubmit} disabled={createMutation.isPending || !typeId || !name.startsWith('An ')}>
            {intl.formatMessage({ id: 'agents.form.submit' })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
