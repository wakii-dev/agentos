import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { navLabel, TEACH_PATH } from "@/lib/nav";
import { Card, PageHeader, Spinner, EmptyState, ErrorNote, Badge } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { runStatusLabel, workflowStatusLabel } from "@/lib/labels";
import { ArrowRight, CalendarClock, Layers3 } from "lucide-react";

export function WorkflowsPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["workflows"],
    queryFn: () => api.listWorkflows({ page_size: 100 }),
  });

  return (
    <div className="ao-rise">
      <PageHeader
        title="Chạy quy trình"
        desc="Các quy trình của bạn. Mở một quy trình để xem cách hoạt động và chạy."
      />
      {isLoading && <Spinner />}
      {error && <ErrorNote message="Không tải được danh sách quy trình." />}
      {data && data.items.length === 0 && (
        <EmptyState title="Chưa có quy trình nào" hint={`Sang tab “${navLabel(TEACH_PATH)}” để dựng cái đầu tiên.`} />
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {data?.items.map((w) => {
          const last = w.last_run ? runStatusLabel(w.last_run.status) : null;
          return (
            <Link key={w.id} to={`/workflows/${w.id}`} className="block">
              <Card className="neon-hover group h-full p-6 hover:-translate-y-1 hover:border-accent/45 hover:shadow-[var(--shadow-card-hover)]">
                <div className="flex h-full flex-col">
                  <div className="flex items-start justify-between gap-4">
                    <div className="grid h-11 w-11 place-items-center rounded-xl bg-tab-workflows-bg text-tab-workflows"><Layers3 className="h-5 w-5" aria-hidden="true" /></div>
                    {last && <Badge className={last.cls}>{last.text}</Badge>}
                  </div>
                  <div className="mt-5">
                    <div className="flex items-center gap-2">
                      <h2 className="text-lg font-semibold tracking-tight text-ink">{w.name}</h2>
                      <Badge className="bg-line-soft text-muted">{workflowStatusLabel(w.status)}</Badge>
                      {w.scheduled && (
                        <Badge className="bg-status-info-bg text-status-info">Tự động</Badge>
                      )}
                    </div>
                    {w.description && <p className="mt-2 line-clamp-2 text-sm leading-6 text-muted">{w.description}</p>}
                  </div>
                <div className="mt-auto flex items-end justify-between gap-4 border-t border-line-soft pt-4 text-xs text-muted">
                  <div className="space-y-1.5">
                    {w.last_run?.finished_at && <span className="flex items-center gap-1.5"><CalendarClock className="h-3.5 w-3.5"/>Chạy gần nhất: {fmtDateTime(w.last_run.finished_at)}</span>}
                    {w.step_count != null && <span className="block">{w.step_count} bước xử lý</span>}
                  </div>
                  <span className="inline-flex items-center gap-1 font-semibold text-accent">Xem chi tiết <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5"/></span>
                </div>
                </div>
              </Card>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
