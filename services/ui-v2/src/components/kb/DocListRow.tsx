/**
 * MỘT dòng của danh sách văn bản phẳng (spec kb-doc-faq-lifecycle v2 R-29, R-30, R-49).
 *
 * Cột: Văn bản · Trạng thái · Danh mục · Phạm vi áp dụng · Hiệu lực · Quyền xem · Thao tác.
 *  - Dưới tên văn bản: dòng ⚠ đầu tiên của `docWarnings` kèm "(+n)", và dòng ⚠ RIÊNG cho
 *    "Xử lý một phần" (số bảng bị giữ + link sang tab Bảng bị giữ lọc theo văn bản).
 *  - Cột Trạng thái CHỈ có trạng thái văn bản + trạng thái tra cứu ("● Đang tra cứu" và
 *    "n FAQ" luôn ở 2 dòng riêng, hoặc "Chưa tra cứu").
 *  - Thao tác: "Chi tiết", "Đọc nội dung để duyệt OCR" (mở tab "Nội dung đã trích"),
 *    "Xác nhận thay thế" (Cấp 2, `allowed_actions`). KHÔNG có nút duyệt / từ chối OCR.
 */
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { FileSearch, ScanSearch } from "lucide-react";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { audienceLabel, docLifecycleLabel, docStatusLabel } from "@/lib/kbLabels";
import {
  activeFaqCount, canReviewOcr, type DocView, docWarnings, effectText, kbQuarantineSearch,
  partialWarningText, servingView,
} from "@/lib/kbDocLabels";
import { Badge, Button } from "@/components/ui";
import { DocReplacementActions } from "@/components/kb/DocReplacementActions";
import { useDocLifecycleRefresh } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  notServing: { id: "kb.doc-list-row.not-serving", defaultMessage: "Chưa tra cứu", description: "Trạng thái" },
  serving: { id: "kb.doc-list-row.serving", defaultMessage: "● Đang tra cứu", description: "Trạng thái" },
  faqN: { id: "kb.doc-list-row.faq-n", defaultMessage: "{n} FAQ", description: "Số FAQ phục vụ" },
  noCode: { id: "kb.doc-list-row.no-code", defaultMessage: "Chưa có mã VB", description: "Văn bản chưa có mã hiển thị" },
  rev: { id: "kb.doc-list-row.rev", defaultMessage: " · bản {n}", description: "Hậu tố bản tệp" },
  active: { id: "kb.doc-list-row.active", defaultMessage: " · {n} FAQ còn hoạt động", description: "Hậu tố số FAQ hoạt động" },
  replaces: { id: "kb.doc-list-row.replaces", defaultMessage: "Thay thế cho văn bản #{id}", description: "Văn bản được thay thế" },
  held: { id: "kb.doc-list-row.held", defaultMessage: "Xem Bảng bị giữ", description: "Liên kết" },
  noCategory: { id: "kb.doc-list-row.no-category", defaultMessage: "Chưa phân loại", description: "Danh mục rỗng" },
  detailAria: { id: "kb.doc-list-row.detail-aria", defaultMessage: "Xem chi tiết văn bản: {title}", description: "aria-label" },
  detail: { id: "kb.doc-list-row.detail", defaultMessage: "Chi tiết", description: "Nút" },
  ocrAria: { id: "kb.doc-list-row.ocr-aria", defaultMessage: "Đọc nội dung để duyệt OCR: {title}", description: "aria-label" },
  ocr: { id: "kb.doc-list-row.ocr", defaultMessage: "Đọc nội dung để duyệt OCR", description: "Nút" },
});

const BTN = "px-2 py-1 text-xs";
const LINK = "rounded font-semibold underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function DocStatusCell({ doc }: { doc: KbLifecycleDocument }) {
  const label = doc.lifecycle_status ? docLifecycleLabel(doc.lifecycle_status) : docStatusLabel(doc.status);
  const sv = servingView(doc);
  return (
    <div className="flex flex-col items-start gap-1 text-xs" data-testid={`doc-status-${doc.id}`}>
      <Badge className={label.cls}>{label.text}</Badge>
      {sv.kind === "off" && <p className="text-muted">{t(MSG.notServing)}</p>}
      {sv.kind === "on" && (
        <div className={sv.faq === 0 ? "font-semibold text-status-err" : "text-status-ok"}>
          <p className="whitespace-nowrap">{t(MSG.serving)}</p>
          <p className="whitespace-nowrap">{t(MSG.faqN, { n: sv.faq })}</p>
        </div>
      )}
    </div>
  );
}

export function DocListRow({ doc, focused = false, onOpen }: {
  doc: KbLifecycleDocument;
  /** Văn bản vừa xem chi tiết — tô nổi + cuộn tới khi quay về danh sách. */
  focused?: boolean;
  onOpen: (view?: DocView) => void;
}) {
  const navigate = useNavigate();
  const refresh = useDocLifecycleRefresh();
  const rowRef = useRef<HTMLTableRowElement>(null);
  useEffect(() => {
    if (focused) rowRef.current?.scrollIntoView?.({ block: "center" });
  }, [focused]);

  const warns = docWarnings(doc);
  const partial = partialWarningText(doc);
  const code = doc.display_code || t(MSG.noCode);
  const scopes = doc.scopes ?? [];

  return (
    <tr ref={rowRef} data-testid={`doc-row-${doc.id}`} aria-current={focused ? "true" : undefined}
      className={`border-t border-line align-top ${focused ? "bg-status-info-bg/40" : ""}`}>
      <td className="px-3 py-3">
        <button type="button" onClick={() => onOpen()}
          className="text-left font-medium text-ink hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" data-i18n="user-content">
          {doc.title}
        </button>
        <p className="text-xs text-muted">
          <span className="font-mono">{code}</span>
          {doc.doc_code ? ` · ${doc.doc_code}` : ""}
          {doc.file_revision != null ? t(MSG.rev, { n: doc.file_revision }) : ""}
          {t(MSG.active, { n: activeFaqCount(doc.faq_counts) })}
        </p>
        {doc.supersedes_id != null && (
          <p className="text-xs text-muted">{t(MSG.replaces, { id: doc.supersedes_id })}</p>
        )}
        {warns.length > 0 && (
          <p data-testid={`doc-warning-${doc.id}`}
            className={`text-xs font-semibold ${warns[0].tone === "err" ? "text-status-err" : "text-status-warn"}`}>
            ⚠ {warns[0].text}{warns.length > 1 ? ` (+${warns.length - 1})` : ""}
          </p>
        )}
        {partial && (
          <p className="text-xs font-semibold text-status-warn" data-testid={`doc-partial-${doc.id}`}>
            ⚠ {partial}
            {(doc.processing_warning?.tables_quarantined ?? 0) > 0 && (
              <>
                {" · "}
                <button type="button" className={LINK}
                  onClick={() => navigate({ search: kbQuarantineSearch(doc.id) })}>
                  {t(MSG.held)}
                </button>
              </>
            )}
          </p>
        )}
      </td>
      <td className="px-3 py-3"><DocStatusCell doc={doc} /></td>
      <td className="px-3 py-3 text-xs text-ink">{doc.category_label || t(MSG.noCategory)}</td>
      <td className="px-3 py-3 text-xs text-ink">
        {scopes.length ? scopes.map((s) => s.label).join(", ") : <span className="text-muted">—</span>}
      </td>
      <td className="px-3 py-3 text-xs text-muted">{effectText(doc.effective_from, doc.effective_to)}</td>
      <td className="px-3 py-3 text-xs text-muted">{audienceLabel(doc.audience)}</td>
      <td className="px-3 py-3">
        <div className="flex flex-col items-end gap-1">
          <Button variant="ghost" className={BTN} onClick={() => onOpen()}
            aria-label={t(MSG.detailAria, { title: doc.title })}>
            <FileSearch className="h-3.5 w-3.5" aria-hidden="true" /> {t(MSG.detail)}
          </Button>
          {canReviewOcr(doc) && (
            <Button variant="ghost" className={BTN} onClick={() => onOpen("content")}
              aria-label={t(MSG.ocrAria, { title: doc.title })}>
              <ScanSearch className="h-3.5 w-3.5" aria-hidden="true" /> {t(MSG.ocr)}
            </Button>
          )}
          <DocReplacementActions doc={doc} onChanged={refresh} buttonCls={BTN} confirmOnly />
        </div>
      </td>
    </tr>
  );
}
