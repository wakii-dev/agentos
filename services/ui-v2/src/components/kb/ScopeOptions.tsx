/**
 * Lựa chọn ĐÓNG cho câu hỏi mơ hồ phạm vi (R-18, ADR-0054 §2): bot hỏi lại,
 * người dùng bấm một phạm vi — hệ thống KHÔNG BAO GIỜ tự chọn giúp.
 */
import type { KbScopeOption } from "@/lib/kbTypes";
import { Button } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  q: { id: "kb.scope-options.q", defaultMessage: "Câu hỏi của anh chị áp dụng cho phạm vi nào?", description: "Tiêu đề chọn phạm vi" },
  group: { id: "kb.scope-options.group", defaultMessage: "Chọn phạm vi áp dụng", description: "aria-label" },
});

export function ScopeOptions({
  options, onPick, disabled,
}: { options: KbScopeOption[]; onPick: (scope: KbScopeOption) => void; disabled?: boolean }) {
  if (!options.length) return null;
  return (
    <div className="mt-3 rounded-xl bg-status-info-bg/50 p-3">
      <p className="text-xs font-semibold text-ink">{t(MSG.q)}</p>
      <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label={t(MSG.group)}>
        {options.map((option) => (
          <Button
            key={option.id}
            type="button"
            variant="ghost"
            disabled={disabled}
            onClick={() => onPick(option)}
          >
            {option.label}
          </Button>
        ))}
      </div>
    </div>
  );
}
