/**
 * "Xuất Excel" cho team AI (spec platform-feedback 1d, R-22, R-23): lọc trạng thái/loại rồi tải tệp xlsx
 * (sheet "Báo cáo" + "Tổng hợp") qua `feedbackApi.exportFile` → `saveExportFile` (đường tải duy nhất).
 * Chỉ trang `/feedback` hiện khối này, và chỉ khi có `feedback.triage` (cổng ở trang; backend vẫn 403).
 * Quá trần ⇒ 422 `FEEDBACK_EXPORT_TOO_LARGE`: hiện NGUYÊN VĂN câu của server (có số dòng khớp) — fail-loud,
 * không có tệp cắt bớt.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Button, ErrorNote } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { feedbackApi } from "@/lib/feedbackApi";
import { saveExportFile } from "@/lib/fileDownload";
import type { FeedbackListFilters } from "@/lib/feedbackTypes";
import { FeedbackFilters } from "@/components/feedback/FeedbackFilters";

const MSG = defineMessages({
  heading: { id: "feedback.export.heading", defaultMessage: "Xuất báo cáo cho team AI", description: "Tiêu đề khối xuất Excel trên /feedback (chỉ team AI thấy)" },
  hint: { id: "feedback.export.hint", defaultMessage: "Tệp Excel gồm sheet \"Báo cáo\" (từng báo cáo, mô tả đã che, link mở báo cáo), \"Tệp đính kèm\" (link tải từng ảnh, video, tệp — cần đăng nhập) và \"Tổng hợp\" (đếm theo trạng thái, loại, mức độ, mảng, pháp nhân, tuần).", description: "Giải thích nội dung tệp xuất" },
  xlsx: { id: "feedback.export.xlsx", defaultMessage: "Xuất Excel", description: "Nút tải tệp xlsx" },
  running: { id: "feedback.export.running", defaultMessage: "Đang xuất…", description: "Nút Xuất Excel khi đang tải" },
  error: { id: "feedback.export.error", defaultMessage: "Không xuất được báo cáo.", description: "Lỗi xuất khi server không trả câu cụ thể" },
});

export function FeedbackExport() {
  const [filters, setFilters] = useState<FeedbackListFilters>({});
  const [error, setError] = useState("");
  const run = useMutation({
    mutationFn: async () => saveExportFile(await feedbackApi.exportFile({ ...filters, format: "xlsx" })),
    onMutate: () => setError(""),
    onError: (err) => setError(formatApiError(err, t(MSG.error))),
  });

  return (
    <section aria-labelledby="feedback-export-heading" className="mb-6 flex flex-col gap-3 rounded-2xl border border-line bg-card p-4">
      <div>
        <h2 id="feedback-export-heading" className="text-sm font-semibold text-ink">{t(MSG.heading)}</h2>
        <p className="mt-1 text-xs text-muted">{t(MSG.hint)}</p>
      </div>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <FeedbackFilters value={filters} onChange={setFilters} />
        <Button variant="ghost" disabled={run.isPending} onClick={() => run.mutate()}>
          <Download className="h-4 w-4" aria-hidden="true" /> {run.isPending ? t(MSG.running) : t(MSG.xlsx)}
        </Button>
      </div>
      {error && <ErrorNote message={error} />}
    </section>
  );
}
