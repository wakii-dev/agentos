/**
 * Mẫu cố định của một ô tệp `"stored": true` trên trang cấu hình quy trình (spec
 * `hr-12-bhxh-decrease-resigned` R-11 · R-12, T-16) — nằm ngay dưới ô đó trong mục "Dữ liệu
 * cần cung cấp khi chạy". Chủ quy trình (quyền `workflow.edit`) tải mẫu lên MỘT lần; thay mẫu
 * = phiên bản mới, bản cũ giữ lại. Server kiểm tệp (.xlsx, dung lượng, không macro) và ghi dấu
 * vân tay khối tiêu đề; lượt chạy có tiêu đề khác sẽ dừng và nêu ô khác. Bản hiện hành và từng
 * bản cũ có nút xem trước / tải về (spec `hr-bhxh-worker-consolidation` R-10).
 *
 * `role="sample"` (spec `run-input-sample-file` R-2): cùng khung cho ô khai `"sample": true` —
 * file mẫu người chạy tải về; lượt chạy KHÔNG dùng file này làm dữ liệu. Chỉ khác chữ + `?role=sample`.
 */
import { useId } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { StoredTemplateActions } from "@/components/runs/StoredTemplateActions";
import { fmtDateTime } from "@/lib/format";
import { formatApiError } from "@/lib/teachErrors";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkflowInput } from "@/lib/types";
import { acceptedFileTypes } from "@/pages/workflowRunInputs";
import { templatesQueryKey, workflowTemplatesApi, type TemplateRole } from "@/lib/workflowTemplatesApi";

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

/** Chữ riêng của file mẫu (role `sample`); khoá không có ở đây dùng chung với mẫu cố định. */
const SAMPLE_MSG = defineMessages({
  title: { id: "work.workflows.sample-template.title", defaultMessage: "File mẫu cho người chạy tải về", description: "Tiêu đề khối file mẫu của ô tệp trên trang cấu hình quy trình" },
  none: { id: "work.workflows.sample-template.none", defaultMessage: "Chưa lưu file mẫu. Form chạy sẽ không có nút \"Tải file mẫu\".", description: "Ô tệp có file mẫu nhưng chưa lưu bản nào" },
  current: { id: "work.workflows.sample-template.current", defaultMessage: "File mẫu: phiên bản {version} · {filename} · {date}", description: "File mẫu đang dùng; {version} = số phiên bản, {filename} = tên tệp, {date} = ngày lưu" },
  upload: { id: "work.workflows.sample-template.upload", defaultMessage: "Tải file mẫu lên", description: "Nhãn ô chọn tệp khi chưa có file mẫu" },
  replace: { id: "work.workflows.sample-template.replace", defaultMessage: "Thay file mẫu (tạo phiên bản mới, bản cũ vẫn giữ)", description: "Nhãn ô chọn tệp để thay file mẫu" },
  hint: { id: "work.workflows.sample-template.hint", defaultMessage: "Người chạy bấm 'Tải file mẫu' để lấy file này; lượt chạy KHÔNG dùng file này làm dữ liệu.", description: "Gợi ý dưới ô tải file mẫu: file mẫu chỉ để người chạy tải về, không phải dữ liệu lượt chạy" },
  saving: { id: "work.workflows.sample-template.saving", defaultMessage: "Đang lưu file mẫu…", description: "Đang tải file mẫu lên" },
  saveError: { id: "work.workflows.sample-template.save-error", defaultMessage: "Không lưu được file mẫu.", description: "Lỗi chung khi lưu file mẫu" },
});

export function StoredTemplateManager({ workflowId, input, canEdit, role = "stored" }: {
  workflowId: string; input: WorkflowInput; canEdit: boolean;
  /** `sample` = file mẫu cho người chạy tải về (không phải dữ liệu lượt chạy). */
  role?: TemplateRole;
}) {
  const fileId = useId();
  const qc = useQueryClient();
  const isSample = role === "sample";
  const copy = isSample ? { ...MSG, ...SAMPLE_MSG } : MSG;
  const queryKey = templatesQueryKey(workflowId, role);
  const query = useQuery({
    queryKey, queryFn: () => workflowTemplatesApi.list(workflowId, role), retry: false,
  });
  const save = useMutation({
    mutationFn: (file: File) => workflowTemplatesApi.upload(workflowId, input.name, file, role),
    onSuccess: () => void qc.invalidateQueries({ queryKey }),
  });
  if (query.isLoading) return <p className="mt-2 text-xs text-muted">{t(MSG.loading)}</p>;
  if (query.isError) return <p className="mt-2 text-xs text-status-err" role="alert">{t(MSG.loadError)}</p>;
  const entry = query.data?.inputs.find((item) => item.input_name === input.name);
  const latest = entry?.latest ?? null;
  return (
    <div className="mt-3 flex flex-col gap-2 border-t border-line pt-3">
      {isSample && <p className="text-xs font-semibold text-ink">{t(SAMPLE_MSG.title)}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <p className={latest ? "text-sm text-ink" : "text-sm text-muted"} data-testid={`stored-template-${input.name}`}>
          {latest
            ? t(copy.current, { version: latest.version, filename: latest.filename, date: fmtDateTime(latest.uploaded_at) })
            : t(copy.none)}
        </p>
        {latest && <StoredTemplateActions workflowId={workflowId} version={latest} role={role} showName={false} />}
      </div>
      {canEdit && (
        <div className="flex flex-col gap-1">
          <label htmlFor={fileId} className="text-xs font-medium text-ink">{t(latest ? copy.replace : copy.upload)}</label>
          <input
            id={fileId}
            type="file"
            accept={(isSample ? acceptedFileTypes(input) : undefined) || ".xlsx"}
            disabled={save.isPending}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) save.mutate(file);
              event.target.value = "";
            }}
            className="block w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-status-info-bg file:px-3 file:py-1 file:text-accent"
          />
          <p className="text-xs text-muted">{t(copy.hint)}</p>
          {save.isPending && <p className="text-xs text-muted">{t(copy.saving)}</p>}
          {save.isSuccess && <p className="text-xs text-status-ok" role="status">{t(MSG.saved, { version: save.data.version })}</p>}
          {save.isError && <p className="text-xs text-status-err" role="alert">{formatApiError(save.error, t(copy.saveError))}</p>}
        </div>
      )}
      {entry && entry.versions.length > 0 && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">{t(MSG.history, { n: entry.versions.length })}</summary>
          <ul className="mt-1 flex flex-col gap-0.5">
            {entry.versions.map((version) => (
              <li key={version.template_id} className="flex flex-wrap items-center gap-2">
                <span>{t(MSG.historyItem, { version: version.version, filename: version.filename, date: fmtDateTime(version.uploaded_at), by: version.uploaded_by })}</span>
                <StoredTemplateActions workflowId={workflowId} version={version} role={role} showName={false} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
