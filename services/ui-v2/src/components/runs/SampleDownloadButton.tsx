/**
 * Nút "Tải file mẫu" + tên tệp của một ô tệp có file mẫu (spec `run-input-sample-file` R-4 / R-5).
 * MỘT component cho form chạy (`RunFileField`) và thẻ form chat (`IntentFormFileField`): link ký
 * sẵn xin ở route file mẫu (`storedTemplateSource(…, "sample")`, `?role=sample`) và tải bằng
 * `useFileDownload` — cùng đường với mẫu đã lưu. Chữ do nơi gọi truyền vào (mỗi nơi giữ khoá i18n
 * của mình). Không bao giờ điền file mẫu vào giá trị của ô (R-3).
 */
import { Download } from "lucide-react";
import { useMemo } from "react";
import { useFileDownload } from "@/components/runs/useArtifactDownload";
import { PREVIEW_MSG } from "@/components/runs/preview/messages";
import { Button } from "@/components/ui";
import { t } from "@/lib/i18n";
import { storedTemplateSource, type TemplateVersionRef } from "@/lib/workflowTemplatesApi";

export function SampleDownloadButton({ workflowId, version, label, ariaLabel, testId }: {
  workflowId: string;
  version: TemplateVersionRef;
  /** Chữ trên nút (đã dịch). */
  label: string;
  /** Nhãn a11y kèm tên tệp (đã dịch). */
  ariaLabel: string;
  testId: string;
}) {
  const source = useMemo(() => storedTemplateSource(workflowId, version, "sample"), [workflowId, version]);
  const download = useFileDownload();
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-2" data-testid={testId}>
      <Button type="button" variant="ghost" className="px-3 py-1.5" disabled={download.pending}
        onClick={() => download.start(source)} aria-label={ariaLabel}>
        <Download className="h-4 w-4" aria-hidden="true" />
        {label}
      </Button>
      <span className="min-w-0 break-all text-sm text-muted">{version.filename}</span>
      {download.error && <span className="text-xs text-status-err" role="alert">{t(PREVIEW_MSG.downloadError)}</span>}
    </span>
  );
}
