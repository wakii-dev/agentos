/**
 * Trích dẫn dưới mỗi câu trả lời — **gọn** theo R-4 (#1): `mã hiệu · tên văn bản`
 * ở dòng đầu, `mục` ở dòng dưới, đoạn trích ngắn (backend cắt ≤ 220 ký tự quanh
 * câu khớp câu hỏi).
 *
 * Hai nút, hai quyền khác nhau (R-5 / #4):
 *  - **Xem văn bản** → `view_url` (`Content-Disposition: inline`) ⇒ mở tab để ĐỌC.
 *  - **Tải về** → CHỈ hiện khi `download_url !== null`. Đó là cơ chế enforce thật:
 *    backend không cấp presign thứ hai khi người này không được tải, nên FE không
 *    phải tự suy quyền (và không thể suy sai). Thiếu khoá ⇒ không có nút (fail-closed).
 *
 * `download_url` chỉ biết được SAU khi gọi `/source`, nên nút "Tải về" xuất hiện
 * sau lần bấm "Xem văn bản" đầu tiên của chính văn bản đó. Cố ý không gọi `/source`
 * sẵn cho mọi trích dẫn: mỗi lần gọi là một presigned URL được cấp (capability dạng
 * bearer) cho một văn bản người dùng có thể không bao giờ mở. Đường tải chủ đạo của
 * người quản trị là màn chi tiết văn bản, nơi `/source` được gọi đúng một lần cho
 * đúng văn bản họ đang mở.
 *
 * URL không được render sẵn vào DOM: presigned là capability dạng bearer, nên chỉ
 * lấy đúng lúc bấm rồi mở tab.
 */
import { useState } from "react";
import { Download, ExternalLink, FileText, Loader2 } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { cn } from "@/lib/format";
import { withoutCellCoords } from "@/lib/kbCellCoords";
import { snippetLines } from "@/lib/kbSnippet";
import type { KbCitation } from "@/lib/kbTypes";
import { ErrorNote } from "@/components/ui";
import { Linkify } from "@/components/kb/Linkify";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  untitled: { id: "kb.citation-list.untitled", defaultMessage: "Văn bản không có tiêu đề", description: "Tên thay thế" },
  page: { id: "kb.citation-list.page", defaultMessage: "trang {n}", description: "Số trang trích dẫn" },
  effective: { id: "kb.citation-list.effective", defaultMessage: "hiệu lực từ {d}", description: "Ngày hiệu lực" },
  viewOnly: { id: "kb.citation-list.view-only", defaultMessage: "Văn bản này chỉ được xem trực tiếp, không tải về được.", description: "Lỗi không tải về" },
  openError: { id: "kb.citation-list.open-error", defaultMessage: "Không mở được văn bản gốc — có thể bạn không thuộc nhóm được xem văn bản này.", description: "Lỗi mở văn bản" },
  basis: { id: "kb.citation-list.basis", defaultMessage: "Căn cứ ({n})", description: "Tiêu đề danh sách trích dẫn" },
  viewAria: { id: "kb.citation-list.view-aria", defaultMessage: "Xem văn bản gốc: {head}", description: "aria-label" },
  view: { id: "kb.citation-list.view", defaultMessage: "Xem văn bản", description: "Nút xem văn bản" },
  downloadAria: { id: "kb.citation-list.download-aria", defaultMessage: "Tải về văn bản: {head}", description: "aria-label" },
  download: { id: "kb.citation-list.download", defaultMessage: "Tải về", description: "Nút tải về" },
});

/** R-4: dòng đầu = mã hiệu + tên văn bản (đúng cách HR gọi một văn bản). */
function citationHead(c: KbCitation): string {
  return [c.doc_code, c.title].filter(Boolean).join(" · ") || t(MSG.untitled);
}

/**
 * R-4: dòng mục dùng `section_label` (lá đọc được, vd "Phụ cấp · Trực đêm") thay
 * cho cả thang mục `section_path`.
 *
 * Ba trạng thái, phân biệt bằng `??` (KHÔNG phải `||`) — và đó là chỗ R-5 từng rò:
 *  - có nhãn ⇒ hiện nhãn (backend đã dựng sạch toạ độ ở `section_label`);
 *  - nhãn là `""` ⇒ backend nói rõ "cả thang mục chỉ là địa chỉ ô, không có lá
 *    đọc được" (`kb_citation_compact.section_label` trả `""` sau khi đã thử cả
 *    tổ tiên) ⇒ **không hiện gì**. `||` trước đây rơi về `section_path` thô, tức
 *    là in đúng "dòng 154" mà R-5 đi xoá;
 *  - thiếu khoá (`undefined`/`null`) ⇒ bản ghi `kb_answer_cache`/`kb_message` ghi
 *    TRƯỚC R-4 ⇒ rơi về `section_path`, qua chắn hiển thị để không rò toạ độ.
 */
function sectionText(c: KbCitation): string {
  return withoutCellCoords(c.section_label ?? c.section_path).trim();
}

/**
 * Thang mục đầy đủ cho `title` — cũng là bề mặt người dùng (R-5 (a)), nên cũng
 * phải sạch toạ độ. Trả `""` khi không thêm thông tin gì so với nhãn đang hiện
 * (khỏi tooltip trùng chữ).
 */
function sectionFullPath(c: KbCitation, shown: string): string {
  const full = withoutCellCoords(c.section_path).trim();
  return full && full !== shown ? full : "";
}

/** Thông tin phụ, đặt sau mục: trang + hiệu lực (không chen vào dòng tên văn bản). */
function citationMeta(c: KbCitation): string {
  const parts: string[] = [];
  if (c.page_from != null) parts.push(t(MSG.page, { n: c.page_from }));
  if (c.effective_from) parts.push(t(MSG.effective, { d: c.effective_from }));
  return parts.join(" · ");
}

const ACTION_CLS =
  "inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-semibold " +
  "text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 " +
  "focus-visible:ring-accent disabled:opacity-50";

/** ``openable=false``: the host cannot open the source here (e.g. RAI Cowork,
 * whose webview holds no token) — show the citation without a dead button. */
export function CitationList({ citations, openable = true }: { citations: KbCitation[]; openable?: boolean }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState("");
  /** `download_url` theo văn bản, nhớ lại sau lần bấm "Xem" đầu tiên. */
  const [downloadable, setDownloadable] = useState<Record<number, boolean>>({});

  if (!citations.length) return null;

  /**
   * Mở bản gốc. `mode="view"` luôn khả dụng; `mode="download"` chỉ được gọi từ nút
   * đã biết là được tải — nhưng vẫn kiểm lại `download_url` ở đây (fail-closed):
   * thiếu thì báo lỗi chứ không âm thầm mở link xem.
   */
  const open = async (documentId: number, mode: "view" | "download") => {
    setError("");
    setBusy(documentId);
    // Mở tab NGAY trong handler (trước await) để trình duyệt không chặn popup.
    const tab = typeof window !== "undefined" ? window.open("about:blank", "_blank") : null;
    if (tab) tab.opener = null;
    try {
      const source = await kbApi.documentSource(documentId);
      setDownloadable((prev) => ({ ...prev, [documentId]: !!source.download_url }));
      const href = mode === "download" ? source.download_url : (source.view_url || source.url);
      if (!href) {
        tab?.close();
        setError(t(MSG.viewOnly));
        return;
      }
      if (tab) tab.location.replace(href);
      else window.open(href, "_blank", "noopener,noreferrer");
    } catch {
      tab?.close();
      setError(t(MSG.openError));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="mt-3 border-t border-line-soft pt-3">
      <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-muted">
        <FileText className="h-3.5 w-3.5" aria-hidden="true" />
        {t(MSG.basis, { n: citations.length })}
      </p>
      <ol className="flex flex-col gap-2">
        {citations.map((c, i) => {
          const head = citationHead(c);
          const section = sectionText(c);
          const fullPath = sectionFullPath(c, section);
          const meta = citationMeta(c);
          // R-5 (b): đoạn trích cũng là bề mặt người dùng. Lượt MỚI đã sạch từ
          // backend (`scrub_frame`); đây là chắn cho dòng đã lưu từ trước.
          const snippet = snippetLines(withoutCellCoords(c.snippet));
          return (
            <li key={`${c.document_id}-${c.chunk_id ?? c.faq_id ?? i}`} className="rounded-xl bg-card-2 px-3 py-2">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-ink" data-i18n="user-content">{head}</p>
                  {section && (
                    // `title` = thang mục đầy đủ (đã sạch toạ độ): nhãn gọn đủ để
                    // đọc, người cần biết mục nằm ở đâu vẫn tra được bằng cách trỏ
                    // chuột. Trùng nhãn ⇒ không gắn title cho khỏi lặp.
                    <p className="text-xs text-muted" title={fullPath || undefined} data-i18n="user-content">{section}</p>
                  )}
                  {meta && <p className="text-xs text-muted">{meta}</p>}
                </div>
                {openable && <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={() => open(c.document_id, "view")}
                    disabled={busy === c.document_id}
                    aria-label={t(MSG.viewAria, { head })}
                    className={ACTION_CLS}
                  >
                    {busy === c.document_id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    ) : (
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    {t(MSG.view)}
                  </button>
                  {downloadable[c.document_id] && (
                    <button
                      type="button"
                      onClick={() => open(c.document_id, "download")}
                      disabled={busy === c.document_id}
                      aria-label={t(MSG.downloadAria, { head })}
                      className={ACTION_CLS}
                    >
                      <Download className="h-3.5 w-3.5" aria-hidden="true" />
                      {t(MSG.download)}
                    </button>
                  )}
                </div>}
              </div>
              {snippet.length > 0 && (
                <p
                  // Bảng đã dựng (nhiều dòng) là chính câu trả lời người dùng cần (các hàng định mức) ⇒
                  // KHÔNG cắt 3 dòng (#1731); backend đã giới hạn ≤ 220 ký tự nên độ cao bị chặn. Một dòng
                  // dài (văn xuôi / bảng không chứng minh được ⇒ nguyên văn) vẫn cắt ở 3 dòng.
                  className={cn("mt-1.5 text-xs leading-5 text-muted", snippet.length === 1 && "line-clamp-3")}
                  data-i18n="user-content"
                >
                  {/* R-14: URL in trong văn bản gốc cũng phải bấm được. Bảng markdown → mỗi hàng một dòng (#1705). */}
                  {snippet.map((line, n) => <span key={n} className="block"><Linkify text={line} /></span>)}
                </p>
              )}
            </li>
          );
        })}
      </ol>
      {error && <div className="mt-2"><ErrorNote message={error} /></div>}
    </div>
  );
}
