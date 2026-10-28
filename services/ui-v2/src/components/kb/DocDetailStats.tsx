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
    <section aria-label="Số liệu văn bản" className="flex flex-col gap-2" data-testid="doc-detail-stats">
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Tile label="Đoạn trích dẫn được" value={p?.chunk_count ?? doc.chunk_count ?? 0} />
        <Tile label="Mục" value={p?.section_count ?? "—"} />
        <Tile label="FAQ Đã duyệt" value={doc.faq_counts?.approved ?? p?.faq_published ?? 0} />
        <Tile label="Chờ duyệt (Mở + Chờ duyệt)"
          value={(doc.faq_counts?.open ?? 0) + (doc.faq_counts?.pending ?? 0)} />
      </dl>
      {faqs?.loading && <Spinner label="Đang đếm FAQ của văn bản…" />}
      {!!faqs?.error && <ErrorNote message="Không đọc được FAQ của văn bản để đếm theo cấp huỷ." />}
      {s && (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
          <Tile label="Mở" value={s.open} />
          <Tile label="Chờ duyệt" value={s.pending} />
          <Tile label="Đã duyệt" value={s.approved} />
          <Tile label="Huỷ bởi Cấp 1" value={s.cancelledCap1} tone="text-status-err" />
          <Tile label="Huỷ bởi Cấp 2" value={s.cancelledCap2} tone="text-status-err" />
          <Tile label="Đã gỡ" value={s.removed} />
          <Tile label="FAQ thêm lẻ" value={s.manual} />
          <Tile label="Tỷ lệ huỷ" value={s.cancelRate == null ? "—" : `${s.cancelRate}%`} />
        </dl>
      )}
      {s && s.cancelledOther > 0 && (
        <p className="text-xs text-muted">{s.cancelledOther} FAQ huỷ không ghi cấp (dữ liệu trước v2).</p>
      )}
      {faqs?.truncated && (
        <p className="text-xs text-status-warn">
          Văn bản có hơn {FAQ_PER_DOC} FAQ — số đếm theo cấp huỷ chỉ tính {FAQ_PER_DOC} FAQ đầu.
        </p>
      )}
    </section>
  );
}
