/**
 * Nút "Xuất Excel" của tab "Tổng quan" (spec insights-ticket-dashboard R-7, R-8, §Design 5): không có `target` ⇒ tệp
 * toàn màn, có ⇒ đủ mọi dòng của danh sách đang xem (không chỉ trang đang hiện). Nội dung tải qua
 * `insightsTicketsApi.exportBlob` → `saveExportFile` (đường tải duy nhất, mẫu `FeedbackExport.tsx`). Tên tệp dựng từ
 * `summary` của chính màn (`exportFilename`: phòng + ngày đầu/cuối của kỳ, FE không tính ngày) nên nút khoá tới khi
 * `summary` về. Quá trần ⇒ 422 kèm số dòng: hiện NGUYÊN VĂN câu của server, không có tệp cắt bớt.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Button, ErrorNote } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { saveExportFile } from "@/lib/fileDownload";
import {
  exportFilename, insightsTicketsApi, type TicketListTarget, type TicketScope, type TicketSummary,
} from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  xlsx: { id: "misc.insights.tickets.export.xlsx", defaultMessage: "Xuất Excel", description: "Nút tải tệp xlsx của tab Tổng quan" },
  running: { id: "misc.insights.tickets.export.running", defaultMessage: "Đang xuất…", description: "Nút Xuất Excel khi đang tải" },
  error: { id: "misc.insights.tickets.export.error", defaultMessage: "Không xuất được tệp Excel.", description: "Lỗi xuất khi server không trả câu cụ thể" },
});

export function ExportButton({ scope, summary, target, testId }: {
  scope: TicketScope;
  /** Bản `summary` của đúng `scope` này; `undefined` = chưa tải xong ⇒ nút khoá. */
  summary: TicketSummary | undefined;
  target?: TicketListTarget;
  testId?: string;
}) {
  const [error, setError] = useState("");
  const run = useMutation({
    mutationFn: async (s: TicketSummary) =>
      saveExportFile({ blob: await insightsTicketsApi.exportBlob(scope, target), filename: exportFilename(s, target) }),
    onMutate: () => setError(""),
    onError: (err) => setError(formatApiError(err, t(MSG.error))),
  });
  return (
    <div className="flex flex-col items-end gap-2">
      <Button variant="ghost" disabled={run.isPending || !summary} onClick={() => summary && run.mutate(summary)} data-testid={testId}>
        <Download className="h-4 w-4" aria-hidden="true" /> {run.isPending ? t(MSG.running) : t(MSG.xlsx)}
      </Button>
      {error && <ErrorNote message={error} />}
    </div>
  );
}
