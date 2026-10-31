/**
 * Banner "cutover đang hoãn" (spec kb-doc-faq-lifecycle R-11, mục 7): bản thay thế đã
 * được Cấp 2 xác nhận nhưng chưa tra cứu ⇒ bản cũ vẫn phục vụ tới khi bản mới đủ điều
 * kiện (job ngày / sự kiện duyệt FAQ cắt). Chỉ đọc cột của hàng; quá hạn thì tab
 * "Cảnh báo" liệt kê (`cutover_overdue`).
 */
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { isCutoverDeferred } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  deferred: { id: "kb.doc-replacement-banner.deferred", defaultMessage: "Cutover đang hoãn: văn bản cũ #{id} tiếp tục phục vụ; hệ thống tự cutover khi văn bản này đủ điều kiện tra cứu (hiệu lực và có FAQ Đã duyệt).", description: "Thông báo cutover hoãn" },
});

export function DocReplacementBanner({ doc }: { doc: KbLifecycleDocument }) {
  if (!isCutoverDeferred(doc)) return null;
  return (
    <p className="rounded-xl bg-status-info-bg px-3 py-2 text-xs text-status-info" role="status">
      {t(MSG.deferred, { id: doc.supersedes_id })}
    </p>
  );
}
