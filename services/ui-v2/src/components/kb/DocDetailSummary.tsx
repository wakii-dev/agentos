/**
 * Phần tóm tắt ở đầu trang chi tiết văn bản (spec kb-doc-faq-lifecycle v2 R-29, R-49):
 * nhãn trạng thái + tra cứu + hiệu lực + quyền xem, ghi chú "Xử lý một phần" (link sang tab
 * Bảng bị giữ lọc theo văn bản; trang/mục/nguyên nhân từng phần chưa đọc được + bước tiếp
 * theo, #2780) và mọi cảnh báo cần xử lý (`docWarnings`). Chỉ đọc hàng.
 */
import { useNavigate } from "react-router-dom";
import type { KbLifecycleDocumentDetail } from "@/lib/kbDocTypes";
import { audienceLabel, docLifecycleLabel, docStatusLabel } from "@/lib/kbLabels";
import {
  docWarnings, effectText, kbQuarantineSearch, partialNote, partialWarningText, servingView,
  unreadPartLines,
} from "@/lib/kbDocLabels";
import { Badge } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  notServing: { id: "kb.doc-detail-summary.not-serving", defaultMessage: "Chưa tra cứu", description: "Badge" },
  serving: { id: "kb.doc-detail-summary.serving", defaultMessage: "● Đang tra cứu · {n} FAQ phục vụ", description: "Badge" },
  download: { id: "kb.doc-detail-summary.download", defaultMessage: "Cho tải về", description: "Badge" },
  held: { id: "kb.doc-detail-summary.held", defaultMessage: "Xem ở tab Bảng bị giữ →", description: "Liên kết" },
});

export function DocDetailSummary({ doc }: { doc: KbLifecycleDocumentDetail }) {
  const navigate = useNavigate();
  const label = doc.lifecycle_status ? docLifecycleLabel(doc.lifecycle_status) : docStatusLabel(doc.status);
  const sv = servingView(doc);
  const partial = partialWarningText(doc);
  const unread = unreadPartLines(doc);
  const warns = docWarnings(doc);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Badge className={label.cls}>{label.text}</Badge>
        {sv.kind === "off" && <Badge className="bg-line-soft text-muted">{t(MSG.notServing)}</Badge>}
        {sv.kind === "on" && (
          <Badge className={sv.faq === 0 ? "bg-status-err-bg text-status-err" : "bg-status-ok-bg text-status-ok"}>
            {t(MSG.serving, { n: sv.faq })}
          </Badge>
        )}
        <span className="text-xs text-muted">
          {effectText(doc.effective_from, doc.effective_to)} · {audienceLabel(doc.audience)}
        </span>
        {doc.allow_download && <Badge className="bg-status-info-bg text-status-info">{t(MSG.download)}</Badge>}
      </div>
      {partial && (
        <div className="rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn" role="status">
          <p>
            ⚠ {partial}. {partialNote()}
            {(doc.processing_warning?.tables_quarantined ?? 0) > 0 && (
              <>
                {" "}
                <button type="button"
                  className="rounded font-semibold underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  onClick={() => navigate({ search: kbQuarantineSearch(doc.id) })}>
                  {t(MSG.held)}
                </button>
              </>
            )}
          </p>
          {unread.lines.length > 0 && (
            <>
              <ul className="mt-1 list-disc pl-5" data-testid="doc-unread-parts">
                {unread.lines.map((line, i) => <li key={i}>{line}</li>)}
                {unread.more && <li>{unread.more}</li>}
              </ul>
              {unread.next.map((step) => <p key={step} className="mt-1 font-semibold">{step}</p>)}
            </>
          )}
        </div>
      )}
      {warns.map((w) => (
        <p key={w.text} role="status"
          className={`rounded-xl px-3 py-2 text-xs ${w.tone === "err" ? "bg-status-err-bg text-status-err" : "bg-status-warn-bg text-status-warn"}`}>
          ⚠ {w.text}
        </p>
      ))}
    </div>
  );
}
