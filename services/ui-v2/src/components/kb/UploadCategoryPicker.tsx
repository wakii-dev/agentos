/**
 * Ô chọn **danh mục nghiệp vụ** của biểu mẫu thêm văn bản (R-12; v2 R-25: BẮT BUỘC — danh
 * mục quyết định phòng ban sở hữu, và kiểm trùng trước tải lên cần nó), kèm cụm đề xuất
 * AI (R-30). Tách khỏi `DocumentUploadForm.tsx` cho gọn file, **không đổi hành vi**:
 * `select` vẫn là đường duy nhất ghi `category_id`, `CategorySuggest` chỉ áp vào ô
 * này qua `onCategoryId`.
 */
import type { KbCategory } from "@/lib/kbDocTypes";
import { Field } from "@/components/ui";
import { CategorySuggest } from "@/components/kb/CategorySuggest";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  label: { id: "kb.upload-category-picker.label", defaultMessage: "Danh mục nghiệp vụ *", description: "Nhãn" },
  hint: { id: "kb.upload-category-picker.hint", defaultMessage: "Bắt buộc. FAQ sinh từ văn bản kế thừa danh mục; phòng ban sở hữu lấy theo danh mục.", description: "Gợi ý" },
  pick: { id: "kb.upload-category-picker.pick", defaultMessage: "Chọn danh mục…", description: "Lựa chọn rỗng" },
});

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none " +
  "focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function UploadCategoryPicker({
  title, categories, categoryId, onCategoryId,
}: {
  title: string;
  categories: KbCategory[];
  categoryId: string;
  onCategoryId: (value: string) => void;
}) {
  return (
    <Field
      label={t(MSG.label)}
      id="kb-category"
      hint={t(MSG.hint)}
    >
      <select
        id="kb-category"
        className={SELECT_CLS}
        value={categoryId}
        onChange={(e) => onCategoryId(e.target.value)}
        aria-required="true"
      >
        <option value="">{t(MSG.pick)}</option>
        {categories.map((c) => (
          <option key={c.id} value={c.id}>{c.label}</option>
        ))}
      </select>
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
