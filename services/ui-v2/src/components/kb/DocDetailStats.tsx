/**
 * Số liệu của một văn bản ở trang chi tiết (spec kb-doc-faq-lifecycle v2 R-49): đoạn / mục
 * đã trích, FAQ theo trạng thái với "Huỷ bởi Cấp 1" và "Huỷ bởi Cấp 2" TÁCH RIÊNG, số FAQ
 * thêm lẻ và tỷ lệ huỷ.
 *
 * Cấp huỷ (`cancel_level`) và nguồn sinh (`origin_kind`) chỉ có trên từng dòng FAQ ⇒ đọc FAQ
 * của chính văn bản này (`useDocTreeFaqs`, cùng khoá với nơi làm tươi FAQ). Quá trần đọc thì
 * nói rõ số là CHƯA ĐỦ, không im lặng.
 */
import type { KbLifecycleDocumentDetail } from "@/lib/kbDocTypes";
import { docFaqStats } from "@/lib/kbDocLabels";
import { ErrorNote, Spinner } from "@/components/ui";
import { FAQ_PER_DOC, useDocTreeFaqs } from "@/components/kb/DocTreeState";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  section: { id: "kb.doc-detail-stats.section", defaultMessage: "Số liệu văn bản", description: "aria-label" },
  chunks: { id: "kb.doc-detail-stats.chunks", defaultMessage: "Đoạn trích dẫn được", description: "Ô số liệu" },
  sections: { id: "kb.doc-detail-stats.sections", defaultMessage: "Mục", description: "Ô số liệu" },
  approvedFaq: { id: "kb.doc-detail-stats.approved-faq", defaultMessage: "FAQ Đã duyệt", description: "Ô số liệu" },
  waiting: { id: "kb.doc-detail-stats.waiting", defaultMessage: "Chờ duyệt (Mở + Chờ duyệt)", description: "Ô số liệu" },
  open: { id: "kb.doc-detail-stats.open", defaultMessage: "Mở", description: "Ô số liệu" },
  pending: { id: "kb.doc-detail-stats.pending", defaultMessage: "Chờ duyệt", description: "Ô số liệu" },
  approved: { id: "kb.doc-detail-stats.approved", defaultMessage: "Đã duyệt", description: "Ô số liệu" },
  cap1: { id: "kb.doc-detail-stats.cap1", defaultMessage: "Huỷ bởi Cấp 1", description: "Ô số liệu" },
  cap2: { id: "kb.doc-detail-stats.cap2", defaultMessage: "Huỷ bởi Cấp 2", description: "Ô số liệu" },
  removed: { id: "kb.doc-detail-stats.removed", defaultMessage: "Đã gỡ", description: "Ô số liệu" },
  manual: { id: "kb.doc-detail-stats.manual", defaultMessage: "FAQ thêm lẻ", description: "Ô số liệu" },
  rate: { id: "kb.doc-detail-stats.rate", defaultMessage: "Tỷ lệ huỷ", description: "Ô số liệu" },
  counting: { id: "kb.doc-detail-stats.counting", defaultMessage: "Đang đếm FAQ của văn bản…", description: "Spinner" },
  countError: { id: "kb.doc-detail-stats.count-error", defaultMessage: "Không đọc được FAQ của văn bản để đếm theo cấp huỷ.", description: "Lỗi" },
  other: { id: "kb.doc-detail-stats.other", defaultMessage: "{n} FAQ huỷ không ghi cấp (dữ liệu trước v2).", description: "Số FAQ huỷ không có cấp" },
  blocked: { id: "kb.doc-detail-stats.blocked", defaultMessage: "{n} FAQ bị cổng bám văn bản chặn — không ai huỷ, không tính vào tỷ lệ huỷ.", description: "Số FAQ Cổng chặn (#2769)" },
  capped: { id: "kb.doc-detail-stats.capped", defaultMessage: "Văn bản có hơn {n} FAQ — số đếm theo cấp huỷ chỉ tính {n} FAQ đầu.", description: "Cảnh báo trần" },
});

function Tile({ label, value, tone }: { label: string; value: string | number; tone?: string }) {
  return (
    <div className="rounded-xl border border-line-soft bg-card-2 px-3 py-2">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`text-base font-semibold ${tone ?? "text-ink"}`}>{value}</dd>
    </div>
  );
}

export function DocDetailStats({ doc }: { doc: KbLifecycleDocumentDetail }) {
  const faqs = useDocTreeFaqs([doc.id]).get(doc.id);
  const p = doc.processing;
  const s = faqs && !faqs.loading && !faqs.error ? docFaqStats(faqs.rows) : null;
  return (
    <section aria-label={t(MSG.section)} className="flex flex-col gap-2" data-testid="doc-detail-stats">
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Tile label={t(MSG.chunks)} value={p?.chunk_count ?? doc.chunk_count ?? 0} />
        <Tile label={t(MSG.sections)} value={p?.section_count ?? "—"} />
        <Tile label={t(MSG.approvedFaq)} value={doc.faq_counts?.approved ?? p?.faq_published ?? 0} />
        <Tile label={t(MSG.waiting)}
          value={(doc.faq_counts?.open ?? 0) + (doc.faq_counts?.pending ?? 0)} />
      </dl>
      {faqs?.loading && <Spinner label={t(MSG.counting)} />}
      {!!faqs?.error && <ErrorNote message={t(MSG.countError)} />}
      {s && (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
          <Tile label={t(MSG.open)} value={s.open} />
          <Tile label={t(MSG.pending)} value={s.pending} />
          <Tile label={t(MSG.approved)} value={s.approved} />
          <Tile label={t(MSG.cap1)} value={s.cancelledCap1} tone="text-status-err" />
          <Tile label={t(MSG.cap2)} value={s.cancelledCap2} tone="text-status-err" />
          <Tile label={t(MSG.removed)} value={s.removed} />
          <Tile label={t(MSG.manual)} value={s.manual} />
          <Tile label={t(MSG.rate)} value={s.cancelRate == null ? "—" : `${s.cancelRate}%`} />
        </dl>
      )}
      {s && s.cancelledOther > 0 && (
        <p className="text-xs text-muted">{t(MSG.other, { n: s.cancelledOther })}</p>
      )}
      {s && s.blocked > 0 && (
        <p className="text-xs text-muted">{t(MSG.blocked, { n: s.blocked })}</p>
      )}
      {faqs?.truncated && (
        <p className="text-xs text-status-warn">
          {t(MSG.capped, { n: FAQ_PER_DOC })}
        </p>
      )}
    </section>
  );
}
