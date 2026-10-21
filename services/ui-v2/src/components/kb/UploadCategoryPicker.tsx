/**
 * Ô chọn **danh mục nghiệp vụ** của biểu mẫu thêm văn bản (R-12), kèm cụm đề xuất
 * AI (R-30). Tách khỏi `DocumentUploadForm.tsx` cho gọn file, **không đổi hành vi**:
 * `select` vẫn là đường duy nhất ghi `category_id`, `CategorySuggest` chỉ áp vào ô
 * này qua `onCategoryId`.
 */
import type { KbCategory } from "@/lib/kbDocTypes";
import { Field } from "@/components/ui";
import { CategorySuggest } from "@/components/kb/CategorySuggest";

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
      label="Danh mục nghiệp vụ"
      id="kb-category"
      hint="Câu hỏi đáp sinh từ văn bản này sẽ kế thừa danh mục."
    >
      <select
        id="kb-category"
        className={SELECT_CLS}
        value={categoryId}
        onChange={(e) => onCategoryId(e.target.value)}
      >
        <option value="">Chưa phân loại</option>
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
