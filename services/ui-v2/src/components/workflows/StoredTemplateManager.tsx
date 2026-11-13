/**
 * Mẫu cố định của một ô tệp `"stored": true` trên trang cấu hình quy trình (spec
 * `hr-12-bhxh-decrease-resigned` R-11 · R-12, T-16) — nằm ngay dưới ô đó trong mục "Dữ liệu
 * cần cung cấp khi chạy". Chủ quy trình (quyền `workflow.edit`) tải mẫu lên MỘT lần; thay mẫu
 * = phiên bản mới, bản cũ giữ lại. Server kiểm tệp (.xlsx, dung lượng, không macro) và ghi dấu
 * vân tay khối tiêu đề; lượt chạy có tiêu đề khác sẽ dừng và nêu ô khác. Bản hiện hành và từng
 * bản cũ có nút xem trước / tải về (spec `hr-bhxh-worker-consolidation` R-10).
 */
import { useId } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { StoredTemplateActions } from "@/components/runs/StoredTemplateActions";
import { fmtDateTime } from "@/lib/format";
import { formatApiError } from "@/lib/teachErrors";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkflowInput } from "@/lib/types";
import { storedTemplatesQueryKey, workflowTemplatesApi } from "@/lib/workflowTemplatesApi";

const MSG = defineMessages({
  loading: { id: "work.workflows.stored-template.loading", defaultMessage: "Đang tải mẫu đã lưu…", description: "Đang tải thông tin mẫu cố định của ô tệp" },
  loadError: { id: "work.workflows.stored-template.load-error", defaultMessage: "Không tải được mẫu đã lưu.", description: "Lỗi tải mẫu cố định" },
  none: { id: "work.workflows.stored-template.none", defaultMessage: "Chưa lưu mẫu. Lượt chạy theo lịch sẽ dừng vì thiếu tệp; lượt chạy tay phải chọn tệp mỗi lần.", description: "Ô tệp dùng mẫu cố định nhưng chưa có mẫu" },
  current: { id: "work.workflows.stored-template.current", defaultMessage: "Mẫu đã lưu: phiên bản {version} · {filename} · {date}", description: "Mẫu cố định đang dùng; {version} = số phiên bản, {filename} = tên tệp, {date} = ngày lưu" },
  upload: { id: "work.workflows.stored-template.upload", defaultMessage: "Tải mẫu lên", description: "Nhãn ô chọn tệp khi chưa có mẫu cố định" },
  replace: { id: "work.workflows.stored-template.replace", defaultMessage: "Thay mẫu (tạo phiên bản mới, bản cũ vẫn giữ)", description: "Nhãn ô chọn tệp để thay mẫu cố định" },
  hint: { id: "work.workflows.stored-template.hint", defaultMessage: "Tệp Excel .xlsx. Mọi lượt chạy không chọn tệp sẽ dùng phiên bản mới nhất.", description: "Gợi ý tải tệp lưu một lần (dùng chung cho tệp mẫu và tệp dữ liệu; yêu cầu riêng nằm ở ghi chú của ô)" },
  saving: { id: "work.workflows.stored-template.saving", defaultMessage: "Đang lưu mẫu…", description: "Đang tải mẫu cố định lên" },
  saved: { id: "work.workflows.stored-template.saved", defaultMessage: "Đã lưu phiên bản {version}.", description: "Đã lưu mẫu cố định; {version} = số phiên bản" },
  saveError: { id: "work.workflows.stored-template.save-error", defaultMessage: "Không lưu được mẫu.", description: "Lỗi chung khi lưu mẫu cố định" },
  history: { id: "work.workflows.stored-template.history", defaultMessage: "Các phiên bản đã lưu ({n})", description: "Tiêu đề mục lịch sử phiên bản mẫu; {n} = số phiên bản" },
  historyItem: { id: "work.workflows.stored-template.history-item", defaultMessage: "Phiên bản {version} · {filename} · {date} · {by}", description: "Một dòng lịch sử mẫu; {by} = người tải lên" },
});

export function StoredTemplateManager({ workflowId, input, canEdit }: {
  workflowId: string; input: WorkflowInput; canEdit: boolean;
}) {
  const fileId = useId();
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: storedTemplatesQueryKey(workflowId), queryFn: () => workflowTemplatesApi.list(workflowId), retry: false,
  });
  const save = useMutation({
    mutationFn: (file: File) => workflowTemplatesApi.upload(workflowId, input.name, file),
    onSuccess: () => void qc.invalidateQueries({ queryKey: storedTemplatesQueryKey(workflowId) }),
  });
  if (query.isLoading) return <p className="mt-2 text-xs text-muted">{t(MSG.loading)}</p>;
  if (query.isError) return <p className="mt-2 text-xs text-status-err" role="alert">{t(MSG.loadError)}</p>;
  const entry = query.data?.inputs.find((item) => item.input_name === input.name);
  const latest = entry?.latest ?? null;
  return (
    <div className="mt-3 flex flex-col gap-2 border-t border-line pt-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className={latest ? "text-sm text-ink" : "text-sm text-muted"} data-testid={`stored-template-${input.name}`}>
          {latest
            ? t(MSG.current, { version: latest.version, filename: latest.filename, date: fmtDateTime(latest.uploaded_at) })
            : t(MSG.none)}
        </p>
        {latest && <StoredTemplateActions workflowId={workflowId} version={latest} showName={false} />}
      </div>
      {canEdit && (
        <div className="flex flex-col gap-1">
          <label htmlFor={fileId} className="text-xs font-medium text-ink">{t(latest ? MSG.replace : MSG.upload)}</label>
          <input
            id={fileId}
            type="file"
            accept=".xlsx"
            disabled={save.isPending}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) save.mutate(file);
              event.target.value = "";
            }}
            className="block w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-status-info-bg file:px-3 file:py-1 file:text-accent"
          />
          <p className="text-xs text-muted">{t(MSG.hint)}</p>
          {save.isPending && <p className="text-xs text-muted">{t(MSG.saving)}</p>}
          {save.isSuccess && <p className="text-xs text-status-ok" role="status">{t(MSG.saved, { version: save.data.version })}</p>}
          {save.isError && <p className="text-xs text-status-err" role="alert">{formatApiError(save.error, t(MSG.saveError))}</p>}
        </div>
      )}
      {entry && entry.versions.length > 0 && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">{t(MSG.history, { n: entry.versions.length })}</summary>
          <ul className="mt-1 flex flex-col gap-0.5">
            {entry.versions.map((version) => (
              <li key={version.template_id} className="flex flex-wrap items-center gap-2">
                <span>{t(MSG.historyItem, { version: version.version, filename: version.filename, date: fmtDateTime(version.uploaded_at), by: version.uploaded_by })}</span>
                <StoredTemplateActions workflowId={workflowId} version={version} showName={false} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
