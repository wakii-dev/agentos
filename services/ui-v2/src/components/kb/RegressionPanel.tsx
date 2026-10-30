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
    onError: (err) => setError(learningErrorMessage(err, "Không chạy được.")),
  });
  const vocab = groups.data?.groups ?? [];
  const rows = runs.data?.runs ?? [];
  const busy = rows.some((r) => r.status === "queued" || r.status === "running");

  return (
    <div className="flex flex-col gap-6">
      <RegressionCasesSection groups={vocab} />

      <section aria-labelledby="kb-regression-runs" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h3 id="kb-regression-runs" className="text-sm font-semibold text-ink">Các lần chạy lại</h3>
          <Button className="ml-auto" disabled={runNow.isPending || busy} onClick={() => runNow.mutate()}>
            <Play className="h-4 w-4" aria-hidden="true" /> Chạy ngay
          </Button>
        </div>
        {busy && <p className="text-xs text-muted" role="status">Đang có lần chạy chờ hoặc đang chạy — danh sách tự cập nhật.</p>}
        {error && <ErrorNote message={error} />}
        {runs.isLoading && <Spinner label="Đang tải các lần chạy…" />}
        {runs.isError && <ErrorNote message={learningErrorMessage(runs.error, "Không tải được các lần chạy.")} />}
        {!runs.isLoading && !runs.isError && rows.length === 0 && (
          <EmptyState title="Chưa có lần chạy nào" hint="Job hằng đêm chạy lại các ca đang dùng; bấm Chạy ngay để chạy thử." />
        )}
        {rows.length > 0 && (
          <div className="overflow-x-auto rounded-2xl border border-line">
            <table className="w-full min-w-[48rem] text-left text-sm">
              <caption className="sr-only">Các lần chạy lại bộ ca kiểm</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3">Lần</th>
                  <th scope="col" className="px-4 py-3">Trạng thái</th>
                  <th scope="col" className="px-4 py-3">Tỉ lệ đạt</th>
                  <th scope="col" className="px-4 py-3">Đạt · không đạt · lỗi</th>
                  <th scope="col" className="px-4 py-3">Thời điểm</th>
                  <th scope="col" className="px-4 py-3">Báo cáo</th>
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
                        aria-label={`Xem báo cáo lần chạy #${r.id}`}>Xem</Button>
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
