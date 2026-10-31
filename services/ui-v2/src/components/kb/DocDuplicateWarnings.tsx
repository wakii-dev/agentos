/**
 * R-22 lớp 1 — văn bản trùng tệp / trùng số hiệu với một văn bản đang mở (BR-11).
 * CHỈ là cảnh báo, không chặn gì. `suggest_replacement` ⇒ gợi ý dùng luồng thay thế
 * (UC8): chưa có API gắn `supersedes_id` cho văn bản đã tải lên, nên gợi ý chỉ ra
 * cách làm (gỡ bản này rồi tải lại với ô "Văn bản thay thế") + mở văn bản trùng.
 */
import { useNavigate } from "react-router-dom";
import type { KbDocumentDuplicateWarning } from "@/lib/kbDocTypes";
import { docLifecycleLabel } from "@/lib/kbLabels";
import { kbDocumentSearch } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  suggest: { id: "kb.doc-duplicate-warnings.suggest", defaultMessage: "Nếu văn bản này thay văn bản trên: gỡ văn bản này rồi tải lại, chọn văn bản trên ở ô “Thay cho văn bản” để Cấp 2 xác nhận văn bản mới thay văn bản cũ.", description: "Gợi ý thay thế" },
  open: { id: "kb.doc-duplicate-warnings.open", defaultMessage: "Mở văn bản trùng", description: "Nút" },
});

export function DocDuplicateWarnings({ warnings }: { warnings?: KbDocumentDuplicateWarning[] }) {
  const navigate = useNavigate();
  if (!warnings || warnings.length === 0) return null;
  return (
    <div className="flex flex-col gap-2 rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn" role="status">
      {warnings.map((w) => (
        <div key={w.document_id} className="flex flex-col gap-1">
          <p className="font-semibold">{w.message_vi}</p>
          <p className="text-ink" data-i18n="user-content">
            {w.display_code ? `${w.display_code} · ` : ""}{w.title}
            {" · "}{docLifecycleLabel(w.lifecycle_status).text}
          </p>
          {w.suggest_replacement && (
            <p className="text-ink">
              {t(MSG.suggest)}
            </p>
          )}
          <button
            type="button"
            className="self-start rounded-lg px-1 font-semibold underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            onClick={() => navigate({ search: kbDocumentSearch(w.document_id) })}
          >
            {t(MSG.open)}
          </button>
        </div>
      ))}
    </div>
  );
}
