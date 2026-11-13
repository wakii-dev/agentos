/**
 * Hộp thoại xem trước file — MỘT chỗ cho mọi màn có file xem được: file kết quả (issue #1727) và
 * mẫu cố định đã lưu (spec `hr-bhxh-worker-consolidation` R-10). Khung = `sessions/Modal`
 * (aria-modal, focus trap, Esc, trả focus về nút mở). Nội dung lấy qua TanStack Query từ nguồn
 * (`PreviewSource` — link ký sẵn qua API có kiểm quyền), đọc theo loại bởi `loadPreview`.
 */
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Modal } from "@/components/sessions/Modal";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { useFileDownload } from "@/components/runs/useArtifactDownload";
import { loadPreview } from "@/lib/artifactPreview/load";
import { MAX_PREVIEW_BYTES, PreviewError, type PreviewKind } from "@/lib/artifactPreview/kinds";
import { fmtBytes } from "@/lib/format";
import { t } from "@/lib/i18n";
import type { PreviewSource } from "@/lib/artifactPreview/source";
import { DocxPreview } from "./DocxPreview";
import { ImagePreview } from "./ImagePreview";
import { PREVIEW_MSG } from "./messages";
import { PdfPreview } from "./PdfPreview";
import { SheetsPreview } from "./SheetsPreview";
import { useState } from "react";

function errorText(error: unknown): string {
  const code = error instanceof PreviewError ? error.code : "download_failed";
  switch (code) {
    case "too_large": return t(PREVIEW_MSG.errorTooLarge, { limit: fmtBytes(MAX_PREVIEW_BYTES) });
    case "unzip_too_large": return t(PREVIEW_MSG.errorUnzipTooLarge);
    case "invalid_file": return t(PREVIEW_MSG.errorInvalid);
    default: return t(PREVIEW_MSG.errorDownload);
  }
}

/** Lỗi không cứu được bằng "Thử lại" (file lớn/hỏng) ⇒ chỉ còn Tải về. */
function retryable(error: unknown): boolean {
  return !(error instanceof PreviewError) || error.code === "download_failed";
}

export function PreviewDialog({
  open, onClose, source, kind,
}: { open: boolean; onClose: () => void; source: PreviewSource; kind: PreviewKind }) {
  const name = source.name;
  const download = useFileDownload();
  // Lỗi do bộ vẽ phát hiện SAU khi tải (PDF/ảnh hỏng) — cùng đường báo lỗi của hộp thoại.
  const [renderError, setRenderError] = useState<unknown>(null);
  const query = useQuery({
    queryKey: ["file-preview", source.key, kind],
    queryFn: ({ signal }) => loadPreview(source, kind, signal),
    enabled: open,
    retry: false,
    // Link ký sẵn hết hạn và nội dung có thể lớn ⇒ không giữ cache giữa hai lần mở.
    gcTime: 0,
    staleTime: 0,
  });
  const error = renderError ?? (query.isError ? query.error : null);
  const retry = () => {
    setRenderError(null);
    void query.refetch();
  };

  const footer = (
    <>
      {error !== null && retryable(error) && <Button variant="ghost" onClick={retry}>{t(PREVIEW_MSG.retry)}</Button>}
      <Button variant="ghost" disabled={download.pending} onClick={() => download.start(source)}>
        <Download className="h-4 w-4" aria-hidden="true" /> {t(PREVIEW_MSG.download)}
      </Button>
      <Button onClick={onClose}>{t(PREVIEW_MSG.close)}</Button>
    </>
  );

  return (
    <Modal open={open} onClose={onClose} size="xl" title={t(PREVIEW_MSG.title, { name })} footer={footer}>
      {download.error && <div className="mb-3"><ErrorNote message={t(PREVIEW_MSG.downloadError)} /></div>}
      {error !== null ? (
        <ErrorNote message={errorText(error)} />
      ) : query.isPending || query.isFetching ? (
        <Spinner label={t(PREVIEW_MSG.loading)} />
      ) : query.data?.kind === "pdf" ? (
        <PdfPreview bytes={query.data.bytes} onInvalid={setRenderError} />
      ) : query.data?.kind === "docx" ? (
        <DocxPreview html={query.data.html} />
      ) : query.data?.kind === "sheets" ? (
        <SheetsPreview model={query.data} />
      ) : query.data?.kind === "image" ? (
        <ImagePreview bytes={query.data.bytes} mime={query.data.mime} name={name} onInvalid={setRenderError} />
      ) : null}
    </Modal>
  );
}
