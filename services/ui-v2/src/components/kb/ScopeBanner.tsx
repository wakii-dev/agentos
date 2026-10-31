/**
 * Nhãn phạm vi bền vững của hội thoại (R-5 phương án B — spec kb-entity-layer).
 *
 * Phương án B giữ lọc ĐÚNG phạm vi đã chọn và KHÔNG mở rộng phạm vi tổ tiên lúc
 * truy xuất, nên UI phải nói rõ "ống kính" đang áp + cho cách bỏ chọn — người
 * ghim một BU cần hiểu vì sao không thấy văn bản của phạm vi khác.
 *
 * Nút "Bỏ chọn phạm vi" chỉ gọi `onClear` (= `useKbChat.chooseScope(null)`);
 * lượt hỏi KẾ sẽ gửi `clear_scope` theo logic sẵn có trong `useKbChat.send`
 * (ADR-0054 §2 "đổi được bất kỳ lúc nào"). KHÔNG gọi API riêng, KHÔNG endpoint
 * mới — tái dùng đúng đường đã có (rules.md §13 canonical path).
 */
import { X } from "lucide-react";
import { SCOPE_BANNER } from "@/lib/kbLabels";
import type { KbScopeOption } from "@/lib/kbTypes";
import { Button } from "@/components/ui";

export function ScopeBanner({
  scope,
  onClear,
  disabled,
}: {
  scope: KbScopeOption | null;
  onClear: () => void;
  disabled?: boolean;
}) {
  if (!scope) return null;
  return (
    <div
      className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-xl bg-status-info-bg px-4 py-2.5 text-sm text-status-info"
      role="status"
    >
      <span className="min-w-0">
        {SCOPE_BANNER.viewingPrefix}{" "}
        <strong className="font-semibold text-ink" data-i18n="user-content">{scope.label}</strong>
      </span>
      <span className="text-xs text-muted">{SCOPE_BANNER.hint}</span>
      <Button
        type="button"
        variant="ghost"
        onClick={onClear}
        disabled={disabled}
        aria-label={SCOPE_BANNER.clearAria}
        className="ml-auto px-2.5 py-1 text-xs"
      >
        <X className="h-3.5 w-3.5" aria-hidden="true" />
        {SCOPE_BANNER.clear}
      </Button>
    </div>
  );
}
