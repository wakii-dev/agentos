/**
 * Hộp chi tiết một dòng ở tab "Chạy lỗi" (spec approvals-rejected-block-failed-runs R-4): ba khối để
 * AMS biết hiện trạng và xử lý tay (#2352) — «Đã tra được» (lời gọi công cụ thành công), «Lỗi»
 * (lỗi từng bước: bước, server.tool, nhóm lỗi, mã lỗi, lúc), «Hệ thống đã giữ lại (chưa gửi)»
 * (lệnh ghi / chuyển giao bị giữ, nguyên văn) — rồi link sang ca làm và lịch sử các lần trước của
 * cùng ticket. Chỉ đọc — nút Chạy lại / Đã xử lý tay ở dòng, không ở đây.
 *
 * Dùng lại `components/sessions/Modal` (focus-trap + Esc + aria-modal — overlay DUY NHẤT của ui-v2).
 * Dữ liệu `GET /approvals/failed-runs/{id}`; mã lỗi chỉ là mã có giới hạn, không có chữ của upstream.
 */
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Modal } from "@/components/sessions/Modal";
import { Badge, Button, ErrorNote, Spinner } from "@/components/ui";
import { FAILED_MSG, failedRunRerunOutcome, failedRunSummary } from "@/components/approvals/FailedRunsPanel.messages";
import { HeldWrites, ReadResults } from "@/components/approvals/FailedRunEvidence";
import { ResultTable } from "@/components/runs/RunResultTables";
import { listLoadErrorMessage } from "@/lib/approvalsApi";
import { fmtDateTime } from "@/lib/format";
import { t, type MessageDescriptor } from "@/lib/i18n";
import {
  FAILED_RUNS_KEY, failedRunsApi, type FailedRunDetail, type FailedRunItem, type FailedRunStatus,
} from "@/lib/failedRunsApi";

const STATUS_LABEL: Record<FailedRunStatus, MessageDescriptor> = {
  open: FAILED_MSG.stOpen,
  superseded: FAILED_MSG.stSuperseded,
  rerun_requested: FAILED_MSG.stRerunRequested,
  resolved_rerun: FAILED_MSG.stResolvedRerun,
  resolved_manual: FAILED_MSG.resolve,
};

const statusText = (status: string): string => {
  const msg = STATUS_LABEL[status as FailedRunStatus];
  return msg ? t(msg) : status;
};

function FaultsTable({ detail, review }: { detail: FailedRunDetail; review: boolean }) {
  const heading = (
    <h3 className="mb-2 text-sm font-semibold text-ink">
      {t(review ? FAILED_MSG.reviewHeading : FAILED_MSG.errorsHeading)}
    </h3>
  );
  if (detail.faults.length === 0) {
    return (
      <section>
        {heading}
        {detail.run_error ? (
          <>
            <h4 className="mb-1 text-xs font-semibold text-muted">{t(FAILED_MSG.runErrorHeading)}</h4>
            <p className="whitespace-pre-line break-words text-sm leading-6 text-muted [overflow-wrap:anywhere]" data-i18n="user-content">
              {detail.run_error}
            </p>
          </>
        ) : <p className="text-sm text-muted">{t(FAILED_MSG.faultsEmpty)}</p>}
      </section>
    );
  }
  const th = "px-2 py-1.5 text-left font-semibold";
  return (
    <section>
      {heading}
      <div className="scrollbar-ui overflow-x-auto rounded-xl border border-line">
        <table className="w-full text-sm">
          <caption className="sr-only">{t(FAILED_MSG.faultsHeading)}</caption>
          <thead className="bg-card-2 text-xs text-muted">
            <tr>
              <th scope="col" className={th}>{t(FAILED_MSG.colStep)}</th>
              <th scope="col" className={th}>{t(FAILED_MSG.colCall)}</th>
              <th scope="col" className={th}>{t(FAILED_MSG.colGroup)}</th>
              <th scope="col" className={th}>{t(FAILED_MSG.colCode)}</th>
              <th scope="col" className={th}>{t(FAILED_MSG.colTime)}</th>
            </tr>
          </thead>
          <tbody>
            {detail.faults.map((f, i) => (
              <tr key={`${f.step}|${f.at}|${i}`} className="border-t border-line align-top">
                <td className="px-2 py-1.5"><code>{f.step ?? "—"}</code></td>
                <td className="px-2 py-1.5 break-all">
                  <code>{[f.server, f.tool].filter(Boolean).join(".") || "—"}</code>
                </td>
                <td className="px-2 py-1.5"><code>{f.reason ?? "—"}</code></td>
                <td className="px-2 py-1.5"><code>{f.code ?? "—"}</code></td>
                <td className="whitespace-nowrap px-2 py-1.5">{f.at ? fmtDateTime(f.at) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function History({ detail }: { detail: FailedRunDetail }) {
  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold text-ink">{t(FAILED_MSG.historyHeading)}</h3>
      {detail.history.length === 0 ? (
        <p className="text-sm text-muted">{t(FAILED_MSG.historyEmpty)}</p>
      ) : (
        <ul className="flex flex-col gap-1.5 text-sm">
          {detail.history.map((h) => (
            <li key={h.id} className="rounded-xl bg-card-2 px-3 py-2">
              <span className="font-medium text-ink">{statusText(h.status)}</span>
              <span className="text-muted">
                {" · "}{fmtDateTime(h.closed_at ?? h.created_at)}
                {h.closed_by && <span data-i18n="user-content"> · {t(FAILED_MSG.historyBy, { name: h.closed_by })}</span>}
              </span>
              {h.close_note && <p className="mt-0.5 break-words text-muted [overflow-wrap:anywhere]" data-i18n="user-content">{h.close_note}</p>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function FailedRunDetailDialog({ item, onClose }: { item: FailedRunItem; onClose: () => void }) {
  const query = useQuery({
    queryKey: [...FAILED_RUNS_KEY, "detail", item.id],
    queryFn: () => failedRunsApi.detail(item.id),
  });
  const detail = query.data;
  const rerunOutcome = failedRunRerunOutcome(detail ?? item);
  return (
    <Modal
      open
      onClose={onClose}
      size="lg"
      title={t(FAILED_MSG.detailTitle, { key: item.item_key })}
      footer={<Button variant="ghost" onClick={onClose}>{t(FAILED_MSG.close)}</Button>}
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2 text-sm text-ink">
          {detail && <Badge className="bg-line-soft text-muted">{statusText(detail.status)}</Badge>}
          <span className="min-w-0 break-words [overflow-wrap:anywhere]">{failedRunSummary(item)}</span>
        </div>
        {rerunOutcome && <p className="break-words text-sm text-status-warn">{rerunOutcome}</p>}
        {query.isLoading && <Spinner />}
        {query.isError && <ErrorNote message={listLoadErrorMessage(query.error)} />}
        {detail && (
          <>
            <ReadResults detail={detail} />
            <FaultsTable detail={detail} review={item.kind === "needs_review"} />
            {/* #2533 R-3: tình hình từng đơn (bảng kết quả quy trình khai) — AMS thấy đủ đơn đã kiểm / đơn cần xử lý tay */}
            {(detail.results ?? []).map((table) => (
              <ResultTable key={table.step_id} table={table} runId={item.run_id} />
            ))}
            <HeldWrites detail={detail} />
            <Link
              to={`/runs/${encodeURIComponent(detail.run_id)}`}
              className="w-fit rounded text-sm text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {t(FAILED_MSG.viewRun)}
            </Link>
            <History detail={detail} />
          </>
        )}
      </div>
    </Modal>
  );
}
