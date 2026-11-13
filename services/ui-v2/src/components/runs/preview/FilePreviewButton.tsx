/**
 * Nút "Xem trước" của MỘT file bất kỳ có nguồn (`PreviewSource`) — file kết quả (issue #1727) và
 * mẫu cố định đã lưu (spec `hr-bhxh-worker-consolidation` R-10) dùng chung nút + hộp thoại này.
 * Loại file không hỗ trợ ⇒ không có nút, chỉ một chú thích để người dùng biết vì sao và còn cách
 * tải về. Hộp thoại chỉ được dựng (và thư viện đọc file chỉ được nạp) khi người dùng bấm.
 * `iconOnly`: chỉ biểu tượng con mắt (nhãn đọc màn hình + tooltip vẫn nêu tên file).
 */
import { useState } from "react";
import { Eye } from "lucide-react";
import { Button } from "@/components/ui";
import { previewKind } from "@/lib/artifactPreview/kinds";
import type { PreviewSource } from "@/lib/artifactPreview/source";
import { t } from "@/lib/i18n";
import { PREVIEW_MSG } from "./messages";
import { PreviewDialog } from "./PreviewDialog";

/** Nút biểu tượng vuông dùng chung cho Xem trước / Tải về dạng chỉ-icon. */
export const PREVIEW_ICON_BTN_CLS =
  "grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-line bg-card text-muted transition hover:text-ink hover:border-accent/35 disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FilePreviewButton({ source, iconOnly = false }: { source: PreviewSource; iconOnly?: boolean }) {
  const [open, setOpen] = useState(false);
  const kind = previewKind(source.name, source.contentType);
  if (!kind) {
    return <span className="text-xs text-muted" data-testid="preview-unsupported">{t(PREVIEW_MSG.unsupported)}</span>;
  }
  const label = t(PREVIEW_MSG.openLabel, { name: source.name });
  return (
    <>
      {iconOnly ? (
        <button type="button" className={PREVIEW_ICON_BTN_CLS} onClick={() => setOpen(true)}
          aria-label={label} title={label} aria-haspopup="dialog">
          <Eye className="h-4 w-4" aria-hidden="true" />
        </button>
      ) : (
        <Button variant="ghost" onClick={() => setOpen(true)} aria-label={label} aria-haspopup="dialog">
          <Eye className="h-4 w-4" aria-hidden="true" /> {t(PREVIEW_MSG.open)}
        </Button>
      )}
      <PreviewDialog open={open} onClose={() => setOpen(false)} source={source} kind={kind} />
    </>
  );
}
