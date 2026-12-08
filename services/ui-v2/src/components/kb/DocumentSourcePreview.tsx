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
 *
 * #2776 (góp ý HR 3.1):
 *  - Khung PDF KHÔNG có `sandbox`: khung có `sandbox` luôn chặn trình xem PDF của trình
 *    duyệt (không cờ `allow-*` nào gỡ được), nên Chrome báo "This page has been blocked".
 *    Điều giữ an toàn là: khung chỉ hiện khi `mime_type` là `application/pdf`, và CHÍNH giá
 *    trị đó được ký vào link (`ResponseContentType`, sửa là hỏng chữ ký) ⇒ khung chỉ có
 *    thể là trình xem PDF của trình duyệt, trên origin của kho tệp (khác origin với app) —
 *    đúng mức phơi nhiễm của nút "Mở tab mới" vốn có.
 *  - Link chỉ sống vài phút: "Mở tab mới" / "Tải về" xin link MỚI lúc bấm, và khung xem
 *    không dùng lại link đã cũ khi quay lại tab (`gcTime: 0`).
 */
import { useQuery } from "@tanstack/react-query";
import { Download, ExternalLink } from "lucide-react";
import { useRef, useState } from "react";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";
import type { KbDocument, KbDocumentSource } from "@/lib/kbTypes";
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
  frameTitle: { id: "kb.document-source-preview.frame-title", defaultMessage: "Bản gốc: {title}", description: "title iframe" },
  noInline: { id: "kb.document-source-preview.no-inline", defaultMessage: "Định dạng này không xem được trong khung — bấm “Mở tab mới” để đọc bản gốc.", description: "Ghi chú" },
  linkError: { id: "kb.document-source-preview.link-error", defaultMessage: "Không lấy được link mới cho bản gốc. Thử lại sau ít phút.", description: "Lỗi khi lấy link mới lúc bấm mở / tải" },
  plainText: { id: "kb.document-source-preview.plain-text", defaultMessage: "Văn bản thuần", description: "Tên định dạng text/plain" },
  popupBlocked: { id: "kb.document-source-preview.popup-blocked", defaultMessage: "Trình duyệt chặn cửa sổ mới. Hãy cho phép cửa sổ bật lên cho trang này rồi bấm lại.", description: "Trình duyệt chặn tab mới" },
});

/** Định dạng nhúng được trong khung xem của trình duyệt. */
const EMBEDDABLE = new Set(["application/pdf"]);

/** Tên định dạng người đọc hiểu (không in mã MIME thô). */
const TYPE_LABELS: Record<string, string> = {
  "application/pdf": "PDF",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word",
  "application/msword": "Word",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "Excel",
  "application/vnd.ms-excel": "Excel",
  "text/markdown": "Markdown",
};

type LinkKind = "view" | "download";
/** Kết quả một lần bấm: mở được, trình duyệt chặn tab, không được xem / tải, lỗi khác. */
type OpenResult = "ok" | "blocked" | "denied" | "failed";

/**
 * Mở link MỚI trong tab mới. Tab được mở NGAY trong lúc bấm (trình chặn popup chỉ cho
 * `window.open` đồng bộ), rồi mới trỏ tới link vừa xin; ngắt `opener` để trang tệp không
 * điều khiển được trang quản trị. Bị chặn tab thì không xin link (không còn cách mở).
 */
async function openFresh(fetchLink: () => Promise<KbDocumentSource>): Promise<OpenResult> {
  const tab = window.open("", "_blank");
  if (!tab) return "blocked";
  tab.opener = null;
  try {
    const fresh = await fetchLink();
    const url = fresh.view_url || fresh.url;
    if (!url) {
      tab.close();
      return "denied";
    }
    tab.location.href = url;
    return "ok";
  } catch (err) {
    tab.close();
    return err instanceof ApiError && (err.status === 403 || err.status === 404) ? "denied" : "failed";
  }
}

/**
 * Tải về bằng link MỚI, không mở tab: link tải là `Content-Disposition: attachment`, nên
 * điều hướng trang hiện tại tới nó chỉ tải tệp, trang quản trị đứng nguyên — không để lại
 * tab trắng, không cần quyền bật cửa sổ.
 */
async function downloadFresh(fetchLink: () => Promise<KbDocumentSource>): Promise<OpenResult> {
  try {
    const fresh = await fetchLink();
    if (!fresh.download_url) return "denied";
    window.location.assign(fresh.download_url);
    return "ok";
  } catch (err) {
    return err instanceof ApiError && (err.status === 403 || err.status === 404) ? "denied" : "failed";
  }
}

const RESULT_MSG = { blocked: MSG.popupBlocked, denied: MSG.error, failed: MSG.linkError } as const;

export function DocumentSourcePreview({ doc }: { doc: KbDocument }) {
  const [result, setResult] = useState<OpenResult>("ok");
  const lastClick = useRef(0);   // chỉ lần bấm mới nhất được ghi kết quả
  const source = useQuery({
    // Khoá theo TỆP, ngoài nhánh ["kb","documents"]: thêm FAQ / thao tác vòng đời làm mới
    // nhánh đó, không được nạp lại khung (về trang 1) khi người dùng đang đọc. Tải lại tệp
    // đổi `object_key` ⇒ link mới.
    queryKey: ["kb", "document-source", doc.id, doc.object_key],
    queryFn: () => kbApi.documentSource(doc.id),
    // Link của khung xem sống ~5 phút: không giữ trong cache khi rời tab "Bản gốc", để
    // quay lại không nạp link đã hết hạn. Nút bấm luôn xin link mới (`openFresh`).
    staleTime: 60_000,
    gcTime: 0,
    refetchOnReconnect: false,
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
  const open = (kind: LinkKind) => {
    const click = ++lastClick.current;
    setResult("ok");
    const fetchLink = () => kbApi.documentSource(doc.id);
    const attempt = kind === "download" ? downloadFresh(fetchLink) : openFresh(fetchLink);
    void attempt.then((r) => {
      if (click === lastClick.current) setResult(r);
    });
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          onClick={() => open("view")}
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
            onClick={() => open("download")}
            aria-label={t(MSG.downloadAria, { title: doc.title })}
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.download)}
          </Button>
        )}
        <span className="text-xs text-muted">
          {data.mime_type === "text/plain" ? t(MSG.plainText)
            : TYPE_LABELS[data.mime_type ?? ""] ?? (data.mime_type || t(MSG.unknownType))}
        </span>
      </div>
      {result !== "ok" && <ErrorNote message={t(RESULT_MSG[result])} />}

      {embeddable ? (
        <iframe
          title={t(MSG.frameTitle, { title: doc.title })}
          src={viewUrl}
          referrerPolicy="no-referrer"
          className="h-[70vh] w-full rounded-xl border border-line bg-card-2"
        />
      ) : (
        <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
          {t(MSG.noInline)}
        </p>
      )}
    </div>
  );
}
