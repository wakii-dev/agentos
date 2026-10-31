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
import { defineMessages, t } from "@/lib/i18n";
import {
  delegationLabel, okRateLabel, type Worker, visibilityLabel, workerStatusChip, workplaceLabel,
} from "@/lib/workforceApi";

const MSG = defineMessages({
  openAria: { id: "work.workforce.card.open-aria", defaultMessage: "Xem hồ sơ nhân viên số {name}", description: "aria-label thẻ nhân viên số; {name} = tên nhân viên số" },
  noJobRole: { id: "work.workforce.card.no-job-role", defaultMessage: "Chưa gán chức danh", description: "Khi nhân viên số chưa có chức danh" },
  workflows: { id: "work.workforce.card.workflows", defaultMessage: "{n, plural, other {# quy trình phụ trách}}", description: "Số quy trình nhân viên số phụ trách" },
  usage30d: { id: "work.workforce.card.usage-30d", defaultMessage: "30 ngày: {count} ca · {rate}", description: "Số ca làm 30 ngày qua; {count} = số ca, {rate} = nhãn tỉ lệ đạt" },
  lastRun: { id: "work.workforce.card.last-run", defaultMessage: "Gần nhất: {at}", description: "Thời điểm ca làm gần nhất; {at} = ngày giờ đã định dạng" },
  openIssues: { id: "work.workforce.card.open-issues", defaultMessage: "{n, plural, other {# việc cần xử lý}}", description: "Số việc (báo sai) đang mở cần xử lý" },
  viewProfile: { id: "work.workforce.card.view-profile", defaultMessage: "Xem hồ sơ", description: "Chữ dẫn sang hồ sơ nhân viên số" },
});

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
      aria-label={t(MSG.openAria, { name: worker.display_name })}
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
            <h2 className="text-lg font-semibold tracking-tight text-ink" data-i18n="user-content">{worker.display_name}</h2>
            <p className="mt-1 text-sm text-muted">
              {worker.job_role?.name ?? t(MSG.noJobRole)}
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
                {t(MSG.workflows, { n: worker.workflows.length })}
              </span>
              <span className="block">
                {t(MSG.usage30d, { count: worker.usage?.runs_30d ?? 0, rate: okRateLabel(worker.usage?.ok_rate) })}
              </span>
              {worker.usage?.last_run_at && (
                <span className="flex items-center gap-1.5">
                  <CalendarClock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  {t(MSG.lastRun, { at: fmtDateTime(worker.usage.last_run_at) })}
                </span>
              )}
              {worker.open_issues > 0 && (
                <span className="flex items-center gap-1.5 text-status-warn">
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  {t(MSG.openIssues, { n: worker.open_issues })}
                </span>
              )}
            </div>
            <span className="inline-flex items-center gap-1 font-semibold text-accent">
              {t(MSG.viewProfile)}
              <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" aria-hidden="true" />
            </span>
          </div>
        </div>
      </Card>
    </Link>
  );
}
