/**
 * Lựa chọn ĐÓNG khi cùng một phạm vi có nhiều mục quy định cho các trường hợp
 * khác nhau (R-31, verdict `needs_clarify`): bot hỏi lại, người dùng bấm một mục
 * — hệ thống KHÔNG BAO GIỜ tự chọn giúp. Cùng khuôn với `ScopeOptions` để hai
 * kiểu hỏi lại nhìn và bấm giống nhau.
 */
import { TIM } from "@/lib/kbLabels";
import type { KbClarifyOption } from "@/lib/kbTypes";
import { Button } from "@/components/ui";

export function ClarifyOptions({
  options, onPick, disabled,
}: {
  options: KbClarifyOption[];
  onPick: (option: KbClarifyOption) => void;
  disabled?: boolean;
}) {
  if (!options.length) return null;
  return (
    <div className="mt-3 rounded-xl bg-status-info-bg/50 p-3">
      <p className="text-xs font-semibold text-ink">{TIM.clarifyTitle}</p>
      <div className="mt-2 flex flex-col items-start gap-2" role="group" aria-label="Chọn mục quy định">
        {options.map((option) => (
          <Button
            key={option.section_id}
            type="button"
            variant="ghost"
            disabled={disabled}
            onClick={() => onPick(option)}
            className="justify-start text-left"
          >
            <span>
              {option.label}
              {option.document_title && option.document_title !== option.label && (
                <span className="ml-1 text-xs font-normal text-muted">({option.document_title})</span>
              )}
            </span>
          </Button>
        ))}
      </div>
    </div>
  );
}
