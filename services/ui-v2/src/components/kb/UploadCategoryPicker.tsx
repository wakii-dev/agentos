/**
 * Ô chọn **danh mục nghiệp vụ** của biểu mẫu thêm văn bản (R-12; v2 R-25: BẮT BUỘC — danh
 * mục quyết định phòng ban sở hữu, và kiểm trùng trước tải lên cần nó), kèm cụm đề xuất
 * AI (R-30). Tách khỏi `DocumentUploadForm.tsx` cho gọn file, **không đổi hành vi**:
 * `select` vẫn là đường duy nhất ghi `category_id`, `CategorySuggest` chỉ áp vào ô
 * này qua `onCategoryId`.
 *
 * Spec kb-upload-form-errors R-7: danh sách bị lọc theo phòng ban người dùng có cấp (D-15) —
 * luôn có dòng giải thích; danh sách rỗng thì nói rõ thay cho ô chọn rỗng.
 */
import type { KbCategory } from "@/lib/kbDocTypes";
import { Field, fieldErrorProps } from "@/components/ui";
import { CategorySuggest } from "@/components/kb/CategorySuggest";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  label: { id: "kb.upload-category-picker.label", defaultMessage: "Danh mục nghiệp vụ", description: "Nhãn" },
  hint: { id: "kb.upload-category-picker.hint", defaultMessage: "Bắt buộc. FAQ sinh từ văn bản kế thừa danh mục; phòng ban sở hữu lấy theo danh mục.", description: "Gợi ý" },
  pick: { id: "kb.upload-category-picker.pick", defaultMessage: "Chọn danh mục…", description: "Lựa chọn rỗng" },
  why: { id: "kb.upload-category-picker.why", defaultMessage: "Danh sách chỉ gồm danh mục của phòng ban anh chị có cấp Nhân viên soạn / Trưởng bộ phận. Cần danh mục khác thì liên hệ quản trị KB.", description: "Giải thích vì sao danh mục bị giới hạn" },
  none: { id: "kb.upload-category-picker.none", defaultMessage: "Anh chị chưa có cấp ở phòng ban nào nên chưa tải văn bản lên được.", description: "Không có danh mục nào được chọn" },
});

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none " +
  "focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function UploadCategoryPicker({
  title, categories, categoryId, onCategoryId, error,
}: {
  title: string;
  categories: KbCategory[];
  categoryId: string;
  onCategoryId: (value: string) => void;
  error?: string;
}) {
  const props = fieldErrorProps("kb-category", error);
  return (
    <Field
      label={t(MSG.label)}
      required
      id="kb-category"
      hint={t(MSG.hint)}
      error={error}
    >
      {categories.length === 0 ? (
        <p id="kb-category" tabIndex={-1} role="status"
          className="rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn focus:outline-none">
          {t(MSG.none)}
        </p>
      ) : (
        <select
          id="kb-category"
          {...props}
          className={cn(SELECT_CLS, props.className)}
          value={categoryId}
          onChange={(e) => onCategoryId(e.target.value)}
          aria-required="true"
        >
          <option value="">{t(MSG.pick)}</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </select>
      )}
      <p className="text-xs text-muted">{t(MSG.why)}</p>
      {categories.length > 0 && (
        <CategorySuggest
          title={title}
          categories={categories}
          selectedId={categoryId}
          onApply={onCategoryId}
        />
      )}
    </Field>
  );
}
