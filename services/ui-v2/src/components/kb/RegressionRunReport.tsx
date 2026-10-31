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
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  latency: { id: "kb.regression-run-report.latency", defaultMessage: "· {ms} ms", description: "Độ trễ của câu; {ms} đã định dạng" },
  noPrev: { id: "kb.regression-run-report.no-prev", defaultMessage: "Chưa có lần chạy trước để so sánh.", description: "Không có lần trước" },
  vs: { id: "kb.regression-run-report.vs", defaultMessage: "So với lần #{id}", description: "So với lần trước" },
  compared: { id: "kb.regression-run-report.compared", defaultMessage: "{n} ca so được", description: "Số ca so được" },
  green: { id: "kb.regression-run-report.green", defaultMessage: "Chuyển xanh ({n})", description: "Ca chuyển đạt" },
  red: { id: "kb.regression-run-report.red", defaultMessage: "Chuyển đỏ ({n})", description: "Ca chuyển trượt" },
  cases: { id: "kb.regression-run-report.cases", defaultMessage: " · {n}/{cap} ca", description: "Hậu tố số ca" },
  passRate: { id: "kb.regression-run-report.pass-rate", defaultMessage: "Tỉ lệ đạt: <b>{rate}</b> · đạt {passed} · không đạt {failed} · lỗi {errored}", description: "Tỉ lệ đạt; <b> in đậm" },
  byGroup: { id: "kb.regression-run-report.by-group", defaultMessage: "Theo nhóm nguyên nhân", description: "Tiêu đề" },
  noResults: { id: "kb.regression-run-report.no-results", defaultMessage: "Chưa có kết quả.", description: "Rỗng" },
  caption: { id: "kb.regression-run-report.caption", defaultMessage: "Tỉ lệ đạt theo nhóm nguyên nhân", description: "Caption" },
  colGroup: { id: "kb.regression-run-report.col-group", defaultMessage: "Nhóm", description: "Tiêu đề cột" },
  colPassed: { id: "kb.regression-run-report.col-passed", defaultMessage: "Đạt / tổng", description: "Tiêu đề cột" },
  colRate: { id: "kb.regression-run-report.col-rate", defaultMessage: "Tỉ lệ", description: "Tiêu đề cột" },
  colPrev: { id: "kb.regression-run-report.col-prev", defaultMessage: "Lần trước", description: "Tiêu đề cột" },
  perCase: { id: "kb.regression-run-report.per-case", defaultMessage: "Từng ca ({n})", description: "Tiêu đề" },
  caseLine: { id: "kb.regression-run-report.case-line", defaultMessage: "Ca #{id} · kỳ vọng {kind}", description: "Dòng ca" },
  cited: { id: "kb.regression-run-report.cited", defaultMessage: " · trích văn bản {ids}", description: "Hậu tố văn bản đã trích" },
  title: { id: "kb.regression-run-report.title", defaultMessage: "Báo cáo lần chạy #{id}", description: "Tiêu đề hộp thoại" },
  close: { id: "kb.regression-run-report.close", defaultMessage: "Đóng", description: "Nút" },
  loading: { id: "kb.regression-run-report.loading", defaultMessage: "Đang tải báo cáo…", description: "Spinner" },
  loadError: { id: "kb.regression-run-report.load-error", defaultMessage: "Không tải được báo cáo.", description: "Lỗi" },
});

const OUTCOME_TONE: Record<string, string> = {
  pass: "bg-status-ok-bg text-status-ok",
  fail: "bg-status-err-bg text-status-err",
  error: "bg-status-warn-bg text-status-warn",
};

function DeltaSummary({ report }: { report: KbRegressionRunReport }) {
  const d = report.delta;
  if (!d) return <p className="text-xs text-muted">{t(MSG.noPrev)}</p>;
  const ids = (xs: number[]) => (xs.length ? xs.map((x) => `#${x}`).join(", ") : "—");
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-xs">
      <dt className="text-muted">{t(MSG.vs, { id: report.previous_run_id })}</dt>
      <dd className="text-ink">{passRateText(d.previous_pass_rate)} → {passRateText(d.pass_rate)} · {t(MSG.compared, { n: d.compared_cases })}</dd>
      <dt className="text-muted">{t(MSG.green, { n: d.turned_green.length })}</dt>
      <dd className="text-status-ok">{ids(d.turned_green)}</dd>
      <dt className="text-muted">{t(MSG.red, { n: d.turned_red.length })}</dt>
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
        {t(MSG.cases, { n: r.case_count, cap: r.case_cap })}
      </p>
      <p className="text-ink">
        {tNode(MSG.passRate, { rate: passRateText(report.pass_rate), passed: r.passed, failed: r.failed, errored: r.errored, b: (c) => <strong>{c}</strong> })}
      </p>
      <DeltaSummary report={report} />

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold text-ink">{t(MSG.byGroup)}</h3>
        {groupRows.length === 0 ? <p className="text-xs text-muted">{t(MSG.noResults)}</p> : (
          <table className="w-full text-left text-xs">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="text-muted">
              <tr>
                <th scope="col" className="py-1 pr-3 font-medium">{t(MSG.colGroup)}</th>
                <th scope="col" className="py-1 pr-3 font-medium">{t(MSG.colPassed)}</th>
                <th scope="col" className="py-1 pr-3 font-medium">{t(MSG.colRate)}</th>
                <th scope="col" className="py-1 font-medium">{t(MSG.colPrev)}</th>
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
        <h3 className="text-sm font-semibold text-ink">{t(MSG.perCase, { n: report.results.length })}</h3>
        <ul className="flex flex-col gap-2">
          {report.results.map((x) => (
            <li key={x.case_id} className="rounded-xl border border-line px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge className={OUTCOME_TONE[x.outcome] ?? "bg-card-2 text-muted"}>
                  {RESULT_OUTCOME_LABELS[x.outcome] ?? x.outcome}
                </Badge>
                <span className="text-xs text-muted">{t(MSG.caseLine, { id: x.case_id, kind: expectedKindLabel(x.expected_kind) })}</span>
                {x.latency_ms != null && <span className="text-xs text-muted">{t(MSG.latency, { ms: String(Math.round(x.latency_ms)) })}</span>}
              </div>
              <p className="mt-1 text-ink">{x.question_redacted}</p>
              <p className="text-xs text-muted">
                {resultReasonLabel(x.reason)}
                {x.cited_document_ids.length > 0 && t(MSG.cited, { ids: x.cited_document_ids.map((n) => `#${n}`).join(", ") })}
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
    <Modal open size="lg" onClose={onClose} title={t(MSG.title, { id: runId })}
      footer={<Button variant="ghost" onClick={onClose}>{t(MSG.close)}</Button>}>
      {report.isLoading && <Spinner label={t(MSG.loading)} />}
      {report.isError && <ErrorNote message={learningErrorMessage(report.error, t(MSG.loadError))} />}
      {report.data && <RegressionRunReportBody report={report.data} groups={groups} />}
    </Modal>
  );
}
