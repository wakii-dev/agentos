/**
 * Lời chào của Tím ở trạng thái rỗng của `/kb-chat` (R-32, T-25).
 *
 * Thay cho `EmptyState` chung: màn hỏi đáp là nơi người dùng gặp Tím lần đầu,
 * nên cần tên + ảnh đại diện + ví dụ bấm được. Ba gợi ý là câu HR chung chung
 * (`kbLabels.TIM.suggestions`) — KHÔNG gắn với văn bản hay đơn vị nào, vì người
 * bấm có thể thuộc tenant/bộ phận bất kỳ và Tím vẫn phải tự hỏi lại phạm vi khi
 * cần (R-17).
 *
 * Bấm một chip = gửi đúng câu đó như người dùng tự gõ, nên không có đường đi
 * riêng nào trong luồng hội thoại.
 */
import { TIM } from "@/lib/kbLabels";
import { TimAvatar } from "@/components/kb/TimAvatar";

export function TimGreeting({
  onPick, disabled,
}: {
  onPick: (question: string) => void;
  disabled?: boolean;
}) {
  return (
    <section
      className="flex flex-col items-center rounded-2xl border border-dashed border-line bg-card-2 px-6 py-12 text-center"
      aria-labelledby="kb-greeting-title"
    >
      <TimAvatar size={56} />
      <p id="kb-greeting-title" className="mt-4 text-base font-semibold text-ink">
        {TIM.greetingTitle}
      </p>
      <p className="mt-1.5 max-w-md text-sm leading-6 text-muted">{TIM.greetingHint}</p>

      <p className="mt-6 text-xs font-medium text-muted">{TIM.suggestionsTitle}</p>
      <div
        className="mt-2 flex flex-wrap justify-center gap-2"
        role="group"
        aria-label={TIM.suggestionsTitle}
      >
        {TIM.suggestions.map((question) => (
          <button
            key={question}
            type="button"
            disabled={disabled}
            onClick={() => onPick(question)}
            className="rounded-full border border-line bg-card px-3.5 py-1.5 text-sm text-ink transition hover:border-accent hover:text-accent focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
          >
            {question}
          </button>
        ))}
      </div>
    </section>
  );
}
