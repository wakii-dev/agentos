/**
 * Biểu mẫu "Thêm / đổi nhãn danh mục" của sub-tab Cấu hình → Danh mục (spec kb-doc-faq-lifecycle
 * v2 R-25, R-26). Vai không có `kb.config` thấy biểu mẫu với mọi ô bị khoá (`locked`, R-48) —
 * không có đường gửi.
 *
 * v2 R-25: **mã phòng ban bắt buộc** (ASCII kebab-case, khớp mã phòng ban trên SSO) — nó
 * quyết ai thao tác văn bản / FAQ thuộc danh mục. Chặn sớm ở FE; server kiểm lại và trả 422
 * `DEPARTMENT_REQUIRED` (câu của server hiện nguyên văn).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";
import { SLUG_RE } from "@/components/kb/CategoryRowOwner";
import { ConfigLock } from "@/components/kb/LifecycleConfigShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  createError: { id: "kb.category-create-form.create-error", defaultMessage: "Không tạo được danh mục.", description: "Lỗi" },
  slugFormat: { id: "kb.category-create-form.slug-format", defaultMessage: "Mã danh mục phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: payroll-ops).", description: "Lỗi" },
  needLabel: { id: "kb.category-create-form.need-label", defaultMessage: "Nhập nhãn tiếng Việt để hiển thị.", description: "Lỗi" },
  needDept: { id: "kb.category-create-form.need-dept", defaultMessage: "Nhập mã phòng ban sở hữu danh mục — bắt buộc (ví dụ: human-resources).", description: "Lỗi" },
  deptFormat: { id: "kb.category-create-form.dept-format", defaultMessage: "Mã phòng ban phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: human-resources).", description: "Lỗi" },
  title: { id: "kb.category-create-form.title", defaultMessage: "Thêm / đổi nhãn danh mục", description: "Tiêu đề" },
  intro: { id: "kb.category-create-form.intro", defaultMessage: "Nhập lại đúng mã của một danh mục dùng chung để tạo bản riêng của pháp nhân.", description: "Gợi ý" },
  slug: { id: "kb.category-create-form.slug", defaultMessage: "Mã danh mục", description: "Nhãn" },
  slugHint: { id: "kb.category-create-form.slug-hint", defaultMessage: "Tiếng Anh, chữ thường, ví dụ: payroll-ops.", description: "Gợi ý" },
  label: { id: "kb.category-create-form.label", defaultMessage: "Nhãn tiếng Việt", description: "Nhãn" },
  labelHint: { id: "kb.category-create-form.label-hint", defaultMessage: "Chữ hiện trên văn bản và bộ lọc.", description: "Gợi ý" },
  dept: { id: "kb.category-create-form.dept", defaultMessage: "Mã phòng ban", description: "Nhãn" },
  deptHint: { id: "kb.category-create-form.dept-hint", defaultMessage: "Bắt buộc. Tiếng Anh chữ thường, khớp mã phòng ban trên SSO (ví dụ: human-resources). Quyết định ai được thao tác văn bản / FAQ thuộc danh mục.", description: "Gợi ý" },
  ord: { id: "kb.category-create-form.ord", defaultMessage: "Thứ tự", description: "Nhãn" },
  ordHint: { id: "kb.category-create-form.ord-hint", defaultMessage: "Số nhỏ hiện trước. Để trống = 0.", description: "Gợi ý" },
  owner: { id: "kb.category-create-form.owner", defaultMessage: "Đầu mối liên hệ", description: "Nhãn" },
  ownerHint: { id: "kb.category-create-form.owner-hint", defaultMessage: "Tuỳ chọn — hiện trong lời từ chối khi câu thuộc danh mục này thiếu căn cứ.", description: "Gợi ý" },
  saving: { id: "kb.category-create-form.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  save: { id: "kb.category-create-form.save", defaultMessage: "Lưu danh mục", description: "Nút" },
});

export function CategoryCreateForm({ locked = false }: { locked?: boolean }) {
  const qc = useQueryClient();
  const [slug, setSlug] = useState("");
  const [label, setLabel] = useState("");
  const [ord, setOrd] = useState("");
  const [ownerContact, setOwnerContact] = useState("");
  const [ownerDept, setOwnerDept] = useState("");
  const [error, setError] = useState("");

  const create = useMutation({
    mutationFn: () => {
      const contact = ownerContact.trim();
      return kbApi.createCategory({
        slug: slug.trim().toLowerCase(),
        label: label.trim(),
        ord: ord.trim() ? Number(ord) : 0,
        owner_department_slug: ownerDept.trim().toLowerCase(),
        ...(contact ? { owner_contact: contact } : {}),
      });
    },
    onMutate: () => setError(""),
    onSuccess: () => {
      setSlug(""); setLabel(""); setOrd(""); setOwnerContact(""); setOwnerDept("");
      void qc.invalidateQueries({ queryKey: ["kb", "categories"] });
    },
    onError: (err) => setError(faqErrorMessage(err, t(MSG.createError))),
  });

  const submit = () => {
    if (locked) return;
    setError("");
    const s = slug.trim().toLowerCase();
    if (!s || !SLUG_RE.test(s)) {
      setError(t(MSG.slugFormat));
      return;
    }
    if (!label.trim()) {
      setError(t(MSG.needLabel));
      return;
    }
    const dept = ownerDept.trim().toLowerCase();
    if (!dept) {
      setError(t(MSG.needDept));
      return;
    }
    if (!SLUG_RE.test(dept)) {
      setError(t(MSG.deptFormat));
      return;
    }
    create.mutate();
  };

  return (
    <Card>
      <h3 className="text-base font-semibold text-ink">{t(MSG.title)}</h3>
      <p className="mt-1 text-xs text-muted">
        {t(MSG.intro)}
      </p>
      <form className="mt-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <ConfigLock locked={locked} className="grid gap-4 sm:grid-cols-3">
          <Field id="kb-cat-slug" label={t(MSG.slug)} hint={t(MSG.slugHint)}>
            <TextInput id="kb-cat-slug" value={slug} maxLength={80} onChange={(e) => setSlug(e.target.value)} />
          </Field>
          <Field id="kb-cat-label" label={t(MSG.label)} hint={t(MSG.labelHint)}>
            <TextInput id="kb-cat-label" value={label} maxLength={200} onChange={(e) => setLabel(e.target.value)} />
          </Field>
          <Field id="kb-cat-new-dept" label={t(MSG.dept)}
            hint={t(MSG.deptHint)}>
            <TextInput id="kb-cat-new-dept" value={ownerDept} maxLength={80} aria-required="true"
              onChange={(e) => setOwnerDept(e.target.value)} />
          </Field>
          <Field id="kb-cat-ord" label={t(MSG.ord)} hint={t(MSG.ordHint)}>
            <TextInput id="kb-cat-ord" inputMode="numeric" value={ord} onChange={(e) => setOrd(e.target.value)} />
          </Field>
          <Field id="kb-cat-new-owner" label={t(MSG.owner)}
            hint={t(MSG.ownerHint)}>
            <TextInput id="kb-cat-new-owner" value={ownerContact} maxLength={200}
              onChange={(e) => setOwnerContact(e.target.value)} />
          </Field>
          <div className="flex flex-col gap-3 sm:col-span-3">
            {error && <ErrorNote message={error} />}
            <Button type="submit" className="self-start" disabled={create.isPending}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              {create.isPending ? t(MSG.saving) : t(MSG.save)}
            </Button>
          </div>
        </ConfigLock>
      </form>
    </Card>
  );
}
