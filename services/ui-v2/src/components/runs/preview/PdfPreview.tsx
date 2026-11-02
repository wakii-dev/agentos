/**
 * PDF → canvas bằng pdf.js (nạp lazy khi mở, worker riêng). Render phía trình duyệt, file không
 * rời máy. Chỉ vẽ tối đa `MAX_PDF_PAGES` trang đầu; phần còn lại báo "tải về để xem đủ".
 * Tắt XFA — xem trước là đọc, không chạy mã trong PDF.
 */
import { useEffect, useRef, useState } from "react";
import { ErrorNote, Spinner } from "@/components/ui";
import { PreviewError } from "@/lib/artifactPreview/kinds";
import { t } from "@/lib/i18n";
import { PREVIEW_MSG } from "./messages";

export const MAX_PDF_PAGES = 30;

type PdfJs = typeof import("pdfjs-dist");

async function loadPdfJs(): Promise<PdfJs> {
  const pdfjs = await import("pdfjs-dist");
  if (!pdfjs.GlobalWorkerOptions.workerSrc) {
    const { default: workerUrl } = await import("pdfjs-dist/build/pdf.worker.min.mjs?url");
    pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;
  }
  return pdfjs;
}

export function PdfPreview({ bytes, onInvalid }: { bytes: ArrayBuffer; onInvalid: (e: PreviewError) => void }) {
  const host = useRef<HTMLDivElement | null>(null);
  const [state, setState] = useState<{ total: number; shown: number } | null>(null);
  const [rendering, setRendering] = useState(true);
  const onInvalidRef = useRef(onInvalid);
  useEffect(() => {
    onInvalidRef.current = onInvalid;
  }, [onInvalid]);

  useEffect(() => {
    let cancelled = false;
    let destroy: (() => Promise<void>) | null = null;
    (async () => {
      try {
        const pdfjs = await loadPdfJs();
        // pdf.js nhận quyền sở hữu buffer (chuyển sang worker) ⇒ đưa bản sao, giữ bản gốc cho "Thử lại".
        const task = pdfjs.getDocument({
          data: new Uint8Array(bytes.slice(0)),
          enableXfa: false,
        });
        destroy = () => task.destroy();
        const doc = await task.promise;
        if (cancelled) return;
        const shown = Math.min(doc.numPages, MAX_PDF_PAGES);
        setState({ total: doc.numPages, shown });
        for (let n = 1; n <= shown && !cancelled; n++) {
          const page = await doc.getPage(n);
          const viewport = page.getViewport({ scale: 1.25 });
          const canvas = document.createElement("canvas");
          canvas.width = Math.floor(viewport.width);
          canvas.height = Math.floor(viewport.height);
          canvas.className = "mx-auto mb-3 max-w-full rounded border border-line bg-white shadow-sm";
          canvas.setAttribute("role", "img");
          canvas.setAttribute("aria-label", t(PREVIEW_MSG.pdfPage, { page: n, total: doc.numPages }));
          host.current?.appendChild(canvas);
          await page.render({ canvas, viewport }).promise;
        }
        if (!cancelled) setRendering(false);
      } catch {
        if (!cancelled) onInvalidRef.current(new PreviewError("invalid_file"));
      }
    })();
    const container = host.current;
    return () => {
      cancelled = true;
      container?.replaceChildren();
      void destroy?.();
    };
  }, [bytes]);

  return (
    <div>
      {rendering && !state && <Spinner label={t(PREVIEW_MSG.loading)} />}
      <div ref={host} />
      {state && state.total > state.shown && (
        <ErrorNote message={t(PREVIEW_MSG.hiddenPages, { count: state.total - state.shown })} />
      )}
    </div>
  );
}
