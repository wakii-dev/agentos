/**
 * Nút "Xuất Excel" của tab "Tổng quan" (spec insights-ticket-dashboard R-7, R-8): không có `target` ⇒ tệp toàn màn,
 * có ⇒ đủ mọi dòng của danh sách đang xem (không chỉ trang đang hiện). Tải qua `insightsTicketsApi.exportFile` →
 * `saveExportFile` (đường tải duy nhất, mẫu `FeedbackExport.tsx`). Quá trần ⇒ 422 kèm số dòng: hiện NGUYÊN VĂN câu
 * của server, không có tệp cắt bớt.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Button, ErrorNote } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { saveExportFile } from "@/lib/fileDownload";
import { insightsTicketsApi, type TicketListTarget, type TicketScope } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  xlsx: { id: "misc.insights.tickets.export.xlsx", defaultMessage: "Xuất Excel", description: "Nút tải tệp xlsx của tab Tổng quan" },
  running: { id: "misc.insights.tickets.export.running", defaultMessage: "Đang xuất…", description: "Nút Xuất Excel khi đang tải" },
  error: { id: "misc.insights.tickets.export.error", defaultMessage: "Không xuất được tệp Excel.", description: "Lỗi xuất khi server không trả câu cụ thể" },
});

export function ExportButton({ scope, target, testId }: { scope: TicketScope; target?: TicketListTarget; testId?: string }) {
  const [error, setError] = useState("");
  const run = useMutation({
    mutationFn: async () => saveExportFile(await insightsTicketsApi.exportFile(scope, target)),
    onMutate: () => setError(""),
    onError: (err) => setError(formatApiError(err, t(MSG.error))),
  });
  return (
    <div className="flex flex-col items-end gap-2">
      <Button variant="ghost" disabled={run.isPending} onClick={() => run.mutate()} data-testid={testId}>
        <Download className="h-4 w-4" aria-hidden="true" /> {run.isPending ? t(MSG.running) : t(MSG.xlsx)}
      </Button>
      {error && <ErrorNote message={error} />}
    </div>
  );
}
