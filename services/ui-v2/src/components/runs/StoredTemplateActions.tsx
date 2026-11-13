/**
 * Tên tệp + hai nút biểu tượng Xem trước / Tải về của MỘT phiên bản mẫu cố định đã lưu (spec
 * `hr-bhxh-worker-consolidation` R-10) — dùng ở form chạy (`RunFileField`) và trang cấu hình
 * (`StoredTemplateManager`, bản hiện hành + từng bản cũ). Không có đường xem/tải riêng: nguồn
 * `storedTemplateSource` đi qua đúng `FilePreviewButton`/`PreviewDialog` và `useFileDownload`
 * của file kết quả; link ký sẵn xin qua API có kiểm quyền + audit.
 */
import { useMemo } from "react";
import { Download } from "lucide-react";
import { useFileDownload } from "@/components/runs/useArtifactDownload";
import { FilePreviewButton, PREVIEW_ICON_BTN_CLS } from "@/components/runs/preview/FilePreviewButton";
import { PREVIEW_MSG } from "@/components/runs/preview/messages";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";
import { storedTemplateSource, type StoredTemplateVersion, type TemplateRole } from "@/lib/workflowTemplatesApi";

export function StoredTemplateActions({ workflowId, version, role, showName = true, className }: {
  workflowId: string;
  version: StoredTemplateVersion;
  /** `sample` ⇒ xin link ở route file mẫu (`?role=sample`); vắng ⇒ theo `version.role`, rồi `stored`. */
  role?: TemplateRole;
  /** `false` khi dòng chữ bên cạnh đã nêu tên tệp. */
  showName?: boolean;
  className?: string;
}) {
  const source = useMemo(() => storedTemplateSource(workflowId, version, role), [workflowId, version, role]);
  const download = useFileDownload();
  const downloadLabel = t(PREVIEW_MSG.downloadLabel, { name: version.filename });
  return (
    <span className={cn("inline-flex min-w-0 flex-wrap items-center gap-1.5", className)}
      data-testid={`stored-template-actions-${version.input_name}-v${version.version}`}>
      {showName && <span className="min-w-0 break-all text-sm text-ink">{version.filename}</span>}
      <FilePreviewButton source={source} iconOnly />
      <button type="button" className={PREVIEW_ICON_BTN_CLS} disabled={download.pending}
        onClick={() => download.start(source)} aria-label={downloadLabel} title={downloadLabel}>
        <Download className="h-4 w-4" aria-hidden="true" />
      </button>
      {download.error && <span className="text-xs text-status-err" role="alert">{t(PREVIEW_MSG.downloadError)}</span>}
    </span>
  );
}
