import { useEffect, useMemo, useState } from 'react';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { Link, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Copy, DollarSign, Folder, LayoutList, Landmark, List, Package, Play, Search, SlidersHorizontal, Stethoscope, Trash2, Users } from 'lucide-react';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { ConfirmDialog } from '@/components/composite/ConfirmDialog';
import type { LucideIcon } from 'lucide-react';
import { toast } from 'sonner';
import { Skeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Checkbox } from '@/components/ui/checkbox';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { EmptyState } from '@/components/composite/EmptyState';
import { ErrorState } from '@/components/composite/ErrorState';
import { PageHeader } from '@/components/composite/PageHeader';
import { BrandAvatar, DataTablePager, EmptyIllustration } from '@/components/foundation';
import { useDepartments } from '@/hooks/useDepartments';
import { fadeInUp, hoverLift, stagger } from '@/lib/motion';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { cn } from '@/lib/utils';

type WorkflowInput = { name: string; type: string; required?: boolean; description?: string; default?: unknown };

interface WorkflowStepDef {
  id: string;
  title?: string;
  capability?: string;
  type?: string;
}

interface Workflow {
  id: string;
  name: string;
  version: string;
  description: string;
  domain: string;
  owner?: string;
  steps?: WorkflowStepDef[];
  inputs?: unknown[];
  definition?: { inputs?: unknown[]; steps?: WorkflowStepDef[] };
  step_count?: number;
  input_count?: number;
  icon?: string;
  runs_this_month?: number;
  avg_duration?: string;
  created_at?: string;
  created_by?: string;
  /** Whether an ENABLED auto schedule exists (GET /workflows/{id}). Drives the
   *  "Đã lên lịch" / "Chỉ chạy thủ công" badge. Absent on the list endpoint. */
  is_scheduled?: boolean;
}

type CreatedRange = 'any' | '7d' | '30d' | '90d';

interface FilterState {
  departments: string[];
  createdRange: CreatedRange;
  trigger: ('manual' | 'scheduled')[];
}

interface DeptTab {
  key: string;
  /** i18n message id (preferred for curated depts) … */
  labelId?: string;
  /** … or a raw label from the DB when no i18n key exists. */
  labelText?: string;
  icon: LucideIcon;
  /** domain-substring filters used to match a template's domain to this dept. */
  domains: string[];
}

type SortMode = 'name_asc' | 'name_desc' | 'runs_desc' | 'runs_asc';
type ViewMode = 'card' | 'compact';

// Maps the DB department `icon` string (lucide icon name) → the lucide component.
// Unknown / empty icon falls back to Folder so a newly-seeded dept renders without
// an FE deploy. The set covers the icons the department seed currently uses.
const DEPT_ICONS: Record<string, LucideIcon> = {
  DollarSign,
  Users,
  Package,
  Stethoscope,
  Landmark,
  Folder,
};

// Curated i18n label keys for the well-known seeded departments. A dept slug not in
// this map falls back to its DB `name` (so a newly-added dept is still labelled).
const DEPT_LABEL_IDS: Record<string, string> = {
  finance: 'templates.dept.finance',
  hr: 'templates.dept.hr',
  procurement: 'templates.dept.procurement',
  bank: 'templates.dept.bank',
};

const FEATURED_THRESHOLD = 50;

export default function TemplatesV2() {
  const intl = useIntl();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [activeDept, setActiveDept] = useState('all');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [sortMode, setSortMode] = useState<SortMode>('name_asc');
  const [viewMode, setViewMode] = useState<ViewMode>(
    () => (localStorage.getItem('templates.viewMode') as ViewMode) ?? 'card',
  );
  const [filters, setFilters] = useState<FilterState>({
    departments: [],
    createdRange: 'any',
    trigger: [],
  });
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [deleteId, setDeleteId] = useState<string | null>(null);
  const pageSize = 12; // one full gallery grid (3 cols × 4 rows)

  useEffect(() => {
    localStorage.setItem('templates.viewMode', viewMode);
  }, [viewMode]);

  // Department tabs sourced from the DB catalog (sot-closeout A1 — Department SoT).
  // Each row carries `domain_filters` (the curated substring grouping) + `icon`, so
  // the dept→domain filter is derived from the DB instead of a hardcoded map. An
  // "all" tab is prepended. While the catalog loads, only "all" shows (graceful).
  // MOVED above the query so the server-side filter params can resolve the grouping.
  const { departments: deptCatalog } = useDepartments();
  const DEPARTMENTS = useMemo<DeptTab[]>(() => {
    const all: DeptTab = { key: 'all', labelId: 'templates.dept.all', icon: Folder, domains: [] };
    const tabs = deptCatalog.map<DeptTab>((d) => ({
      key: d.slug,
      labelId: DEPT_LABEL_IDS[d.slug],
      labelText: DEPT_LABEL_IDS[d.slug] ? undefined : d.name,
      icon: DEPT_ICONS[d.icon ?? ''] ?? Folder,
      domains: d.domain_filters ?? [],
    }));
    return [all, ...tabs];
  }, [deptCatalog]);

  // Debounce the free-text search so we don't fire a server request per keystroke.
  const [debouncedQuery, setDebouncedQuery] = useState('');
  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(query.trim()), 300);
    return () => clearTimeout(t);
  }, [query]);

  // Phase-2 SERVER-SIDE filter params: department (tab OR multi-select → domain
  // substrings), created range → ISO cutoff, trigger → manual/scheduled, search, sort.
  // The backend pushes all of these into the COUNT + page (paginate_query), so the pager
  // is accurate over the WHOLE filtered set — no client-side page-scoped filtering.
  const serverParams = useMemo(() => {
    let domains: string[] = [];
    if (activeDept !== 'all') {
      domains = DEPARTMENTS.find((d) => d.key === activeDept)?.domains ?? [];
    } else if (filters.departments.length > 0) {
      domains = DEPARTMENTS.filter((d) => filters.departments.includes(d.key)).flatMap((d) => d.domains);
    }
    const daysMap: Record<string, number> = { '7d': 7, '30d': 30, '90d': 90 };
    const days = daysMap[filters.createdRange] ?? 0;
    const createdAfter = days > 0
      ? new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString()
      : undefined;
    const trigger = filters.trigger.length === 1 ? filters.trigger[0] : undefined;
    const sort = sortMode === 'name_asc' || sortMode === 'name_desc' ? sortMode : undefined;
    return {
      page, page_size: pageSize,
      ...(debouncedQuery ? { q: debouncedQuery } : {}),
      ...(domains.length ? { domains: domains.join(',') } : {}),
      ...(createdAfter ? { created_after: createdAfter } : {}),
      ...(trigger ? { trigger } : {}),
      ...(sort ? { sort } : {}),
    };
  }, [page, activeDept, filters, debouncedQuery, sortMode, DEPARTMENTS]);

  // Reset to page 1 whenever a filter / sort / search changes — else you can land on an
  // out-of-range page of a now-smaller filtered set (blank grid).
  useEffect(() => {
    setPage(1);
  }, [debouncedQuery, activeDept, filters, sortMode]);

  const { data: page_data, isLoading, isPlaceholderData, error, refetch } = useQuery({
    queryKey: ['workflows', serverParams],
    queryFn: () => api.workflows(serverParams),
    placeholderData: keepPreviousData,
  });
  const items: Workflow[] = useMemo(() => (page_data?.items ?? []) as Workflow[], [page_data]);
  const total = page_data?.total ?? 0;

  const cloneMutation = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => api.cloneWorkflow(id, name),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['workflows'] });
      toast.success(intl.formatMessage({ id: 'templates.clone.success', defaultMessage: 'Đã nhân bản quy trình' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'templates.clone.error')),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteWorkflow(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['workflows'] });
      qc.invalidateQueries({ queryKey: ['teams'] });
      toast.success(intl.formatMessage({ id: 'templates.delete.success', defaultMessage: 'Đã xoá quy trình' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'templates.delete.error')),
  });

  // Phase-2: filtering + sorting are SERVER-SIDE (see serverParams + list_workflows).
  // The page is already the filtered, sorted, paginated slice — render it as-is.
  const sorted = items;

  const activeFilterCount =
    (filters.departments.length > 0 ? 1 : 0) +
    (filters.createdRange !== 'any' ? 1 : 0) +
    (filters.trigger.length > 0 ? 1 : 0);

  return (
    <div className="space-y-6">
      <PageHeader
        title={intl.formatMessage({ id: 'templates.title' })}
        subtitle={intl.formatMessage({ id: 'templates.subtitle' })}
        action={
          <Button asChild>
            <Link to="/teams/new">
              {intl.formatMessage({ id: 'templates.newTemplate' })}
            </Link>
          </Button>
        }
      />

      {/* Department tabs + search/sort/view controls */}
      <div className="flex items-center gap-2 border-b border-line-soft">
        {/* Tabs scroll independently so the right-side controls are never clipped */}
        <div className="flex gap-0 overflow-x-auto flex-1 min-w-0">
          {DEPARTMENTS.map((d) => {
            const isActive = activeDept === d.key;
            const Icon = d.icon;
            return (
              <Button
                key={d.key}
                variant="ghost"
                size="sm"
                data-testid="dept-tab"
                data-active={isActive ? 'true' : 'false'}
                onClick={() => setActiveDept(d.key)}
                className={cn(
                  'rounded-none border-b-2 whitespace-nowrap px-3',
                  isActive
                    ? 'border-current font-medium'
                    : 'border-transparent text-muted-foreground hover:text-ink-2',
                )}
                style={isActive ? { color: 'var(--brand)', borderBottomColor: 'var(--brand)' } : undefined}
              >
                <Icon size={14} strokeWidth={1.5} className="shrink-0" aria-hidden />
                <span>{d.labelId ? intl.formatMessage({ id: d.labelId }) : d.labelText}</span>
              </Button>
            );
          })}
        </div>

        <div className="shrink-0 flex items-center gap-2 pb-1">
          <div className="relative">
            <Search strokeWidth={1.5} className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden />
            <Input
              type="search"
              placeholder={intl.formatMessage({ id: 'templates.searchPlaceholder' })}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="pl-8 h-8 w-44 text-sm"
            />
          </div>

          {/* Filters toggle */}
          <Button
            variant="outline"
            size="sm"
            className={cn('h-8 gap-1.5 text-sm', filtersOpen && 'bg-muted')}
            onClick={() => setFiltersOpen((v) => !v)}
          >
            <SlidersHorizontal size={14} strokeWidth={1.5} aria-hidden />
            {intl.formatMessage({ id: 'templates.filters.button', defaultMessage: 'Bộ lọc' })}
            {activeFilterCount > 0 && (
              <span className="ml-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary text-[10px] font-medium text-primary-foreground px-1">
                {activeFilterCount}
              </span>
            )}
          </Button>

          <Select value={sortMode} onValueChange={(v) => setSortMode(v as SortMode)}>
            <SelectTrigger className="h-8 w-36 text-sm focus:ring-0 focus:ring-offset-0" aria-label="Sort order">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="name_asc">Name A→Z</SelectItem>
              <SelectItem value="name_desc">Name Z→A</SelectItem>
              <SelectItem value="runs_desc">Most runs</SelectItem>
              <SelectItem value="runs_asc">Fewest runs</SelectItem>
            </SelectContent>
          </Select>

          <div className="flex items-center h-8">
            <Button
              variant="ghost"
              size="icon"
              className={cn('h-8 w-8 rounded-l-md rounded-r-none border border-r-0 border-input focus-visible:ring-0', viewMode === 'card' && 'bg-muted')}
              onClick={() => setViewMode('card')}
              aria-label="Card view"
            >
              <LayoutList className="h-3.5 w-3.5" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className={cn('h-8 w-8 rounded-r-md rounded-l-none border border-input focus-visible:ring-0', viewMode === 'compact' && 'bg-muted')}
              onClick={() => setViewMode('compact')}
              aria-label="Compact view"
            >
              <List className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </div>

      {/* Inline filter panel — full width, pushes cards below */}
      {filtersOpen && (
        <div className="rounded-lg border border-line-soft bg-paper p-4">
          <div className="grid grid-cols-3 gap-6">
            {/* Department multi-select */}
            <div className="space-y-3">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                {intl.formatMessage({ id: 'templates.filters.department', defaultMessage: 'Phòng ban' })}
              </p>
              <div className="space-y-2">
                {DEPARTMENTS.filter((d) => d.key !== 'all').map((dept) => (
                  <label key={dept.key} className="flex items-center gap-2 text-sm cursor-pointer">
                    <Checkbox
                      checked={filters.departments.includes(dept.key)}
                      disabled={activeDept !== 'all'}
                      onCheckedChange={(checked) => {
                        setFilters((prev) => ({
                          ...prev,
                          departments: checked
                            ? [...prev.departments, dept.key]
                            : prev.departments.filter((k) => k !== dept.key),
                        }));
                      }}
                    />
                    <span className={activeDept !== 'all' ? 'text-muted-foreground' : ''}>
                      {dept.labelId ? intl.formatMessage({ id: dept.labelId }) : dept.labelText}
                    </span>
                  </label>
                ))}
              </div>
            </div>

            {/* Created time range */}
            <div className="space-y-3">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                {intl.formatMessage({ id: 'templates.filters.created', defaultMessage: 'Ngày tạo' })}
              </p>
              <RadioGroup
                value={filters.createdRange}
                onValueChange={(v) => setFilters((prev) => ({ ...prev, createdRange: v as CreatedRange }))}
                className="space-y-2"
              >
                {([
                  ['7d', 'templates.filters.created.7d'],
                  ['30d', 'templates.filters.created.30d'],
                  ['90d', 'templates.filters.created.90d'],
                  ['any', 'templates.filters.created.any'],
                ] as const).map(([value, id]) => (
                  <label key={value} className="flex items-center gap-2 text-sm cursor-pointer">
                    <RadioGroupItem value={value} />
                    <span>{intl.formatMessage({ id })}</span>
                  </label>
                ))}
              </RadioGroup>
            </div>

            {/* Trigger type */}
            <div className="space-y-3">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                {intl.formatMessage({ id: 'templates.filters.trigger', defaultMessage: 'Kích hoạt' })}
              </p>
              <div className="space-y-2">
                {([
                  ['manual', 'templates.filters.trigger.manual'],
                  ['scheduled', 'templates.filters.trigger.scheduled'],
                ] as const).map(([value, id]) => (
                  <label key={value} className="flex items-center gap-2 text-sm cursor-pointer">
                    <Checkbox
                      checked={filters.trigger.includes(value)}
                      onCheckedChange={(checked) => {
                        setFilters((prev) => ({
                          ...prev,
                          trigger: checked
                            ? [...prev.trigger, value]
                            : prev.trigger.filter((t) => t !== value),
                        }));
                      }}
                    />
                    <span>{intl.formatMessage({ id })}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Gallery / Compact list */}
      {isLoading ? (
        viewMode === 'compact' ? (
          <div className="divide-y divide-line-soft rounded-lg border border-line-soft overflow-hidden">
            {[1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-11 w-full" />)}
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-48 w-full rounded-xl" />
            ))}
          </div>
        )
      ) : error ? (
        <ErrorState message={String((error as Error)?.message || error)} onRetry={() => refetch()} />
      ) : sorted.length === 0 ? (
        <EmptyState
          icon={<EmptyIllustration variant="grid" />}
          title={intl.formatMessage({ id: 'templates.empty.title' })}
          description={intl.formatMessage({ id: 'templates.empty.body' })}
        />
      ) : viewMode === 'compact' ? (
        <WorkflowCompactList
          workflows={sorted}
          intl={intl}
          onRun={(id) => navigate(`/workflows/${id}/run`)}
          onClone={(id, name) => cloneMutation.mutate({ id, name })}
          onDelete={(id) => setDeleteId(id)}
        />
      ) : (
        <motion.div
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
          variants={stagger()}
          initial="hidden"
          animate="visible"
        >
          {sorted.map((w) => (
            <TemplateCardV2
              key={w.id}
              workflow={w}
              intl={intl}
              onClone={(id, name) => cloneMutation.mutate({ id, name })}
              onDelete={(id) => setDeleteId(id)}
            />
          ))}
        </motion.div>
      )}

      {/* Server-driven pager — the COUNT + page now reflect the active filters
          (server-side, Phase 2), so it is accurate over the whole filtered set. */}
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
        open={!!deleteId}
        onOpenChange={(o) => { if (!o) setDeleteId(null); }}
        title={intl.formatMessage({ id: 'templates.delete.confirm', defaultMessage: 'Xoá công việc này?' })}
        description={intl.formatMessage({ id: 'templates.deleteDialog.body', defaultMessage: 'Công việc sẽ được lưu trữ và lịch chạy tự động bị huỷ. Hành động này không thể hoàn tác.' })}
        variant="destructive"
        confirmLabel={intl.formatMessage({ id: 'templates.action.delete', defaultMessage: 'Xoá' })}
        cancelLabel={intl.formatMessage({ id: 'common.cancel', defaultMessage: 'Huỷ' })}
        onConfirm={() => { if (deleteId) deleteMutation.mutate(deleteId); }}
      />
    </div>
  );
}

function WorkflowCompactList({
  workflows,
  intl,
  onRun,
  onClone,
  onDelete,
}: {
  workflows: Workflow[];
  intl: ReturnType<typeof useIntl>;
  onRun: (id: string) => void;
  onClone: (id: string, name: string) => void;
  onDelete: (id: string) => void;
}) {
  return (
    <div className="rounded-lg border border-line-soft overflow-hidden">
      {/* Column headers */}
      <div className="grid grid-cols-[1fr_minmax(100px,120px)_60px_60px_140px] gap-4 items-center px-4 py-2 bg-muted/40 border-b border-line-soft text-xs font-medium uppercase tracking-wide text-muted-foreground">
        <span>{intl.formatMessage({ id: 'templates.col.name', defaultMessage: 'Tên' })}</span>
        <span className="hidden md:block">{intl.formatMessage({ id: 'templates.col.creator', defaultMessage: 'Người tạo' })}</span>
        <span className="hidden sm:block text-center">{intl.formatMessage({ id: 'templates.col.inputs', defaultMessage: 'Inputs' })}</span>
        <span className="hidden sm:block text-center">{intl.formatMessage({ id: 'templates.col.steps', defaultMessage: 'Steps' })}</span>
        <span className="text-center">{intl.formatMessage({ id: 'templates.col.actions', defaultMessage: 'Thao tác' })}</span>
      </div>

      {/* Rows */}
      <div className="divide-y divide-line-soft">
        {workflows.map((w) => (
          <div
            key={w.id}
            className="grid grid-cols-[1fr_minmax(100px,120px)_60px_60px_140px] gap-4 items-center px-4 py-2.5 hover:bg-muted/30 transition-colors"
          >
            {/* Name + department */}
            <div className="flex items-center gap-3 min-w-0">
              <BrandAvatar domain={w.domain ?? ''} size={32} />
              <div className="min-w-0">
                <span className="font-medium text-sm truncate block">{w.name}</span>
                <span className="text-xs text-muted-foreground truncate block">{w.owner ?? w.domain}</span>
              </div>
            </div>

            {/* Creator */}
            <span className="text-xs text-muted-foreground hidden md:block truncate">
              {w.created_by ?? '—'}
            </span>

            {/* Inputs */}
            <span className="text-xs text-muted-foreground hidden sm:block text-center">
              {w.input_count ?? '—'}
            </span>

            {/* Steps */}
            <span className="text-xs text-muted-foreground hidden sm:block text-center">
              {w.step_count ?? '—'}
            </span>

            {/* Actions */}
            <div className="flex items-center gap-1 justify-center shrink-0">
              <Button
                size="sm"
                className="h-7 px-2.5 text-xs"
                onClick={() => onRun(w.id)}
              >
                <Play size={11} strokeWidth={1.5} className="mr-1" aria-hidden />
                {intl.formatMessage({ id: 'templates.action.start' })}
              </Button>
              <Button
                variant="outline"
                size="icon"
                className="h-7 w-7"
                aria-label={intl.formatMessage({ id: 'templates.action.clone' })}
                onClick={() => {
                  const newName = prompt(
                    intl.formatMessage({ id: 'templates.clone.prompt', defaultMessage: 'Tên quy trình mới:' }),
                    `${w.name} (copy)`,
                  );
                  if (newName) onClone(w.id, newName);
                }}
              >
                <Copy size={12} strokeWidth={1.5} aria-hidden />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7 text-muted-foreground hover:text-status-err hover:bg-status-err-bg"
                aria-label={intl.formatMessage({ id: 'templates.action.delete', defaultMessage: 'Xoá' })}
                onClick={() => onDelete(w.id)}
              >
                <Trash2 size={12} strokeWidth={1.5} aria-hidden />
              </Button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function TemplateCardV2({
  workflow,
  intl,
  onClone,
  onDelete,
}: {
  workflow: Workflow;
  intl: ReturnType<typeof useIntl>;
  onClone: (id: string, name: string) => void;
  onDelete: (id: string) => void;
}) {
  const [detailOpen, setDetailOpen] = useState(false);

  // Resolve the workflow detail (GET /workflows/{id}) eagerly so the schedule badge
  // ("Đã lên lịch" / "Chỉ chạy thủ công", from `is_scheduled`) is visible on the
  // card without opening the detail dialog. Cached 60s + react-query dedupes, so the
  // dialog reuses the same cache entry (no second fetch on open).
  const { data: detail, isLoading: detailLoading } = useQuery<Workflow>({
    queryKey: ['workflow', workflow.id],
    queryFn: () => api.workflow(workflow.id),
    staleTime: 60_000,
  });

  const resolved = detail ?? workflow;
  // `is_scheduled` is only derived server-side on the detail endpoint; until the
  // detail resolves we omit the badge (rather than guess) to avoid a flash of the
  // wrong state.
  const isScheduled = detail?.is_scheduled;
  const inputs = (
    (resolved.inputs ?? resolved.definition?.inputs ?? []) as WorkflowInput[]
  ).filter((i) => i.name);

  const steps = resolved.steps ?? resolved.definition?.steps ?? [];

  const stepsCount = steps.length || (workflow.step_count ?? 0);
  const inputsCount = inputs.length || (workflow.input_count ?? 0);
  const isFeatured = (workflow.runs_this_month ?? 0) > FEATURED_THRESHOLD;

  return (
    <motion.div
      data-testid="workflow-card"
      variants={fadeInUp}
      {...hoverLift}
      className={cn(
        'group flex flex-col rounded-lg border border-line-soft bg-paper p-5 shadow-1 transition-shadow hover:shadow-2',
        isFeatured && 'bg-gradient-to-br from-paper to-accent-soft/40',
      )}
    >
      <div className="flex items-start gap-3">
        <BrandAvatar domain={workflow.domain ?? ''} size={40} />
        <div className="min-w-0 flex-1">
          <h3 className="text-h3 line-clamp-2 leading-snug">{workflow.name}</h3>
          <div className="flex items-center gap-1.5 flex-wrap mt-1">
            <span className="text-xs px-1.5 py-0.5 rounded bg-bg text-muted-foreground">
              v{workflow.version}
            </span>
            {isFeatured && (
              <span
                className="text-xs px-1.5 py-0.5 rounded"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                {intl.formatMessage({ id: 'templates.featured' })}
              </span>
            )}
          </div>
          <span className="inline-block mt-1 text-xs px-1.5 py-0.5 rounded bg-accent-soft text-accent truncate max-w-full">
            {workflow.owner ?? workflow.domain}
          </span>
        </div>
      </div>

      <p className="text-small text-muted-foreground flex-1 line-clamp-3 mt-3">{workflow.description}</p>

      <div className="flex flex-wrap gap-x-3 gap-y-1 text-small text-muted-foreground mt-3 pt-3 border-t border-line-soft">
        {workflow.runs_this_month != null && (
          <span>{intl.formatMessage({ id: 'templates.stat.runs' }, { n: workflow.runs_this_month })}</span>
        )}
        {workflow.avg_duration && <span>{workflow.avg_duration}</span>}
        <button
          type="button"
          className="text-small text-muted-foreground hover:underline underline-offset-2 transition-colors text-left"
          onClick={() => setDetailOpen(true)}
        >
          {intl.formatMessage({ id: 'templates.stat.steps' }, { inputs: inputsCount, steps: stepsCount })}
        </button>
        {isScheduled !== undefined && (
          <span
            data-testid="tc-schedule-badge"
            className={cn(
              'text-small',
              isScheduled ? 'text-status-ok-text' : 'text-muted-foreground',
            )}
          >
            {intl.formatMessage({
              id: isScheduled ? 'team_creation.templates.scheduled_badge' : 'team_creation.templates.manual_badge',
            })}
          </span>
        )}
      </div>

      <div className="flex gap-2 mt-4">
        <Button asChild className="flex-1" size="sm">
          <Link to={`/workflows/${workflow.id}/run`}>
            <Play size={14} strokeWidth={1.5} className="mr-1" aria-hidden />
            {intl.formatMessage({ id: 'templates.action.start' })}
          </Link>
        </Button>
        <Button
          variant="outline"
          size="icon"
          aria-label={intl.formatMessage({ id: 'templates.action.clone' })}
          onClick={() => {
            const newName = prompt(intl.formatMessage({ id: 'templates.clone.prompt', defaultMessage: 'Tên quy trình mới:' }), `${workflow.name} (copy)`);
            if (newName) onClone(workflow.id, newName);
          }}
        >
          <Copy size={14} strokeWidth={1.5} aria-hidden />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label={intl.formatMessage({ id: 'templates.action.delete', defaultMessage: 'Xoá' })}
          title={intl.formatMessage({ id: 'templates.action.delete', defaultMessage: 'Xoá' })}
          onClick={() => onDelete(workflow.id)}
          className="opacity-0 group-hover:opacity-100 transition-opacity text-muted-foreground hover:text-status-err hover:bg-status-err-bg"
        >
          <Trash2 size={14} strokeWidth={1.5} aria-hidden />
        </Button>
      </div>

      <Dialog open={detailOpen} onOpenChange={setDetailOpen}>
        <DialogContent className="max-w-lg max-h-[80vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="text-h2">{workflow.name}</DialogTitle>
            {workflow.description && (
              <p className="text-small text-muted-foreground mt-1">{workflow.description}</p>
            )}
          </DialogHeader>

          <div className="divide-y divide-line-soft mt-2">
            <div className="py-4">
              <p className="text-small font-semibold uppercase tracking-wide text-muted-foreground mb-3">
                Inputs ({inputsCount})
              </p>
              {detailLoading ? (
                <div className="space-y-2">
                  {Array.from({ length: inputsCount || 2 }).map((_, i) => (
                    <Skeleton key={i} className="h-10 w-full rounded-md" />
                  ))}
                </div>
              ) : inputs.length === 0 ? (
                <p className="text-small text-muted-foreground italic">No inputs required.</p>
              ) : (
                <ul className="space-y-3">
                  {inputs.map((inp) => (
                    <li key={inp.name} className="rounded-md border border-line-soft bg-bg px-3 py-2">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-small font-semibold">{inp.name}</span>
                        <span className="text-tiny px-1.5 py-0.5 rounded bg-paper font-mono text-muted-foreground border border-line-soft">
                          {inp.type}
                        </span>
                        <span className={cn('text-tiny font-medium ml-auto', inp.required ? 'text-status-err' : 'text-muted-foreground')}>
                          {inp.required ? 'required' : 'optional'}
                        </span>
                      </div>
                      {inp.description && (
                        <p className="text-small text-muted-foreground mt-1">{inp.description}</p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {(detailLoading || steps.length > 0) && (
              <div className="py-4">
                <p className="text-small font-semibold uppercase tracking-wide text-muted-foreground mb-3">
                  Steps ({stepsCount})
                </p>
                {detailLoading ? (
                  <div className="space-y-2">
                    {Array.from({ length: stepsCount || 3 }).map((_, i) => (
                      <Skeleton key={i} className="h-6 w-full rounded-md" />
                    ))}
                  </div>
                ) : (
                  <ol className="space-y-2">
                    {steps.map((step, i) => (
                      <li key={step.id} className="flex gap-3 items-start">
                        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-bg border border-line-soft text-tiny font-mono text-muted-foreground">
                          {i + 1}
                        </span>
                        <span className="text-small pt-0.5">{step.title ?? step.capability ?? step.type ?? step.id}</span>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>
    </motion.div>
  );
}
