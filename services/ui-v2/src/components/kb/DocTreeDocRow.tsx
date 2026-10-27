/**
 * Dòng VĂN BẢN của cây (spec kb-doc-faq-lifecycle R-1, R-5, R-11, R-20, R-21).
 *
 * Cột: mở rộng · văn bản (mã VB-…, số hiệu, danh mục, liên kết thay thế) · trạng thái
 * vòng đời (8) + trạng thái xử lý + "AI không sinh FAQ" · tra cứu (số FAQ đang phục vụ,
 * cảnh báo khi 0) · hiệu lực · đếm FAQ theo trạng thái (`faq_counts` của SERVER — một
 * truy vấn cho cả trang, không đọc FAQ để đếm) · thao tác.
 * Thao tác: "Chi tiết", nút vòng đời gọn (`DocumentLifecycleActions compact`, tập nút =
 * `allowed_actions`) và "Thêm FAQ" khi server trao `add_faq`.
 */
import { useEffect, useRef } from "react";
import { ChevronDown, ChevronRight, FileSearch, Plus } from "lucide-react";
import type { KbDocumentFaqCounts, KbLifecycleDocument } from "@/lib/kbDocTypes";
import { docLifecycleLabel, docLifecycleTone } from "@/lib/kbFaqLabels";
import { docStatusLabel, effectiveWindow, processingLabel } from "@/lib/kbLabels";
import { Badge, Button } from "@/components/ui";
import type { DocFaqs } from "@/components/kb/DocTreeState";
import { isAddEligible } from "@/components/kb/FaqAddDialog";
import { DocumentLifecycleActions } from "@/components/kb/DocLifecycleActions";

const BTN = "px-2 py-1 text-xs";

const COUNT_LABELS: [keyof KbDocumentFaqCounts, string, string][] = [
  ["open", "Mở", "Mở"], ["pending", "Chờ", "Chờ duyệt"], ["approved", "Duyệt", "Đã duyệt"],
  ["cancelled", "Huỷ", "Huỷ"], ["removed", "Gỡ", "Đã gỡ"],
];

const NO_COUNTS: KbDocumentFaqCounts = {
  open: 0, pending: 0, approved: 0, cancelled: 0, removed: 0, unresolved: 0, served: 0, total: 0,
};

export function DocTreeDocRow({ doc, faqs, focused = false, expanded, onToggle, onOpen, onAddFaq }: {
  doc: KbLifecycleDocument;
  /** FAQ đã tải (chỉ khi văn bản đang mở) — dùng cho "Thêm lẻ". */
  faqs: DocFaqs | undefined;
  /** Văn bản được mở qua liên kết `?doc=` ⇒ tô nổi + cuộn tới. */
  focused?: boolean;
  expanded: boolean;
  onToggle: () => void;
  onOpen: () => void;
  onAddFaq: () => void;
}) {
  const rowRef = useRef<HTMLTableRowElement>(null);
  useEffect(() => {
    if (focused) rowRef.current?.scrollIntoView?.({ block: "center" });
  }, [focused]);
  const counts = doc.faq_counts ?? NO_COUNTS;
  const code = doc.display_code || "Chưa có mã VB";
  const processing = doc.status !== "ready" ? docStatusLabel(doc.status) : processingLabel(doc);
  const served = counts.served;
  const loaded = !!faqs && !faqs.loading && !faqs.error;
  const manual = (faqs?.rows ?? []).filter((r) => (r.origin_kind ?? "").startsWith("MANUAL")).length;
  const decided = counts.approved + counts.cancelled;
  const cancelRate = decided > 0 ? Math.round((counts.cancelled / decided) * 100) : null;

  return (
    <tr ref={rowRef} className={`border-t border-line align-top ${focused ? "bg-status-info-bg/40" : ""}`}
      data-testid={`doc-row-${doc.id}`} aria-current={focused ? "true" : undefined}>
      <td className="px-2 py-3">
        <button type="button" onClick={onToggle} aria-expanded={expanded}
          aria-label={`${expanded ? "Thu gọn" : "Mở"} FAQ của ${code}`}
          className="rounded-lg p-1 text-muted hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          {expanded ? <ChevronDown className="h-4 w-4" aria-hidden="true" />
            : <ChevronRight className="h-4 w-4" aria-hidden="true" />}
        </button>
      </td>
      <td className="px-3 py-3">
        <p className="font-medium text-ink">{doc.title}</p>
        <p className="text-xs text-muted">
          <span className="font-mono">{code}</span>
          {doc.doc_code ? ` · ${doc.doc_code}` : ""}
          {doc.category_label ? ` · ${doc.category_label}` : " · Chưa phân loại"}
        </p>
        {doc.supersedes_id != null && (
          <p className="mt-1 text-xs text-muted">
            Thay thế cho văn bản #{doc.supersedes_id}
            {doc.replace_confirmed === false && (
              <Badge className="ml-1 bg-status-warn-bg text-status-warn">Chờ Cấp 2 xác nhận thay thế</Badge>
            )}
          </p>
        )}
      </td>
      <td className="px-3 py-3">
        <div className="flex flex-wrap gap-1">
          <Badge className={docLifecycleTone(doc.lifecycle_status)}>{docLifecycleLabel(doc.lifecycle_status)}</Badge>
          {processing && <Badge className={processing.cls}>{processing.text}</Badge>}
          {doc.ai_no_faq && <Badge className="bg-status-warn-bg text-status-warn">AI không sinh FAQ</Badge>}
        </div>
      </td>
      <td className="px-3 py-3 text-xs" data-testid={`doc-serving-${doc.id}`}>
        {doc.serving ? (
          <>
            <p className="font-semibold text-status-ok">● Đang tra cứu</p>
            <p className={served === 0 ? "font-semibold text-status-err" : "text-muted"}>
              {`${served} FAQ phục vụ${served === 0 ? " — cần xử lý" : ""}`}
            </p>
          </>
        ) : <p className="text-muted">Chưa tra cứu</p>}
      </td>
      <td className="px-3 py-3 text-xs text-muted">{effectiveWindow(doc.effective_from, doc.effective_to)}</td>
      <td className="px-3 py-3 text-xs">
        <div className="flex flex-wrap gap-1">
          {COUNT_LABELS.map(([k, short, long]) => (
            <span key={k} title={long} className="rounded-full bg-card-2 px-2 py-0.5 text-muted">
              {short} <strong className="text-ink">{counts[k]}</strong>
            </span>
          ))}
        </div>
        <p className="mt-1 text-muted">
          Tổng {counts.total}
          {loaded ? ` · Thêm lẻ ${manual}${faqs?.truncated ? "+" : ""}` : ""}
          {cancelRate != null ? ` · Tỷ lệ huỷ ${cancelRate}%` : ""}
        </p>
        {counts.unresolved > 0 && (
          <p className="text-status-warn">{counts.unresolved} FAQ chờ duyệt ở chuỗi duyệt chưa xác định</p>
        )}
      </td>
      <td className="px-3 py-3">
        <div className="flex flex-col items-end gap-1">
          <Button variant="ghost" className={BTN} onClick={onOpen} aria-label={`Xem chi tiết văn bản: ${doc.title}`}>
            <FileSearch className="h-3.5 w-3.5" aria-hidden="true" /> Chi tiết
          </Button>
          <DocumentLifecycleActions doc={doc} compact />
          {isAddEligible(doc) && (
            <Button variant="ghost" className={BTN} onClick={onAddFaq} aria-label={`Thêm FAQ vào ${code}`}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" /> Thêm FAQ
            </Button>
          )}
        </div>
      </td>
    </tr>
  );
}
