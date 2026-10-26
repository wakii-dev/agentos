/**
 * Kết quả "chạy thử" (spec cowork-teach-trial-preview): câu trạng thái tổng +
 * từng bước (tên · trạng thái · tóm tắt/lỗi). Presentational: nhận view đã chiếu
 * từ `teachTrialModel`, mọi chữ ra DOM là text.
 */
import { Badge, Card } from "@/components/ui";

import { type TrialResultView, trialOverallLabel } from "../teachTrialModel";
import { TrialOutputView } from "./TrialOutputView";

export function TrialResultView({ view }: { view: TrialResultView }) {
  const notOk = view.notReady || ["fail", "error", "partial"].includes(view.overall);
  const tone = notOk ? "bg-status-warn-bg text-status-warn" : "bg-status-ok-bg text-status-ok";
  return (
    <Card>
      <div className="flex flex-col gap-2" data-testid="teach-trial-result">
        <div className="flex items-center gap-2">
          <Badge className={tone}>Chạy thử</Badge>
          <span className="text-sm text-ink" data-testid="teach-trial-overall">{trialOverallLabel(view)}</span>
        </div>
        {view.blocking.length > 0 && (
          <ul className="flex flex-col gap-1" data-testid="teach-trial-blocking">
            {view.blocking.map((b) => (
              <li key={b} className="rounded-xl bg-status-warn-bg px-3 py-2 text-sm leading-6 text-ink">{b}</li>
            ))}
          </ul>
        )}
        <TrialOutputView check={view.outputCheck} preview={view.outputPreview} />
        {view.rows.length > 0 && (
          <ul className="flex flex-col gap-1" data-testid="teach-trial-rows">
            {view.rows.map((row, i) => (
              <li key={`${row.name}-${i}`} className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink">
                <div className="flex items-center gap-2">
                  <span className="min-w-0 truncate font-medium">{row.name || "Bước chưa đặt tên"}</span>
                  <Badge className="ml-auto shrink-0 bg-card-2 text-muted">{row.status || "?"}</Badge>
                </div>
                {row.summary && <p className="mt-1 text-xs leading-5 text-muted">{row.summary}</p>}
                {row.error && <p className="mt-1 text-xs leading-5 text-status-err">{row.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
