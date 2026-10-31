/**
 * Phần theo-hàng của tab "Danh mục" (tách khỏi `CategoriesTab.tsx` cho gọn file,
 * **không đổi hành vi**): form sửa đầu mối của một danh mục riêng (R-30) và cụm
 * thao tác lưu trữ / dùng lại. Xem docstring đầu `CategoriesTab.tsx` cho bối cảnh
 * R-12 / R-30 / TD-0560. v2 R-25 / R-26 / R-48: chỉ Quản trị (`kb.config`) sửa được — vai khác
 * thấy form với ô bị khoá (`locked`, không có đường gửi); mã phòng ban BẮT BUỘC — không xoá trống được (server: 422 `DEPARTMENT_REQUIRED`).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { kbApi, type KbCategoryOwnerFields, type KbCategoryWithOwner } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { Button, Field, TextInput } from "@/components/ui";
import { ConfigLock } from "@/components/kb/LifecycleConfigShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  saveError: { id: "kb.category-row-owner.save-error", defaultMessage: "Không lưu được đầu mối danh mục.", description: "Lỗi" },
  needDept: { id: "kb.category-row-owner.need-dept", defaultMessage: "Mã phòng ban là bắt buộc — không để trống (ví dụ: human-resources).", description: "Lỗi" },
  deptFormat: { id: "kb.category-row-owner.dept-format", defaultMessage: "Mã phòng ban phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: tax-ops).", description: "Lỗi" },
  owner: { id: "kb.category-row-owner.owner", defaultMessage: "Đầu mối liên hệ", description: "Nhãn" },
  ownerHint: { id: "kb.category-row-owner.owner-hint", defaultMessage: "Hiện trong lời từ chối khi câu hỏi thuộc danh mục này mà thiếu căn cứ.", description: "Gợi ý" },
  ownerPh: { id: "kb.category-row-owner.owner-ph", defaultMessage: "Ví dụ: Phòng Nhân sự · hr@fpt.com", description: "Placeholder" },
  dept: { id: "kb.category-row-owner.dept", defaultMessage: "Mã phòng ban", description: "Nhãn" },
  deptHint: { id: "kb.category-row-owner.dept-hint", defaultMessage: "Bắt buộc. Tiếng Anh, chữ thường, khớp mã phòng ban trên SSO (ví dụ: human-resources).", description: "Gợi ý" },
  saveAria: { id: "kb.category-row-owner.save-aria", defaultMessage: "Lưu đầu mối danh mục {label}", description: "aria-label" },
  saving: { id: "kb.category-row-owner.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  save: { id: "kb.category-row-owner.save", defaultMessage: "Lưu đầu mối", description: "Nút" },
  updateError: { id: "kb.category-row-owner.update-error", defaultMessage: "Không cập nhật được danh mục.", description: "Lỗi" },
  sharedRo: { id: "kb.category-row-owner.shared-ro", defaultMessage: "Dùng chung — chỉ đọc.", description: "Nhãn" },
  override: { id: "kb.category-row-owner.override", defaultMessage: "Thêm danh mục cùng mã “{slug}” ở biểu mẫu trên để có bản riêng của pháp nhân.", description: "Gợi ý" },
  archiveAria: { id: "kb.category-row-owner.archive-aria", defaultMessage: "Lưu trữ danh mục {label}", description: "aria-label" },
  reuseAria: { id: "kb.category-row-owner.reuse-aria", defaultMessage: "Dùng lại danh mục {label}", description: "aria-label" },
  archive: { id: "kb.category-row-owner.archive", defaultMessage: "Lưu trữ", description: "Nút" },
  reuse: { id: "kb.category-row-owner.reuse", defaultMessage: "Dùng lại", description: "Nút" },
});

/** Chữ hoa/tiếng Việt/khoảng trắng đều bị backend từ chối ⇒ chặn sớm cho dễ hiểu. */
export const SLUG_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;

/**
 * Sửa đầu mối của MỘT danh mục riêng (R-30). Form cục bộ, chỉ PATCH đúng những
 * trường đã đổi — `""` gửi đi để XOÁ đầu mối, bỏ qua trường không đổi để backend
 * giữ nguyên (ngữ nghĩa `KbCategoryOwnerFields`). Không tự ghi gì khác.
 */
export function CategoryOwnerForm({ row, locked = false }: { row: KbCategoryWithOwner; locked?: boolean }) {
  const qc = useQueryClient();
  const [contact, setContact] = useState(row.owner_contact ?? "");
  const [dept, setDept] = useState(row.owner_department_slug ?? "");
  const [error, setError] = useState("");

  const patch = useMutation({
    mutationFn: (body: KbCategoryOwnerFields) => kbApi.patchCategory(row.id, body),
    onMutate: () => setError(""),
    onSuccess: (updated) => {
      setContact(updated.owner_contact ?? "");
      setDept(updated.owner_department_slug ?? "");
      qc.invalidateQueries({ queryKey: ["kb", "categories"] });
    },
    onError: (err) => setError(faqErrorMessage(err, t(MSG.saveError))),
  });

  const dirty =
    contact.trim() !== (row.owner_contact ?? "") || dept.trim() !== (row.owner_department_slug ?? "");

  const save = () => {
    if (locked) return;
    setError("");
    const slug = dept.trim().toLowerCase();
    if (!slug) {
      setError(t(MSG.needDept));
      return;
    }
    if (!SLUG_RE.test(slug)) {
      setError(t(MSG.deptFormat));
      return;
    }
    // Chỉ gửi trường đã đổi; "" XOÁ, giữ nguyên nếu không đổi.
    const body: KbCategoryOwnerFields = {};
    if (contact.trim() !== (row.owner_contact ?? "")) body.owner_contact = contact.trim();
    if (slug !== (row.owner_department_slug ?? "")) body.owner_department_slug = slug;
    patch.mutate(body);
  };

  return (
    <ConfigLock locked={locked} className="flex flex-col gap-2">
      <Field
        id={`kb-cat-owner-${row.id}`}
        label={t(MSG.owner)}
        hint={t(MSG.ownerHint)}
      >
        <TextInput
          id={`kb-cat-owner-${row.id}`}
          value={contact}
          maxLength={200}
          placeholder={t(MSG.ownerPh)}
          onChange={(e) => setContact(e.target.value)}
        />
      </Field>
      <Field
        id={`kb-cat-dept-${row.id}`}
        label={t(MSG.dept)}
        hint={t(MSG.deptHint)}
      >
        <TextInput
          id={`kb-cat-dept-${row.id}`}
          aria-required="true"
          value={dept}
          maxLength={80}
          onChange={(e) => setDept(e.target.value)}
        />
      </Field>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
      <Button
        variant="ghost"
        className="self-start px-2 py-1 text-xs"
        disabled={patch.isPending || !dirty}
        onClick={save}
        aria-label={t(MSG.saveAria, { label: row.label })}
      >
        {patch.isPending ? t(MSG.saving) : t(MSG.save)}
      </Button>
    </ConfigLock>
  );
}

export function CategoryRowActions({ row, locked = false }: { row: KbCategoryWithOwner; locked?: boolean }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");

  const patch = useMutation({
    mutationFn: (body: { status?: string; label?: string }) => kbApi.patchCategory(row.id, body),
    onMutate: () => setError(""),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb", "categories"] }),
    onError: (err) => setError(faqErrorMessage(err, t(MSG.updateError))),
  });

  if (row.shared) {
    return (
      <div className="text-xs text-muted">
        <p>{t(MSG.sharedRo)}</p>
        <p>{t(MSG.override, { slug: row.slug })}</p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1">
      <Button
        variant="ghost"
        className="self-start px-2 py-1 text-xs"
        disabled={locked || patch.isPending}
        onClick={() => { if (!locked) patch.mutate({ status: row.status === "active" ? "archived" : "active" }); }}
        aria-label={t(row.status === "active" ? MSG.archiveAria : MSG.reuseAria, { label: row.label })}
      >
        {row.status === "active" ? t(MSG.archive) : t(MSG.reuse)}
      </Button>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}
