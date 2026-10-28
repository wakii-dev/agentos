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
    onError: (err) => setError(faqErrorMessage(err, "Không tạo được danh mục.")),
  });

  const submit = () => {
    if (locked) return;
    setError("");
    const s = slug.trim().toLowerCase();
    if (!s || !SLUG_RE.test(s)) {
      setError("Mã danh mục phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: payroll-ops).");
      return;
    }
    if (!label.trim()) {
      setError("Nhập nhãn tiếng Việt để hiển thị.");
      return;
    }
    const dept = ownerDept.trim().toLowerCase();
    if (!dept) {
      setError("Nhập mã phòng ban sở hữu danh mục — bắt buộc (ví dụ: human-resources).");
      return;
    }
    if (!SLUG_RE.test(dept)) {
      setError("Mã phòng ban phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: human-resources).");
      return;
    }
    create.mutate();
  };

  return (
    <Card>
      <h3 className="text-base font-semibold text-ink">Thêm / đổi nhãn danh mục</h3>
      <p className="mt-1 text-xs text-muted">
        Nhập lại đúng mã của một danh mục dùng chung để tạo bản riêng của đơn vị.
      </p>
      <form className="mt-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <ConfigLock locked={locked} className="grid gap-4 sm:grid-cols-3">
          <Field id="kb-cat-slug" label="Mã danh mục" hint="Tiếng Anh, chữ thường, ví dụ: payroll-ops.">
            <TextInput id="kb-cat-slug" value={slug} maxLength={80} onChange={(e) => setSlug(e.target.value)} />
          </Field>
          <Field id="kb-cat-label" label="Nhãn tiếng Việt" hint="Chữ hiện trên văn bản và bộ lọc.">
            <TextInput id="kb-cat-label" value={label} maxLength={200} onChange={(e) => setLabel(e.target.value)} />
          </Field>
          <Field id="kb-cat-new-dept" label="Mã phòng ban"
            hint="Bắt buộc. Tiếng Anh chữ thường, khớp mã phòng ban trên SSO (ví dụ: human-resources). Quyết định ai được thao tác văn bản / FAQ thuộc danh mục.">
            <TextInput id="kb-cat-new-dept" value={ownerDept} maxLength={80} aria-required="true"
              onChange={(e) => setOwnerDept(e.target.value)} />
          </Field>
          <Field id="kb-cat-ord" label="Thứ tự" hint="Số nhỏ hiện trước. Để trống = 0.">
            <TextInput id="kb-cat-ord" inputMode="numeric" value={ord} onChange={(e) => setOrd(e.target.value)} />
          </Field>
          <Field id="kb-cat-new-owner" label="Đầu mối liên hệ"
            hint="Tuỳ chọn — hiện trong lời từ chối khi câu thuộc danh mục này thiếu căn cứ.">
            <TextInput id="kb-cat-new-owner" value={ownerContact} maxLength={200}
              onChange={(e) => setOwnerContact(e.target.value)} />
          </Field>
          <div className="flex flex-col gap-3 sm:col-span-3">
            {error && <ErrorNote message={error} />}
            <Button type="submit" className="self-start" disabled={create.isPending}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              {create.isPending ? "Đang lưu…" : "Lưu danh mục"}
            </Button>
          </div>
        </ConfigLock>
      </form>
    </Card>
  );
}
