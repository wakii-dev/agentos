/**
 * Nút "Xuất Excel" của dashboard nền tảng "Tất cả" (issue #3399): tệp xlsx của ĐÚNG phạm vi đang xem (kỳ hoặc khoảng
 * ngày + tenant trên URL, cùng tham số với `GET /insights/platform/summary`). Dùng chung `usePlatformSummary` với
 * `PlatformPanel` / `PlatformHeader` (cùng `platformSummaryKey` ⇒ không gọi API thêm) và dựng scope bằng cùng
 * `platformScope`. Tên tệp lấy từ `summary` của chính màn (`platformExportFilename`: tenant hiệu lực + ngày đầu/cuối
 * của kỳ, FE không tính ngày) nên nút khoá tới khi `summary` của đúng phạm vi này về; số cũ giữ lại khi đổi tenant
 * (`keepPreviousData`) KHÔNG đủ điều kiện, để tệp và tên tệp không lệch phạm vi. Đường tải duy nhất: `saveExportFile`.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Button, ErrorNote } from "@/components/ui";
import { useOverviewUrl } from "@/components/insights/overviewUrl";
import { usePlatformSummary } from "@/components/insights/platform/usePlatformSummary";
import { saveExportFile } from "@/lib/fileDownload";
import { defineMessages, t } from "@/lib/i18n";
import { insightsPlatformApi, platformExportFilename, platformScope, type PlatformSummary } from "@/lib/insightsPlatformApi";
import type { TicketWindow } from "@/lib/insightsTicketsApi";
import { formatApiError } from "@/lib/teachErrors";

const MSG = defineMessages({
  xlsx: { id: "misc.insights.platform.export.xlsx", defaultMessage: "Xuất Excel", description: "Nút tải tệp xlsx của dashboard nền tảng (Tất cả phòng ban)" },
  running: { id: "misc.insights.platform.export.running", defaultMessage: "Đang xuất…", description: "Nút Xuất Excel của dashboard nền tảng khi đang tải" },
  error: { id: "misc.insights.platform.export.error", defaultMessage: "Không xuất được tệp Excel.", description: "Lỗi xuất dashboard nền tảng khi server không trả câu cụ thể" },
});

export function PlatformExportButton({ win }: { win: TicketWindow }) {
  const { range, tenant } = useOverviewUrl();
  const query = usePlatformSummary(win);
  const [error, setError] = useState("");
  const run = useMutation({
    mutationFn: async (s: PlatformSummary) =>
      saveExportFile({
        blob: await insightsPlatformApi.exportBlob(platformScope(win, range, tenant)),
        filename: platformExportFilename(s),
      }),
    onMutate: () => setError(""),
    onError: (err) => setError(formatApiError(err, t(MSG.error))),
  });
  const summary = query.isPlaceholderData ? undefined : query.data;
  return (
    <div className="flex flex-col items-end gap-2">
      <Button variant="ghost" disabled={run.isPending || !summary} onClick={() => summary && run.mutate(summary)} data-testid="platform-export">
        <Download className="h-4 w-4" aria-hidden="true" /> {run.isPending ? t(MSG.running) : t(MSG.xlsx)}
      </Button>
      {error && <ErrorNote message={error} />}
    </div>
  );
}
