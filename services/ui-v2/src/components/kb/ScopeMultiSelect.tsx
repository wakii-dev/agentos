/**
 * Chọn PHẠM VI ÁP DỤNG của văn bản (R-17) — BẮT BUỘC: nội dung không khai phạm vi
 * không bao giờ được `ready` (ADR-0054 §1), nên FE chặn trước khi gửi multipart.
 */
import type { KbScope } from "@/lib/kbTypes";
import { RequiredMark } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  legend: { id: "kb.scope-multi-select.legend", defaultMessage: "Phạm vi áp dụng", description: "Tiêu đề nhóm chọn phạm vi" },
  hint: { id: "kb.scope-multi-select.hint", defaultMessage: "Văn bản này áp dụng cho nhóm người hỏi nào? Chọn ít nhất một phạm vi — thiếu phạm vi thì văn bản không được dùng để trả lời.", description: "Gợi ý" },
  none: { id: "kb.scope-multi-select.none", defaultMessage: "Chưa có phạm vi nào. Tạo ở tab “Phạm vi” trước khi tải văn bản lên.", description: "Không có phạm vi" },
});

export function ScopeMultiSelect({
  scopes, value, onChange, error,
}: {
  scopes: KbScope[];
  value: number[];
  onChange: (ids: number[]) => void;
  error?: string;
}) {
  const toggle = (id: number) => {
    onChange(value.includes(id) ? value.filter((v) => v !== id) : [...value, id]);
  };

  return (
    <fieldset id="kb-scopes" tabIndex={-1}
      aria-describedby={error ? "kb-scopes-error" : undefined}
      className="flex flex-col gap-2 focus:outline-none">
      <legend className="text-sm font-medium text-ink">
        {t(MSG.legend)}<RequiredMark />
      </legend>
      <p className="text-xs text-muted">
        {t(MSG.hint)}
      </p>
      {scopes.length === 0 ? (
        <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn">
          {t(MSG.none)}
        </p>
      ) : (
        <div className="flex flex-wrap gap-2 rounded-xl bg-card-2 p-3">
          {scopes.map((s) => (
            <label
              key={s.id}
              className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-line bg-card px-3 py-1.5 text-sm text-ink"
            >
              <input
                type="checkbox"
                checked={value.includes(s.id)}
                onChange={() => toggle(s.id)}
                className="accent-accent"
              />
              {s.label}
            </label>
          ))}
        </div>
      )}
      {error && <p id="kb-scopes-error" className="text-xs text-status-err" role="alert">{error}</p>}
    </fieldset>
  );
}
