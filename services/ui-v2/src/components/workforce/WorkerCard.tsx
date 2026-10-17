/**
 * Thẻ một nhân viên số trong danh sách `/workforce`.
 *
 * Presentational: không tự fetch, không giữ state — trang truyền `worker` vào.
 * Mọi màu qua semantic token (rules.md §3.7).
 */
import { Link } from "react-router-dom";
import { AlertCircle, ArrowRight, CalendarClock, Layers3, MapPin, ShieldCheck, UserRound } from "lucide-react";
import { Badge, Card } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import {
  delegationLabel, okRateLabel, type Worker, visibilityLabel, workerStatusChip, workplaceLabel,
} from "@/lib/workforceApi";

export function WorkerCard({ worker }: { worker: Worker }) {
  const status = workerStatusChip(worker.status);
  const unitPath = worker.org_unit ? [...worker.org_unit.path] : [];
  // `path` đã gồm chính bộ phận của nhân viên số (CTE đi từ gốc xuống) — hiện
  // breadcrumb khi sâu hơn 1 cấp, còn lại chỉ cần tên bộ phận.
  const breadcrumb = unitPath.length > 1 ? unitPath.join(" › ") : worker.org_unit?.name;

  return (
    <Link
      to={`/workforce/${encodeURIComponent(worker.worker_id)}`}
      className="block rounded-2xl focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      aria-label={`Xem hồ sơ nhân viên số ${worker.display_name}`}
    >
      <Card className="neon-hover group h-full p-6 hover:-translate-y-1 hover:border-accent/45 hover:shadow-[var(--shadow-card-hover)]">
        <div className="flex h-full flex-col">
          <div className="flex items-start justify-between gap-4">
            <div className="grid h-11 w-11 place-items-center rounded-xl bg-tab-teams-bg text-tab-teams">
              <UserRound className="h-5 w-5" aria-hidden="true" />
            </div>
            <Badge className={status.cls}>{status.text}</Badge>
          </div>

          <div className="mt-5">
            <h2 className="text-lg font-semibold tracking-tight text-ink">{worker.display_name}</h2>
            <p className="mt-1 text-sm text-muted">
              {worker.job_role?.name ?? "Chưa gán chức danh"}
            </p>
            {breadcrumb && (
              <p className="mt-2 flex items-center gap-1.5 text-xs text-muted">
                <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span className="truncate">{breadcrumb}</span>
              </p>
            )}
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Badge className="bg-line-soft text-muted">{visibilityLabel(worker.visibility)}</Badge>
              <Badge className="bg-line-soft text-muted">{workplaceLabel(worker.workplace)}</Badge>
              <Badge className="bg-status-info-bg text-status-info">
                <ShieldCheck className="mr-1 inline h-3 w-3" aria-hidden="true" />
                {delegationLabel(worker.delegation_level)}
              </Badge>
            </div>
          </div>

          <div className="mt-auto flex items-end justify-between gap-4 border-t border-line-soft pt-4 text-xs text-muted">
            <div className="space-y-1.5">
              <span className="flex items-center gap-1.5">
                <Layers3 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                {worker.workflows.length} quy trình phụ trách
              </span>
              <span className="block">
                30 ngày: {worker.usage?.runs_30d ?? 0} ca · {okRateLabel(worker.usage?.ok_rate)}
              </span>
              {worker.usage?.last_run_at && (
                <span className="flex items-center gap-1.5">
                  <CalendarClock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  Gần nhất: {fmtDateTime(worker.usage.last_run_at)}
                </span>
              )}
              {worker.open_issues > 0 && (
                <span className="flex items-center gap-1.5 text-status-warn">
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  {worker.open_issues} việc cần xử lý
                </span>
              )}
            </div>
            <span className="inline-flex items-center gap-1 font-semibold text-accent">
              Xem hồ sơ
              <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" aria-hidden="true" />
            </span>
          </div>
        </div>
      </Card>
    </Link>
  );
}
