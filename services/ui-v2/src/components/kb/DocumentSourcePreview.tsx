/**
 * Xem trước BẢN GỐC của văn bản ngay trong màn quản trị (spec kb-feedback-wave
 * **R-10**, #7 — trước đây không có cách nào xem mà không tải về).
 *
 * `GET /kb/documents/{id}/source` trả link presigned ngắn hạn:
 *  - `view_url` — `Content-Disposition: inline` ⇒ nhúng khung xem được / mở tab đọc;
 *  - `download_url` — `null` khi người này KHÔNG được tải (R-5) ⇒ không có nút.
 *
 * Chỉ nhúng khung với PDF (trình duyệt có trình xem sẵn). Định dạng khác (DOCX,
 * XLSX…) không hiển thị được trong khung, nên mở tab mới thay vì hiện khung trắng.
 */
import { useQuery } from "@tanstack/react-query";
import { Download, ExternalLink } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import type { KbDocument } from "@/lib/kbTypes";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  noFile: { id: "kb.document-source-preview.no-file", defaultMessage: "Văn bản này không có tệp gốc trong kho (được nạp từ nguồn đồng bộ).", description: "Không có tệp gốc" },
  loading: { id: "kb.document-source-preview.loading", defaultMessage: "Đang lấy link xem văn bản…", description: "Spinner" },
  error: { id: "kb.document-source-preview.error", defaultMessage: "Không lấy được link xem bản gốc — có thể bạn không thuộc nhóm được xem văn bản này.", description: "Lỗi" },
  openAria: { id: "kb.document-source-preview.open-aria", defaultMessage: "Mở bản gốc trong tab mới: {title}", description: "aria-label" },
  open: { id: "kb.document-source-preview.open", defaultMessage: "Mở tab mới", description: "Nút" },
  downloadAria: { id: "kb.document-source-preview.download-aria", defaultMessage: "Tải về bản gốc: {title}", description: "aria-label" },
  download: { id: "kb.document-source-preview.download", defaultMessage: "Tải về", description: "Nút" },
  unknownType: { id: "kb.document-source-preview.unknown-type", defaultMessage: "không rõ định dạng", description: "Định dạng không rõ" },
  expires: { id: "kb.document-source-preview.expires", defaultMessage: "{type} · link hết hạn sau {min} phút", description: "Định dạng + hạn link" },
  frameTitle: { id: "kb.document-source-preview.frame-title", defaultMessage: "Bản gốc: {title}", description: "title iframe" },
  noInline: { id: "kb.document-source-preview.no-inline", defaultMessage: "Định dạng này không xem được trong khung — bấm “Mở tab mới” để đọc bản gốc.", description: "Ghi chú" },
});

/** Định dạng nhúng được trong khung xem của trình duyệt. */
const EMBEDDABLE = new Set(["application/pdf"]);

/**
 * Hộp cát cho khung xem: cố tình KHÔNG có `allow-top-navigation`, nên một tệp tải
 * lên không thể điều hướng cả trang quản trị đi đâu khác. `allow-scripts` +
 * `allow-same-origin` là cặp trình xem PDF của trình duyệt cần để chạy (và chúng
 * chỉ "same-origin" với MinIO, không phải với app này).
 */
const SANDBOX = "allow-same-origin allow-scripts allow-popups";

export function DocumentSourcePreview({ doc }: { doc: KbDocument }) {
  const source = useQuery({
    queryKey: ["kb", "documents", doc.id, "source"],
    queryFn: () => kbApi.documentSource(doc.id),
    // Presigned hết hạn sau ~15 phút — không giữ cache lâu hơn phiên xem.
    staleTime: 60_000,
    enabled: !!doc.object_key,
  });

  if (!doc.object_key) {
    return (
      <p className="text-sm text-muted">
        {t(MSG.noFile)}
      </p>
    );
  }
  if (source.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (source.isError || !source.data) {
    return (
      <ErrorNote message={t(MSG.error)} />
    );
  }

  const data = source.data;
  const viewUrl = data.view_url || data.url;
  const embeddable = EMBEDDABLE.has(data.mime_type ?? "");

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          onClick={() => window.open(viewUrl, "_blank", "noopener,noreferrer")}
          aria-label={t(MSG.openAria, { title: doc.title })}
        >
          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
          {t(MSG.open)}
        </Button>
        {/* R-5: chỉ có nút khi backend thật sự cấp link tải. */}
        {data.download_url && (
          <Button
            variant="ghost"
            className="px-3 py-1.5 text-xs"
            onClick={() => window.open(data.download_url as string, "_blank", "noopener,noreferrer")}
            aria-label={t(MSG.downloadAria, { title: doc.title })}
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.download)}
          </Button>
        )}
        <span className="text-xs text-muted">
          {t(MSG.expires, { type: data.mime_type || t(MSG.unknownType), min: Math.round((data.expires_in || 0) / 60) })}
        </span>
      </div>

      {embeddable ? (
        <iframe
          title={t(MSG.frameTitle, { title: doc.title })}
          src={viewUrl}
          sandbox={SANDBOX}
          className="h-[60vh] w-full rounded-xl border border-line bg-card-2"
        />
      ) : (
        <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
          {t(MSG.noInline)}
        </p>
      )}
    </div>
  );
}
