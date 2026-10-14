import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { Trash2, ArrowRight, Users } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { ErrorState } from '@/components/composite/ErrorState';
import { ConfirmDialog } from '@/components/composite/ConfirmDialog';
import { DataTablePager } from '@/components/foundation';
import { api, TeamStatus } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { fadeInUp, stagger } from '@/lib/motion';

interface TeamDraft {
  session_id: string;
  name: string | null;
  phase: string;
  status: TeamStatus;
  agent_count: number;
  updated_at: string | null;
}

const PHASE_LABEL: Record<string, string> = {
  recruit: 'team_creation.phase.recruit',
  propose: 'team_creation.phase.propose',
  orchestrate: 'team_creation.phase.orchestrate',
  trial: 'team_creation.phase.trial',
  activate: 'team_creation.phase.activate',
};

function formatWhen(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString();
}

export default function Teams() {
  const intl = useIntl();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [deleteTarget, setDeleteTarget] = useState<TeamDraft | null>(null);
  const [page, setPage] = useState(1);
  const pageSize = 20;

  // Server-side pagination: page in the react-query key; keepPreviousData keeps
  // the current list visible during a page transition. The delete mutation
  // invalidates ['teams'] (prefix-matches every paged key) so the page refreshes.
  const { data: page_data, isLoading, isPlaceholderData, error, refetch } = useQuery({
    queryKey: ['teams', { page, page_size: pageSize }],
    queryFn: () => api.teamList({ page, page_size: pageSize }),
    placeholderData: keepPreviousData,
  });
  const drafts: TeamDraft[] = useMemo(() => (page_data?.items ?? []) as TeamDraft[], [page_data]);
  const total = page_data?.total ?? 0;

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.teamDelete(id),
    onSuccess: (data) => {
      if (data.action === 'deactivated') {
        toast.success(intl.formatMessage({ id: 'teams.deactivatedToast', defaultMessage: 'Đã ngừng kích hoạt team và lưu trữ workflow' }));
      } else {
        toast.success(intl.formatMessage({ id: 'teams.deleted', defaultMessage: 'Đã xoá team' }));
      }
      // Deactivation archives the linked workflow, so refresh BOTH lists to keep
      // /teams and /workflows in sync (the delete-desync fix).
      queryClient.invalidateQueries({ queryKey: ['teams'] });
      queryClient.invalidateQueries({ queryKey: ['workflows'] });
    },
    onError: (e: Error) => toast.error(e.message),
  });

  // Delete dialog copy varies by row status: draft → hard-delete; activated →
  // deactivate (workflow archived, row stays); deactivated → delete history.
  const dialogCopy = (() => {
    if (deleteTarget?.status === TeamStatus.Activated) {
      return {
        title: intl.formatMessage({ id: 'teams.deleteDialog.deactivate.title', defaultMessage: 'Ngừng kích hoạt team?' }),
        description: intl.formatMessage({ id: 'teams.deleteDialog.deactivate.body', defaultMessage: 'Workflow sẽ được lưu trữ và lịch chạy tự động bị huỷ. Team vẫn còn trong danh sách.' }),
        confirm: intl.formatMessage({ id: 'teams.deactivate', defaultMessage: 'Ngừng kích hoạt' }),
      };
    }
    if (deleteTarget?.status === TeamStatus.Deactivated) {
      return {
        title: intl.formatMessage({ id: 'teams.deleteDialog.deleteHistory.title', defaultMessage: 'Xoá lịch sử team?' }),
        description: intl.formatMessage({ id: 'teams.deleteDialog.deleteHistory.body', defaultMessage: 'Xoá vĩnh viễn team đã ngừng kích hoạt này. Hành động này không thể hoàn tác.' }),
        confirm: intl.formatMessage({ id: 'teams.delete', defaultMessage: 'Xoá' }),
      };
    }
    return {
      title: intl.formatMessage({ id: 'teams.deleteDialog.title', defaultMessage: 'Xoá bản nháp này?' }),
      description: intl.formatMessage({ id: 'teams.deleteDialog.body', defaultMessage: 'Hành động này không thể hoàn tác.' }),
      confirm: intl.formatMessage({ id: 'teams.delete', defaultMessage: 'Xoá' }),
    };
  })();

  return (
    <div className="space-y-6">
      <PageHeader
        title={intl.formatMessage({ id: 'teams.title', defaultMessage: 'Đội nhóm AI' })}
        subtitle={intl.formatMessage({ id: 'teams.subtitle', defaultMessage: 'Tiếp tục draft dở dang hoặc tạo team mới' })}
        action={
          <Button onClick={() => navigate('/teams/new')}>
            {intl.formatMessage({ id: 'teams.new', defaultMessage: 'Tạo team mới' })}
          </Button>
        }
      />

      {isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : error ? (
        <ErrorState message={formatApiError(error, intl)} onRetry={() => refetch()} />
      ) : !drafts || drafts.length === 0 ? (
        <EmptyState
          icon={<Users className="h-10 w-10 text-muted-foreground" strokeWidth={1.5} />}
          title={intl.formatMessage({ id: 'teams.empty.title', defaultMessage: 'Chưa có team nào' })}
          description={intl.formatMessage({ id: 'teams.empty.body', defaultMessage: 'Tạo team mới để bắt đầu phân tích yêu cầu và dạy đồng đội AI.' })}
          action={
            <Button onClick={() => navigate('/teams/new')}>
              {intl.formatMessage({ id: 'teams.new', defaultMessage: 'Tạo team mới' })}
            </Button>
          }
        />
      ) : (
        <motion.div className="space-y-3" variants={stagger()} initial="hidden" animate="visible">
          {drafts.map((d) => (
            <motion.div
              key={d.session_id}
              variants={fadeInUp}
              data-testid="team-draft-row"
              className="grid grid-cols-[1fr_auto] items-center gap-4 p-4 bg-paper border border-line-soft rounded-lg shadow-1"
            >
              <div className="min-w-0 space-y-1">
                <div className="font-semibold text-sm truncate">
                  {d.name || intl.formatMessage({ id: 'teams.untitled', defaultMessage: 'Team chưa đặt tên' })}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  <Badge variant="outline" className="text-[11px]">
                    {intl.formatMessage({ id: PHASE_LABEL[d.phase] || 'team_creation.phase.recruit' })}
                  </Badge>
                  {d.status === TeamStatus.Activated ? (
                    <Badge variant="outline" className="text-[11px] bg-status-ok-bg text-status-ok border-status-ok/30">
                      {intl.formatMessage({ id: 'teams.status.activated', defaultMessage: 'Đã kích hoạt' })}
                    </Badge>
                  ) : d.status === TeamStatus.Deactivated ? (
                    <Badge variant="outline" className="text-[11px] bg-status-err-bg text-status-err border-status-err/30">
                      {intl.formatMessage({ id: 'teams.status.deactivated', defaultMessage: 'Đã huỷ kích hoạt' })}
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="text-[11px] bg-status-warn-bg text-status-warn border-status-warn/30">
                      {intl.formatMessage({ id: 'teams.status.draft', defaultMessage: 'Bản nháp' })}
                    </Badge>
                  )}
                  {d.agent_count > 0 && (
                    <span>{intl.formatMessage({ id: 'teams.agentCount', defaultMessage: '{n} đồng đội' }, { n: d.agent_count })}</span>
                  )}
                  {d.updated_at && <span>· {formatWhen(d.updated_at)}</span>}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  data-testid="team-draft-resume"
                  onClick={() => navigate(`/teams/new?session=${encodeURIComponent(d.session_id)}`)}
                >
                  {intl.formatMessage({ id: 'teams.resume', defaultMessage: 'Tiếp tục' })}
                  <ArrowRight className="h-4 w-4 ml-1" />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  data-testid="team-draft-delete"
                  className="text-muted-foreground hover:text-status-err"
                  aria-label={intl.formatMessage({ id: 'teams.delete', defaultMessage: 'Xoá' })}
                  onClick={() => setDeleteTarget(d)}
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </div>
            </motion.div>
          ))}
        </motion.div>
      )}

      {!isLoading && !error && total > pageSize && (
        <DataTablePager
          page={page}
          pageSize={pageSize}
          total={total}
          onPageChange={setPage}
          isFetching={isPlaceholderData}
        />
      )}

      <ConfirmDialog
        open={!!deleteTarget}
        onOpenChange={(o) => { if (!o) setDeleteTarget(null); }}
        title={dialogCopy.title}
        description={dialogCopy.description}
        variant="destructive"
        confirmLabel={dialogCopy.confirm}
        cancelLabel={intl.formatMessage({ id: 'teams.cancel', defaultMessage: 'Huỷ' })}
        onConfirm={() => {
          if (deleteTarget) deleteMutation.mutate(deleteTarget.session_id);
          setDeleteTarget(null);
        }}
      />
    </div>
  );
}
