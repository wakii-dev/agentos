/**
 * Nút "Xem trước" đặt cạnh "Tải về" ở MỌI nơi liệt kê file kết quả (issue #1727). Loại file
 * không hỗ trợ ⇒ không có nút, chỉ một chú thích để người dùng biết vì sao và còn cách tải về.
 * Hộp thoại chỉ được dựng (và thư viện đọc file chỉ được nạp) khi người dùng bấm.
 */
import { useState } from "react";
import { Eye } from "lucide-react";
import { Button } from "@/components/ui";
import { previewKind } from "@/lib/artifactPreview/kinds";
import { t } from "@/lib/i18n";
import type { ArtifactRef } from "@/lib/teachRunResultApi";
import { PREVIEW_MSG } from "./messages";
import { PreviewDialog } from "./PreviewDialog";

export function ArtifactPreviewButton({
  artifact, contentType,
}: { artifact: ArtifactRef; contentType?: string | null }) {
  const [open, setOpen] = useState(false);
  const kind = previewKind(artifact.name, contentType);
  if (!kind) {
    return <span className="text-xs text-muted" data-testid="preview-unsupported">{t(PREVIEW_MSG.unsupported)}</span>;
  }
  return (
    <>
      <Button variant="ghost" onClick={() => setOpen(true)}
        aria-label={t(PREVIEW_MSG.openLabel, { name: artifact.name ?? String(artifact.artifact_id) })}
        aria-haspopup="dialog">
        <Eye className="h-4 w-4" aria-hidden="true" /> {t(PREVIEW_MSG.open)}
      </Button>
      <PreviewDialog open={open} onClose={() => setOpen(false)} artifact={artifact} kind={kind} />
    </>
  );
}
