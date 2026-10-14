import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { ErrorState } from '@/components/composite/ErrorState';
import { Breadcrumb } from '@/components/composite/Breadcrumb';
import { DataTable, type Column } from '@/components/foundation/DataTable';
import { EmptyIllustration } from '@/components/foundation/EmptyIllustration';
import { TimestampRelative } from '@/components/foundation/TimestampRelative';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { fadeInUp, stagger } from '@/lib/motion';

export default function BuilderEntry() {
  const intl = useIntl();

  // /workflows is server-paginated; this entry filters to drafts CLIENT-SIDE, so
  // it fetches a sufficient page (page_size=200, the server max) and reads
  // `.items` — keeping the draft filter correct (not page-1-only). Drafts are a
  // small slice, so a single max page suffices for v1.
  const { data: workflowsPage, isLoading, error, refetch } = useQuery({
    queryKey: ['workflows', { page: 1, page_size: 200 }],
    queryFn: () => api.workflows({ page: 1, page_size: 200 }),
  });

  const drafts = useMemo(
    () => (workflowsPage?.items ?? []).filter((w) => w.status === 'draft'),
    [workflowsPage],
  );

  const columns: Column<Record<string, unknown>>[] = useMemo(() => [
    {
      key: 'name',
      label: intl.formatMessage({ id: 'builder.entry.col.name' }),
      sortable: true,
      render: (row) => (
        <Link to={`/builder/${row.id as string}`} className="text-accent hover:underline font-medium">
          {row.name as string}
        </Link>
      ),
    },
    {
      key: 'version',
      label: intl.formatMessage({ id: 'builder.entry.col.version' }),
    },
    {
      key: 'updated_at',
      label: intl.formatMessage({ id: 'builder.entry.col.updated' }),
      sortable: true,
      render: (row) => row.updated_at ? <TimestampRelative value={row.updated_at as string} /> : '—',
    },
    {
      key: 'owner_role',
      label: intl.formatMessage({ id: 'builder.entry.col.owner' }),
      render: (row) => (row.owner_role as string) ?? '—',
    },
  ], [intl]);

  const breadcrumbItems = [
    { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
    { label: intl.formatMessage({ id: 'common.breadcrumb.builder' }) },
  ];

  if (isLoading) {
    return (
      <div className="space-y-4 p-4 sm:p-6">
        <Breadcrumb items={breadcrumbItems} />
        <PageHeader title={intl.formatMessage({ id: 'builder.entry.title' })} subtitle={intl.formatMessage({ id: 'builder.entry.subtitle' })} />
        <div className="h-32 animate-pulse rounded-md bg-paper-2" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-4 p-4 sm:p-6">
        <Breadcrumb items={breadcrumbItems} />
        <PageHeader title={intl.formatMessage({ id: 'builder.entry.title' })} subtitle={intl.formatMessage({ id: 'builder.entry.subtitle' })} />
        <ErrorState message={formatApiError(error, intl)} onRetry={() => refetch()} />
      </div>
    );
  }

  return (
    <motion.div className="space-y-4 p-4 sm:p-6" variants={stagger()} initial="hidden" animate="visible">
      <motion.div variants={fadeInUp}>
        <Breadcrumb items={breadcrumbItems} />
      </motion.div>
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'builder.entry.title' })}
          subtitle={intl.formatMessage({ id: 'builder.entry.subtitle' })}
          action={
            <Button asChild size="sm">
              <Link to="/teams/new">
                <Plus size={14} className="mr-1" aria-hidden />
                {intl.formatMessage({ id: 'builder.entry.cta.new' })}
              </Link>
            </Button>
          }
        />
      </motion.div>
      <motion.div variants={fadeInUp}>
        <DataTable
        columns={columns}
        data={drafts as unknown as Record<string, unknown>[]}
        sortable
        stickyHeader
        emptyState={
          <EmptyState
            icon={<EmptyIllustration variant="grid" />}
            title={intl.formatMessage({ id: 'builder.entry.empty.title' })}
            description={intl.formatMessage({ id: 'builder.entry.empty.body' })}
            action={
              <Button asChild size="sm" variant="outline">
                <Link to="/workflows">
                  {intl.formatMessage({ id: 'builder.entry.cta.new' })}
                </Link>
              </Button>
            }
          />
        }
      />
      </motion.div>
    </motion.div>
  );
}
