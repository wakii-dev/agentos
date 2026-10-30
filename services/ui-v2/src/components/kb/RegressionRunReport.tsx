/**
 * Báo cáo một lần chạy lại (spec kb-learning-loop R-3) — `GET /kb/regression/runs/{id}`: tỉ lệ
 * đạt chung + theo nhóm nguyên nhân, so với lần trước (`delta`: tỉ lệ trước/sau, ca chuyển
 * xanh / chuyển đỏ), và từng kết quả. Mọi số do server tính; FE chỉ hiển thị.
 */
import { useQuery } from "@tanstack/react-query";
import { kbLearningApi } from "@/lib/kbLearningApi";
import type { KbRegressionRunReport, KbUnansweredGroupDef } from "@/lib/kbLearningTypes";
import { fmtDateTime } from "@/lib/format";
import {
  RESULT_OUTCOME_LABELS, expectedKindLabel, groupLabel, learningErrorMessage, passRateText,
  resultReasonLabel, runStatusLabel, runTriggerLabel, stopReasonLabel,
} from "@/lib/kbLearningLabels";
import { Badge, Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

const OUTCOME_TONE: Record<string, string> = {
  pass: "bg-status-ok-bg text-status-ok",
  fail: "bg-status-err-bg text-status-err",
  error: "bg-status-warn-bg text-status-warn",
};

function DeltaSummary({ report }: { report: KbRegressionRunReport }) {
  const d = report.delta;
  if (!d) return <p className="text-xs text-muted">Chưa có lần chạy trước để so sánh.</p>;
  const ids = (xs: number[]) => (xs.length ? xs.map((x) => `#${x}`).join(", ") : "—");
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-xs">
      <dt className="text-muted">So với lần #{report.previous_run_id}</dt>
      <dd className="text-ink">{passRateText(d.previous_pass_rate)} → {passRateText(d.pass_rate)} · {d.compared_cases} ca so được</dd>
      <dt className="text-muted">Chuyển xanh ({d.turned_green.length})</dt>
      <dd className="text-status-ok">{ids(d.turned_green)}</dd>
      <dt className="text-muted">Chuyển đỏ ({d.turned_red.length})</dt>
      <dd className="text-status-err">{ids(d.turned_red)}</dd>
    </dl>
  );
}

export function RegressionRunReportBody({ report, groups }: {
  report: KbRegressionRunReport; groups: readonly KbUnansweredGroupDef[];
}) {
  const r = report.run;
  const groupRows = Object.entries(report.groups);
  return (
    <div className="flex flex-col gap-4 text-sm">
      <p className="text-xs text-muted">
        {runTriggerLabel(r.trigger)} · {runStatusLabel(r.status)}
        {r.stop_reason && ` (${stopReasonLabel(r.stop_reason)})`} · {fmtDateTime(r.started_at ?? r.created_at)}
        {` · ${r.case_count}/${r.case_cap} ca`}
      </p>
      <p className="text-ink">
        Tỉ lệ đạt: <strong>{passRateText(report.pass_rate)}</strong> · đạt {r.passed} · không đạt {r.failed} · lỗi {r.errored}
      </p>
      <DeltaSummary report={report} />

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold text-ink">Theo nhóm nguyên nhân</h3>
        {groupRows.length === 0 ? <p className="text-xs text-muted">Chưa có kết quả.</p> : (
          <table className="w-full text-left text-xs">
            <caption className="sr-only">Tỉ lệ đạt theo nhóm nguyên nhân</caption>
            <thead className="text-muted">
              <tr>
                <th scope="col" className="py-1 pr-3 font-medium">Nhóm</th>
                <th scope="col" className="py-1 pr-3 font-medium">Đạt / tổng</th>
                <th scope="col" className="py-1 pr-3 font-medium">Tỉ lệ</th>
                <th scope="col" className="py-1 font-medium">Lần trước</th>
              </tr>
            </thead>
            <tbody>
              {groupRows.map(([code, g]) => (
                <tr key={code} className="border-t border-line-soft">
                  <th scope="row" className="py-1.5 pr-3 font-normal text-ink">{groupLabel(code, groups)}</th>
                  <td className="py-1.5 pr-3 text-ink">{g.passed} / {g.total}</td>
                  <td className="py-1.5 pr-3 font-semibold text-ink">{passRateText(g.pass_rate)}</td>
                  <td className="py-1.5 text-muted">{passRateText(report.delta?.groups[code]?.previous_pass_rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold text-ink">Từng ca ({report.results.length})</h3>
        <ul className="flex flex-col gap-2">
          {report.results.map((x) => (
            <li key={x.case_id} className="rounded-xl border border-line px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge className={OUTCOME_TONE[x.outcome] ?? "bg-card-2 text-muted"}>
                  {RESULT_OUTCOME_LABELS[x.outcome] ?? x.outcome}
                </Badge>
                <span className="text-xs text-muted">Ca #{x.case_id} · kỳ vọng {expectedKindLabel(x.expected_kind)}</span>
                {x.latency_ms != null && <span className="text-xs text-muted">· {Math.round(x.latency_ms)} ms</span>}
              </div>
              <p className="mt-1 text-ink">{x.question_redacted}</p>
              <p className="text-xs text-muted">
                {resultReasonLabel(x.reason)}
                {x.cited_document_ids.length > 0 && ` · trích văn bản ${x.cited_document_ids.map((n) => `#${n}`).join(", ")}`}
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

export function RegressionRunReport({ runId, groups, onClose }: {
  runId: number; groups: readonly KbUnansweredGroupDef[]; onClose: () => void;
}) {
  const report = useQuery({
    queryKey: ["kb", "regression", "run", runId],
    queryFn: () => kbLearningApi.runReport(runId),
  });
  return (
    <Modal open size="lg" onClose={onClose} title={`Báo cáo lần chạy #${runId}`}
      footer={<Button variant="ghost" onClick={onClose}>Đóng</Button>}>
      {report.isLoading && <Spinner label="Đang tải báo cáo…" />}
      {report.isError && <ErrorNote message={learningErrorMessage(report.error, "Không tải được báo cáo.")} />}
      {report.data && <RegressionRunReportBody report={report.data} groups={groups} />}
    </Modal>
  );
}
