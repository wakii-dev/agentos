/**
 * Hàng nút phía trên khung chat khi cột lịch sử đang ẩn (spec portal-shell-layout R-4b/e):
 * "Lịch sử" mở lại cột, "Câu hỏi mới" tạo hội thoại mới. Cùng hai nút ở mọi độ rộng.
 */
import { History, Plus } from "lucide-react";
import { Button } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  history: { id: "kb.history-toggle.history", defaultMessage: "Lịch sử", description: "Nút mở lại cột lịch sử hội thoại" },
  new: { id: "kb.history-toggle.new", defaultMessage: "Câu hỏi mới", description: "Nút tạo hội thoại mới khi cột lịch sử ẩn" },
});

export function HistoryToggleBar({ onShow, onCreate, focusShow }: {
  onShow: () => void;
  onCreate: () => void;
  /** Cột vừa bị ẩn bằng nút trong danh sách (nút đó đã biến mất) ⇒ đưa focus sang nút mở lại. */
  focusShow?: boolean;
}) {
  return (
    <div className="flex gap-2">
      <Button type="button" variant="ghost" onClick={onShow} aria-expanded="false" autoFocus={focusShow}>
        <History className="h-4 w-4" aria-hidden="true" />
        {t(MSG.history)}
      </Button>
      <Button type="button" variant="ghost" onClick={onCreate}>
        <Plus className="h-4 w-4" aria-hidden="true" />
        {t(MSG.new)}
      </Button>
    </div>
  );
}
