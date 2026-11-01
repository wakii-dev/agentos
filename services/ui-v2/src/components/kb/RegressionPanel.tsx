/**
 * Mục "Ca kiểm hồi quy" trong tab Câu chưa trả lời được (spec kb-learning-loop R-3): bộ ca +
 * các lần chạy lại + "Chạy ngay". Job hằng đêm chạy tối đa `kb.regression.max_cases_per_night`
 * ca/đơn vị (OQ-3, cấu hình ở Quản trị → Cấu hình KB) qua đúng cửa `/kb/chat` của nhân viên.
 * "Chạy ngay" khi đã có lần chờ/đang chạy ⇒ 409, hàng đợi lỗi ⇒ 503 (lần chạy ghi "Lỗi").
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { kbLearningApi } from "@/lib/kbLearningApi";
import { fmtDateTime } from "@/lib/format";
import {
  RUN_STATUS_TONE, learningErrorMessage, passRateText, runStatusLabel, runTriggerLabel, stopReasonLabel,
} from "@/lib/kbLearningLabels";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { RegressionCasesSection } from "@/components/kb/RegressionCasesSection";
import { RegressionRunReport } from "@/components/kb/RegressionRunReport";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  runError: { id: "kb.regression-panel.run-error", defaultMessage: "Không chạy được.", description: "Lỗi" },
  title: { id: "kb.regression-panel.title", defaultMessage: "Các lần chạy lại", description: "Tiêu đề" },
  runNow: { id: "kb.regression-panel.run-now", defaultMessage: "Chạy ngay", description: "Nút" },
  busy: { id: "kb.regression-panel.busy", defaultMessage: "Đang có lần chạy chờ hoặc đang chạy — danh sách tự cập nhật.", description: "Trạng thái" },
  loading: { id: "kb.regression-panel.loading", defaultMessage: "Đang tải các lần chạy…", description: "Spinner" },
  loadError: { id: "kb.regression-panel.load-error", defaultMessage: "Không tải được các lần chạy.", description: "Lỗi" },
  emptyTitle: { id: "kb.regression-panel.empty-title", defaultMessage: "Chưa có lần chạy nào", description: "Rỗng" },
  emptyHint: { id: "kb.regression-panel.empty-hint", defaultMessage: "Job hằng đêm chạy lại các ca đang dùng; bấm Chạy ngay để chạy thử.", description: "Rỗng" },
  caption: { id: "kb.regression-panel.caption", defaultMessage: "Các lần chạy lại bộ ca kiểm", description: "Caption" },
  colRun: { id: "kb.regression-panel.col-run", defaultMessage: "Lần", description: "Tiêu đề cột" },
  colStatus: { id: "kb.regression-panel.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  colRate: { id: "kb.regression-panel.col-rate", defaultMessage: "Tỉ lệ đạt", description: "Tiêu đề cột" },
  colCounts: { id: "kb.regression-panel.col-counts", defaultMessage: "Đạt · không đạt · lỗi", description: "Tiêu đề cột" },
  colAt: { id: "kb.regression-panel.col-at", defaultMessage: "Thời điểm", description: "Tiêu đề cột" },
  colReport: { id: "kb.regression-panel.col-report", defaultMessage: "Báo cáo", description: "Tiêu đề cột" },
  viewAria: { id: "kb.regression-panel.view-aria", defaultMessage: "Xem báo cáo lần chạy #{id}", description: "aria-label" },
  view: { id: "kb.regression-panel.view", defaultMessage: "Xem", description: "Nút" },
});

/** Còn lần chờ/đang chạy ⇒ hỏi lại danh sách mỗi 15 s để thấy trạng thái đổi. */
const ACTIVE_POLL_MS = 15_000;

export function RegressionPanel() {
  const qc = useQueryClient();
  const [openRun, setOpenRun] = useState<number | null>(null);
  const [error, setError] = useState("");
  const groups = useQuery({ queryKey: ["kb", "unanswered", "groups"], queryFn: () => kbLearningApi.unansweredGroups() });
  const runs = useQuery({
    queryKey: ["kb", "regression", "runs"],
    queryFn: () => kbLearningApi.listRuns(),
    refetchInterval: (q) =>
      (q.state.data?.runs ?? []).some((r) => r.status === "queued" || r.status === "running") ? ACTIVE_POLL_MS : false,
  });
  const runNow = useMutation({
    mutationFn: () => kbLearningApi.runNow(),
    onMutate: () => setError(""),
    onSettled: () => void qc.invalidateQueries({ queryKey: ["kb", "regression", "runs"] }),
    onError: (err) => setError(learningErrorMessage(err, t(MSG.runError))),
  });
  const vocab = groups.data?.groups ?? [];
  const rows = runs.data?.runs ?? [];
  const busy = rows.some((r) => r.status === "queued" || r.status === "running");

  return (
    <div className="flex flex-col gap-6">
      <RegressionCasesSection groups={vocab} />

      <section aria-labelledby="kb-regression-runs" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h3 id="kb-regression-runs" className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
          <Button className="ml-auto" disabled={runNow.isPending || busy} onClick={() => runNow.mutate()}>
            <Play className="h-4 w-4" aria-hidden="true" /> {t(MSG.runNow)}
          </Button>
        </div>
        {busy && <p className="text-xs text-muted" role="status">{t(MSG.busy)}</p>}
        {error && <ErrorNote message={error} />}
        {runs.isLoading && <Spinner label={t(MSG.loading)} />}
        {runs.isError && <ErrorNote message={learningErrorMessage(runs.error, t(MSG.loadError))} />}
        {!runs.isLoading && !runs.isError && rows.length === 0 && (
          <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
        )}
        {rows.length > 0 && (
          <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
            <table className="w-full min-w-[48rem] text-left text-sm">
              <caption className="sr-only">{t(MSG.caption)}</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3">{t(MSG.colRun)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colStatus)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colRate)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colCounts)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colAt)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colReport)}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="border-t border-line-soft align-top">
                    <td className="px-4 py-3 text-xs text-muted">#{r.id} · {runTriggerLabel(r.trigger)}</td>
                    <td className="px-4 py-3 text-xs">
                      <Badge className={RUN_STATUS_TONE[r.status] ?? "bg-card-2 text-muted"}>{runStatusLabel(r.status)}</Badge>
                      {r.stop_reason && <p className="mt-1 text-muted">{stopReasonLabel(r.stop_reason)}</p>}
                    </td>
                    <td className="px-4 py-3 font-semibold text-ink">{passRateText(r.pass_rate)}</td>
                    <td className="px-4 py-3 text-xs text-muted">{r.passed} · {r.failed} · {r.errored} / {r.case_count}</td>
                    <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(r.started_at ?? r.created_at)}</td>
                    <td className="px-4 py-3">
                      <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => setOpenRun(r.id)}
                        aria-label={t(MSG.viewAria, { id: r.id })}>{t(MSG.view)}</Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {openRun !== null && <RegressionRunReport runId={openRun} groups={vocab} onClose={() => setOpenRun(null)} />}
    </div>
  );
}
